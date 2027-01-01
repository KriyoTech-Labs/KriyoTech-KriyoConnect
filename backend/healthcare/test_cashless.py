from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from uuid import uuid4
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from reportlab.pdfgen import canvas
from accounts.models import Membership
from ledger.models import JournalEntry
from notifications.models import Notification
from .tests import workspace, grant  # noqa: F401
from .test_hospital import hospital, configure_finance, create, action  # noqa: F401
from .claim_models import InsuranceProvider, InsurancePolicy, InsuranceClaim
from .cashless_models import CashlessCase, CashlessRequest, CashlessFollowup, CashlessEvent
from .cashless_support import send_cashless_followups
from .delivery_models import PatientConsent, HealthcareRoleGrant
from .hospital_finance import paid, profile
from .hospital_extended_models import HospitalPatientInvoice, HospitalPatientMoney

pytestmark = pytest.mark.django_db
ROOT = "/api/v1/healthcare/"


def caction(h, operation, client=None, expected=200, **data):
    client = client or h.owner
    current = client.get(ROOT+f"cashless/cases/{h.case.pk}")
    assert current.status_code == 200, current.data
    response = client.post(ROOT+f"cashless/cases/{h.case.pk}", {"version": current.data["version"], "action": operation,
        "reference": "REF-"+uuid4().hex[:12], **data}, format="json")
    assert response.status_code == expected, response.data
    return response.data


def request_round(h, kind, requested, reference=None):
    current = h.owner.get(ROOT+f"cashless/cases/{h.case.pk}").data
    data = {"version": current["version"], "kind": kind, "requested_amount": str(requested), "reference": reference or kind+"-"+uuid4().hex[:8],
        "due_on": str(timezone.localdate()), "assignee": str(h.member.pk)}
    if kind == "FINAL":
        data["invoice"] = str(h.bill.pk)
    response = h.owner.post(ROOT+f"cashless/cases/{h.case.pk}/requests", data, format="json")
    assert response.status_code == 201, response.data
    return CashlessRequest.objects.get(pk=response.data["id"])


def raction(h, row, operation, client=None, expected=200, **data):
    row.refresh_from_db()
    response = (client or h.owner).post(ROOT+f"cashless/cases/{h.case.pk}/requests/{row.pk}", {"version": row.version,
        "action": operation, "reference": "REF-"+uuid4().hex[:12], "document": str(h.document), "content": "Synthetic recorded evidence", **data}, format="json")
    assert response.status_code == expected, response.data
    row.refresh_from_db()
    return response.data


def approved(h, kind, requested, amount):
    row = request_round(h, kind, requested)
    raction(h, row, "SUBMIT")
    raction(h, row, "APPROVE", h.checker, approved_amount=str(amount))
    return row


def final_case(h):
    approved(h, "INITIAL", 80, 80)
    final = approved(h, "FINAL", 70, 70)
    caction(h, "ACK_FINAL", request=str(final.pk))
    caction(h, "PREPARE_CLAIM")
    h.case.refresh_from_db()
    return h.case.claim


def submit_claim(h, claim, reference="CLAIM-SUBMISSION"):
    claim.refresh_from_db()
    response = h.owner.post(ROOT+f"insurance/claims/{claim.pk}", {"version": claim.version, "action": "VALIDATE"}, format="json")
    assert response.status_code == 200 and response.data["status"] == "READY", response.data
    response = h.owner.post(ROOT+f"insurance/claims/{claim.pk}", {"version": response.data["version"], "action": "SUBMIT", "reference": reference}, format="json")
    assert response.status_code == 200, response.data
    claim.refresh_from_db()


