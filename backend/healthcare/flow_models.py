"""Operational queue segments; existing appointments and encounters remain canonical."""
from django.db import models
from .delivery_models import ScopedRecord

ACTIVE_FLOW_STATES = ["WAITING", "CALLED", "IN_CONSULTATION", "SKIPPED"]


class PatientFlowQueue(ScopedRecord):
    code = models.SlugField(max_length=12)
    practitioner = models.ForeignKey("healthcare.HealthcarePractitioner", on_delete=models.PROTECT)
    room = models.CharField(max_length=60)
    active = models.BooleanField(default=True)
    paused = models.BooleanField(default=False)
    display_digest = models.CharField(max_length=64, blank=True, db_index=True)
    display_expires_at = models.DateTimeField(null=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "code"], name="flow_queue_branch_code"),
            models.UniqueConstraint(fields=["branch", "department", "practitioner"], condition=models.Q(active=True), name="flow_active_practitioner_queue")]


class PatientFlowCounter(models.Model):
    queue = models.ForeignKey(PatientFlowQueue, on_delete=models.PROTECT)
    day = models.DateField()
    number = models.PositiveIntegerField(default=0)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["queue", "day"], name="flow_daily_counter")]


class PatientFlowTicket(ScopedRecord):
    queue = models.ForeignKey(PatientFlowQueue, on_delete=models.PROTECT, related_name="tickets")
    appointment = models.ForeignKey("healthcare.HealthcareAppointment", on_delete=models.PROTECT, related_name="flow_tickets")
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    practitioner = models.ForeignKey("healthcare.HealthcarePractitioner", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", null=True, on_delete=models.PROTECT)
    previous = models.OneToOneField("self", null=True, on_delete=models.PROTECT, related_name="next_segment")
    day = models.DateField()
    number = models.PositiveIntegerField()
    token = models.CharField(max_length=40)
    status = models.CharField(max_length=20, default="WAITING", choices=[(value, value) for value in
        [*ACTIVE_FLOW_STATES, "COMPLETED", "CANCELLED", "TRANSFERRED"]])
    issued_at = models.DateTimeField()
    first_called_at = models.DateTimeField(null=True)
    last_called_at = models.DateTimeField(null=True)
    call_count = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(null=True)
    ended_at = models.DateTimeField(null=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["queue", "day", "number"], name="flow_daily_ticket_number"),
            models.UniqueConstraint(fields=["appointment"], condition=models.Q(status__in=ACTIVE_FLOW_STATES), name="flow_active_appointment"),
            models.UniqueConstraint(fields=["patient"], condition=models.Q(status__in=ACTIVE_FLOW_STATES), name="flow_active_patient"),
            models.UniqueConstraint(fields=["practitioner"], condition=models.Q(status__in=["CALLED", "IN_CONSULTATION"]), name="flow_active_doctor"),
            models.CheckConstraint(condition=models.Q(number__gt=0), name="flow_positive_number")]


class PatientFlowEvent(ScopedRecord):
    ticket = models.ForeignKey(PatientFlowTicket, on_delete=models.PROTECT, related_name="events")
    action = models.CharField(max_length=24)
    reference = models.CharField(max_length=100, blank=True)
    recorded_at = models.DateTimeField()
