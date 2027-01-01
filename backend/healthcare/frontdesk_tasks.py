"""Opt-in generic patient reminders using the configured Django email transport."""
from datetime import timedelta
from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException
from .administration_api import consent
from .frontdesk_api import enabled
from .frontdesk_models import PatientAccount, PatientReminderDelivery
from .delivery_models import HealthcareAppointment
from .hospital_extended_workflows import patient_group


@shared_task(name="healthcare.frontdesk_tasks.send_patient_reminders")
def send_patient_reminders():
    delivered = 0
    # Bounded work per run; delivery rows deduplicate schedule/version changes.
    for account_id in PatientAccount.objects.filter(active=True, reminders=True, user__is_active=True).values_list("pk", flat=True).iterator():
        with transaction.atomic():
            from tenants.models import Branch
            branch_id = PatientAccount.objects.filter(pk=account_id).values_list("patient__branch_id", flat=True).first()
            Branch.objects.select_for_update().get(pk=branch_id)
            account = PatientAccount.objects.select_for_update().select_related("patient__branch__tenant").get(pk=account_id)
            if not account.active or not account.reminders:
                continue
            try:
                enabled(account.patient, "POST")
                consent(account.patient, "COMMUNICATION")
                consent(account.patient, "ADMINISTRATION")
            except APIException:
                continue
            appointments = HealthcareAppointment.objects.filter(patient_id__in=patient_group(account.patient), status="BOOKED",
                starts_at__gt=timezone.now(), starts_at__lte=timezone.now()+timedelta(hours=24)).order_by("starts_at")[:100]
            for appointment in appointments:
                row, _ = PatientReminderDelivery.objects.get_or_create(account=account, appointment=appointment,
                    occurrence=appointment.starts_at.isoformat())
                if row.delivered_at:
                    continue
                mail = EmailMessage("Patient front desk reminder", "You have an upcoming appointment. Sign in to your patient front desk for details.\n"+
                    settings.FRONTEND_BASE_URL.rstrip("/")+"/portal/healthcare?branch="+str(account.patient.branch_id), settings.DEFAULT_FROM_EMAIL, [account.email],
                    headers={"Message-ID": "<patient-reminder-"+row.pk.hex+"@kriyoconnect.invalid>"})
                try:
                    if mail.send(fail_silently=False) != 1:
                        continue
                except Exception:
                    continue
                row.delivered_at = timezone.now()
                row.save(update_fields=["delivered_at"])
                delivered += 1
    return delivered