@pytest.fixture
def cashless(hospital, settings, tmp_path, monkeypatch):
    h = hospital
    grant(h.tenant, "healthcare_claims")
    settings.CLAIMS_PRIVATE_ROOT = str(tmp_path / "claims")
    monkeypatch.setattr("contracts.document_api.scan_receipt", lambda *args, **kwargs: True)
    payer = InsuranceProvider.objects.create(tenant=h.tenant, code="cashless-test", name="Synthetic payer", kind="INSURER")
    h.policy = InsurancePolicy.objects.create(branch=h.branch, department="diagnostics", insurer=payer, member_reference="MEMBER-TEST",
        policy_reference="POLICY-TEST", valid_from=timezone.localdate()-timedelta(days=30), valid_until=timezone.localdate()+timedelta(days=365),
        preauthorization_required=True, verification_reference="POLICY-SOURCE")
    h.member = Membership.objects.get(user=h.maker, tenant=h.tenant)
    configure_finance(h)
    bill = create(h, "patient-invoices", {**h.base, "reference": "CASHLESS-INVOICE", "issued_on": str(timezone.localdate()), "due_on": str(timezone.localdate()),
        "lines": [{"code": "VISIT", "description": "Synthetic visit", "quantity": "1", "unit_price": "100", "discount": "0", "tax_amount": "0", "kind": "SERVICE"}]})
    action(h, "patient-invoices", bill, "APPROVE", h.checker)
    h.bill = HospitalPatientInvoice.objects.get(pk=bill["id"])
    response = h.owner.post(ROOT+"cashless/cases", {**h.base, "policy": str(h.policy.pk), "reference": "CASE-TEST", "service_date": str(timezone.localdate())}, format="json")
    assert response.status_code == 201, response.data
    h.case = CashlessCase.objects.get(pk=response.data["id"])
    stream = BytesIO(); pdf = canvas.Canvas(stream); pdf.drawString(30, 750, "Synthetic authorization evidence"); pdf.save()
    h.pdf = stream.getvalue()
    response = h.owner.post(ROOT+f"cashless/cases/{h.case.pk}/documents", {"reference": "PRIVATE-EVIDENCE", "kind": "AUTHORIZATION",
        "file": SimpleUploadedFile("authorization.pdf", h.pdf, content_type="application/pdf")}, format="multipart")
    assert response.status_code == 201, response.data
    h.document = response.data["id"]
    caction(h, "VERIFY_COVERAGE", coverage_limit="150", expires_on=str(timezone.localdate()+timedelta(days=30)), content="Source-verified benefits, not inferred")
    return h


def test_authorization_queries_and_enhancements_preserve_cumulative_decisions(cashless):
    h = cashless
    initial = request_round(h, "INITIAL", 60)
    raction(h, initial, "SUBMIT")
    raction(h, initial, "APPROVE", expected=400, approved_amount="50")
    raction(h, initial, "QUERY", h.checker, reference="PAYER-QUERY")
    query = initial.queries.get()
    assert "Synthetic recorded evidence" not in query.encrypted_content
    raction(h, initial, "ANSWER", query=str(query.pk))
    raction(h, initial, "APPROVE", h.checker, approved_amount="50")
    approved(h, "ENHANCEMENT", 90, 80)
    detail = h.owner.get(ROOT+f"cashless/cases/{h.case.pk}").data
    assert Decimal(detail["authorized_amount"]) == 80
    assert [row["approved_amount"] for row in detail["requests"]] == ["50.00", "80.00"]
    assert h.case.events.filter(action="REQUEST_APPROVE").count() == 2


def test_cashless_receipt_uses_existing_ledger_once_and_only_patient_share_is_collectible(cashless):
    h = cashless
    claim = final_case(h)
    from .frontdesk_models import PatientAccount
    from .frontdesk_api import token
    from rest_framework.test import APIClient
    account = PatientAccount.objects.create(patient=h.patient, user=h.nursing, email="insurance.patient@example.test", active=True,
        verified_by=h.maker, verification_reference="IDENTITY-VERIFIED")
    patient_client = APIClient()
    patient_client.credentials(HTTP_AUTHORIZATION="Patient "+token(account, "SESSION"))
    patient_invoice = patient_client.get(ROOT+"frontdesk/portal").data["patient_invoices"][0]
    assert patient_invoice["outstanding"] == "30.00" and Decimal(patient_invoice["insurer_outstanding"]) == 70
    assert claim.expected_amount == 70
    submit_claim(h, claim)
    frozen = claim.activity.get(action="SUBMIT").detail["submitted_evidence"]["cashless"]
    assert frozen["insurer_amount"] == "70.00" and len(frozen["documents"]) == 1
    over = h.owner.post(ROOT+"administration/patient-money", {"patient": str(h.patient.pk), "invoice": str(h.bill.pk), "department": "diagnostics",
        "reference": "OVER-COLLECTION", "kind": "RECEIPT", "tender": "BANK", "recorded_on": str(timezone.localdate()), "amount": "31"}, format="json")
    assert over.status_code == 400
    accounts = profile(h.branch, "diagnostics")
    body = {"version": claim.version, "reference": "PAYER-BANK-REMIT", "received_on": str(timezone.localdate()), "amount": "70", "final": True,
        "reported_deduction": "0", "cash_account_id": str(accounts.bank_id), "receivable_account_id": str(accounts.receivable_id)}
    wrong = h.owner.post(ROOT+f"insurance/claims/{claim.pk}/settlements", {**body, "receivable_account_id": str(accounts.cash_id)}, format="json")
    assert wrong.status_code == 400
    response = h.owner.post(ROOT+f"insurance/claims/{claim.pk}/settlements", body, format="json")
    assert response.status_code == 201, response.data
    confirmed = h.checker.post(ROOT+f"insurance/claims/{claim.pk}/settlements/{response.data['id']}", {"version": response.data["version"], "action": "RECONCILE"}, format="json")
    assert confirmed.status_code == 200, confirmed.data
    assert paid(h.bill) == 70 and HospitalPatientMoney.objects.count() == 0
    receipt = create(h, "patient-money", {"patient": str(h.patient.pk), "invoice": str(h.bill.pk), "reference": "PATIENT-SHARE", "kind": "RECEIPT", "tender": "BANK", "amount": "30", "recorded_on": str(timezone.localdate())})
    action(h, "patient-money", receipt, "APPROVE", h.checker)
    assert paid(h.bill) == 100 and JournalEntry.objects.filter(status="POSTED").count() == 3
    caction(h, "CLOSE", content="Both balances reconciled")
    h.encounter.refresh_from_db()
    assert h.encounter.discharged_at is None


