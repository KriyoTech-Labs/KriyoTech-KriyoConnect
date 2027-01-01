"""Branch-serialized routine OPD queue operations and append-only event history."""
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from .delivery_models import HealthcareAppointment
from .flow_models import ACTIVE_FLOW_STATES, PatientFlowQueue, PatientFlowCounter, PatientFlowTicket, PatientFlowEvent


def event(request, ticket, action, reference=""):
    from .extension_api import audit
    PatientFlowEvent.objects.create(branch=ticket.branch, department=ticket.department, created_by=request.user,
        ticket=ticket, action=action, reference=reference, recorded_at=timezone.now())
    audit(request, ticket, "flow."+action.lower(), {"version": ticket.version, "reference": reference})


def valid_practitioner(practitioner):
    if (not practitioner.active or not practitioner.verified_by_id or practitioner.license_expires < timezone.localdate()
        or practitioner.employee.status != "ACTIVE" or not practitioner.employee.user_id or not practitioner.employee.user.is_active):
        raise ValidationError("The queue needs a current independently verified practitioner and active staff account.")


def validate_ticket_patient(ticket, require_arrived=True):
    from .administration_api import consent
    if ticket.patient.branch_id != ticket.branch_id or ticket.patient.department != ticket.department:
        raise ValidationError("Registration scope changed. Resolve this visit through registration.")
    consent(ticket.patient, "ADMINISTRATION")
    if require_arrived and ticket.appointment.status != "ARRIVED":
        raise ValidationError("The existing appointment must still be arrived.")


def new_segment(request, queue, appointment, previous=None):
    from .administration_api import consent
    from .hospital_extended_workflows import patient_group
    patient = appointment.patient
    if not queue.active or not patient or appointment.status != "ARRIVED":
        raise ValidationError("Issue a token only for an arrived patient in an active queue.")
    if patient.branch_id != queue.branch_id or patient.department != queue.department:
        raise ValidationError("The queue must match the current registration branch and department.")
    consent(patient, "ADMINISTRATION")
    valid_practitioner(queue.practitioner)
    if PatientFlowTicket.objects.filter(patient_id__in=patient_group(patient), status__in=ACTIVE_FLOW_STATES).exists():
        raise ValidationError("This patient already has an active queue visit. Use transfer or resolve that visit.")
    today = timezone.localdate()
    counter, _ = PatientFlowCounter.objects.select_for_update().get_or_create(queue=queue, day=today)
    counter.number += 1
    counter.save(update_fields=["number"])
    row = PatientFlowTicket.objects.create(branch=queue.branch, department=queue.department, created_by=request.user,
        queue=queue, practitioner=queue.practitioner, appointment=appointment, patient=patient, previous=previous,
        day=today, number=counter.number, token=f"{queue.code.upper()}-{today:%m%d}-{counter.number:03d}", issued_at=timezone.now())
    queue.version += 1
    queue.save(update_fields=["version"])
    event(request, row, "ISSUED" if previous is None else "TRANSFER_RECEIVED")
    return row


@transaction.atomic
def issue_for_arrival(request, appointment, queue=None):
    from tenants.models import Branch
    Branch.objects.select_for_update().get(pk=appointment.branch_id)
    appointment = HealthcareAppointment.objects.select_for_update().get(pk=appointment.pk)
    if queue is not None:
        queue = PatientFlowQueue.objects.select_for_update().get(pk=queue.pk)
    existing = PatientFlowTicket.objects.filter(appointment=appointment, status__in=ACTIVE_FLOW_STATES).first()
    if existing:
        if queue and existing.queue_id != queue.pk:
            raise ValidationError("This appointment already has an active token. Use transfer.")
        return existing
    if queue is None:
        queue = PatientFlowQueue.objects.select_for_update().filter(branch=appointment.branch, department=appointment.department,
            practitioner=appointment.practitioner, active=True).first()
    if queue is None:
        return None  # Existing arrival workflows continue when no queue is configured.
    if queue.practitioner_id != appointment.practitioner_id or queue.branch_id != appointment.branch_id or queue.department != appointment.department:
        raise ValidationError("Initial token issuance must use the booked practitioner's queue.")
    return new_segment(request, queue, appointment)


def appointment_transition(request, appointment, action):
    row = PatientFlowTicket.objects.select_for_update().filter(appointment=appointment, status__in=ACTIVE_FLOW_STATES).first()
    if not row:
        return
    if row.status == "IN_CONSULTATION" or action == "COMPLETE":
        raise ValidationError("Resolve the visit in the assigned doctor's queue console before changing this appointment.")
    if action == "CANCEL":
        row.status, row.ended_at, row.version = "CANCELLED", timezone.now(), row.version+1
        row.save(update_fields=["status", "ended_at", "version"])
        event(request, row, "APPOINTMENT_CANCELLED")


def assert_encounter_resolved(encounter):
    if PatientFlowTicket.objects.filter(encounter=encounter, status__in=ACTIVE_FLOW_STATES).exists():
        raise ValidationError("Finish the active queue consultation before discharge or department transfer.")
