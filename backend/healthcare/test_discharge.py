"""Synthetic acceptance for discharge planning and owned recovery follow-up."""
from datetime import timedelta
from uuid import uuid4
import pytest
from django.utils import timezone
from accounts.models import Membership
from notifications.models import Notification
from .tests import workspace  # noqa: F401
from .test_hospital import hospital, create, action, configure_finance, invoice  # noqa: F401
from .test_frontdesk import patient  # noqa: F401
from .delivery_models import PatientConsent, HealthcareRoleGrant, PractitionerAvailability, HealthcareAppointment
from .hospital_models import HospitalChartEntry
from .hospital_workflows import protected
from .discharge_models import DischargePlan, DischargeTask, DischargeCheckin
from .discharge_tasks import send_discharge_reminders

pytestmark = pytest.mark.django_db
ROOT = "/api/v1/healthcare/"


def plan(h):
    member = Membership.objects.get(user=h.maker, tenant=h.tenant)
    response = h.owner.post(ROOT+"discharge/plans", {"encounter": str(h.encounter.pk), "coordinator": str(member.pk),
        "planned_on": str(timezone.localdate()), "reference": "PLAN-"+uuid4().hex[:8]}, format="json")
    assert response.status_code == 201, response.data
    h.plan = DischargePlan.objects.get(pk=response.data["id"])
    h.member = member
    return response.data


def update(h, operation, client=None, expected=200, **body):
    h.plan.refresh_from_db()
    response = (client or h.owner).post(ROOT+f"discharge/plans/{h.plan.pk}", {"version": h.plan.version,
        "action": operation, "reference": "EVIDENCE-"+uuid4().hex[:8], **body}, format="json")
    assert response.status_code == expected, response.data
    h.plan.refresh_from_db()
    return response.data


def work(h, collection="tasks", item=None, expected=201, client=None, **data):
    h.plan.refresh_from_db()
    response = (client or h.owner).post(ROOT+f"discharge/plans/{h.plan.pk}/{collection}"+(f"/{item}" if item else ""), {
        "version": h.plan.version, "reference": "WORK-"+uuid4().hex[:8], "due_at": (timezone.now()+timedelta(days=1)).isoformat(),
        "assignee": str(h.member.pk), "kind": "READINESS", "content": "Synthetic staff instruction", **data}, format="json")
    assert response.status_code == expected, response.data
    h.plan.refresh_from_db()
    return response.data


def review(h):
    return update(h, "SAVE_REVIEW", medicines=[{"admission": "Synthetic medicine A / recorded admission regimen", "discharge": "Synthetic medicine A / clinician recorded regimen", "decision": "CONTINUE", "rationale": "Synthetic clinician decision"}],
        instructions="Synthetic hospital-approved instructions <reviewed>", reconciliation_note="Admission history and current records reviewed.")


def release(h):
    review(h)
    update(h, "APPROVE")
    update(h, "READY")
    # Neither payment nor financial clearance is required for clinical discharge or instructions.
    encounter = {"id": str(h.encounter.pk)}
    action(h, "encounters", encounter, "DISCHARGE", discharged_at=timezone.now().isoformat())
    entry = create(h, "chart-entries", {**h.base, "kind": "DISCHARGE", "practitioner": str(h.practitioner.pk),
        "recorded_at": timezone.now().isoformat(), "reference": "SIGNED-SUMMARY", "content": "Synthetic clinician discharge summary"})
    action(h, "chart-entries", entry, "SIGN")
    return update(h, "RELEASE", summary=entry["id"])


def test_discharge_release_uses_existing_encounter_signed_summary_and_private_patient_plan(patient):
    h = patient
    plan(h)
    configure_finance(h)
    bill = invoice(h)
    action(h, "patient-invoices", bill, "APPROVE", h.checker)
    assert h.patient_client.get(ROOT+f"frontdesk/discharge/{h.plan.pk}").status_code == 404
    data = release(h)
    assert data["status"] == "RELEASED" and data["approval_current"]
    assert data["financial"][0]["patient_pending"] == "95.00"  # An unpaid balance never blocks clinical release.
    assert h.nurse.get(ROOT+f"discharge/plans/{h.plan.pk}").data["financial"] is None
    assert h.patient_client.get(ROOT+"frontdesk/discharge").data["results"][0]["instructions"]["medicines"][0]["decision"] == "CONTINUE"
    for client, path in [(h.owner, f"discharge/plans/{h.plan.pk}/document"), (h.patient_client, f"frontdesk/discharge/{h.plan.pk}")]:
        response = client.get(ROOT+path)
        assert response.status_code == 200 and response.content.startswith(b"%PDF")
        assert "no-store" in response["Cache-Control"]
    update(h, "SAVE_REVIEW", expected=400)
    update(h, "CLOSE")
    assert h.patient_client.get(ROOT+f"frontdesk/discharge/{h.plan.pk}").status_code == 200