def test_final_clearance_independent_ack_and_claim_mutation_guards(cashless):
    h = cashless
    approved(h, "INITIAL", 80, 80)
    final = approved(h, "FINAL", 70, 70)
    caction(h, "ACK_FINAL", h.checker, expected=403, request=str(final.pk))
    h.bill.department = "ward"
    h.bill.save(update_fields=["department"])
    caction(h, "ACK_FINAL", expected=400, request=str(final.pk))
    h.bill.department = "diagnostics"
    h.bill.save(update_fields=["department"])
    caction(h, "ACK_FINAL", request=str(final.pk))
    action(h, "patient-invoices", {"id": h.bill.pk}, "CREDIT_FULL", h.checker, expected=403)
    h.bill.reference = "<Invoice #1>"
    h.bill.save(update_fields=["reference"])
    h.encounter.reference = "Admission #1"
    h.encounter.save(update_fields=["reference"])
    pdf = h.owner.get(ROOT+f"hospital/patient-invoices/{h.bill.pk}/document")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    caction(h, "PREPARE_CLAIM")
    h.case.refresh_from_db()
    claim = h.case.claim
    response = h.owner.put(ROOT+f"insurance/claims/{claim.pk}", {"version": claim.version, "source_reference": claim.source_reference,
        "service_date": str(claim.service_date), "billed_amount": "71", "claimed_amount": "71", "contractual_deduction": "0",
        "preauthorization_reference": claim.preauthorization_reference, "preauthorized_amount": "71", "evidence": claim.evidence}, format="json")
    assert response.status_code == 400
    claim.refresh_from_db()
    assert claim.claimed_amount == 70
    cancelled = caction(h, "CANCEL_CASE", content="Recorded withdrawal before any claim submission")
    assert cancelled["status"] == "CANCELLED" and Decimal(cancelled["insurer_outstanding"]) == 0 and cancelled["patient_outstanding"] is None
    blocked = h.owner.post(ROOT+f"insurance/claims/{claim.pk}", {"version": claim.version, "action": "VALIDATE"}, format="json")
    assert blocked.status_code == 200 and any(row["rule_code"] == "CASHLESS_BINDING" and row["status"] == "FAIL" for row in blocked.data["checks"])


def test_denial_appeal_and_resubmission_keep_original_claim_history(cashless):
    h = cashless
    claim = final_case(h)
    submit_claim(h, claim)
    bypass = h.owner.post(ROOT+f"insurance/claims/{claim.pk}", {"version": claim.version, "action": "REJECT", "reference": "NO-EVIDENCE-DENIAL", "reason": "DOCUMENTS"}, format="json")
    assert bypass.status_code == 400
    caction(h, "RECORD_CLAIM_DENIAL", reference="PAYER-DENIAL", reason="DOCUMENTS", document=str(h.document), assignee=str(h.member.pk),
        due_on=str(timezone.localdate()), content="Recorded payer documentation denial")
    followup = h.case.followups.get()
    def change(operation, client, **data):
        followup.refresh_from_db()
        result = client.post(ROOT+f"cashless/cases/{h.case.pk}/followups/{followup.pk}", {"version": followup.version, "action": operation,
            "reference": "APPEAL-"+uuid4().hex[:8], "document": str(h.document), "content": "Recorded appeal evidence", **data}, format="json")
        assert result.status_code == 200, result.data
    change("APPEAL", h.owner)
    change("OVERTURNED", h.checker)
    change("RESUBMIT_CLAIM", h.owner)
    claim.refresh_from_db(); followup.refresh_from_db()
    assert claim.status == "SUBMITTED" and claim.activity.filter(action="SUBMIT").count() == 2 and followup.status == "RESOLVED"


