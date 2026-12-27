from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from audit.models import AuditLog
from rule_reconciliation.services.universal_engine import ToleranceManager
from rule_reconciliation.strategies.base import RuleCheck

from .models import Contract, ContractAmendment, ContractStatus, ContractVersion

ZERO = Decimal("0")


def contract_terms(contract, day):
    """Select approved terms by service/invoice date; base terms remain immutable."""
    approved = [row for row in contract.amendments.all()
                if row.status == ContractStatus.APPROVED and row.effective_date <= day]
    amendment = max(approved, key=lambda row: (row.effective_date, row.pk), default=None)
    if amendment:
        return {"effective_date": amendment.effective_date, "expiry_date": amendment.expiry_date,
                "rates": amendment.rates, "amendment": amendment.pk}
    return {"effective_date": contract.effective_date, "expiry_date": contract.expiry_date,
            "rates": [{"item_code": row.item_code, "uom": row.uom, "unit_rate": str(row.unit_rate)}
                      for row in contract.rates.all()], "amendment": None}


def contract_invoice_checks(contract, invoice, department):
    checks = []

    def check(code, passed, message, expected="", actual=""):
        checks.append(RuleCheck(code, "PASS" if passed else "FAIL", message=message,
                                expected=str(expected), actual=str(actual)).to_dict())

    check("CONTRACT_SCOPE", contract.tenant_id == invoice.tenant_id and contract.branch_id == invoice.branch_id
          and contract.department == department, "The contract must cover the invoice branch and department.")
    check("CONTRACT_APPROVAL", contract.status == ContractStatus.APPROVED and bool(contract.approved_by_id),
          "An independently approved contract is required.")
    check("CONTRACT_SUPPLIER", bool(contract.vendor_id) and contract.vendor_id == invoice.vendor_id,
          "The supplier must match the contract.")
    check("CONTRACT_CURRENCY", contract.currency == invoice.tenant.settings.get("healthcare_currency", "INR"),
          "The contract currency must match the workspace reporting currency.")
    day = invoice.invoice_date
    terms = contract_terms(contract, day or timezone.localdate())
    check("CONTRACT_PERIOD", bool(day and terms["effective_date"] and terms["expiry_date"]
          and terms["effective_date"] <= day <= terms["expiry_date"]), "The invoice date must fall within the contract period.",
          terms["amendment"] or "Base contract", day)
    rates = {(row["item_code"], row["uom"]): Decimal(row["unit_rate"]) for row in terms["rates"]}
    lines = list(invoice.lines.using("default").filter(tenant_id=invoice.tenant_id).order_by("line_no", "pk"))
    check("CONTRACT_LINES", bool(lines), "Invoice lines are required to check contracted unit rates.")
    for line in lines:
        rate = rates.get((line.item_code, line.uom))
        check("CONTRACT_RATE", rate is not None and ToleranceManager.amount_within_tolerance(
            rate, line.rate, ZERO, ZERO), f"Contracted rate for invoice line {line.line_no}.",
            rate if rate is not None else "No matching contract item and unit", line.rate)
    return checks


@transaction.atomic
def change_contract(contract, actor, version, action):
    contract = Contract.objects.select_for_update().get(pk=contract.pk)
    if version != contract.version:
        raise ValidationError("This contract changed. Refresh before submitting.")
    if action == "SUBMIT" and contract.status == ContractStatus.DRAFT:
        from .tariffs import validate_insurer_terms
        validate_insurer_terms(contract)
        if not contract.rates.using("default").exists():
            raise ValidationError("Record at least one contracted rate before submitting.")
        contract.status = ContractStatus.APPROVAL_PENDING
    elif action == "APPROVE" and contract.status == ContractStatus.APPROVAL_PENDING:
        if actor.pk == contract.created_by_id:
            raise PermissionDenied("Another finance user must approve this contract.")
        from .tariffs import validate_insurer_terms
        validate_insurer_terms(contract)
        contract.status = ContractStatus.APPROVED
        contract.approved_by = actor
        contract.approved_at = timezone.now()
    else:
        raise ValidationError("This transition is unavailable for the current contract.")
    contract.version += 1
    contract.save(update_fields=["status", "version", "approved_by", "approved_at"])
    AuditLog.objects.create(tenant=contract.tenant, branch=contract.branch, actor=actor,
        action="contract." + action.lower(), object_type="contract", object_id=str(contract.pk),
        metadata={"version": contract.version})
    return contract


@transaction.atomic
def change_amendment(contract, pk, actor, version, action):
    contract = Contract.objects.select_for_update().get(pk=contract.pk)
    amendment = ContractAmendment.objects.select_for_update().get(pk=pk, contract=contract)
    if amendment.version != version or contract.version != amendment.base_version:
        raise ValidationError("This contract or amendment changed. Prepare a new amendment from the latest contract.")
    if contract.status != ContractStatus.APPROVED or not contract.approved_by_id:
        raise ValidationError("Only approved contracts can be amended.")
    if action == "SUBMIT" and amendment.status == ContractStatus.DRAFT:
        amendment.status = ContractStatus.APPROVAL_PENDING
    elif action == "APPROVE" and amendment.status == ContractStatus.APPROVAL_PENDING:
        if actor.pk == amendment.created_by_id:
            raise PermissionDenied("Another finance user must approve this amendment.")
        latest = contract.amendments.filter(status=ContractStatus.APPROVED).order_by("-effective_date").first()
        if amendment.effective_date < timezone.localdate() or (latest and amendment.effective_date <= latest.effective_date):
            raise ValidationError("Amendments must start today or later and after the latest approved amendment.")
        from .tariffs import validate_insurer_terms
        validate_insurer_terms(contract, rates=amendment.rates, expiry=amendment.expiry_date)
        amendment.status = ContractStatus.APPROVED
        amendment.approved_by = actor
        amendment.approved_at = timezone.now()
        previous_terms = contract_terms(contract, amendment.effective_date)
        ContractVersion.objects.create(contract=contract, version=contract.version,
            metadata_snapshot={"effective_date": str(previous_terms["effective_date"]), "expiry_date": str(previous_terms["expiry_date"]),
                "amendment": previous_terms["amendment"],
                "approved_amendments": list(contract.amendments.filter(status=ContractStatus.APPROVED).values_list("pk", flat=True)),
                "rates": previous_terms["rates"]},
            change_notes=amendment.reason, created_by=actor)
        contract.version += 1
        contract.save(update_fields=["version", "updated_at"])
    else:
        raise ValidationError("This amendment transition is unavailable.")
    amendment.version += 1
    amendment.save(update_fields=["status", "version", "approved_by", "approved_at"])
    AuditLog.objects.create(tenant=contract.tenant, branch=contract.branch, actor=actor,
        action="contract.amendment." + action.lower(), object_type="contract_amendment", object_id=str(amendment.pk),
        metadata={"contract": str(contract.pk), "version": amendment.version, "evidence_reference": amendment.evidence_reference})
    return amendment

