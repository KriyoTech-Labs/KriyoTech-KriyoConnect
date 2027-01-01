"""Healthcare extensions. ERP financial, inventory and employee masters remain canonical."""
import uuid

from django.conf import settings
from django.db import models
from documents.storage import PrivateDocumentStorage


class ScopedRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("tenants.Branch", on_delete=models.PROTECT)
    department = models.SlugField(max_length=64)
    version = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True


class AssetActivity(ScopedRecord):
    asset = models.ForeignKey("healthcare.MedicalAsset", on_delete=models.PROTECT, related_name="activity")
    kind = models.CharField(max_length=16, choices=[("DOWNTIME", "Downtime"), ("UTILIZATION", "Utilization")])
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    reference = models.CharField(max_length=100)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(ended_at__isnull=True) | models.Q(ended_at__gt=models.F("started_at")), name="health_activity_interval")]


class AssetPartUsage(ScopedRecord):
    work_order = models.ForeignKey("healthcare.AssetWorkOrder", on_delete=models.PROTECT)
    stock_movement = models.OneToOneField("inventory.StockMovement", on_delete=models.PROTECT)


class HealthcareBudget(ScopedRecord):
    starts_on = models.DateField()
    ends_on = models.DateField()
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    reference = models.CharField(max_length=100)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="healthcare_budgets")
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(ends_on__gte=models.F("starts_on"), amount__gt=0), name="health_budget_valid")]


def claim_document_path(instance, filename):
    from partners.context import current_schema
    prefix = "" if current_schema() == "public" else f"resellers/{current_schema()}/"
    return f"{prefix}{instance.claim.policy.branch.tenant_id}/{instance.claim_id}/{instance.pk}.{filename.rsplit('.', 1)[-1].lower()}"


class ClaimDocument(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    claim = models.ForeignKey("healthcare.InsuranceClaim", on_delete=models.PROTECT, related_name="documents")
    file = models.FileField(storage=PrivateDocumentStorage("claims"), upload_to=claim_document_path, max_length=512)
    filename = models.CharField(max_length=255)
    media_type = models.CharField(max_length=100)
    checksum_sha256 = models.CharField(max_length=64)
    size_bytes = models.PositiveBigIntegerField()
    reference = models.CharField(max_length=100)
    kind = models.CharField(max_length=16, choices=[("INVOICE", "Invoice"), ("SERVICE", "Service evidence"), ("AUTHORIZATION", "Authorization")])
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["claim", "checksum_sha256"], name="health_claim_document_unique")]


class HealthcareRoleGrant(models.Model):
    membership = models.ForeignKey("accounts.Membership", on_delete=models.CASCADE)
    branch = models.ForeignKey("tenants.Branch", on_delete=models.CASCADE)
    department = models.SlugField(max_length=64)
    role = models.CharField(max_length=20, choices=[(x, x.title()) for x in ["ADMINISTRATOR", "PRACTITIONER", "NURSE", "RECEPTION", "LAB", "PHARMACY", "COMPLIANCE", "RADIOLOGY", "PATIENT_SERVICES", "BILLING", "BLOOD_BANK", "CSSD", "AMBULANCE", "MORTUARY"]])
    class Meta:
        constraints = [models.UniqueConstraint(fields=["membership", "branch", "department", "role"], name="health_clinical_grant_unique")]


class HealthcarePatient(ScopedRecord):
    reference = models.SlugField(max_length=100)
    encrypted_details = models.TextField()
    active = models.BooleanField(default=True)
    portal_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="healthcare_patient_profiles")
    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "reference"], name="health_patient_reference")]


class PatientConsent(ScopedRecord):
    patient = models.ForeignKey(HealthcarePatient, on_delete=models.PROTECT, related_name="consents")
    purpose = models.CharField(max_length=30, choices=[(x, x.title()) for x in ["ADMINISTRATION", "LABORATORY", "DISPENSING", "COMMUNICATION", "CLINICAL", "RADIOLOGY", "SURGERY", "INSURANCE"]])
    reference = models.CharField(max_length=100)
    granted = models.BooleanField()
    expires_on = models.DateField()


class HealthcarePractitioner(ScopedRecord):
    employee = models.ForeignKey("hr.HREmployee", on_delete=models.PROTECT)
    specialty = models.CharField(max_length=100)
    license_reference = models.CharField(max_length=100)
    license_expires = models.DateField()
    active = models.BooleanField(default=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT,
                                    related_name="verified_healthcare_credentials")
    credential_reminder_for = models.DateField(null=True)
    credential_updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT,
                                             related_name="updated_healthcare_credentials")
    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "employee"], name="health_practitioner_employee")]


class PractitionerAvailability(ScopedRecord):
    practitioner = models.ForeignKey(HealthcarePractitioner, on_delete=models.PROTECT, related_name="availability")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="health_availability_interval")]


class HealthcareAppointment(ScopedRecord):
    patient = models.ForeignKey(HealthcarePatient, on_delete=models.PROTECT, null=True)
    practitioner = models.ForeignKey(HealthcarePractitioner, on_delete=models.PROTECT)
    starts_at = models.DateTimeField(null=True)
    ends_at = models.DateTimeField(null=True)
    status = models.CharField(max_length=16, default="WAITLIST", choices=[(x, x.title()) for x in ["WAITLIST", "BOOKED", "ARRIVED", "COMPLETED", "CANCELLED", "NO_SHOW"]])
    reference = models.CharField(max_length=100)
    arrived_at = models.DateTimeField(null=True)
    reminder_sent_at = models.DateTimeField(null=True)
    follow_up_on = models.DateField(null=True)
    follow_up_sent_at = models.DateTimeField(null=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(status="WAITLIST", starts_at__isnull=True, ends_at__isnull=True) | models.Q(ends_at__gt=models.F("starts_at")), name="health_appointment_interval")]