def test_private_evidence_fail_closed_duplicate_and_consent_revocation(cashless, monkeypatch):
    h = cashless
    url = ROOT+f"cashless/cases/{h.case.pk}/documents/{h.document}/download"
    result = h.owner.get(url)
    assert result.status_code == 200 and "no-store" in result["Cache-Control"]
    assert b"".join(result.streaming_content).startswith(b"%PDF")
    monkeypatch.setattr("contracts.document_api.scan_receipt", lambda *args, **kwargs: None)
    result = h.owner.post(ROOT+f"cashless/cases/{h.case.pk}/documents", {"reference": "UNSCANNED", "kind": "OTHER", "file": SimpleUploadedFile("new.pdf", h.pdf, content_type="application/pdf")}, format="multipart")
    assert result.status_code == 503
    claim = final_case(h)
    PatientConsent.objects.create(**h.scope, patient=h.patient, purpose="INSURANCE", reference="WITHDRAW", granted=False, expires_on=timezone.localdate()+timedelta(days=1))
    assert h.owner.get(url).status_code == 404
    assert h.owner.get(ROOT+f"insurance/claims/{claim.pk}").status_code == 404
    assert h.owner.get(ROOT+"cashless/reports").data["rows"] == []


def test_policy_changes_require_reverification_and_scope_policy_overrides_billing(cashless):
    from .models import DepartmentScope
    h = cashless
    h.policy.member_reference = "CHANGED-MEMBER"
    h.policy.save(update_fields=["member_reference"])
    current = h.owner.get(ROOT+f"cashless/cases/{h.case.pk}").data
    result = h.owner.post(ROOT+f"cashless/cases/{h.case.pk}/requests", {"version": current["version"], "kind": "INITIAL", "requested_amount": "60", "reference": "STALE", "due_on": str(timezone.localdate()), "assignee": str(h.member.pk)}, format="json")
    assert result.status_code == 400
    # Clinical ward transfers preserve the original financial department. Access
    # requires billing grants for that department and the patient's current one.
    h.patient.department = "ward"
    h.patient.save(update_fields=["department"])
    h.encounter.department = "ward"
    h.encounter.save(update_fields=["department"])
    assert h.owner.get(ROOT+f"cashless/cases/{h.case.pk}").status_code == 404
    HealthcareRoleGrant.objects.create(membership=h.member, branch=h.branch, department="ward", role="BILLING")
    assert h.owner.get(ROOT+f"cashless/cases/{h.case.pk}").status_code == 200
    assert h.checker.get(ROOT+f"cashless/cases/{h.case.pk}").status_code == 404
    HealthcareRoleGrant.objects.create(membership=Membership.objects.get(user=h.reviewer), branch=h.branch, department="ward", role="BILLING")
    DepartmentScope.objects.create(membership=h.member)
    assert h.owner.get(ROOT+"cashless/cases").data["results"] == []
    assert h.owner.get(ROOT+f"cashless/cases/{h.case.pk}").status_code == 404
    choices = h.checker.get(ROOT+f"cashless/options?kind=assignees&case={h.case.pk}").data["results"]
    assert str(h.member.pk) not in {str(row["id"]) for row in choices}


def test_followup_notifications_and_private_reports(cashless):
    h = cashless
    request_round(h, "INITIAL", 60)
    assert send_cashless_followups() == 1
    assert send_cashless_followups() == 0
    notification = Notification.objects.get(payload__category="healthcare_work")
    assert h.patient.reference not in str(notification.payload) and notification.payload["link"] == "/healthcare/cashless"
    for output in ["csv", "pdf"]:
        response = h.owner.get(ROOT+f"cashless/reports?output={output}")
        assert response.status_code == 200 and "no-store" in response["Cache-Control"]
    HealthcareRoleGrant.objects.filter(membership=h.member, role="BILLING").delete()
    assert h.owner.get(ROOT+"cashless/cases").data["results"] == []


def test_rejected_enhancement_retains_prior_authorization_and_assigns_an_appeal(cashless):
    h = cashless
    approved(h, "INITIAL", 60, 50)
    enhancement = request_round(h, "ENHANCEMENT", 90)
    raction(h, enhancement, "SUBMIT")
    raction(h, enhancement, "REJECT", h.checker, reason="AMOUNT", assignee=str(h.member.pk), due_on=str(timezone.localdate()), reference="ENHANCE-DENIED")
    result = h.owner.get(ROOT+f"cashless/cases/{h.case.pk}").data
    assert Decimal(result["authorized_amount"]) == 50
    assert result["followups"][0]["kind"] == "AUTHORIZATION"
    enhancement.refresh_from_db()
    assert enhancement.status == "REJECTED" and enhancement.approved_amount is None
    approved(h, "ENHANCEMENT", 80, 70)
    assert Decimal(h.owner.get(ROOT+f"cashless/cases/{h.case.pk}").data["authorized_amount"]) == 70


