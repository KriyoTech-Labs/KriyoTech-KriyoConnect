"""Recorded insurer evidence; existing claims and ERP journals stay authoritative."""
import hashlib
import json
import re
from decimal import Decimal
from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError, PermissionDenied
from .cashless_models import CashlessCase, CashlessEvent, CashlessRequest, CashlessFollowup

ZERO = Decimal("0")


def evidence_reference(value, fallback):
    """Keep human references when the existing claim contract permits them."""
    return value if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}", value) else str(fallback)


def policy_fingerprint(policy):
    fields = {name: str(getattr(policy, name)) for name in ["branch_id", "department", "insurer_id", "tpa_id", "member_reference", "policy_reference", "valid_from", "valid_until", "verification_reference", "preauthorization_required"]}
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def permission(case):
    from .administration_api import consent
    consent(case.patient, "ADMINISTRATION")
    consent(case.patient, "INSURANCE")
    if case.patient.branch_id != case.branch_id:
        raise ValidationError("Registration scope changed; review the case with registration.")


def coverage(case):
    permission(case)
    policy = case.policy
    date = case.service_date
    if (case.status == "CANCELLED" or case.coverage_status != "VERIFIED" or not case.coverage_expires_on
        or case.coverage_expires_on < timezone.localdate() or case.coverage_limit <= 0
        or case.policy_fingerprint != policy_fingerprint(policy) or not policy.verification_reference
        or not policy.valid_from <= date <= policy.valid_until or not policy.insurer.active
        or policy.tpa_id and not policy.tpa.active):
        raise ValidationError("Current source coverage verification and unchanged active policy evidence are required.")


def value(raw, positive=False):
    return serializers.DecimalField(max_digits=16, decimal_places=2, min_value=Decimal("0.01") if positive else ZERO).run_validation(raw)


def reference(raw):
    return serializers.RegexField(r"\A[A-Za-z0-9][A-Za-z0-9._:/-]*\Z", max_length=100).run_validation(raw)


def note(raw):
    return serializers.CharField(max_length=4000).run_validation(raw)


def event(request, case, action, ref, content="", snapshot=None):
    from .hospital_workflows import protected
    from .extension_api import audit
    CashlessEvent.objects.create(branch=case.branch, department=case.department, created_by=request.user,
        case=case, action=action, reference=ref, encrypted_content=protected({"content": content}), snapshot=snapshot or {})
    case.version += 1
    case.save()
    audit(request, case, "cashless."+action.lower(), {"reference": ref, "version": case.version})


def authorized_amount(case):
    latest = case.requests.filter(status="APPROVED", kind__in=["INITIAL", "ENHANCEMENT"]).order_by("-created_at", "-pk").first()
    return latest.approved_amount if latest else ZERO


def insurer_received(case):
    from .claims import received_amount
    return received_amount(case.claim) if case.claim_id else ZERO


def invoice_collected(invoice):
    case = CashlessCase.objects.filter(invoice=invoice).select_related("claim").first()
    return insurer_received(case) if case else ZERO


def insurer_reserved(invoice):
    case = CashlessCase.objects.filter(invoice=invoice).exclude(status="CANCELLED").select_related("claim").first()
    return max(ZERO, case.insurer_amount-insurer_received(case)) if case else ZERO


def invoice_allocated(invoice):
    return CashlessCase.objects.filter(invoice=invoice).exclude(status="CANCELLED").exists()


def claim_binding(claim, for_settlement=False):
    case = CashlessCase.objects.filter(claim=claim).select_related("patient", "encounter", "policy__insurer", "policy__tpa", "invoice__journal", "final_request").first()
    if not case:
        return None
    permission(case) if for_settlement else coverage(case)
    if not for_settlement and case.insurer_amount > case.coverage_limit:
        raise ValidationError("Reconcile the allocation with the newly verified benefit limit before claim submission.")
    if (case.status not in {"FINAL_APPROVED", "CLOSED"} or not case.invoice_id or case.invoice.status != "POSTED"
        or case.invoice.journal.status != "POSTED" or case.invoice.total != case.invoice_total or case.invoice.currency != case.currency
        or case.invoice.branch_id != case.branch_id or case.invoice.department != case.department
        or case.currency != case.branch.tenant.settings.get("healthcare_currency", "INR")
        or claim.policy_id != case.policy_id or claim.expected_amount != case.insurer_amount
        or claim.claimed_amount != case.insurer_amount or claim.billed_amount != case.insurer_amount or claim.contractual_deduction
        or claim.service_date != case.service_date or claim.preauthorized_amount != case.insurer_amount
        or claim.preauthorization_reference != case.final_request.response_reference
        or claim.evidence.get("invoice") != evidence_reference(case.invoice.reference, case.invoice_id)
        or claim.evidence.get("service") != evidence_reference(case.encounter.reference, case.encounter_id)):
        raise ValidationError("The claim must retain its acknowledged cashless invoice allocation and approval evidence.")
    return case


def settlement_binding(claim, cash_account_id, receivable_account_id, journal_id=None):
    case = claim_binding(claim, for_settlement=True)
    if case:
        from .hospital_finance import profile, validate_accounts
        config = profile(case.branch, case.department)
        validate_accounts(config)
        if cash_account_id != config.bank_id or receivable_account_id != config.receivable_id:
            raise ValidationError("Cashless settlement must use the hospital's bank and existing patient-invoice receivable accounts; do not post revenue twice.")
        if not case.invoice.journal.lines.filter(account_id=receivable_account_id, debit=case.invoice.total, credit=0).exists():
            raise ValidationError("The current receivable configuration must match the original invoice journal before reconciliation.")
        from .hospital_extended_models import HospitalPatientMoney
        if journal_id and HospitalPatientMoney.objects.filter(journal_id=journal_id).exists():
            raise ValidationError("This ERP journal is already patient receipt evidence and cannot also count as insurer settlement.")
    return case