def test_readiness_requires_assigned_work_and_licensed_clinician_approval(hospital):
    h = hospital
    plan(h)
    review(h)
    HealthcareRoleGrant.objects.filter(membership__user=h.nursing, role="PRACTITIONER").delete()
    update(h, "APPROVE", h.nurse, expected=403)
    update(h, "READY", expected=400)
    update(h, "APPROVE")
    task = work(h)["tasks"][0]
    update(h, "READY", expected=400)
    work(h, item=task["id"], client=h.checker, action="COMPLETE", expected=403)
    work(h, item=task["id"], action="COMPLETE", expected=200)
    update(h, "READY")
    update(h, "RELEASE", expected=400, summary=str(uuid4()))
    update(h, "REOPEN")
    assert h.plan.approved_by_id is None
    update(h, "READY", expected=400)


def test_source_changes_and_review_edits_require_reapproval_and_versions(hospital):
    h = hospital
    plan(h)
    review(h)
    update(h, "APPROVE")
    from .hospital_extended_models import HospitalMedicationPlan
    from .delivery_models import HealthcarePrescription
    from inventory.models import StockItem
    item = StockItem.objects.create(tenant=h.tenant, code="DISCHARGE-MED", name="Synthetic medicine", expiry_tracking=True)
    prescription = HealthcarePrescription.objects.create(**h.scope, patient=h.patient, practitioner=h.practitioner,
        item=item, quantity=1, expires_on=timezone.localdate()+timedelta(days=10), reference="SOURCE-MED")
    update(h, "READY", expected=400)
    update(h, "APPROVE")
    stale = h.plan.version
    review(h)
    assert not h.plan.approved_by_id
    response = h.owner.post(ROOT+f"discharge/plans/{h.plan.pk}", {"version": stale, "action": "READY", "reference": "STALE"}, format="json")
    assert response.status_code == 400
    assert "changed" in str(response.data)
    invalid = update(h, "SAVE_REVIEW", expected=400, medicines=[{"admission": "", "discharge": "", "decision": "CONTINUE", "rationale": "No recorded regimen"}], instructions="Synthetic", reconciliation_note="Synthetic")
    assert invalid


def test_followup_booking_reuses_availability_conflicts_and_linked_appointment_completion(hospital):
    h = hospital
    plan(h)
    start = timezone.now()+timedelta(days=1)
    end = start+timedelta(minutes=30)
    PractitionerAvailability.objects.create(**h.scope, practitioner=h.practitioner, starts_at=start, ends_at=end)
    data = dict(kind="FOLLOW_UP", starts_at=start.isoformat(), ends_at=end.isoformat(), practitioner=str(h.practitioner.pk))
    result = work(h, **data)
    task = result["tasks"][0]
    booking = HealthcareAppointment.objects.get(pk=task["appointment"])
    assert booking.patient_id == h.patient.pk and booking.practitioner_id == h.practitioner.pk
    work(h, expected=400, **data)
    assert h.plan.tasks.count() == 1  # Conflicting attempt rolls back its task too.
    work(h, item=task["id"], action="COMPLETE", expected=400)
    action(h, "appointments", {"id": str(booking.pk)}, "CANCEL")
    work(h, item=task["id"], action="COMPLETE", expected=200)


def test_owned_patient_checkin_callback_escalates_and_requires_assigned_outcome(patient):
    h = patient
    plan(h)
    release(h)
    replacement = Membership.objects.get(user=h.reviewer, tenant=h.tenant)
    changed = update(h, "EDIT", coordinator=str(replacement.pk))
    assert changed["approval_current"] and changed["status"] == "RELEASED"
    result = work(h, collection="checkins")
    checkin = result["checkins"][0]
    body = {"checkin": checkin["id"], "version": checkin["version"], "wellbeing": "SAME", "callback": True, "content": "Synthetic request for a staff call"}
    path = ROOT+f"frontdesk/discharge/{h.plan.pk}"
    response = h.patient_client.post(path, body, format="json")
    assert response.status_code == 200, response.data
    assert h.patient_client.post(path, body, format="json").status_code == 404
    task = h.plan.tasks.get()
    assert task.kind == "ESCALATION" and task.assignee_id == replacement.pk
    update(h, "CLOSE", expected=400)
    work(h, collection="checkins", item=checkin["id"], action="REVIEW", expected=400)
    work(h, item=task.pk, action="CANCEL", expected=400)
    work(h, item=task.pk, action="COMPLETE", expected=403)
    work(h, item=task.pk, action="COMPLETE", client=h.checker, expected=200)
    work(h, collection="checkins", item=checkin["id"], action="REVIEW", expected=200)
    update(h, "CLOSE")
    assert DischargeCheckin.objects.get(pk=checkin["id"]).reviewed_by_id == h.maker.pk


