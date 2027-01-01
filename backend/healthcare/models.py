import uuid

from django.conf import settings
from django.db import models


class ServiceEvent(models.Model):
    class Kind(models.TextChoices):
        CONSULTATION = "CONSULTATION"
        TREATMENT = "TREATMENT"
        PROCEDURE = "PROCEDURE"
        LAB = "LAB"
        PHARMACY = "PHARMACY"
        CONSUMABLE = "CONSUMABLE"
        ROOM = "ROOM"
        EQUIPMENT = "EQUIPMENT"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("tenants.Branch", on_delete=models.PROTECT)
    source = models.SlugField(max_length=64)
    source_id = models.CharField(max_length=100)
    department = models.SlugField(max_length=64)
    service_date = models.DateField()
    kind = models.CharField(max_length=16, choices=Kind.choices)
    invoice_reference = models.CharField(max_length=100, blank=True)
    expected = models.DecimalField(max_digits=16, decimal_places=2)
    billed = models.DecimalField(max_digits=16, decimal_places=2)
    collected = models.DecimalField(max_digits=16, decimal_places=2)
    discount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    discount_authorized = models.BooleanField(default=False)
    evidence = models.JSONField(default=dict, blank=True)
    charge_group = models.SlugField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["branch", "source", "source_id"], name="health_unique_service_source"),
            models.CheckConstraint(
                condition=models.Q(expected__gte=0, billed__gte=0, collected__gte=0, discount__gte=0),
                name="health_service_amounts_nonnegative",
            ),
        ]
        indexes = [
            models.Index(fields=["branch", "service_date", "department"]),
            models.Index(fields=["branch", "source", "department", "charge_group"]),
        ]


class RevenueRule(models.Model):
    class Code(models.TextChoices):
        UNBILLED = "UNBILLED", "Unbilled service"
        UNAUTHORIZED_DISCOUNT = "UNAUTHORIZED_DISCOUNT", "Unauthorized discount"
        UNDERBILLED = "UNDERBILLED", "Underbilling"
        OVERBILLED = "OVERBILLED", "Overbilling"
        PAYMENT_MISMATCH = "PAYMENT_MISMATCH", "Collection exceeds billed amount"
        TARIFF_VARIANCE = "TARIFF_VARIANCE", "Contracted tariff variance"
        DUPLICATE_CHARGE = "DUPLICATE_CHARGE", "Duplicate posted charge"
        CLAIM_UNDERPAYMENT = "CLAIM_UNDERPAYMENT", "Final insurer underpayment"
        REFUND_VARIANCE = "REFUND_VARIANCE", "Refund exceeds authorized amount"
        RECEIPT_VARIANCE = "RECEIPT_VARIANCE", "Receipt reconciliation variance"

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.CASCADE)
    code = models.CharField(max_length=24, choices=Code.choices)
    kind = models.CharField(max_length=16, choices=ServiceEvent.Kind.choices, blank=True)
    source = models.SlugField(max_length=64, blank=True)
    effective_date = models.DateField()
    tolerance = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    severity = models.CharField(max_length=8, choices=[("HIGH", "High"), ("MEDIUM", "Medium"), ("LOW", "Low")])
    enabled = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "code", "kind", "source", "effective_date"], name="health_rule_revision_unique",
            ),
            models.CheckConstraint(condition=models.Q(tolerance__gte=0), name="health_rule_tolerance_nonneg"),
        ]


class RevenueException(models.Model):
    class Status(models.TextChoices):
        DETECTED = "DETECTED"
        UNDER_REVIEW = "UNDER_REVIEW"
        CONFIRMED = "CONFIRMED"
        FALSE_POSITIVE = "FALSE_POSITIVE"
        CORRECTION_APPROVED = "CORRECTION_APPROVED"
        RECOVERY_PENDING = "RECOVERY_PENDING"
        RECOVERED = "RECOVERED"
        CLOSED = "CLOSED"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(ServiceEvent, on_delete=models.PROTECT)
    rule = models.ForeignKey(RevenueRule, null=True, on_delete=models.PROTECT)
    code = models.CharField(max_length=24, choices=RevenueRule.Code.choices)
    severity = models.CharField(max_length=8)
    expected = models.DecimalField(max_digits=16, decimal_places=2)
    actual = models.DecimalField(max_digits=16, decimal_places=2)
    difference = models.DecimalField(max_digits=16, decimal_places=2)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DETECTED)
    version = models.PositiveIntegerField(default=1)
    recovered_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event", "code"], name="health_unique_exception_code")]