class HealthcareBed(ScopedRecord):
    ward = models.CharField(max_length=100)
    room = models.CharField(max_length=100)
    code = models.SlugField(max_length=50)
    active = models.BooleanField(default=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "code"], name="health_bed_code")]


class HealthcareEncounter(ScopedRecord):
    patient = models.ForeignKey(HealthcarePatient, on_delete=models.PROTECT)
    kind = models.CharField(max_length=3, choices=[("OPD", "OPD"), ("IPD", "IPD")])
    bed = models.ForeignKey(HealthcareBed, null=True, on_delete=models.PROTECT)
    admitted_at = models.DateTimeField()
    discharged_at = models.DateTimeField(null=True)
    reference = models.CharField(max_length=100)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["bed"], condition=models.Q(discharged_at__isnull=True, bed__isnull=False), name="health_occupied_bed"),
                       models.UniqueConstraint(fields=["patient"], condition=models.Q(discharged_at__isnull=True, kind="IPD"), name="health_patient_admission")]


class HealthcareLabTest(ScopedRecord):
    code = models.SlugField(max_length=64)
    name = models.CharField(max_length=160)
    unit = models.CharField(max_length=30)
    active = models.BooleanField(default=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "code"], name="health_lab_test_code")]


class HealthcareLabOrder(ScopedRecord):
    patient = models.ForeignKey(HealthcarePatient, on_delete=models.PROTECT)
    test = models.ForeignKey(HealthcareLabTest, on_delete=models.PROTECT)
    practitioner = models.ForeignKey(HealthcarePractitioner, on_delete=models.PROTECT)
    sample_reference = models.CharField(max_length=100, blank=True)
    encrypted_result = models.TextField(blank=True)
    status = models.CharField(max_length=16, default="ORDERED", choices=[(x, x.title()) for x in ["ORDERED", "COLLECTED", "RESULT_ENTERED", "VERIFIED", "CANCELLED"]])
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="verified_health_lab_orders")
    result_entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="entered_health_lab_orders")


class HealthcarePrescription(ScopedRecord):
    patient = models.ForeignKey(HealthcarePatient, on_delete=models.PROTECT)
    practitioner = models.ForeignKey(HealthcarePractitioner, on_delete=models.PROTECT)
    item = models.ForeignKey("inventory.StockItem", on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=16, decimal_places=3)
    reference = models.CharField(max_length=100)
    expires_on = models.DateField()
    status = models.CharField(max_length=12, default="AUTHORIZED")
    warehouse_work = models.OneToOneField("inventory.WarehouseWork", null=True, on_delete=models.PROTECT)


class HealthcareDuty(ScopedRecord):
    employee = models.ForeignKey("hr.HREmployee", on_delete=models.PROTECT)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    on_call = models.BooleanField(default=False)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="approved_health_duties")
    status = models.CharField(max_length=12, default="PROPOSED")
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="health_duty_interval")]


class HealthcareConnection(ScopedRecord):
    name = models.CharField(max_length=100)
    adapter = models.CharField(max_length=16, choices=[(x, x) for x in ["REST", "FHIR", "WEBHOOK", "CSV", "XLSX", "HL7", "DICOMWEB", "SFTP"]])
    endpoint = models.URLField(max_length=1000, blank=True)
    records_path = models.CharField(max_length=200, default="records", blank=True)
    encrypted_credentials = models.TextField(blank=True)
    mappings = models.JSONField(default=dict)
    interval_minutes = models.PositiveIntegerField(default=60)
    enabled = models.BooleanField(default=False)
    next_run = models.DateTimeField(null=True)
    last_run = models.DateTimeField(null=True)
    status = models.CharField(max_length=20, default="NOT_CONFIGURED")
    consecutive_failures = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=300, blank=True)


class HealthcareSyncJob(ScopedRecord):
    connection = models.ForeignKey(HealthcareConnection, on_delete=models.PROTECT, related_name="jobs")
    idempotency_key = models.UUIDField()
    checksum = models.CharField(max_length=64)
    records = models.JSONField(default=list)
    status = models.CharField(max_length=16, default="STAGED")
    error = models.CharField(max_length=500, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    result = models.JSONField(default=dict)
    next_attempt = models.DateTimeField(null=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["connection", "idempotency_key"], name="health_sync_replay")]


class HealthcareTelemetry(ScopedRecord):
    asset = models.ForeignKey("healthcare.MedicalAsset", on_delete=models.PROTECT)
    source_reference = models.CharField(max_length=100)
    measured_at = models.DateTimeField()
    metric = models.SlugField(max_length=64)
    value = models.DecimalField(max_digits=18, decimal_places=6)
    unit = models.CharField(max_length=30)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["asset", "source_reference"], name="health_telemetry_replay")]


class PatientPrivacyRequest(ScopedRecord):
    patient = models.ForeignKey(HealthcarePatient, on_delete=models.PROTECT)
    kind = models.CharField(max_length=10, choices=[("EXPORT", "Contact export"), ("DEIDENTIFY", "Contact de-identification")])
    reference = models.CharField(max_length=100)
    status = models.CharField(max_length=12, default="REQUESTED")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="health_privacy_reviews")
    completed_at = models.DateTimeField(null=True)


class PatientBillingEvidence(ScopedRecord):
    patient = models.ForeignKey(HealthcarePatient, on_delete=models.PROTECT, related_name="billing_evidence")
    service_event = models.OneToOneField("healthcare.ServiceEvent", on_delete=models.PROTECT)
    reference = models.CharField(max_length=100)
