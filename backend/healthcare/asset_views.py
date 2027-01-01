from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from audit.models import AuditLog
from contracts.models import Contract, ContractStatus
from contracts.services import contract_terms

from .models import AssetWorkOrder, MedicalAsset
from .scope import lock_department_scope, require_departments, scope_to_departments, scope_to_selected_branch
from .views import FINANCE, HealthcareAPI, inputs, money, page


ASSET_READ = FINANCE | {"APPROVER", "AUDITOR", "STORE"}
ASSET_WRITE = FINANCE | {"STORE"}


class AssetAPI(HealthcareAPI):
    readers = ASSET_READ


def assets_for(request):
    rows = scope_to_selected_branch(
        MedicalAsset.objects.using("default").filter(branch__tenant=request.tenant, branch__active=True),
        request,
    )
    return scope_to_departments(rows, request)


class AssetInput(serializers.ModelSerializer):
    serial_number = serializers.CharField(max_length=100)
    asset_tag = serializers.CharField(max_length=100)
    purchase_value = serializers.DecimalField(max_digits=16, decimal_places=2, min_value=0)

    class Meta:
        model = MedicalAsset
        fields = (
            "id", "department", "name", "category", "manufacturer", "model", "serial_number",
            "asset_tag", "location", "purchase_date", "purchase_value", "warranty_end", "amc_end",
            "next_maintenance", "next_calibration", "status", "telemetry_enabled",
        )
        read_only_fields = ("id",)


def asset_row(asset):
    amc = amc_details(asset)
    return AssetInput(asset).data | {
        "branch": asset.branch_id,
        "work_orders": asset.work_orders.count(),
        "due_maintenance": bool(asset.next_maintenance and asset.next_maintenance <= timezone.localdate()),
        "due_calibration": bool(asset.next_calibration and asset.next_calibration <= timezone.localdate()),
        "amc_contract": asset.amc_contract_id, "amc_version": asset.amc_version,
        "amc": amc, "amc_end": amc["expiry_date"] if amc else asset.amc_end,
    }


def amc_details(asset):
    if not asset.amc_contract_id:
        return None
    contract = asset.amc_contract
    today = timezone.localdate()
    terms = contract_terms(contract, today)
    valid = (contract.status == ContractStatus.APPROVED and bool(contract.approved_by_id)
             and contract.tenant_id == asset.branch.tenant_id and contract.branch_id == asset.branch_id
             and contract.department == asset.department)
    start, end = terms["effective_date"], terms["expiry_date"]
    coverage = "UNAVAILABLE" if not valid or not start or not end else (
        "UPCOMING" if today < start else "EXPIRED" if today > end else "ACTIVE")
    return {"contract": contract.pk, "contract_number": contract.contract_number, "supplier": contract.counterparty,
            "effective_date": start, "expiry_date": end, "coverage": coverage, "amendment": terms["amendment"]}


def save_asset(asset):
    try:
        with transaction.atomic():
            asset.save(using="default")
    except IntegrityError:
        duplicates = MedicalAsset.objects.using("default").filter(branch_id=asset.branch_id).exclude(pk=asset.pk)
        if duplicates.filter(Q(serial_number=asset.serial_number) | Q(asset_tag=asset.asset_tag)).exists():
            raise ValidationError("This serial number or asset tag is already registered in this branch.") from None
        raise


def payload_with_optional_dates(payload, fields):
    normalized = payload.copy()
    for field in fields:
        if normalized.get(field) == "":
            normalized[field] = None
    return normalized


class Assets(AssetAPI):
    def get(self, request):
        rows = assets_for(request).select_related("branch", "amc_contract").prefetch_related(
            "work_orders", "amc_contract__rates", "amc_contract__amendments").order_by("name", "asset_tag")
        if status := request.query_params.get("status"):
            rows = rows.filter(status=status)
        if category := request.query_params.get("category"):
            rows = rows.filter(category__iexact=category[:64])
        return page(request, rows, asset_row)

    @transaction.atomic
    def post(self, request):
        self.require(ASSET_WRITE)
        branch = self.branch(request)
        payload = payload_with_optional_dates(request.data, ("purchase_date", "warranty_end", "amc_end", "next_maintenance", "next_calibration"))
        data = inputs(AssetInput, payload)
        lock_department_scope(request)
        require_departments(request, branch, {data["department"]})
        asset = MedicalAsset(branch=branch, **data)
        save_asset(asset)
        AuditLog.objects.create(
            tenant=request.tenant, branch=branch, actor=request.user,
            action="healthcare.asset.created", object_type="medical_asset", object_id=str(asset.pk),
        )
        return Response(asset_row(asset), status=201)


