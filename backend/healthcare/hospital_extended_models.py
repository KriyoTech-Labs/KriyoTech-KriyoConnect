"""Patient finance and specialist operational records, sharing ERP masters."""
from django.conf import settings
from django.db import models
from .delivery_models import ScopedRecord


class HospitalFinanceProfile(ScopedRecord):
    reference = models.CharField(max_length=100)
    receivable = models.ForeignKey("ledger.Account", on_delete=models.PROTECT, related_name="+")
    revenue = models.ForeignKey("ledger.Account", on_delete=models.PROTECT, related_name="+")
    cash = models.ForeignKey("ledger.Account", on_delete=models.PROTECT, related_name="+")
    bank = models.ForeignKey("ledger.Account", on_delete=models.PROTECT, related_name="+")
    deposits = models.ForeignKey("ledger.Account", on_delete=models.PROTECT, related_name="+")
    tax = models.ForeignKey("ledger.Account", on_delete=models.PROTECT, related_name="+")
    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "department"], name="hospital_finance_profile")]


class HospitalCashShift(ScopedRecord):
    reference = models.CharField(max_length=100)
    opening_amount = models.DecimalField(max_digits=18, decimal_places=2)
    counted_amount = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    expected_amount = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    status = models.CharField(max_length=16, default="OPEN")
    closed_at = models.DateTimeField(null=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "department", "created_by"], condition=models.Q(status="OPEN"), name="hospital_open_cash_shift")]


class HospitalPatientInvoice(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    reference = models.CharField(max_length=100)
    issued_on = models.DateField()
    due_on = models.DateField()
    currency = models.CharField(max_length=3, default="INR")
    lines = models.JSONField(default=list)
    subtotal = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    status = models.CharField(max_length=16, default="DRAFT")
    journal = models.OneToOneField("ledger.JournalEntry", null=True, on_delete=models.PROTECT, related_name="hospital_invoice")
    reversal = models.OneToOneField("ledger.JournalEntry", null=True, on_delete=models.PROTECT, related_name="hospital_invoice_reversal")
    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "reference"], name="hospital_patient_invoice_ref")]


class HospitalPatientMoney(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    invoice = models.ForeignKey(HospitalPatientInvoice, null=True, blank=True, on_delete=models.PROTECT)
    source = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT)
    shift = models.ForeignKey(HospitalCashShift, null=True, blank=True, on_delete=models.PROTECT)
    kind = models.CharField(max_length=20, choices=[(x, x.title()) for x in ["DEPOSIT", "RECEIPT", "APPLY_DEPOSIT", "REFUND"]])
    tender = models.CharField(max_length=16, choices=[("CASH", "Cash"), ("BANK", "Confirmed bank evidence"), ("INTERNAL", "Deposit application")])
    reference = models.CharField(max_length=100)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    recorded_on = models.DateField()
    currency = models.CharField(max_length=3, default="INR")
    status = models.CharField(max_length=16, default="PENDING")
    journal = models.OneToOneField("ledger.JournalEntry", null=True, on_delete=models.PROTECT)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "reference"], name="hospital_patient_money_ref"),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="hospital_patient_money_positive")]


