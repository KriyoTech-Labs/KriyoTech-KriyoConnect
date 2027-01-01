"""Routine queue acceptance using existing registration, scheduling and encounters."""
from datetime import timedelta
import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.test import APIClient
from accounts.models import Membership
from .tests import workspace  # noqa: F401
from .test_hospital import hospital  # noqa: F401
from .delivery_models import HealthcareAppointment, HealthcarePatient, HealthcarePractitioner, HealthcareEncounter, PatientConsent, HealthcareRoleGrant
from .flow_models import PatientFlowQueue, PatientFlowTicket, PatientFlowEvent, PatientFlowCounter
from .frontdesk_api import token
from .frontdesk_models import PatientAccount
from .hospital_workflows import protected

pytestmark = pytest.mark.django_db
ROOT = "/api/v1/healthcare/"


def make_queue(h, code="a", practitioner=None):
    response = h.owner.post(ROOT+"flow/queues", {"practitioner": str((practitioner or h.practitioner).pk), "code": code, "room": "Room "+code.upper()}, format="json")
    assert response.status_code == 201, response.data
    return PatientFlowQueue.objects.get(pk=response.data["id"])


def second_patient(h, reference="SECOND"):
    patient = HealthcarePatient.objects.create(**h.scope, reference=reference, encrypted_details=protected({"display_name": "Synthetic other patient"}))
    for purpose, _ in PatientConsent._meta.get_field("purpose").choices:
        PatientConsent.objects.create(**h.scope, patient=patient, purpose=purpose, granted=True, reference="TEST", expires_on=timezone.localdate()+timedelta(days=3))
    return patient


def arrive(h, patient=None):
    appointment = HealthcareAppointment.objects.create(**h.scope, patient=patient or h.patient, practitioner=h.practitioner,
        reference="VISIT-"+str(HealthcareAppointment.objects.count()), starts_at=timezone.now()+timedelta(minutes=20),
        ends_at=timezone.now()+timedelta(minutes=40), status="BOOKED")
    response = h.owner.patch(ROOT+f"administration/appointments/{appointment.pk}", {"version": 1, "action": "ARRIVE"}, format="json")
    assert response.status_code == 200, response.data
    return appointment, PatientFlowTicket.objects.get(appointment=appointment)


def queue_action(h, queue, action, client=None, expected=200, **extra):
    queue.refresh_from_db()
    response = (client or h.owner).post(ROOT+f"flow/queues/{queue.pk}", {"version": queue.version, "action": action, **extra}, format="json")
    assert response.status_code == expected, response.data
    return response.data


def ticket_action(h, row, action, client=None, expected=200, **extra):
    row.refresh_from_db()
    response = (client or h.owner).post(ROOT+f"flow/tickets/{row.pk}", {"version": row.version, "action": action, **extra}, format="json")
    assert response.status_code == expected, response.data
    return response.data


def test_arrival_issues_daily_tokens_idempotently_and_existing_qr_joins_queue(hospital, monkeypatch):
    h = hospital
    queue = make_queue(h)
    appointment, row = arrive(h)
    assert row.number == 1 and row.status == "WAITING"
    duplicate = h.owner.post(ROOT+"flow/tickets", {"queue": str(queue.pk), "appointment": str(appointment.pk)}, format="json")
    assert duplicate.status_code == 201 and str(duplicate.data["id"]) == str(row.pk)
    assert PatientFlowEvent.objects.filter(ticket=row, action="ISSUED").count() == 1
    other = second_patient(h)
    next_appointment = HealthcareAppointment.objects.create(**h.scope, patient=other, practitioner=h.practitioner, reference="QR-VISIT",
        starts_at=timezone.now()+timedelta(minutes=20), ends_at=timezone.now()+timedelta(minutes=40), status="BOOKED")
    from .frontdesk_models import PatientCheckInPass
    from .frontdesk_api import digest
    PatientCheckInPass.objects.create(appointment=next_appointment, digest=digest("synthetic-qr-pass"), expires_at=timezone.now()+timedelta(minutes=5), version=1)
    response = h.owner.post(ROOT+"frontdesk-staff/check-in", {"pass": "synthetic-qr-pass"}, format="json")
    assert response.status_code == 200 and response.data["queue_token"].endswith("002")
    assert PatientFlowCounter.objects.get(queue=queue).number == 2
    ticket_action(h, row, "CANCEL", reference="Daily numbering acceptance")
    tomorrow = timezone.localdate()+timedelta(days=1)
    with monkeypatch.context() as patch:
        patch.setattr("healthcare.flow_services.timezone.localdate", lambda *args: tomorrow)
        _, next_day = arrive(h)
        assert next_day.number == 1 and next_day.day == tomorrow
    assert PatientFlowCounter.objects.filter(queue=queue).count() == 2


