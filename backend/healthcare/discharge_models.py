"""Human-approved transition-of-care records; existing encounters stay canonical."""
from django.conf import settings
from django.db import models
from .delivery_models import ScopedRecord


class DischargePlan(ScopedRecord):
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    reference = models.CharField(max_length=100)
    planned_on = models.DateField()
    coordinator = models.ForeignKey("accounts.Membership", on_delete=models.PROTECT)
    status = models.CharField(max_length=16, default="PLANNING")
    encrypted_review = models.TextField(blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    approved_at = models.DateTimeField(null=True)
    source_snapshot = models.JSONField(default=dict)
    summary = models.ForeignKey("healthcare.HospitalChartEntry", null=True, on_delete=models.PROTECT)
    released_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "reference"], name="discharge_plan_reference"),
            models.UniqueConstraint(fields=["encounter"], condition=~models.Q(status="CANCELLED"), name="discharge_active_encounter")]


class DischargeTask(ScopedRecord):
    plan = models.ForeignKey(DischargePlan, on_delete=models.PROTECT, related_name="tasks")
    kind = models.CharField(max_length=20, choices=[(x, x.title()) for x in ["READINESS", "PENDING_RESULT", "FOLLOW_UP", "CALLBACK", "ESCALATION"]])
    reference = models.CharField(max_length=100)
    assignee = models.ForeignKey("accounts.Membership", on_delete=models.PROTECT)
    due_at = models.DateTimeField()
    status = models.CharField(max_length=16, default="OPEN")
    encrypted_content = models.TextField()
    encrypted_outcome = models.TextField(blank=True)
    appointment = models.ForeignKey("healthcare.HealthcareAppointment", null=True, on_delete=models.PROTECT)
    completed_at = models.DateTimeField(null=True)
    notified_on = models.DateField(null=True)


class DischargeCheckin(ScopedRecord):
    plan = models.ForeignKey(DischargePlan, on_delete=models.PROTECT, related_name="checkins")
    reference = models.CharField(max_length=100)
    due_at = models.DateTimeField()
    status = models.CharField(max_length=16, default="SCHEDULED")
    encrypted_response = models.TextField(blank=True)
    submitted_at = models.DateTimeField(null=True)
    reviewed_at = models.DateTimeField(null=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    review_task = models.OneToOneField(DischargeTask, null=True, on_delete=models.PROTECT)


class DischargeEvent(ScopedRecord):
    plan = models.ForeignKey(DischargePlan, on_delete=models.PROTECT, related_name="events")
    action = models.CharField(max_length=40)
    reference = models.CharField(max_length=100)
    encrypted_content = models.TextField(blank=True)
