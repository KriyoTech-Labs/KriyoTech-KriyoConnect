"""Synthetic acceptance: separate patient identity through scheduling and ERP finance."""
from datetime import timedelta
import hashlib
import hmac
import json
import re
from uuid import uuid4
import pytest
from django.core import mail
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient
from accounts.models import Membership
from .tests import workspace  # noqa: F401
from .test_hospital import hospital, configure_finance, invoice, action  # noqa: F401
from .delivery_models import HealthcarePatient, HealthcareAppointment, PractitionerAvailability, PatientConsent, HealthcareRoleGrant
from .frontdesk_models import PatientAccount, PatientAccessToken, PatientMessage, PatientPaymentAttempt
from .frontdesk_tasks import send_patient_reminders
from .hospital_extended_models import HospitalPatientMoney
from .hospital_models import HospitalChartEntry
from .hospital_workflows import protected

pytestmark = pytest.mark.django_db
ROOT = "/api/v1/healthcare/"
FD = ROOT+"frontdesk/"
PASSWORD = "Patient-acceptance-739!"


def invite(h, email="synthetic.patient@example.test"):
    response = h.owner.post(ROOT+"frontdesk-staff/access", {"patient": str(h.patient.pk), "email": email,
        "identity_verified": True, "verification_reference": "STAFF-CHECK-1"}, format="json")
    assert response.status_code == 201, response.data
    return re.search(r"#invite=([^&\s]+)", mail.outbox[-1].body).group(1)