def test_doctor_fifo_recall_skip_restore_pause_and_shared_encounter_finish(hospital):
    h = hospital
    queue = make_queue(h)
    appointment, first = arrive(h)
    _, second = arrive(h, second_patient(h))
    queue_action(h, queue, "PAUSE")
    queue_action(h, queue, "CALL_NEXT", expected=403)
    queue_action(h, queue, "RESUME")
    called = queue_action(h, queue, "CALL_NEXT")
    assert str(called["ticket"]["id"]) == str(first.pk)
    queue_action(h, queue, "CALL_NEXT", expected=400)
    ticket_action(h, first, "RECALL")
    first.refresh_from_db()
    assert first.call_count == 2
    ticket_action(h, first, "SKIP", reference="Patient briefly away")
    assert str(queue_action(h, queue, "CALL_NEXT")["ticket"]["id"]) == str(second.pk)
    ticket_action(h, second, "START")
    second.refresh_from_db()
    assert second.encounter.kind == "OPD"
    ticket_action(h, second, "FINISH")
    ticket_action(h, first, "RESTORE", reference="Returned")
    queue_action(h, queue, "CALL_NEXT")
    ticket_action(h, first, "START")
    first.refresh_from_db()
    assert first.encounter_id == h.encounter.pk
    assert not h.encounter.discharged_at
    # Existing appointment and encounter actions cannot bypass a live consultation.
    appointment.refresh_from_db()
    response = h.owner.patch(ROOT+f"administration/appointments/{appointment.pk}", {"version": appointment.version, "action": "COMPLETE"}, format="json")
    assert response.status_code == 400
    response = h.owner.patch(ROOT+f"administration/encounters/{h.encounter.pk}", {"version": 1, "action": "DISCHARGE", "discharged_at": timezone.now().isoformat()}, format="json")
    assert response.status_code == 400
    ticket_action(h, first, "FINISH")
    appointment.refresh_from_db()
    assert appointment.status == "COMPLETED"
    h.encounter.refresh_from_db()
    assert h.encounter.discharged_at is None
    assert list(first.events.order_by("recorded_at").values_list("action", flat=True)) == ["ISSUED", "CALLED", "RECALL", "SKIP", "RESTORE", "CALLED", "START", "FINISH"]


def test_transfer_preserves_appointment_and_encounter_and_requires_assigned_doctor(hospital):
    h = hospital
    source = make_queue(h)
    target_doctor = HealthcarePractitioner.objects.get(employee__user=h.reviewer)
    target = make_queue(h, "b", target_doctor)
    appointment, row = arrive(h)
    queue_action(h, source, "CALL_NEXT")
    ticket_action(h, row, "START", client=h.checker, expected=403)
    ticket_action(h, row, "START")
    result = ticket_action(h, row, "TRANSFER", reference="Different practitioner review", target=str(target.pk))
    destination = PatientFlowTicket.objects.get(pk=result["transferred_to"])
    assert destination.appointment_id == appointment.pk and destination.encounter_id == h.encounter.pk
    row.refresh_from_db()
    assert row.status == "TRANSFERRED" and row.ended_at
    queue_action(h, target, "CALL_NEXT", client=h.checker)
    ticket_action(h, destination, "START", client=h.checker)
    ticket_action(h, destination, "FINISH", client=h.checker)
    appointment.refresh_from_db()
    assert appointment.practitioner_id == h.practitioner.pk and appointment.status == "COMPLETED"