class HospitalPatientProblem(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    practitioner = models.ForeignKey("healthcare.HealthcarePractitioner", on_delete=models.PROTECT)
    kind = models.CharField(max_length=16, choices=[("ALLERGY", "Allergy"), ("PROBLEM", "Problem list")])
    reference = models.CharField(max_length=100)
    encrypted_content = models.TextField()
    status = models.CharField(max_length=16, default="ACTIVE")


class HospitalMedicationPlan(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    practitioner = models.ForeignKey("healthcare.HealthcarePractitioner", on_delete=models.PROTECT)
    prescription = models.OneToOneField("healthcare.HealthcarePrescription", on_delete=models.PROTECT)
    reference = models.CharField(max_length=100)
    encrypted_content = models.TextField()
    witness_required = models.BooleanField(default=True)
    status = models.CharField(max_length=16, default="ACTIVE")


class HospitalMedicationAdministration(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    plan = models.ForeignKey(HospitalMedicationPlan, on_delete=models.PROTECT)
    reference = models.CharField(max_length=100)
    scheduled_at = models.DateTimeField()
    recorded_at = models.DateTimeField()
    outcome = models.CharField(max_length=16, choices=[(x, x.title()) for x in ["GIVEN", "OMITTED", "REFUSED"]])
    quantity = models.DecimalField(max_digits=16, decimal_places=3)
    encrypted_content = models.TextField()
    status = models.CharField(max_length=16, default="PENDING")
    witnessed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    class Meta:
        constraints = [models.UniqueConstraint(fields=["plan", "scheduled_at"], condition=~models.Q(status="VOID"), name="hospital_mar_scheduled_dose")]


class HospitalObservation(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    reference = models.CharField(max_length=100)
    recorded_at = models.DateTimeField()
    encrypted_content = models.TextField()
    status = models.CharField(max_length=16, default="RECORDED")


class HospitalBloodDonor(ScopedRecord):
    reference = models.CharField(max_length=100)
    consent_reference = models.CharField(max_length=100)
    encrypted_content = models.TextField()
    status = models.CharField(max_length=16, default="REGISTERED")
    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "reference"], name="hospital_blood_donor_ref")]


class HospitalBloodUnit(ScopedRecord):
    donor = models.ForeignKey(HospitalBloodDonor, on_delete=models.PROTECT)
    lot = models.OneToOneField("inventory.WarehouseLot", on_delete=models.PROTECT)
    reference = models.CharField(max_length=100)
    component = models.CharField(max_length=20, choices=[(x, x.title()) for x in ["WHOLE_BLOOD", "RED_CELLS", "PLASMA", "PLATELETS", "OTHER"]])
    blood_group = models.CharField(max_length=3, choices=[(x, x) for x in ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]])
    collected_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    encrypted_content = models.TextField()
    status = models.CharField(max_length=16, default="QUARANTINE")
    screened_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    released_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "reference"], name="hospital_blood_unit_ref")]


class HospitalBloodIssue(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    practitioner = models.ForeignKey("healthcare.HealthcarePractitioner", on_delete=models.PROTECT)
    unit = models.ForeignKey(HospitalBloodUnit, on_delete=models.PROTECT)
    reference = models.CharField(max_length=100)
    encrypted_content = models.TextField()
    status = models.CharField(max_length=16, default="REQUESTED")
    crossmatched_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    stock_movement = models.OneToOneField("inventory.StockMovement", null=True, on_delete=models.PROTECT)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["unit"], condition=~models.Q(status="CANCELLED"), name="hospital_blood_unit_issue")]


class HospitalSterileTray(ScopedRecord):
    reference = models.CharField(max_length=100)
    encrypted_content = models.TextField()
    status = models.CharField(max_length=16, default="DIRTY")
    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "reference"], name="hospital_sterile_tray_ref")]


class HospitalSterilization(ScopedRecord):
    tray = models.ForeignKey(HospitalSterileTray, on_delete=models.PROTECT)
    equipment = models.ForeignKey("healthcare.MedicalAsset", on_delete=models.PROTECT)
    reference = models.CharField(max_length=100)
    encrypted_content = models.TextField()
    status = models.CharField(max_length=16, default="RECEIVED")
    processed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    released_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    expires_at = models.DateTimeField(null=True)
    surgery = models.ForeignKey("healthcare.HospitalSurgery", null=True, on_delete=models.PROTECT)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["tray"], condition=models.Q(status__in=["RECEIVED", "CLEANED", "PROCESSED", "RELEASED"]), name="hospital_active_sterile_cycle")]