class AssetDetail(AssetAPI):
    @transaction.atomic
    def put(self, request, pk):
        self.require(ASSET_WRITE)
        lock_department_scope(request)
        asset = get_object_or_404(assets_for(request).select_for_update(of=("self",)), pk=pk)
        payload = payload_with_optional_dates(request.data, ("purchase_date", "warranty_end", "amc_end", "next_maintenance", "next_calibration"))
        data = inputs(AssetInput, payload)
        require_departments(request, asset.branch, {data["department"]})
        if asset.amc_contract_id:
            if data["department"] != asset.department:
                raise ValidationError("Unlink the AMC contract before moving this asset to another department.")
            if "amc_end" in data and data["amc_end"] != amc_details(asset)["expiry_date"]:
                raise ValidationError("Linked AMC dates are managed by approved contract terms.")
            data.pop("amc_end", None)
        for key, value in data.items():
            if key != "id":
                setattr(asset, key, value)
        save_asset(asset)
        AuditLog.objects.create(
            tenant=request.tenant, branch_id=asset.branch_id, actor=request.user,
            action="healthcare.asset.updated", object_type="medical_asset", object_id=str(asset.pk),
        )
        return Response(asset_row(asset))


class AMCInput(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    contract = serializers.UUIDField(allow_null=True)
    evidence_reference = serializers.CharField(max_length=100)


class AssetAMC(AssetAPI):
    @transaction.atomic
    def patch(self, request, pk):
        self.require(FINANCE)
        lock_department_scope(request)
        asset = get_object_or_404(assets_for(request).select_for_update(of=("self",)), pk=pk)
        data = inputs(AMCInput, request.data)
        if data["version"] != asset.amc_version:
            raise ValidationError("This AMC link changed. Refresh before updating it.")
        previous = str(asset.amc_contract_id) if asset.amc_contract_id else None
        contract = None
        if data["contract"]:
            contract = get_object_or_404(Contract.objects.select_for_update().filter(
                tenant=request.tenant, branch=asset.branch, department=asset.department), pk=data["contract"])
            terms = contract_terms(contract, timezone.localdate())
            if (contract.status != ContractStatus.APPROVED or not contract.approved_by_id or not contract.vendor_id
                or not terms["effective_date"] or not terms["expiry_date"] or terms["expiry_date"] < timezone.localdate()):
                raise ValidationError("Choose an approved AMC contract with current or upcoming coverage.")
            if asset.status == MedicalAsset.Status.RETIRED:
                raise ValidationError("Retired assets cannot receive an AMC link.")
        asset.amc_contract = contract
        asset.amc_version += 1
        asset.save(update_fields=["amc_contract", "amc_version"])
        AuditLog.objects.create(tenant=request.tenant, branch=asset.branch, actor=request.user,
            action="healthcare.asset.amc_changed", object_type="medical_asset", object_id=str(asset.pk),
            metadata={"previous_contract": previous, "contract": str(contract.pk) if contract else None,
                      "version": asset.amc_version, "evidence_reference": data["evidence_reference"]})
        return Response(asset_row(asset))


class WorkOrderInput(serializers.ModelSerializer):
    class Meta:
        model = AssetWorkOrder
        fields = (
            "id", "kind", "status", "scheduled_date", "completed_date", "vendor_name", "reference",
            "expenditure", "notes", "version", "supplier_invoice",
        )
        read_only_fields = fields


class WorkOrderCreate(serializers.Serializer):
    asset = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=AssetWorkOrder.Kind.choices)
    scheduled_date = serializers.DateField()
    vendor_name = serializers.CharField(max_length=160, required=False, allow_blank=True, default="")
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        unknown = set(self.initial_data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({key: "Unknown field." for key in sorted(unknown)})
        return attrs


class WorkOrderTransition(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    status = serializers.ChoiceField(choices=[
        AssetWorkOrder.Status.IN_PROGRESS,
        AssetWorkOrder.Status.COMPLETED,
        AssetWorkOrder.Status.CANCELLED,
    ])
    completed_date = serializers.DateField(required=False)
    next_due_date = serializers.DateField(required=False)
    expenditure = serializers.DecimalField(max_digits=16, decimal_places=2, min_value=0, required=False)
    vendor_name = serializers.CharField(max_length=160, required=False, allow_blank=True)
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        unknown = set(self.initial_data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({key: "Unknown field." for key in sorted(unknown)})
        return attrs


def work_order_row(row):
    return WorkOrderInput(row).data | {
        "asset": row.asset_id,
        "asset_name": row.asset.name,
        "asset_tag": row.asset.asset_tag,
        "expenditure": money(row.expenditure),
    }


class WorkOrders(AssetAPI):
    def get(self, request):
        asset_id = request.query_params.get("asset")
        rows = AssetWorkOrder.objects.using("default").filter(asset__in=assets_for(request))
        if asset_id:
            rows = rows.filter(asset_id=asset_id)
        if status := request.query_params.get("status"):
            rows = rows.filter(status=status)
        return page(request, rows.select_related("asset").order_by("-scheduled_date", "-pk"), work_order_row)

    @transaction.atomic
    def post(self, request):
        self.require(ASSET_WRITE)
        lock_department_scope(request)
        payload = payload_with_optional_dates(request.data, ("completed_date",))
        data = inputs(WorkOrderCreate, payload)
        asset_id = data.pop("asset")
        asset = get_object_or_404(assets_for(request).select_for_update(of=("self",)), pk=asset_id)
        row = AssetWorkOrder.objects.using("default").create(
            asset=asset, created_by=request.user, status=AssetWorkOrder.Status.OPEN,
            expenditure=0, **data,
        )
        AuditLog.objects.create(
            tenant=request.tenant, branch_id=asset.branch_id, actor=request.user,
            action="healthcare.asset_work_order.created", object_type="asset_work_order", object_id=str(row.pk),
            metadata={"status": row.status, "version": row.version},
        )
        return Response(work_order_row(row), status=201)


class AssetWorkOrderDetail(AssetAPI):
    @transaction.atomic
    def patch(self, request, pk):
        self.require(ASSET_WRITE)
        lock_department_scope(request)
        row = get_object_or_404(
            AssetWorkOrder.objects.using("default").filter(asset__in=assets_for(request))
            .select_related("asset").select_for_update(of=("self",)),
            pk=pk,
        )
        payload = payload_with_optional_dates(request.data, ("completed_date",))
        data = inputs(WorkOrderTransition, payload)
        if data["version"] != row.version:
            raise ValidationError({"version": "This work order changed. Reload it before recording another update."})

        allowed = {
            AssetWorkOrder.Status.OPEN: {AssetWorkOrder.Status.IN_PROGRESS, AssetWorkOrder.Status.CANCELLED},
            AssetWorkOrder.Status.IN_PROGRESS: {AssetWorkOrder.Status.COMPLETED, AssetWorkOrder.Status.CANCELLED},
        }
        next_status = data["status"]
        if next_status not in allowed.get(row.status, set()):
            raise ValidationError({"status": f"A {row.status.lower()} work order cannot move to {next_status.lower()}."})

        completing = next_status == AssetWorkOrder.Status.COMPLETED
        if completing and ("completed_date" not in data or "expenditure" not in data):
            raise ValidationError({"completed_date": "Completion requires both a completion date and expenditure."})
        if not completing and ({"completed_date", "expenditure", "next_due_date"} & data.keys()):
            raise ValidationError({"status": "Completion date and expenditure can only be recorded when completing work."})
        schedule_field = {
            AssetWorkOrder.Kind.PREVENTIVE: "next_maintenance",
            AssetWorkOrder.Kind.CALIBRATION: "next_calibration",
        }.get(row.kind)
        next_due = data.get("next_due_date")
        if next_due and (not schedule_field or next_due <= data["completed_date"]):
            raise ValidationError({"next_due_date": "Choose a preventive or calibration due date after completion."})

        previous_status = row.status
        for field in ("vendor_name", "reference", "notes"):
            if field in data:
                setattr(row, field, data[field])
        row.status = next_status
        if completing:
            row.completed_date = data["completed_date"]
            row.expenditure = data["expenditure"]
        row.version += 1
        row.save()
        if next_due:
            MedicalAsset.objects.using("default").filter(pk=row.asset_id).update(**{schedule_field: next_due})
        AuditLog.objects.create(
            tenant=request.tenant, branch_id=row.asset.branch_id, actor=request.user,
            action="healthcare.asset_work_order.status_changed",
            object_type="asset_work_order", object_id=str(row.pk),
            metadata={
                "previous_status": previous_status,
                "status": row.status,
                "version": row.version,
                "completed_date": row.completed_date.isoformat() if row.completed_date else None,
                "expenditure": money(row.expenditure),
                "next_due_date": next_due.isoformat() if next_due else None,
            },
        )
        return Response(work_order_row(row))


class AssetOverview(AssetAPI):
    def get(self, request):
        today = timezone.localdate()
        assets = assets_for(request)
        overdue = assets.filter(
            Q(next_maintenance__lt=today) | Q(next_calibration__lt=today),
            status=MedicalAsset.Status.ACTIVE,
        ).count()
        work_orders = AssetWorkOrder.objects.filter(asset__in=assets)
        open_orders = work_orders.exclude(status__in=["COMPLETED", "CANCELLED"])
        completed_orders = work_orders.filter(status=AssetWorkOrder.Status.COMPLETED)
        return Response({
            "assets": assets.count(),
            "out_of_service": assets.filter(status=MedicalAsset.Status.OUT_OF_SERVICE).count(),
            "overdue_schedules": overdue,
            "open_work_orders": open_orders.count(),
            "maintenance_expenditure": money(completed_orders.aggregate(total=Sum("expenditure"))["total"]),
        })


class AssetAlerts(AssetAPI):
    def get(self, request):
        days = serializers.IntegerField(min_value=1, max_value=365).run_validation(
            request.query_params.get("days", "30"),
        )
        today = timezone.localdate()
        window_end = today + timedelta(days=days)
        fields = (
            ("next_maintenance", "MAINTENANCE"),
            ("next_calibration", "CALIBRATION"),
            ("warranty_end", "WARRANTY"),
            ("amc_end", "AMC"),
        )
        due_query = Q()
        for field, _ in fields:
            due_query |= Q(**{f"{field}__lte": window_end})
        assets = assets_for(request).filter(due_query | Q(amc_contract__isnull=False)).exclude(
            status=MedicalAsset.Status.RETIRED).select_related("branch", "amc_contract").prefetch_related(
                "amc_contract__rates", "amc_contract__amendments")
        rows = []
        for asset in assets.order_by("branch_id", "department", "asset_tag"):
            for field, kind in fields:
                amc = amc_details(asset) if kind == "AMC" else None
                due_date = amc["expiry_date"] if amc else getattr(asset, field)
                if due_date is None or due_date > window_end:
                    continue
                if due_date < today:
                    status = "OVERDUE" if kind in {"MAINTENANCE", "CALIBRATION"} else "EXPIRED"
                elif due_date == today:
                    status = "DUE"
                else:
                    status = "UPCOMING"
                rows.append({
                    "id": f"{asset.pk}:{kind}",
                    "asset": str(asset.pk),
                    "asset_name": asset.name,
                    "asset_tag": asset.asset_tag,
                    "branch": str(asset.branch_id),
                    "department": asset.department,
                    "kind": kind,
                    "status": status,
                    "due_date": due_date.isoformat(),
                    "days_until_due": (due_date - today).days,
                })
        rows.sort(key=lambda row: (row["due_date"], row["asset_tag"], row["kind"]))
        return page(request, rows, lambda row: row)
