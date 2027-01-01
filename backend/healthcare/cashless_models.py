import uuid
from django.db import models
from documents.storage import PrivateDocumentStorage
from .delivery_models import ScopedRecord


class CashlessCase(ScopedRecord):
    service_date = models.DateField()
    patient = models.ForeignKey("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    encounter = models.ForeignKey("healthcare.HealthcareEncounter", on_delete=models.PROTECT)
    policy = models.ForeignKey("healthcare.InsurancePolicy", on_delete=models.PROTECT)
    reference = models.CharField(max_length=100)
    currency = models.CharField(max_length=3, default="INR")
    status = models.CharField(max_length=20, default="OPEN")
    coverage_status = models.CharField(max_length=16, default="UNVERIFIED")
    coverage_limit = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    coverage_expires_on = models.DateField(null=True)
    coverage_reference = models.CharField(max_length=100, blank=True)
    policy_fingerprint = models.CharField(max_length=64, blank=True)
    encrypted_coverage = models.TextField(blank=True)
    verified_by = models.ForeignKey("accounts.User", null=True, on_delete=models.PROTECT, related_name="+")
    invoice = models.OneToOneField("healthcare.HospitalPatientInvoice", null=True, on_delete=models.PROTECT, related_name="cashless_case")
    claim = models.OneToOneField("healthcare.InsuranceClaim", null=True, on_delete=models.PROTECT, related_name="cashless_case")
    final_request = models.OneToOneField("healthcare.CashlessRequest", null=True, on_delete=models.PROTECT, related_name="+")
    insurer_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    invoice_total = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    acknowledged_by = models.ForeignKey("accounts.User", null=True, on_delete=models.PROTECT, related_name="+")
    class Meta:
        constraints = [models.UniqueConstraint(fields=["branch", "reference"], name="cashless_case_reference"),
            models.UniqueConstraint(fields=["encounter", "policy"], condition=~models.Q(status="CANCELLED"), name="cashless_active_encounter_policy")]


class CashlessRequest(ScopedRecord):
    case = models.ForeignKey(CashlessCase, on_delete=models.PROTECT, related_name="requests")
    kind = models.CharField(max_length=16, choices=[(v, v) for v in ["INITIAL", "ENHANCEMENT", "FINAL"]])
    status = models.CharField(max_length=16, default="DRAFT")
    requested_amount = models.DecimalField(max_digits=16, decimal_places=2)
    approved_amount = models.DecimalField(max_digits=16, decimal_places=2, null=True)
    reference = models.CharField(max_length=100)
    response_reference = models.CharField(max_length=100, blank=True)
    due_on = models.DateField()
    assignee = models.ForeignKey("accounts.Membership", on_delete=models.PROTECT)
    invoice = models.ForeignKey("healthcare.HospitalPatientInvoice", null=True, on_delete=models.PROTECT)
    decision_by = models.ForeignKey("accounts.User", null=True, on_delete=models.PROTECT, related_name="+")
    submitted_by = models.ForeignKey("accounts.User", null=True, on_delete=models.PROTECT, related_name="+")
    submitted_documents = models.JSONField(default=list)
    notified_on = models.DateField(null=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["case"], condition=models.Q(status__in=["DRAFT", "SUBMITTED", "QUERY"]), name="cashless_one_pending_request"),
            models.UniqueConstraint(fields=["case", "reference"], name="cashless_request_reference"),
            models.CheckConstraint(condition=models.Q(requested_amount__gt=0), name="cashless_positive_request")]


def cashless_path(instance, filename):
    from partners.context import current_schema
    prefix = "" if current_schema() == "public" else f"resellers/{current_schema()}/"
    return f"{prefix}{instance.branch.tenant_id}/cashless/{instance.case_id}/{instance.pk}.{filename.rsplit('.', 1)[-1].lower()}"


class CashlessDocument(ScopedRecord):
    case = models.ForeignKey(CashlessCase, on_delete=models.PROTECT, related_name="documents")
    file = models.FileField(storage=PrivateDocumentStorage("claims"), upload_to=cashless_path, max_length=512)
    filename = models.CharField(max_length=255)
    media_type = models.CharField(max_length=100)
    checksum_sha256 = models.CharField(max_length=64)
    size_bytes = models.PositiveBigIntegerField()
    reference = models.CharField(max_length=100)
    kind = models.CharField(max_length=20)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["case", "checksum_sha256"], name="cashless_document_digest")]


class CashlessQuery(ScopedRecord):
    request = models.ForeignKey(CashlessRequest, on_delete=models.PROTECT, related_name="queries")
    reference = models.CharField(max_length=100)
    encrypted_content = models.TextField()
    answered_at = models.DateTimeField(null=True)
    answered_by = models.ForeignKey("accounts.User", null=True, on_delete=models.PROTECT, related_name="+")
    encrypted_answer = models.TextField(blank=True)


class CashlessFollowup(ScopedRecord):
    case = models.ForeignKey(CashlessCase, on_delete=models.PROTECT, related_name="followups")
    request = models.ForeignKey(CashlessRequest, null=True, on_delete=models.PROTECT)
    kind = models.CharField(max_length=16)
    reason = models.CharField(max_length=24)
    reference = models.CharField(max_length=100)
    encrypted_content = models.TextField()
    status = models.CharField(max_length=16, default="OPEN")
    due_on = models.DateField()
    assignee = models.ForeignKey("accounts.Membership", on_delete=models.PROTECT)
    submitted_by = models.ForeignKey("accounts.User", null=True, on_delete=models.PROTECT, related_name="+")
    notified_on = models.DateField(null=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["case", "reference"], name="cashless_followup_reference")]


class CashlessEvent(ScopedRecord):
    case = models.ForeignKey(CashlessCase, on_delete=models.PROTECT, related_name="events")
    action = models.CharField(max_length=32)
    reference = models.CharField(max_length=100)
    encrypted_content = models.TextField()
    snapshot = models.JSONField(default=dict)
