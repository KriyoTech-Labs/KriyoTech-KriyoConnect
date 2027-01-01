from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from audit.models import AuditLog
from inventory.models import StockMovement
from payments.models import PayoutInstruction
from payments.services import with_invoice_balances
from payments.views import PayoutInstructionCollection, PayoutInstructionDecision, payout_payload
from .asset_views import assets_for
from .delivery_models import AssetActivity, AssetPartUsage, HealthcareBudget
from .models import AssetWorkOrder
from .scope import lock_department_scope, require_departments, require_shared_access, scope_to_departments, scope_to_selected_branch
from .views import FINANCE, HealthcareAPI, inputs, money, page, tagged_invoices


class AdvancedAPI(HealthcareAPI):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        from .integration_api import require_module
        require_module(request, "advanced")


def scoped(model, request):
    return scope_to_departments(scope_to_selected_branch(model.objects.filter(
        branch__tenant=request.tenant, branch__active=True), request), request)


def audit(request, row, action, metadata=None):
    AuditLog.objects.create(tenant=request.tenant, branch=row.branch, actor=request.user,
        action="healthcare." + action, object_type=row._meta.model_name, object_id=str(row.pk), metadata=metadata or {})


class Payables(AdvancedAPI):
    def get(self, request):
        rows = with_invoice_balances(tagged_invoices(request)).select_related("healthcare_tag").order_by("invoice_date", "pk")
        return page(request, rows, lambda row: {"id": row.pk, "invoice": row.invoice_number,
            "department": row.healthcare_tag.department, "status": row.status, "outstanding": money(row.outstanding_balance),
            "instructions": [payout_payload(x) for x in row.payout_instructions.select_related("invoice", "vendor", "requested_by", "reviewed_by").order_by("-created_at")[:5]]})

    @transaction.atomic
    def post(self, request, pk):
        self.require(FINANCE)
        if not self.access["features"].get("payment_tracking", {}).get("enabled"):
            raise PermissionDenied("Enable the existing ERP payment workflow before preparing payouts.")
        require_shared_access(request)
        lock_department_scope(request)
        get_object_or_404(tagged_invoices(request).select_for_update(of=("self",)), pk=pk)
        if str(request.data.get("invoice_id")) != str(pk):
            raise ValidationError("The invoice must match the selected Healthcare record.")
        return PayoutInstructionCollection().post(request)


class PayableDecision(AdvancedAPI):
    @transaction.atomic
    def post(self, request, pk):
        self.require(FINANCE)
        if not self.access["features"].get("payment_tracking", {}).get("enabled"):
            raise PermissionDenied("Enable the existing ERP payment workflow before reviewing payouts.")
        require_shared_access(request)
        lock_department_scope(request)
        get_object_or_404(PayoutInstruction.objects.filter(invoice__in=tagged_invoices(request)), pk=pk)
        return PayoutInstructionDecision().post(request, instruction_id=pk)


class ActivityInput(serializers.ModelSerializer):
    asset = serializers.UUIDField()
    class Meta:
        model = AssetActivity
        fields = ["asset", "kind", "started_at", "ended_at", "reference"]


class AssetActivities(AdvancedAPI):
    readers = FINANCE | {"STORE", "AUDITOR", "APPROVER"}
    def get(self, request):
        return page(request, scoped(AssetActivity, request).select_related("asset").order_by("-started_at"), lambda row: {
            "id": row.pk, "asset": row.asset_id, "asset_name": row.asset.name, "kind": row.kind,
            "started_at": row.started_at, "ended_at": row.ended_at, "reference": row.reference, "version": row.version,
            "hours": str(round(Decimal(str(((row.ended_at or timezone.now()) - row.started_at).total_seconds())) / 3600, 2))})

    @transaction.atomic
    def post(self, request):
        self.require(FINANCE | {"STORE"})
        lock_department_scope(request)
        data = inputs(ActivityInput, request.data)
        asset = get_object_or_404(assets_for(request).select_for_update(of=("self",)), pk=data.pop("asset"))
        start, end = data["started_at"], data.get("ended_at")
        if start > timezone.now() or (end and (end <= start or end > timezone.now())):
            raise ValidationError("Record an actual activity interval ending after its start and no later than now.")
        from django.db.models import Q
        if asset.activity.filter(started_at__lt=end or timezone.now()).filter(Q(ended_at__isnull=True) | Q(ended_at__gt=start)).exists():
            raise ValidationError("The activity overlaps an existing utilization or downtime interval.")
        row = AssetActivity.objects.create(branch=asset.branch, department=asset.department, asset=asset, created_by=request.user, **data)
        audit(request, row, "asset_activity.recorded")
        return Response({"id": row.pk, "version": row.version}, status=201)

    @transaction.atomic
    def patch(self, request, pk):
        self.require(FINANCE | {"STORE"})
        lock_department_scope(request)
        row = get_object_or_404(scoped(AssetActivity, request).select_for_update(), pk=pk)
        version = serializers.IntegerField(min_value=1).run_validation(request.data.get("version"))
        end = serializers.DateTimeField().run_validation(request.data.get("ended_at"))
        if row.ended_at or version != row.version or not row.started_at < end <= timezone.now():
            raise ValidationError("Refresh an open activity and supply a valid end time.")
        row.ended_at, row.version = end, row.version + 1
        row.save(update_fields=["ended_at", "version"])
        audit(request, row, "asset_activity.closed")
        return Response({"version": row.version})