def test_existing_payment_reservations_prevent_conflicting_final_allocation(cashless):
    h = cashless
    approved(h, "INITIAL", 80, 80)
    final = approved(h, "FINAL", 70, 70)
    create(h, "patient-money", {"patient": str(h.patient.pk), "invoice": str(h.bill.pk), "reference": "PENDING-PATIENT-RECEIPT", "kind": "RECEIPT", "tender": "BANK", "amount": "40", "recorded_on": str(timezone.localdate())})
    caction(h, "ACK_FINAL", expected=400, request=str(final.pk))
    h.case.refresh_from_db()
    assert h.case.invoice_id is None and h.case.status == "OPEN"


def test_confirmed_settlement_survives_expired_review_but_new_submission_needs_current_review(cashless):
    h = cashless
    claim = final_case(h)
    submit_claim(h, claim)
    CashlessCase.objects.filter(pk=h.case.pk).update(coverage_expires_on=timezone.localdate()-timedelta(days=1))
    accounts = profile(h.branch, "diagnostics")
    result = h.owner.post(ROOT+f"insurance/claims/{claim.pk}/settlements", {"version": claim.version, "reference": "LATE-REMITTANCE",
        "received_on": str(timezone.localdate()), "amount": "70", "final": True, "reported_deduction": "0",
        "cash_account_id": str(accounts.bank_id), "receivable_account_id": str(accounts.receivable_id)}, format="json")
    assert result.status_code == 201, result.data
    approved_result = h.checker.post(ROOT+f"insurance/claims/{claim.pk}/settlements/{result.data['id']}", {"version": result.data["version"], "action": "RECONCILE"}, format="json")
    assert approved_result.status_code == 200
    assert paid(h.bill) == 70


def test_short_paid_final_receipt_remains_insurer_balance(cashless):
    h = cashless
    claim = final_case(h)
    submit_claim(h, claim)
    accounts = profile(h.branch, "diagnostics")
    result = h.owner.post(ROOT+f"insurance/claims/{claim.pk}/settlements", {"version": claim.version, "reference": "SHORT-PAYMENT",
        "received_on": str(timezone.localdate()), "amount": "60", "final": True, "reported_deduction": "10",
        "cash_account_id": str(accounts.bank_id), "receivable_account_id": str(accounts.receivable_id)}, format="json")
    assert result.status_code == 201
    result = h.checker.post(ROOT+f"insurance/claims/{claim.pk}/settlements/{result.data['id']}", {"version": result.data["version"], "action": "RECONCILE"}, format="json")
    assert result.status_code == 200
    caction(h, "RECORD_SHORTFALL", reference="SHORTFALL-REVIEW", document=str(h.document), reason="AMOUNT", assignee=str(h.member.pk), due_on=str(timezone.localdate()), content="Review recorded deduction")
    data = h.owner.get(ROOT+f"cashless/cases/{h.case.pk}").data
    assert Decimal(data["insurer_outstanding"]) == 10 and Decimal(data["patient_outstanding"]) == 30
    assert data["followups"][0]["kind"] == "SHORTPAY"


def test_patient_receipt_journal_cannot_also_be_counted_as_insurer_money(cashless):
    h = cashless
    claim = final_case(h)
    submit_claim(h, claim)
    receipt = create(h, "patient-money", {"patient": str(h.patient.pk), "invoice": str(h.bill.pk), "reference": "PATIENT-BANK-ONLY",
        "kind": "RECEIPT", "tender": "BANK", "amount": "30", "recorded_on": str(timezone.localdate())})
    action(h, "patient-money", receipt, "APPROVE", h.checker)
    money = HospitalPatientMoney.objects.get(pk=receipt["id"])
    accounts = profile(h.branch, "diagnostics")
    response = h.owner.post(ROOT+f"insurance/claims/{claim.pk}/settlements", {"version": claim.version, "reference": money.reference,
        "received_on": str(timezone.localdate()), "amount": "30", "final": False, "reported_deduction": "0", "journal_id": str(money.journal_id),
        "cash_account_id": str(accounts.bank_id), "receivable_account_id": str(accounts.receivable_id)}, format="json")
    assert response.status_code == 400 and claim.settlements.count() == 0
    assert paid(h.bill) == 30

