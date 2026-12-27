from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from audit.models import AuditLog
from vendors.models import Vendor
from healthcare.scope import lock_department_scope, require_departments, scope_to_departments, scope_to_selected_branch
from healthcare.views import FINANCE, HealthcareAPI, inputs, page
from .models import Contract, ContractAmendment, ContractRate, ContractStatus, InsurerTariffMapping
from .services import change_contract, change_amendment, contract_terms


def visible_contracts(request):
    return scope_to_departments(scope_to_selected_branch(Contract.objects.using("default").filter(
        tenant=request.tenant, branch__tenant=request.tenant, branch__active=True,
    ), request), request)


class RateInput(serializers.Serializer):
    item_code = serializers.CharField(max_length=100)
    uom = serializers.CharField(max_length=30)
    unit_rate = serializers.DecimalField(max_digits=18, decimal_places=6, min_value=0)


class ContractInput(serializers.Serializer):
    contract_number = serializers.CharField(max_length=100)
    title = serializers.CharField(max_length=255)
    department = serializers.SlugField(max_length=64)
    vendor = serializers.UUIDField(required=False)
    insurer = serializers.UUIDField(required=False)
    effective_date = serializers.DateField()
    expiry_date = serializers.DateField()
    currency = serializers.RegexField(r"\A[A-Z]{3}\Z", default="INR")
    rates = RateInput(many=True, min_length=1, max_length=100)

    def validate(self, data):
        if bool(data.get("vendor")) == bool(data.get("insurer")):
            raise ValidationError("Choose either an ERP supplier or an insurer for the contract.")
        if data["expiry_date"] < data["effective_date"]:
            raise ValidationError("Contract expiry cannot precede its effective date.")
        rates = {(row["item_code"], row["uom"]) for row in data["rates"]}
        if len(rates) != len(data["rates"]):
            raise ValidationError("Use a single rate per item and unit.")
        return data


def contract_row(row):
    terms = contract_terms(row, timezone.localdate())
    return {"id": row.pk, "contract_number": row.contract_number, "title": row.title,
        "department": row.department, "vendor": row.vendor_id, "insurer": row.insurer_id,
        "kind": "INSURER" if row.insurer_id else "SUPPLIER", "counterparty": row.counterparty,
        "effective_date": row.effective_date, "expiry_date": row.expiry_date, "status": row.status,
        "currency": row.currency, "version": row.version,
        "current_terms": terms,
        "amendments": [amendment_row(amendment) for amendment in row.amendments.all()],
        "tariff_mappings": list(row.tariff_mappings.values("id", "service_code", "service_unit", "item_code", "uom")),
        "rates": [{"item_code": rate.item_code, "uom": rate.uom, "unit_rate": str(rate.unit_rate)}
                  for rate in row.rates.all()]}


class Contracts(HealthcareAPI):
    def get(self, request):
        rows = visible_contracts(request).prefetch_related("rates", "amendments").order_by("-created_at", "pk")
        return page(request, rows, contract_row)

    @transaction.atomic
    def post(self, request):
        self.require(FINANCE)
        branch = self.branch(request)
        lock_department_scope(request)
        data = inputs(ContractInput, request.data)
        require_departments(request, branch, {data["department"]})
        vendor_id, insurer_id = data.pop("vendor", None), data.pop("insurer", None)
        vendor, insurer = None, None
        if insurer_id:
            if not self.access["features"].get("healthcare_claims", {}).get("enabled"):
                raise PermissionDenied("Enable Insurance Claims Intelligence before creating insurer contracts.")
            from healthcare.claim_models import InsuranceProvider
            insurer = get_object_or_404(InsuranceProvider.objects, tenant=request.tenant, pk=insurer_id,
                                        active=True, kind=InsuranceProvider.Kind.INSURER)
        else:
            vendor = get_object_or_404(Vendor.objects.using("default"), tenant=request.tenant, pk=vendor_id, approved=True)
        rates = data.pop("rates")
        row = Contract.objects.create(tenant=request.tenant, branch=branch, vendor=vendor, insurer=insurer,
                                      counterparty=(insurer or vendor).name,
                                      owner=request.user, created_by=request.user, **data)
        ContractRate.objects.bulk_create(ContractRate(contract=row, **rate) for rate in rates)
        AuditLog.objects.create(tenant=request.tenant, branch=branch, actor=request.user,
                                action="contract.created", object_type="contract", object_id=str(row.pk))
        return Response(contract_row(row), status=201)


class ContractAction(serializers.Serializer):
    action = serializers.ChoiceField(choices=["SUBMIT", "APPROVE"])
    version = serializers.IntegerField(min_value=1)


class ContractDetail(HealthcareAPI):
    def get(self, request, pk):
        return Response(contract_row(get_object_or_404(visible_contracts(request).prefetch_related("rates"), pk=pk)))

    @transaction.atomic
    def post(self, request, pk):
        self.require(FINANCE)
        lock_department_scope(request)
        row = get_object_or_404(visible_contracts(request), pk=pk)
        row = change_contract(row, request.user, **inputs(ContractAction, request.data))
        return Response(contract_row(row))