@pytest.fixture
def patient(hospital, settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    cache.clear()
    h = hospital
    raw = invite(h)
    client = APIClient()
    response = client.post(FD+"auth", {"action": "ACTIVATE", "invitation": raw,
        "password": PASSWORD, "accept_terms": True}, format="json")
    assert response.status_code == 200, response.data
    client.credentials(HTTP_AUTHORIZATION="Patient "+response.data["token"])
    h.patient_client, h.invitation, h.patient_token = client, raw, response.data["token"]
    return h


def test_patient_identity_separate_login_logout_and_recovery(patient):
    h = patient
    account = PatientAccount.objects.get(patient=h.patient)
    assert not Membership.objects.filter(user=account.user).exists()
    assert h.patient_client.get(FD+"portal").status_code == 200
    assert h.patient_client.get(ROOT+"administration/patients").status_code in {401, 403}
    assert h.patient_client.post(FD+"auth", {"action": "ACTIVATE", "invitation": h.invitation, "password": PASSWORD, "accept_terms": True}, format="json").status_code == 404
    anonymous = APIClient()
    bad = anonymous.post(FD+"auth", {"action": "LOGIN", "email": account.email, "branch": str(h.branch.pk), "password": "wrong"}, format="json")
    assert bad.status_code in {401, 403}
    login = anonymous.post(FD+"auth", {"action": "LOGIN", "email": account.email, "branch": str(h.branch.pk), "password": PASSWORD}, format="json")
    assert login.status_code == 200
    assert h.patient_client.delete(FD+"session").status_code == 204
    assert h.patient_client.get(FD+"portal").status_code == 401
    anonymous.credentials(HTTP_AUTHORIZATION="Patient "+login.data["token"])
    invite(h)
    assert anonymous.get(FD+"portal").status_code == 401
    assert not PatientAccessToken.objects.filter(digest=h.patient_token).exists()


def test_patient_booking_qr_staff_scope_and_replay(patient):
    h = patient
    start = timezone.now()+timedelta(minutes=30)
    end = start+timedelta(minutes=30)
    PractitionerAvailability.objects.create(**h.scope, practitioner=h.practitioner, starts_at=start, ends_at=end)
    slots = h.patient_client.get(FD+f"availability?patient={h.patient.pk}")
    assert slots.status_code == 200, slots.data
    assert len(slots.data["results"]) == 1
    body = {"action": "BOOK", "patient": str(h.patient.pk), "practitioner": str(h.practitioner.pk), "starts_at": start.isoformat(), "ends_at": end.isoformat()}
    booking = h.patient_client.post(FD+"portal", body, format="json")
    assert booking.status_code == 201, booking.data
    assert h.patient_client.post(FD+"portal", body, format="json").status_code == 400
    check = h.patient_client.post(FD+"check-in", {"appointment": booking.data["id"]}, format="json")
    assert check.status_code == 200, check.data
    HealthcareRoleGrant.objects.filter(membership__user=h.stock_user, role__in=["RECEPTION", "ADMINISTRATOR"]).delete()
    assert h.store.post(ROOT+"frontdesk-staff/check-in", {"pass": check.data["pass"]}, format="json").status_code in {403, 404}
    arrived = h.owner.post(ROOT+"frontdesk-staff/check-in", {"pass": check.data["pass"]}, format="json")
    assert arrived.status_code == 200, arrived.data
    assert h.owner.post(ROOT+"frontdesk-staff/check-in", {"pass": check.data["pass"]}, format="json").status_code == 404
    assert HealthcareAppointment.objects.get(pk=booking.data["id"]).status == "ARRIVED"


def test_private_documents_owned_current_consent_and_released_only(patient):
    h = patient
    configure_finance(h)
    bill = invoice(h)
    action(h, "patient-invoices", bill, "APPROVE", h.checker)
    response = h.patient_client.get(FD+f"documents/invoice/{bill['id']}")
    assert response.status_code == 200 and response.content.startswith(b"%PDF")
    assert "no-store" in response["Cache-Control"]
    other = HealthcarePatient.objects.create(**h.scope, reference="OTHER", encrypted_details=protected({"display_name": "Other"}))
    signed = HospitalChartEntry.objects.create(**h.scope, patient=other, encounter=h.encounter, practitioner=h.practitioner, kind="DISCHARGE", status="SIGNED",
        reference="OTHER-DISCHARGE", recorded_at=timezone.now(), encrypted_content=protected({"content": "Private other report"}))
    assert h.patient_client.get(FD+f"documents/discharge/{signed.pk}").status_code == 404
    signed.patient, signed.status = h.patient, "DRAFT"
    signed.save()
    assert h.patient_client.get(FD+f"documents/discharge/{signed.pk}").status_code == 404
    signed.status = "SIGNED"
    signed.save()
    assert h.patient_client.get(FD+f"documents/discharge/{signed.pk}").status_code == 200
    PatientConsent.objects.create(**h.scope, patient=h.patient, purpose="CLINICAL", reference="WITHDRAW", granted=False, expires_on=timezone.localdate()+timedelta(days=1))
    assert h.patient_client.get(FD+f"documents/discharge/{signed.pk}").status_code == 400


def gateway(settings, monkeypatch):
    settings.RAZORPAY_KEY_ID = "rzp_test_synthetic"
    settings.RAZORPAY_KEY_SECRET = "synthetic-checkout-secret"
    settings.RAZORPAY_WEBHOOK_SECRET = "synthetic-webhook-secret"
    settings.RAZORPAY_API_BASE_URL = "https://synthetic.invalid/v1"
    calls = []
    orders = {}
    def transport(method, path, payload=None):
        calls.append((method, path))
        if path == "/orders" and method == "POST":
            order = {**payload, "id": "order_SYNTHETIC"}
            orders[order["id"]] = order
            return order
        if path.startswith("/orders/"):
            return orders[path.rsplit("/", 1)[-1]]
        row = PatientPaymentAttempt.objects.get(order_id="order_SYNTHETIC")
        return {"id": "pay_SYNTHETIC", "order_id": row.order_id, "amount": row.amount_minor, "currency": row.currency, "status": "captured"}
    monkeypatch.setattr("healthcare.frontdesk_payments.razorpay_request", transport)
    return calls


def test_online_payment_idempotence_capture_and_existing_ledger_approval(patient, settings, monkeypatch):
    h = patient
    calls = gateway(settings, monkeypatch)
    h.tenant.settings["healthcare_patient_checkout"] = {"enabled": True, "key_id": settings.RAZORPAY_KEY_ID, "reference": "SYNTHETIC-MERCHANT-APPROVAL"}
    h.tenant.save(update_fields=["settings"])
    configure_finance(h)
    bill = invoice(h)
    action(h, "patient-invoices", bill, "APPROVE", h.checker)
    body = {"invoice": bill["id"], "key": str(uuid4())}
    response = h.patient_client.post(FD+"payments", body, format="json")
    assert response.status_code == 201, response.data
    attempt = response.data
    assert attempt["amount"] == 9500
    assert h.patient_client.post(FD+"payments", body, format="json").data["id"] == attempt["id"]
    assert calls.count(("POST", "/orders")) == 1
    # Ordinary finance entry and crediting must honor the online reservation.
    action(h, "patient-invoices", bill, "CREDIT_FULL", h.checker, expected=403)
    manual = h.owner.post(ROOT+"administration/patient-money", {"patient": str(h.patient.pk), "invoice": bill["id"],
        "department": "diagnostics", "reference": "CONFLICTING-MANUAL", "kind": "RECEIPT", "tender": "BANK",
        "amount": "95.00", "recorded_on": str(timezone.localdate())}, format="json")
    assert manual.status_code == 400
    assert h.patient_client.post(FD+"payments", {**body, "key": str(uuid4())}, format="json").status_code == 400
    url = FD+f"payments/{attempt['id']}/verify"
    assert h.patient_client.post(url, {"payment_id": "pay_SYNTHETIC", "signature": "forged"}, format="json").status_code == 403
    signature = hmac.new(settings.RAZORPAY_KEY_SECRET.encode(), b"order_SYNTHETIC|pay_SYNTHETIC", hashlib.sha256).hexdigest()
    verified = h.patient_client.post(url, {"payment_id": "pay_SYNTHETIC", "signature": signature}, format="json")
    assert verified.status_code == 200, verified.data
    assert verified.data["ledger_status"] == "PENDING"
    assert h.patient_client.post(url, {"payment_id": "pay_SYNTHETIC", "signature": signature}, format="json").status_code == 200
    assert HospitalPatientMoney.objects.filter(reference__startswith="ONLINE-").count() == 1
    receipt = HospitalPatientMoney.objects.get(reference__startswith="ONLINE-")
    action(h, "patient-money", {"id": receipt.pk}, "CANCEL", h.checker, expected=403)
    action(h, "patient-money", {"id": receipt.pk}, "APPROVE", h.checker)
    receipt.refresh_from_db()
    assert receipt.journal.status == "POSTED"
    assert h.patient_client.get(FD+"portal").data["patient_invoices"][0]["outstanding"] == "0.00"
    callback = {"event": "payment.captured", "payload": {"payment": {"entity": {"id": "pay_SYNTHETIC", "order_id": "order_SYNTHETIC"}}}}
    raw = json.dumps(callback).encode()
    header = hmac.new(settings.RAZORPAY_WEBHOOK_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    anonymous = APIClient()
    assert anonymous.post(FD+"payments/webhook", raw, content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE=header).status_code == 200
    assert HospitalPatientMoney.objects.filter(reference__startswith="ONLINE-").count() == 1


def test_messages_encrypted_scoped_and_reminders_opt_in_deduplicated(patient):
    h = patient
    assert h.patient_client.post(FD+"communications", {"content": "Synthetic administrative question"}, format="json").status_code == 201
    row = PatientMessage.objects.get()
    assert "Synthetic administrative question" not in row.encrypted_content
    assert h.owner.get(ROOT+f"frontdesk-staff/messages?patient={h.patient.pk}").data["messages"][0]["content"] == "Synthetic administrative question"
    assert h.owner.post(ROOT+"frontdesk-staff/messages", {"patient": str(h.patient.pk), "content": "Synthetic reply"}, format="json").status_code == 201
    # Patient-services staff can select and message a registration without broad
    # access to its encrypted clinical/contact profile or invitation privileges.
    HealthcareRoleGrant.objects.filter(membership__user=h.maker).exclude(role="PATIENT_SERVICES").delete()
    directory = h.owner.get(ROOT+"frontdesk-staff/access")
    assert directory.status_code == 200
    assert str(directory.data["results"][0]["id"]) == str(h.patient.pk)
    assert set(directory.data["results"][0]) == {"id", "reference", "department"}
    assert h.owner.get(ROOT+"administration/patients").data["results"] == []
    assert h.owner.get(ROOT+f"frontdesk-staff/messages?patient={h.patient.pk}").status_code == 200
    assert h.owner.post(ROOT+"frontdesk-staff/access", {"patient": str(h.patient.pk), "action": "REVOKE"}, format="json").status_code == 404
    assert h.patient_client.get(FD+"communications").data["messages"][0]["from_staff"]
    start = timezone.now()+timedelta(hours=1)
    HealthcareAppointment.objects.create(**h.scope, patient=h.patient, practitioner=h.practitioner, reference="REMINDER", starts_at=start, ends_at=start+timedelta(minutes=30), status="BOOKED")
    before = len(mail.outbox)
    assert send_patient_reminders() == 0
    assert h.patient_client.post(FD+"communications", {"reminders": True}, format="json").status_code == 200
    assert send_patient_reminders() == 1
    assert send_patient_reminders() == 0
    assert len(mail.outbox) == before+1
    assert "REMINDER" not in mail.outbox[-1].body
    PatientConsent.objects.create(**h.scope, patient=h.patient, purpose="COMMUNICATION", reference="WITHDRAW", granted=False, expires_on=timezone.localdate()+timedelta(days=1))
    assert h.patient_client.get(FD+"communications").status_code == 400
    assert h.patient_client.post(FD+"communications", {"content": "Blocked"}, format="json").status_code == 400
    assert h.patient_client.post(FD+"communications", {"reminders": False}, format="json").status_code == 200
    assert send_patient_reminders() == 0


def test_revoked_department_access_cannot_invite_or_read_messages(patient):
    h = patient
    HealthcareRoleGrant.objects.filter(membership__user=h.maker).delete()
    assert h.owner.post(ROOT+"frontdesk-staff/access", {"patient": str(h.patient.pk), "action": "REVOKE"}, format="json").status_code == 404
    assert h.owner.get(ROOT+f"frontdesk-staff/messages?patient={h.patient.pk}").status_code == 404
    assert h.patient_client.get(FD+"portal").status_code == 200


def test_expired_sessions_and_module_disable_fail_closed(patient):
    h = patient
    h.tenant.settings["healthcare_modules"]["operations"] = False
    h.tenant.save(update_fields=["settings"])
    assert h.patient_client.get(FD+"portal").status_code == 403
    h.tenant.settings["healthcare_modules"]["operations"] = True
    h.tenant.save(update_fields=["settings"])
    PatientAccessToken.objects.filter(kind="SESSION").update(expires_at=timezone.now()-timedelta(seconds=1))
    assert h.patient_client.get(FD+"portal").status_code == 401


def test_failed_invitation_delivery_rolls_back_and_expired_link_cannot_activate(hospital, settings, monkeypatch):
    h = hospital
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    cache.clear()
    def broken_mail(*args, **kwargs):
        raise RuntimeError("Synthetic transport failure")
    with monkeypatch.context() as patch:
        patch.setattr("healthcare.frontdesk_api.send_mail", broken_mail)
        response = h.owner.post(ROOT+"frontdesk-staff/access", {"patient": str(h.patient.pk), "email": "failed@example.test",
            "identity_verified": True, "verification_reference": "CHECK"}, format="json")
        assert response.status_code == 400
        assert not PatientAccount.objects.exists()
    raw = invite(h)
    PatientAccessToken.objects.filter(kind="INVITE").update(expires_at=timezone.now()-timedelta(seconds=1))
    response = APIClient().post(FD+"auth", {"action": "ACTIVATE", "invitation": raw, "password": PASSWORD, "accept_terms": True}, format="json")
    assert response.status_code == 404
    assert not PatientAccount.objects.get().active


def test_changed_appointment_invalidates_qr_and_administrative_consent_hides_schedule(patient):
    h = patient
    start = timezone.now()+timedelta(minutes=20)
    appointment = HealthcareAppointment.objects.create(**h.scope, patient=h.patient, practitioner=h.practitioner,
        reference="CHANGED", status="BOOKED", starts_at=start, ends_at=start+timedelta(minutes=20))
    check = h.patient_client.post(FD+"check-in", {"appointment": str(appointment.pk)}, format="json")
    assert check.status_code == 200
    appointment.version += 1
    appointment.save(update_fields=["version"])
    assert h.owner.post(ROOT+"frontdesk-staff/check-in", {"pass": check.data["pass"]}, format="json").status_code == 400
    PatientConsent.objects.create(**h.scope, patient=h.patient, purpose="ADMINISTRATION", granted=False,
        reference="WITHDRAW", expires_on=timezone.localdate()+timedelta(days=1))
    assert h.patient_client.get(FD+"portal").data["appointments"] == []
    assert h.patient_client.post(FD+"check-in", {"appointment": str(appointment.pk)}, format="json").status_code == 400
    response = h.patient_client.post(FD+"portal", {"action": "CONSENT", "patient": str(h.patient.pk), "purpose": "ADMINISTRATION",
        "granted": True, "reference": "RENEW", "expires_on": str(timezone.localdate()+timedelta(days=1))}, format="json")
    assert response.status_code == 201
    assert len(h.patient_client.get(FD+"portal").data["appointments"]) == 1


def test_uncertain_payment_order_is_preserved_and_recovered_by_scoped_finance(patient, settings, monkeypatch):
    from admin_console.billing import GatewayError
    h = patient
    gateway(settings, monkeypatch)
    h.tenant.settings["healthcare_patient_checkout"] = {"enabled": True, "key_id": settings.RAZORPAY_KEY_ID, "reference": "SYNTHETIC-MERCHANT-APPROVAL"}
    h.tenant.save(update_fields=["settings"])
    configure_finance(h)
    bill = invoice(h)
    action(h, "patient-invoices", bill, "APPROVE", h.checker)
    def unavailable(*args, **kwargs):
        raise GatewayError("Synthetic timeout after provider accepted order")
    monkeypatch.setattr("healthcare.frontdesk_payments.razorpay_request", unavailable)
    body = {"invoice": bill["id"], "key": str(uuid4())}
    response = h.patient_client.post(FD+"payments", body, format="json")
    assert response.status_code == 503
    attempt = PatientPaymentAttempt.objects.get()
    assert attempt.status == "CREATING"
    assert h.patient_client.post(FD+"payments", body, format="json").data["id"] == attempt.pk
    def recovered(method, path, payload=None):
        return {"id": "order_RECOVERED", "receipt": attempt.pk.hex, "amount": attempt.amount_minor, "currency": attempt.currency}
    monkeypatch.setattr("healthcare.frontdesk_payments.razorpay_request", recovered)
    result = h.owner.post(ROOT+"frontdesk-staff/payments", {"attempt": str(attempt.pk), "order_id": "order_RECOVERED"}, format="json")
    assert result.status_code == 200, result.data
    assert result.data["status"] == "READY"
    assert HospitalPatientMoney.objects.count() == 0


def test_reminder_transport_failure_is_retryable(patient, monkeypatch):
    from django.core.mail import EmailMessage
    h = patient
    start = timezone.now()+timedelta(hours=1)
    HealthcareAppointment.objects.create(**h.scope, patient=h.patient, practitioner=h.practitioner, reference="RETRY-EMAIL",
        starts_at=start, ends_at=start+timedelta(minutes=30), status="BOOKED")
    assert h.patient_client.post(FD+"communications", {"reminders": True}, format="json").status_code == 200
    with monkeypatch.context() as patch:
        patch.setattr(EmailMessage, "send", lambda *args, **kwargs: 0)
        assert send_patient_reminders() == 0
    assert send_patient_reminders() == 1
    assert send_patient_reminders() == 0


def test_checkout_requires_explicit_hospital_merchant_approval(patient, settings, monkeypatch):
    h = patient
    gateway(settings, monkeypatch)
    configure_finance(h)
    bill = invoice(h)
    action(h, "patient-invoices", bill, "APPROVE", h.checker)
    assert not h.patient_client.get(FD+"payments").data["configured"]
    assert h.patient_client.post(FD+"payments", {"invoice": bill["id"], "key": str(uuid4())}, format="json").status_code == 503
    body = {"enabled": True, "key_id": settings.RAZORPAY_KEY_ID, "reference": "HOSPITAL-MERCHANT-REVIEW", "merchant_verified": False}
    endpoint = ROOT+"frontdesk-staff/payment-configuration"
    assert h.checker.post(endpoint, body, format="json").status_code == 403
    assert h.owner.post(endpoint, body, format="json").status_code == 400
    assert h.owner.post(endpoint, {**body, "merchant_verified": True}, format="json").status_code == 200
    assert h.patient_client.get(FD+"payments").data["configured"]
    settings.RAZORPAY_KEY_ID = "rzp_rotated_synthetic"
    assert not h.patient_client.get(FD+"payments").data["configured"]
