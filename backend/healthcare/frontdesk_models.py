"""Patient-only credentials and workflow evidence; no ERP membership grants."""
import uuid
from django.conf import settings
from django.db import models


class PatientAccount(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    patient = models.OneToOneField("healthcare.HealthcarePatient", on_delete=models.PROTECT)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    email = models.EmailField()
    password = models.CharField(max_length=128, blank=True)
    active = models.BooleanField(default=False)
    reminders = models.BooleanField(default=False)
    verified_at = models.DateTimeField(null=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="verified_patient_accounts")
    verification_reference = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)


class PatientAccessToken(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(PatientAccount, on_delete=models.CASCADE)
    digest = models.CharField(max_length=64, unique=True)
    kind = models.CharField(max_length=10, choices=[("INVITE", "Invite"), ("SESSION", "Session")])
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True)


class PatientCheckInPass(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    appointment = models.ForeignKey("healthcare.HealthcareAppointment", on_delete=models.PROTECT)
    digest = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    version = models.PositiveIntegerField()
    used_at = models.DateTimeField(null=True)


class PatientMessage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(PatientAccount, on_delete=models.PROTECT)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    from_staff = models.BooleanField(default=False)
    encrypted_content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class PatientPaymentAttempt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(PatientAccount, on_delete=models.PROTECT)
    invoice = models.ForeignKey("healthcare.HospitalPatientInvoice", on_delete=models.PROTECT)
    key = models.UUIDField()
    amount_minor = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3)
    order_id = models.CharField(max_length=100, unique=True, null=True)
    payment_id = models.CharField(max_length=100, unique=True, null=True)
    receipt = models.OneToOneField("healthcare.HospitalPatientMoney", on_delete=models.PROTECT, null=True)
    status = models.CharField(max_length=24, default="CREATING")
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["account", "key"], name="patient_payment_retry_key")]


class PatientReminderDelivery(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(PatientAccount, on_delete=models.CASCADE)
    appointment = models.ForeignKey("healthcare.HealthcareAppointment", on_delete=models.CASCADE)
    occurrence = models.CharField(max_length=100)
    delivered_at = models.DateTimeField(null=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["account", "appointment", "occurrence"], name="patient_reminder_occurrence")]