def amendment_row(row):
    return {"id": row.pk, "status": row.status, "version": row.version, "base_version": row.base_version,
            "effective_date": row.effective_date, "expiry_date": row.expiry_date, "rates": row.rates,
            "reason": row.reason, "evidence_reference": row.evidence_reference,
            "created_by": row.created_by_id, "approved_by": row.approved_by_id, "approved_at": row.approved_at}


class AmendmentInput(serializers.Serializer):
    base_version = serializers.IntegerField(min_value=1)
    effective_date = serializers.DateField()
    expiry_date = serializers.DateField()
    reason = serializers.CharField(max_length=500)
    evidence_reference = serializers.CharField(max_length=100)
    rates = RateInput(many=True, min_length=1, max_length=100)

    def validate(self, data):
        if data["effective_date"] < timezone.localdate() or data["expiry_date"] < data["effective_date"]:
            raise ValidationError("Amendments require a start date today or later and a valid expiry date.")
        if len({(row["item_code"], row["uom"]) for row in data["rates"]}) != len(data["rates"]):
            raise ValidationError("Use a single rate per item and unit.")
        data["rates"] = [{**row, "unit_rate": str(row["unit_rate"])} for row in data["rates"]]
        return data


class Amendments(HealthcareAPI):
    @transaction.atomic
    def post(self, request, pk):
        self.require(FINANCE)
        lock_department_scope(request)
        contract = get_object_or_404(visible_contracts(request).select_for_update(of=("self",)), pk=pk)
        data = inputs(AmendmentInput, request.data)
        if (contract.status != ContractStatus.APPROVED or not contract.approved_by_id
            or not contract.effective_date or contract.version != data["base_version"]):
            raise ValidationError("Refresh and use the latest approved contract version.")
        latest = contract.amendments.filter(status=ContractStatus.APPROVED).order_by("-effective_date").first()
        if data["effective_date"] < contract.effective_date or (latest and data["effective_date"] <= latest.effective_date):
            raise ValidationError("Choose an effective date after the latest approved amendment and within the contract timeline.")
        row = ContractAmendment.objects.create(contract=contract, created_by=request.user, **data)
        AuditLog.objects.create(tenant=request.tenant, branch=contract.branch, actor=request.user,
            action="contract.amendment.created", object_type="contract_amendment", object_id=str(row.pk),
            metadata={"contract": str(contract.pk), "evidence_reference": row.evidence_reference})
        return Response(amendment_row(row), status=201)


class AmendmentDetail(HealthcareAPI):
    @transaction.atomic
    def post(self, request, pk, amendment_id):
        self.require(FINANCE)
        lock_department_scope(request)
        contract = get_object_or_404(visible_contracts(request), pk=pk)
        get_object_or_404(ContractAmendment.objects, pk=amendment_id, contract=contract)
        row = change_amendment(contract, amendment_id, request.user, **inputs(ContractAction, request.data))
        return Response(amendment_row(row))


class TariffMappingInput(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    service_code = serializers.SlugField(max_length=100)
    service_unit = serializers.CharField(max_length=30)
    item_code = serializers.CharField(max_length=100)
    uom = serializers.CharField(max_length=30)


class TariffMappings(HealthcareAPI):
    @transaction.atomic
    def post(self, request, pk):
        self.require(FINANCE)
        if not self.access["features"].get("healthcare_claims", {}).get("enabled"):
            raise PermissionDenied("Insurance Claims Intelligence is disabled.")
        lock_department_scope(request)
        contract = get_object_or_404(visible_contracts(request).select_for_update(of=("self",)), pk=pk)
        data = inputs(TariffMappingInput, request.data)
        if (contract.version != data.pop("version") or contract.status != ContractStatus.DRAFT or not contract.insurer_id):
            raise ValidationError("Refresh an insurer contract draft before adding a service mapping.")
        if not contract.rates.filter(item_code=data["item_code"], uom=data["uom"]).exists():
            raise ValidationError("Map to an existing item and unit in this contract's rate schedule.")
        if contract.tariff_mappings.count() >= 100:
            raise ValidationError("A contract supports up to 100 service mappings.")
        if contract.tariff_mappings.filter(service_code=data["service_code"], service_unit=data["service_unit"]).exists():
            raise ValidationError("This contract already maps the service and unit.")
        mapping = InsurerTariffMapping.objects.create(contract=contract, **data)
        contract.version += 1
        contract.save(update_fields=["version", "updated_at"])
        AuditLog.objects.create(tenant=request.tenant, branch=contract.branch, actor=request.user,
            action="contract.tariff_mapped", object_type="contract", object_id=str(contract.pk),
            metadata={"mapping": mapping.pk, "version": contract.version})
        return Response(contract_row(contract), status=201)