def assignee(request, case, raw):
    from django.shortcuts import get_object_or_404
    from accounts.models import Membership
    from .delivery_models import HealthcareRoleGrant
    member = get_object_or_404(Membership, pk=serializers.UUIDField().run_validation(raw), tenant=case.branch.tenant,
        is_active=True, user__is_active=True, role__in=["OWNER", "FINANCE"])
    if not HealthcareRoleGrant.objects.filter(membership=member, branch=case.branch, department=case.department, role="BILLING").exists():
        raise ValidationError("Assign a current finance member with this department's billing grant.")
    from types import SimpleNamespace
    target = SimpleNamespace(tenant=case.branch.tenant, membership=member, user=member.user, query_params={"branch": "all"}, headers={})
    from .cashless_api import cases
    if not cases(target).filter(pk=case.pk).exists():
        raise ValidationError("The assignee's department/branch policy does not include this case.")
    return member


def document(case, raw):
    from django.shortcuts import get_object_or_404
    return get_object_or_404(case.documents, pk=serializers.UUIDField().run_validation(raw))


def document_snapshot(doc):
    return {"id": str(doc.pk), "reference": doc.reference, "checksum": doc.checksum_sha256, "kind": doc.kind}


def followup(request, case, data, kind, linked_request=None):
    from .hospital_workflows import protected
    ref = reference(data.get("reference"))
    if case.followups.filter(reference=ref).exists():
        raise ValidationError("This follow-up reference is already recorded.")
    due = serializers.DateField().run_validation(data.get("due_on"))
    if due < timezone.localdate():
        raise ValidationError("Use a current or future follow-up deadline.")
    reason = serializers.ChoiceField(choices=["DOCUMENTS", "COVERAGE", "AUTHORIZATION", "CODING", "AMOUNT", "OTHER"]).run_validation(data.get("reason"))
    return CashlessFollowup.objects.create(branch=case.branch, department=case.department, created_by=request.user,
        case=case, request=linked_request, kind=kind, reason=reason, reference=ref, due_on=due,
        assignee=assignee(request, case, data.get("assignee")), encrypted_content=protected({"content": note(data.get("content"))}))


def acknowledge_final(request, case, data):
    from django.shortcuts import get_object_or_404
    from .hospital_finance import paid, online_reservation
    from .hospital_extended_models import HospitalPatientMoney
    coverage(case)
    row = get_object_or_404(case.requests, pk=serializers.UUIDField().run_validation(data.get("request")), kind="FINAL", status="APPROVED")
    if row.approved_amount > min(case.coverage_limit, authorized_amount(case), row.requested_amount):
        raise ValidationError("The final decision exceeds the currently verified and authorized limits.")
    if row.decision_by_id == request.user.pk:
        raise PermissionDenied("A different finance user must acknowledge the payer decision.")
    invoice = row.invoice
    if not invoice or invoice.status != "POSTED" or invoice.journal.status != "POSTED" or invoice.currency != case.currency or invoice.branch_id != case.branch_id or invoice.department != case.department:
        raise ValidationError("Final clearance requires the current posted invoice in the case currency.")
    if CashlessCase.objects.filter(invoice=invoice).exclude(pk=case.pk).exists():
        raise ValidationError("This invoice is already allocated to a cashless case.")
    pending = HospitalPatientMoney.objects.filter(invoice=invoice, status="PENDING", kind__in=["RECEIPT", "APPLY_DEPOSIT"]).aggregate(total=Sum("amount"))["total"] or ZERO
    # Captured online orders already have a pending receipt; do not count both.
    from .frontdesk_models import PatientPaymentAttempt
    orders = PatientPaymentAttempt.objects.filter(invoice=invoice, receipt__isnull=True, status__in=["CREATING", "READY"]).aggregate(total=Sum("amount_minor"))["total"] or 0
    if row.approved_amount > invoice.total-paid(invoice)-pending-Decimal(orders)/100:
        raise ValidationError("The insurer allocation conflicts with existing receipts or payment reservations.")
    case.invoice, case.final_request, case.insurer_amount = invoice, row, row.approved_amount
    case.invoice_total, case.acknowledged_by, case.status = invoice.total, request.user, "FINAL_APPROVED"


def prepare_claim(request, case, data):
    from .claim_models import InsuranceClaim
    from .claim_views import ClaimInput
    from .views import inputs
    from .claims import create_claim
    coverage(case)
    if case.status != "FINAL_APPROVED" or case.claim_id:
        raise ValidationError("Acknowledge final billing once before preparing its claim.")
    payload = {"source_reference": "CASHLESS-"+case.pk.hex, "service_date": str(case.service_date),
        "billed_amount": str(case.insurer_amount), "contractual_deduction": "0", "claimed_amount": str(case.insurer_amount),
        "preauthorization_reference": case.final_request.response_reference, "preauthorized_amount": str(case.insurer_amount),
        "evidence": {"invoice": evidence_reference(case.invoice.reference, case.invoice_id), "service": evidence_reference(case.encounter.reference, case.encounter_id)},
        **{key: data[key] for key in ["tariff_service_code", "tariff_unit", "tariff_quantity"] if data.get(key)}}
    parsed = inputs(ClaimInput, payload)
    case.claim = create_claim(case.policy, request.user, parsed)
    case.save(update_fields=["claim"])
    claim_binding(case.claim)
    return case.claim