def test_display_is_token_only_expiring_rotatable_and_not_an_erp_credential(hospital):
    h = hospital
    queue = make_queue(h)
    _, row = arrive(h)
    raw = queue_action(h, queue, "ROTATE_DISPLAY")["display_token"]
    kiosk = APIClient()
    kiosk.credentials(HTTP_AUTHORIZATION="QueueDisplay "+raw)
    result = kiosk.get(ROOT+"flow/display")
    assert result.status_code == 200 and result.data["waiting"] == 1
    queue_action(h, queue, "CALL_NEXT")
    result = kiosk.get(ROOT+"flow/display")
    assert set(result.data) == {"paused", "waiting", "serving", "refreshed_at"}
    assert set(result.data["serving"][0]) == {"token", "room", "status"}
    assert h.patient.reference not in str(result.data) and str(h.patient.pk) not in str(result.data)
    assert kiosk.get(ROOT+"flow/tickets").status_code in {401, 403}
    assert "no-store" in result["Cache-Control"]
    queue_action(h, queue, "ROTATE_DISPLAY")
    assert kiosk.get(ROOT+"flow/display").status_code == 404
    raw = queue_action(h, queue, "ROTATE_DISPLAY")["display_token"]
    kiosk.credentials(HTTP_AUTHORIZATION="QueueDisplay "+raw)
    PatientFlowQueue.objects.filter(pk=queue.pk).update(display_expires_at=timezone.now()-timedelta(seconds=1))
    assert kiosk.get(ROOT+"flow/display").status_code == 404


def test_patient_status_owned_only_and_current_consent_applies(hospital):
    h = hospital
    queue = make_queue(h)
    _, first = arrive(h)
    other = second_patient(h)
    _, second = arrive(h, other)
    account = PatientAccount.objects.create(patient=other, user=h.nursing, email="synthetic@example.test", active=True,
        verified_by=h.maker, verification_reference="VERIFIED")
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Patient "+token(account, "SESSION"))
    result = client.get(ROOT+"frontdesk/flow")
    assert result.status_code == 200 and len(result.data["tickets"]) == 1
    assert result.data["tickets"][0]["token"] == second.token and result.data["tickets"][0]["ahead"] == 1
    PatientConsent.objects.create(**h.scope, patient=other, purpose="ADMINISTRATION", granted=False, reference="WITHDRAW", expires_on=timezone.localdate()+timedelta(days=1))
    assert client.get(ROOT+"frontdesk/flow").status_code == 400
    queue_action(h, queue, "CALL_NEXT")
    first.refresh_from_db()
    assert first.status == "CALLED"
    # A restricted token can still be administratively cancelled without releasing identity details.
    result = h.owner.get(ROOT+f"flow/tickets?queue={queue.pk}")
    restricted_row = next(item for item in result.data["results"] if str(item["id"]) == str(second.pk))
    assert restricted_row["restricted"] and restricted_row["patient_reference"] == ""
    ticket_action(h, second, "CANCEL", reference="Consent withdrawn")


def test_reports_use_measured_seconds_and_private_exports(hospital):
    h = hospital
    queue = make_queue(h)
    _, row = arrive(h)
    queue_action(h, queue, "CALL_NEXT")
    ticket_action(h, row, "START")
    ticket_action(h, row, "FINISH")
    history = h.owner.get(ROOT+f"flow/tickets/{row.pk}/history")
    assert history.status_code == 200 and history.data["results"][-1]["action"] == "FINISH"
    now = timezone.now()
    PatientFlowTicket.objects.filter(pk=row.pk).update(issued_at=now-timedelta(minutes=20), started_at=now-timedelta(minutes=10), ended_at=now)
    response = h.owner.get(ROOT+f"flow/reports?queue={queue.pk}")
    assert response.status_code == 200, response.data
    values = dict(zip(response.data["columns"], response.data["rows"][0]))
    assert values["Average wait seconds"] == 600 and values["Average consultation seconds"] == 600
    assert values["Completed"] == 1 and values["Wait samples"] == 1
    for output in ["csv", "pdf"]:
        result = h.owner.get(ROOT+f"flow/reports?queue={queue.pk}&output={output}")
        assert result.status_code == 200 and "no-store" in result["Cache-Control"]
        assert h.patient.reference.encode() not in result.content
    assert h.owner.get(ROOT+"flow/reports?start=2024-01-01&end=2026-01-01").status_code == 400