class RevenueDecision(models.Model):
    exception = models.ForeignKey(RevenueException, on_delete=models.PROTECT, related_name="decisions")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    previous = models.CharField(max_length=20, choices=RevenueException.Status.choices)
    status = models.CharField(max_length=20, choices=RevenueException.Status.choices)
    evidence_reference = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)


class HealthcareInvoice(models.Model):
    invoice = models.OneToOneField("invoices.Invoice", on_delete=models.PROTECT, related_name="healthcare_tag")
    department = models.SlugField(max_length=64)
    contract = models.ForeignKey("contracts.Contract", null=True, blank=True, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class DepartmentScope(models.Model):
    """An absent scope preserves ERP access. An existing empty scope grants no departments."""

    membership = models.OneToOneField("accounts.Membership", on_delete=models.CASCADE)


class DepartmentGrant(models.Model):
    scope = models.ForeignKey(DepartmentScope, on_delete=models.CASCADE, related_name="grants")
    branch = models.ForeignKey("tenants.Branch", on_delete=models.CASCADE)
    department = models.SlugField(max_length=64)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["scope", "branch", "department"], name="health_department_grant_unique"),
        ]


class ReportSchedule(models.Model):
    membership = models.ForeignKey("accounts.Membership", on_delete=models.CASCADE)
    report = models.CharField(max_length=16)
    interval_days = models.PositiveSmallIntegerField()
    next_run = models.DateTimeField(db_index=True)
    last_run = models.DateTimeField(null=True)
    snapshot = models.JSONField(default=dict, blank=True)


class MedicalAsset(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        OUT_OF_SERVICE = "OUT_OF_SERVICE", "Out of service"
        RETIRED = "RETIRED", "Retired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey("tenants.Branch", on_delete=models.PROTECT)
    department = models.SlugField(max_length=64)
    name = models.CharField(max_length=160)
    category = models.CharField(max_length=64)
    manufacturer = models.CharField(max_length=120, blank=True)
    model = models.CharField(max_length=120, blank=True)
    serial_number = models.CharField(max_length=100)
    asset_tag = models.CharField(max_length=100)
    location = models.CharField(max_length=160, blank=True)
    purchase_date = models.DateField(null=True, blank=True)
    purchase_value = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    warranty_end = models.DateField(null=True, blank=True)
    amc_end = models.DateField(null=True, blank=True)
    amc_contract = models.ForeignKey("contracts.Contract", null=True, blank=True, on_delete=models.PROTECT,
                                     related_name="medical_assets")
    amc_version = models.PositiveIntegerField(default=1)
    next_maintenance = models.DateField(null=True, blank=True)
    next_calibration = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    telemetry_enabled = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["branch", "serial_number"], name="health_asset_serial_unique"),
            models.UniqueConstraint(fields=["branch", "asset_tag"], name="health_asset_tag_unique"),
            models.CheckConstraint(condition=models.Q(purchase_value__gte=0), name="health_asset_value_nonnegative"),
        ]
        indexes = [
            models.Index(fields=["branch", "department", "status"], name="health_asset_scope_idx"),
            models.Index(fields=["next_maintenance"], name="health_asset_next_maint_idx"),
            models.Index(fields=["next_calibration"], name="health_asset_next_cal_idx"),
        ]


class AssetWorkOrder(models.Model):
    class Kind(models.TextChoices):
        PREVENTIVE = "PREVENTIVE", "Preventive maintenance"
        CORRECTIVE = "CORRECTIVE", "Breakdown repair"
        CALIBRATION = "CALIBRATION", "Calibration"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "In progress"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    asset = models.ForeignKey(MedicalAsset, on_delete=models.PROTECT, related_name="work_orders")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    scheduled_date = models.DateField()
    completed_date = models.DateField(null=True, blank=True)
    vendor_name = models.CharField(max_length=160, blank=True)
    reference = models.CharField(max_length=100, blank=True)
    expenditure = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    version = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    supplier_invoice = models.ForeignKey("invoices.Invoice", null=True, blank=True, on_delete=models.PROTECT,
                                        related_name="healthcare_maintenance_orders")

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(expenditure__gte=0), name="health_asset_expenditure_nonnegative"),
        ]
        indexes = [models.Index(fields=["scheduled_date", "status"], name="health_asset_work_idx")]