def test_consent_and_department_revocation_hide_cases_and_private_patient_files(patient):
    h = patient
    plan(h)
    release(h)
    from .delivery_models import HealthcarePatient, HealthcareEncounter
    other_patient = HealthcarePatient.objects.create(**h.scope, reference="OTHER-PATIENT", encrypted_details=protected({"display_name": "Other synthetic patient"}))
    other_encounter = HealthcareEncounter.objects.create(**h.scope, patient=other_patient, kind="OPD", admitted_at=h.encounter.admitted_at,
        discharged_at=timezone.now(), reference="OTHER-ENCOUNTER")
    other_summary = HospitalChartEntry.objects.create(**h.scope, patient=other_patient, encounter=other_encounter, practitioner=h.practitioner,
        kind="DISCHARGE", recorded_at=timezone.now(), reference="OTHER-SUMMARY", encrypted_content=protected({"content": "Other private handoff"}),
        status="SIGNED", signed_by=h.maker, signed_at=timezone.now())
    other_plan = DischargePlan.objects.create(**h.scope, patient=other_patient, encounter=other_encounter, coordinator=h.member,
        reference="OTHER-PLAN", planned_on=timezone.localdate(), status="RELEASED", summary=other_summary)
    assert h.patient_client.get(ROOT+f"frontdesk/discharge/{other_plan.pk}").status_code == 404
    assert h.patient_client.post(ROOT+f"frontdesk/discharge/{other_plan.pk}", {}, format="json").status_code == 404
    assert len(h.patient_client.get(ROOT+"frontdesk/discharge").data["results"]) == 1
    HealthcareRoleGrant.objects.filter(membership__user=h.stock_user, role__in=["PRACTITIONER", "NURSE"]).delete()
    assert h.store.get(ROOT+"discharge/plans").data["count"] == 0
    assert h.store.get(ROOT+f"discharge/plans/{h.plan.pk}/document").status_code == 404
    from .models import DepartmentScope
    DepartmentScope.objects.create(membership=h.member)
    assert h.owner.get(ROOT+"discharge/plans").data["count"] == 0
    # A later admission/ward transfer must not erase the patient's released handoff.
    # Staff still need the original plan scope and current registration scope.
    h.patient.department = "ward"
    h.patient.save(update_fields=["department"])
    assert h.patient_client.get(ROOT+f"frontdesk/discharge/{h.plan.pk}").status_code == 200
    assert h.checker.get(ROOT+"discharge/plans").data["count"] == 0
    HealthcareRoleGrant.objects.create(membership=Membership.objects.get(user=h.reviewer), branch=h.branch, department="ward", role="NURSE")
    historical = h.checker.get(ROOT+f"discharge/plans/{h.plan.pk}")
    assert historical.status_code == 200 and historical.data["approval_current"]
    directory = h.checker.get(ROOT+f"discharge/options?kind=assignees&plan={h.plan.pk}")
    assert directory.status_code == 200
    assert {str(row["id"]) for row in directory.data["results"]} == {str(Membership.objects.get(user=h.reviewer).pk)}
    PatientConsent.objects.create(**h.scope, patient=h.patient, purpose="CLINICAL", reference="REVOKE", granted=False, expires_on=timezone.localdate())
    assert h.checker.get(ROOT+"discharge/plans").data["count"] == 0
    assert h.patient_client.get(ROOT+f"frontdesk/discharge/{h.plan.pk}").status_code == 400


def test_staff_reminders_deduplicate_and_stop_after_access_or_consent_revocation(hospital):
    h = hospital
    plan(h)
    work(h, kind="PENDING_RESULT")
    DischargeTask.objects.filter(plan=h.plan).update(due_at=timezone.now()-timedelta(minutes=1))
    assert send_discharge_reminders() == 1
    assert send_discharge_reminders() == 0
    notification = Notification.objects.filter(payload__category="healthcare_work").last()
    assert notification and "SYNTHETIC-PATIENT" not in str(notification.payload)
    DischargeTask.objects.filter(plan=h.plan).update(notified_on=None)
    HealthcareRoleGrant.objects.filter(membership=h.member, role__in=["PRACTITIONER", "NURSE"]).delete()
    assert send_discharge_reminders() == 0


def test_cancelled_plan_preserves_history_and_allows_new_plan_after_transfer_review(hospital):
    h = hospital
    plan(h)
    from .hospital_workflows import assert_transfer_ready
    from rest_framework.exceptions import ValidationError
    with pytest.raises(ValidationError):
        assert_transfer_ready(h.encounter)
    update(h, "CANCEL")
    assert_transfer_ready(h.encounter)
    old = h.plan
    plan(h)
    assert old.pk != h.plan.pk and old.events.count() == 2


def test_unanswered_checkin_cancellation_and_noncallback_review(patient):
    h = patient
    plan(h)
    release(h)
    result = work(h, collection="checkins")
    checkin = result["checkins"][0]
    work(h, collection="checkins", item=checkin["id"], action="CANCEL", expected=200)
    result = work(h, collection="checkins")
    checkin = next(row for row in result["checkins"] if row["status"] == "SCHEDULED")
    response = h.patient_client.post(ROOT+f"frontdesk/discharge/{h.plan.pk}", {"checkin": checkin["id"], "version": checkin["version"],
        "wellbeing": "BETTER", "callback": False, "content": "Synthetic submitted update"}, format="json")
    assert response.status_code == 200, response.data
    assert h.plan.tasks.get().kind == "CALLBACK"  # Even a reassuring answer is reviewed by staff.