class HospitalSpecialistEpisode(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    practitioner = models.ForeignKey("healthcare.HealthcarePractitioner", on_delete=models.PROTECT)
    specialty = models.CharField(max_length=16, choices=[(x, x.title()) for x in ["MATERNITY", "NEONATAL", "DIALYSIS", "ONCOLOGY", "EMERGENCY"]])
    related_patient = models.ForeignKey("healthcare.HealthcarePatient", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    equipment = models.ForeignKey("healthcare.MedicalAsset", null=True, blank=True, on_delete=models.PROTECT)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    reference = models.CharField(max_length=100)
    encrypted_content = models.TextField()
    status = models.CharField(max_length=16, default="PLANNED")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="hospital_specialist_interval")]


class HospitalSpecialistEvent(ScopedRecord):
    episode = models.ForeignKey(HospitalSpecialistEpisode, on_delete=models.PROTECT, related_name="events")
    kind = models.CharField(max_length=32)
    recorded_at = models.DateTimeField()
    encrypted_content = models.TextField()


class HospitalAmbulanceDispatch(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    vehicle = models.ForeignKey("fleet_vehicles.FleetVehicle", on_delete=models.PROTECT)
    employee = models.ForeignKey("hr.HREmployee", on_delete=models.PROTECT)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    reference = models.CharField(max_length=100)
    encrypted_content = models.TextField()
    status = models.CharField(max_length=16, default="ASSIGNED")


class HospitalMortuaryCase(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    practitioner = models.ForeignKey("healthcare.HealthcarePractitioner", on_delete=models.PROTECT)
    deceased_at = models.DateTimeField()
    reference = models.CharField(max_length=100)
    custody_reference = models.CharField(max_length=100)
    encrypted_content = models.TextField()
    status = models.CharField(max_length=16, default="PENDING")
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    released_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")


class HospitalWasteBatch(ScopedRecord):
    reference = models.CharField(max_length=100)
    category = models.CharField(max_length=80)
    quantity = models.DecimalField(max_digits=16, decimal_places=3)
    unit = models.CharField(max_length=12, choices=[("KG", "kg"), ("L", "litres"), ("CONTAINER", "containers")])
    encrypted_content = models.TextField()
    status = models.CharField(max_length=16, default="SEGREGATED")


class HospitalDietOrder(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    practitioner = models.ForeignKey("healthcare.HealthcarePractitioner", on_delete=models.PROTECT)
    reference = models.CharField(max_length=100)
    service_at = models.DateTimeField()
    encrypted_content = models.TextField()
    status = models.CharField(max_length=16, default="ORDERED")
    stock_movement = models.OneToOneField("inventory.StockMovement", null=True, on_delete=models.PROTECT)


class HospitalPatientIdentityLink(ScopedRecord):
    source_patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT, related_name="hospital_identity_source")
    target_patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT, related_name="hospital_identity_aliases")
    reference = models.CharField(max_length=100)
    encrypted_content = models.TextField()
    status = models.CharField(max_length=16, default="REQUESTED")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["source_patient"], condition=models.Q(status__in=["REQUESTED", "CONFIRMED"]), name="hospital_patient_active_identity_link")]


def clinical_document_path(instance, filename):
    from partners.context import current_schema
    prefix = "" if current_schema() == "public" else f"resellers/{current_schema()}/"
    return f"{prefix}{instance.branch.tenant_id}/{instance.patient_id}/{instance.pk}.{filename.rsplit('.', 1)[-1].lower()}"


class HospitalClinicalDocument(ScopedRecord):
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    reference = models.CharField(max_length=100)
    from documents.storage import PrivateDocumentStorage
    file = models.FileField(storage=PrivateDocumentStorage("clinical"), upload_to=clinical_document_path, max_length=512)
    filename = models.CharField(max_length=255)
    media_type = models.CharField(max_length=100)
    checksum_sha256 = models.CharField(max_length=64)
    size_bytes = models.PositiveBigIntegerField()
    class Meta:
        constraints = [models.UniqueConstraint(fields=["patient", "checksum_sha256"], name="hospital_clinical_document_checksum")]