class HealthcareAutomation(models.Model):
    branch = models.ForeignKey("tenants.Branch", on_delete=models.PROTECT)
    department = models.SlugField(max_length=64)
    name = models.CharField(max_length=100)
    trigger = models.CharField(max_length=24, choices=[
        ("REVENUE_EXCEPTION", "Revenue exception detected"),
        ("MAINTENANCE_DUE", "Asset maintenance due"),
        ("CALIBRATION_DUE", "Asset calibration due"),
        ("CONTRACT_EXPIRING", "Contract expiring"),
        ("INVOICE_UNMATCHED", "Invoice unmatched"), ("CLAIM_REJECTED", "Claim rejected"),
        ("CLAIM_OVERDUE", "Claim overdue"), ("SETTLEMENT_RECEIVED", "Settlement received"),
        ("STOCK_LOW", "Stock low"), ("BATCH_EXPIRING", "Batch expiring"),
        ("CREDENTIAL_EXPIRING", "Credential expiring"), ("APPOINTMENT_CREATED", "Appointment created"),
        ("SYNC_FAILED", "Synchronization failed"), ("ASSET_BREAKDOWN", "Open asset downtime"),
        ("WORK_ORDER_OVERDUE", "Work order overdue"),
        ("PRICE_MISMATCH", "Procurement price mismatch"),
    ])
    assignee = models.ForeignKey("accounts.Membership", on_delete=models.PROTECT)
    lookahead_days = models.PositiveSmallIntegerField(default=0)
    due_days = models.PositiveSmallIntegerField(default=3)
    enabled = models.BooleanField(default=True)
    last_run = models.DateTimeField(null=True)
    notify = models.BooleanField(default=False)
    escalate_after_days = models.PositiveSmallIntegerField(default=7)
    escalate_to = models.ForeignKey("accounts.Membership", null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="healthcare_escalation_rules")
    minimum_difference = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    report = models.CharField(max_length=16, blank=True)


class HealthcareReviewTask(models.Model):
    rule = models.ForeignKey(HealthcareAutomation, on_delete=models.PROTECT)
    occurrence = models.CharField(max_length=100)
    source_id = models.CharField(max_length=64)
    assignee = models.ForeignKey("accounts.Membership", on_delete=models.PROTECT)
    due_on = models.DateField()
    status = models.CharField(max_length=12, choices=[("OPEN", "Open"), ("COMPLETED", "Completed")], default="OPEN")
    reference = models.CharField(max_length=100, blank=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["rule", "occurrence"], name="health_review_task_occurrence")]
    notified_at = models.DateTimeField(null=True)
    escalated_at = models.DateTimeField(null=True)


from .frontdesk_models import PatientAccount, PatientAccessToken, PatientCheckInPass, PatientMessage, PatientPaymentAttempt, PatientReminderDelivery  # noqa: E402, F401
from .flow_models import PatientFlowQueue, PatientFlowCounter, PatientFlowTicket, PatientFlowEvent  # noqa: E402, F401
from .cashless_models import CashlessCase, CashlessRequest, CashlessDocument, CashlessQuery, CashlessFollowup, CashlessEvent  # noqa: E402, F401
from .discharge_models import DischargePlan, DischargeTask, DischargeCheckin, DischargeEvent  # noqa: E402, F401
from .claim_models import ClaimActivity, ClaimSettlement, InsuranceClaim, InsurancePolicy, InsuranceProvider  # noqa: E402, F401
from .hospital_models import (HospitalChartEntry, HospitalRadiologyRoom, HospitalRadiologyOrder, HospitalTheatre,
    HospitalSurgery, HospitalCareTask, HospitalReferral, HospitalBedTurnover)  # noqa: E402, F401
from .hospital_extended_models import (HospitalFinanceProfile, HospitalCashShift, HospitalPatientInvoice,
    HospitalPatientMoney, HospitalPatientProblem, HospitalMedicationPlan, HospitalMedicationAdministration,
    HospitalObservation, HospitalBloodDonor, HospitalBloodUnit, HospitalBloodIssue, HospitalSterileTray,
    HospitalSterilization, HospitalSpecialistEpisode, HospitalSpecialistEvent, HospitalAmbulanceDispatch,
    HospitalMortuaryCase, HospitalWasteBatch, HospitalDietOrder, HospitalPatientIdentityLink, HospitalClinicalDocument)  # noqa: E402, F401
from .delivery_models import (AssetActivity, AssetPartUsage, HealthcareBudget, ClaimDocument, HealthcareRoleGrant,
    HealthcarePatient, PatientConsent, HealthcarePractitioner, PractitionerAvailability, HealthcareAppointment,
    HealthcareBed, HealthcareEncounter, HealthcareLabTest, HealthcareLabOrder, HealthcarePrescription, HealthcareDuty,
    HealthcareConnection, HealthcareSyncJob, HealthcareTelemetry, PatientPrivacyRequest, PatientBillingEvidence)