def test_scope_revocation_stale_versions_and_cancel_synchronization(hospital):
    h = hospital
    queue = make_queue(h)
    appointment, row = arrive(h)
    queue.refresh_from_db()
    stale = queue.version
    queue_action(h, queue, "PAUSE")
    assert h.owner.post(ROOT+f"flow/queues/{queue.pk}", {"version": stale, "action": "RESUME"}, format="json").status_code == 400
    appointment.refresh_from_db()
    response = h.owner.patch(ROOT+f"administration/appointments/{appointment.pk}", {"version": appointment.version, "action": "CANCEL"}, format="json")
    assert response.status_code == 200
    row.refresh_from_db()
    assert row.status == "CANCELLED"
    HealthcareRoleGrant.objects.filter(membership__user=h.maker).delete()
    assert h.owner.get(ROOT+"flow/queues").data["results"] == []
    assert h.owner.get(ROOT+"flow/tickets").data["results"] == []
    assert h.owner.post(ROOT+f"flow/queues/{queue.pk}", {"version": queue.version, "action": "RESUME"}, format="json").status_code == 404


def test_active_patient_and_doctor_database_constraints(hospital):
    h = hospital
    queue = make_queue(h)
    appointment, row = arrive(h)
    with pytest.raises(IntegrityError), transaction.atomic():
        PatientFlowTicket.objects.create(**h.scope, queue=queue, patient=h.patient, practitioner=h.practitioner,
            appointment=appointment, day=timezone.localdate(), number=99, token="DUPLICATE", issued_at=timezone.now())
    assert PatientFlowTicket.objects.filter(status="WAITING").count() == 1


def test_department_policy_and_foreign_department_transfer_are_enforced(hospital):
    from .models import DepartmentScope
    h = hospital
    source = make_queue(h)
    _, row = arrive(h)
    # Even an actor holding both departments must not silently move the encounter.
    target_practitioner = HealthcarePractitioner.objects.get(employee__user=h.reviewer)
    target = PatientFlowQueue.objects.create(**{**h.scope, "department": "other"}, practitioner=target_practitioner, code="other", room="Room 99")
    HealthcareRoleGrant.objects.create(membership=Membership.objects.get(user=h.maker), branch=h.branch, department="other", role="ADMINISTRATOR")
    ticket_action(h, row, "TRANSFER", reference="Department change", target=str(target.pk), expected=404)
    row.refresh_from_db()
    assert row.queue_id == source.pk and row.status == "WAITING"
    # A present but empty department policy overrides otherwise broad role grants.
    DepartmentScope.objects.create(membership=Membership.objects.get(user=h.maker))
    assert h.owner.get(ROOT+"flow/queues").data["results"] == []
    assert h.owner.get(ROOT+"flow/tickets").data["results"] == []
    assert h.owner.get(ROOT+"flow/reports").data["rows"] == []


def test_patient_queue_polling_has_a_separate_read_budget(hospital):
    import time
    from django.core.cache import cache
    from .frontdesk_api import PatientRate
    h = hospital
    make_queue(h)
    arrive(h)
    account = PatientAccount.objects.create(patient=h.patient, user=h.nursing, email="poll@example.test", active=True,
        verified_by=h.maker, verification_reference="VERIFIED")
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Patient "+token(account, "SESSION"))
    key = PatientRate.cache_format % {"scope": "user", "ident": h.nursing.pk}
    cache.set(key, [time.time()]*180, 3600)
    try:
        assert client.get(ROOT+"frontdesk/portal").status_code == 429
        assert client.get(ROOT+"frontdesk/flow").status_code == 200
    finally:
        cache.delete(key)


def test_consultation_requires_current_clinical_consent_and_display_rechecks_module(hospital):
    h = hospital
    queue = make_queue(h)
    _, row = arrive(h)
    queue_action(h, queue, "CALL_NEXT")
    PatientConsent.objects.create(**h.scope, patient=h.patient, purpose="CLINICAL", granted=False,
        reference="WITHDRAW", expires_on=timezone.localdate()+timedelta(days=1))
    ticket_action(h, row, "START", expected=400)
    row.refresh_from_db()
    assert row.status == "CALLED" and row.encounter_id is None
    raw = queue_action(h, queue, "ROTATE_DISPLAY")["display_token"]
    kiosk = APIClient()
    kiosk.credentials(HTTP_AUTHORIZATION="QueueDisplay "+raw)
    assert kiosk.get(ROOT+"flow/display").status_code == 200
    h.tenant.settings["healthcare_modules"]["operations"] = False
    h.tenant.save(update_fields=["settings"])
    assert kiosk.get(ROOT+"flow/display").status_code == 403