class AssetParts(AdvancedAPI):
    readers = FINANCE | {"STORE", "AUDITOR"}
    def get(self, request):
        return page(request, scoped(AssetPartUsage, request).select_related("work_order__asset", "stock_movement__stock_item").order_by("-created_at"),
            lambda row: {"id": row.pk, "asset": row.work_order.asset.name, "work_order": row.work_order_id,
                "item": row.stock_movement.stock_item.name, "quantity": str(row.stock_movement.quantity), "cost": money(row.stock_movement.total_cost)})

    @transaction.atomic
    def post(self, request):
        self.require(FINANCE | {"STORE"})
        require_shared_access(request)
        lock_department_scope(request)
        work = get_object_or_404(AssetWorkOrder.objects.select_for_update().filter(asset__in=assets_for(request)),
            pk=serializers.UUIDField().run_validation(request.data.get("work_order")))
        movement = get_object_or_404(StockMovement.objects.select_for_update(),
            pk=serializers.UUIDField().run_validation(request.data.get("stock_movement")), tenant=request.tenant,
            branch=work.asset.branch, status="POSTED", movement_type="ISSUE", client__isnull=True)
        from .hospital_extended_models import HospitalBloodIssue, HospitalDietOrder
        if (AssetPartUsage.objects.filter(stock_movement=movement).exists() or HospitalBloodIssue.objects.filter(stock_movement=movement).exists()
            or HospitalDietOrder.objects.filter(stock_movement=movement).exists()):
            raise ValidationError("This ERP stock issue is already attributed to maintenance.")
        row = AssetPartUsage.objects.create(branch=work.asset.branch, department=work.asset.department,
            work_order=work, stock_movement=movement, created_by=request.user)
        audit(request, row, "asset_part.attributed")
        return Response({"id": row.pk}, status=201)


class MaintenanceInvoice(AdvancedAPI):
    @transaction.atomic
    def patch(self, request, pk):
        self.require(FINANCE)
        lock_department_scope(request)
        row = get_object_or_404(AssetWorkOrder.objects.filter(asset__in=assets_for(request)).select_for_update(), pk=pk)
        if row.version != serializers.IntegerField(min_value=1).run_validation(request.data.get("version")):
            raise ValidationError("Refresh the work order.")
        invoice = get_object_or_404(tagged_invoices(request), pk=serializers.UUIDField().run_validation(request.data.get("invoice")),
            branch=row.asset.branch, healthcare_tag__department=row.asset.department)
        if row.supplier_invoice_id and row.supplier_invoice_id != invoice.pk:
            raise ValidationError("The work order already references another supplier invoice.")
        row.supplier_invoice, row.version = invoice, row.version + 1
        row.save(update_fields=["supplier_invoice", "version"])
        AuditLog.objects.create(tenant=request.tenant, branch=row.asset.branch, actor=request.user,
            action="healthcare.maintenance.invoice_linked", object_type="asset_work_order", object_id=str(row.pk))
        return Response({"version": row.version, "invoice": invoice.pk})


class BudgetInput(serializers.ModelSerializer):
    class Meta:
        model = HealthcareBudget
        fields = ["department", "starts_on", "ends_on", "amount", "reference"]


class Budgets(AdvancedAPI):
    def get(self, request):
        def row(budget):
            from .advanced_reporting import budget_actual
            actual = budget_actual(request, budget)
            return {"id": budget.pk, "department": budget.department, "starts_on": budget.starts_on, "ends_on": budget.ends_on,
                "amount": money(budget.amount), "actual": money(actual), "variance": money(budget.amount-actual),
                "approved": bool(budget.approved_by_id), "version": budget.version, "reference": budget.reference}
        return page(request, scoped(HealthcareBudget, request).order_by("-starts_on"), row)

    @transaction.atomic
    def post(self, request):
        self.require(FINANCE)
        branch = self.branch(request)
        lock_department_scope(request)
        data = inputs(BudgetInput, request.data)
        require_departments(request, branch, {data["department"]})
        if data["amount"] <= 0 or data["ends_on"] < data["starts_on"]:
            raise ValidationError("Use a positive budget with valid dates.")
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=branch.pk)
        if HealthcareBudget.objects.filter(branch=branch, department=data["department"], starts_on__lte=data["ends_on"], ends_on__gte=data["starts_on"]).exists():
            raise ValidationError("Budget periods cannot overlap in a department.")
        row = HealthcareBudget.objects.create(branch=branch, created_by=request.user, **data)
        audit(request, row, "budget.created")
        return Response({"id": row.pk}, status=201)

    @transaction.atomic
    def patch(self, request, pk):
        self.require(FINANCE)
        lock_department_scope(request)
        row = get_object_or_404(scoped(HealthcareBudget, request).select_for_update(), pk=pk)
        if row.created_by_id == request.user.pk or row.approved_by_id:
            raise PermissionDenied("A different finance user must approve an unapproved budget.")
        if row.version != serializers.IntegerField().run_validation(request.data.get("version")):
            raise ValidationError("Refresh the budget.")
        row.approved_by, row.version = request.user, row.version+1
        row.save(update_fields=["approved_by", "version"])
        audit(request, row, "budget.approved")
        return Response({"version": row.version})
