"""Encounter-linked hospital workflows; ERP masters remain canonical."""
from django.conf import settings
from django.db import models

from .delivery_models import ScopedRecord


class HospitalChartEntry(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    practitioner = models.ForeignKey("healthcare.HealthcarePractitioner", null=True, blank=True, on_delete=models.PROTECT)
    kind = models.CharField(max_length=16, choices=[(x, x.title()) for x in ["NOTE", "OBSERVATION", "TRIAGE", "DISCHARGE"]])
    triage_priority = models.CharField(max_length=16, blank=True, choices=[("", "Not applicable"),
        ("IMMEDIATE", "Immediate"), ("URGENT", "Urgent"), ("STANDARD", "Standard")])
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="addenda")
    recorded_at = models.DateTimeField()
    reference = models.CharField(max_length=100)
    encrypted_content = models.TextField()
    status = models.CharField(max_length=12, default="DRAFT")
    signed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="signed_hospital_entries")
    signed_at = models.DateTimeField(null=True)


class HospitalRadiologyRoom(ScopedRecord):
    code = models.SlugField(max_length=50)
    name = models.CharField(max_length=100)
    modality = models.CharField(max_length=16, choices=[(x, x) for x in ["XRAY", "CT", "MRI", "ULTRASOUND", "OTHER"]])
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "code"], name="hospital_radiology_room_code")]


class HospitalRadiologyOrder(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    practitioner = models.ForeignKey("healthcare.HealthcarePractitioner", on_delete=models.PROTECT)
    modality = models.CharField(max_length=16, choices=HospitalRadiologyRoom._meta.get_field("modality").choices)
    procedure = models.CharField(max_length=160)
    reference = models.CharField(max_length=100)
    room = models.ForeignKey(HospitalRadiologyRoom, null=True, on_delete=models.PROTECT)
    starts_at = models.DateTimeField(null=True)
    ends_at = models.DateTimeField(null=True)
    status = models.CharField(max_length=16, default="ORDERED")
    encrypted_report = models.TextField(blank=True)
    report_entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="entered_radiology_reports")
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="verified_radiology_reports")
    verified_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=(models.Q(starts_at__isnull=True, ends_at__isnull=True) |
            models.Q(starts_at__isnull=False, ends_at__isnull=False, ends_at__gt=models.F("starts_at"))), name="hospital_radiology_interval")]


class HospitalTheatre(ScopedRecord):
    code = models.SlugField(max_length=50)
    name = models.CharField(max_length=100)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "code"], name="hospital_theatre_code")]


class HospitalSurgery(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    practitioner = models.ForeignKey("healthcare.HealthcarePractitioner", on_delete=models.PROTECT)
    theatre = models.ForeignKey(HospitalTheatre, on_delete=models.PROTECT)
    procedure = models.CharField(max_length=160)
    reference = models.CharField(max_length=100)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    status = models.CharField(max_length=16, default="PLANNED")
    encrypted_checklist = models.TextField(blank=True)
    checklist_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="hospital_surgery_checklists")
    started_at = models.DateTimeField(null=True)
    completed_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="hospital_surgery_interval")]


class HospitalCareTask(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    kind = models.CharField(max_length=20, choices=[(x, x.title()) for x in ["NURSING", "DIET", "PATIENT_TRANSPORT", "HOUSEKEEPING", "MAINTENANCE"]])
    assignee = models.ForeignKey("accounts.Membership", on_delete=models.PROTECT)
    due_at = models.DateTimeField()
    reference = models.CharField(max_length=100)
    encrypted_instructions = models.TextField()
    encrypted_completion = models.TextField(blank=True)
    status = models.CharField(max_length=16, default="OPEN")
    completed_at = models.DateTimeField(null=True)


class HospitalReferral(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    practitioner = models.ForeignKey("healthcare.HealthcarePractitioner", on_delete=models.PROTECT)
    destination = models.CharField(max_length=160)
    reference = models.CharField(max_length=100)
    encrypted_content = models.TextField()
    encrypted_outcome = models.TextField(blank=True)
    status = models.CharField(max_length=16, default="REQUESTED")
    completed_at = models.DateTimeField(null=True)


class HospitalBedTurnover(ScopedRecord):
    bed = models.ForeignKey("healthcare.HealthcareBed", on_delete=models.PROTECT)
    reference = models.CharField(max_length=100)
    status = models.CharField(max_length=16, default="DIRTY")
    cleaned_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="cleaned_hospital_beds")
    released_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="released_hospital_beds")
    released_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["bed"], condition=~models.Q(status="READY"), name="hospital_open_bed_turnover")]
