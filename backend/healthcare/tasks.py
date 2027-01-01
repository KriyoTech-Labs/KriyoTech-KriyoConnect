import logging
from .cashless_support import send_cashless_followups  # noqa: F401
from .discharge_tasks import send_discharge_reminders  # noqa: F401
from .frontdesk_tasks import send_patient_reminders  # noqa: F401

from celery import shared_task
from django.utils import timezone

from .models import ReportSchedule
from .reporting import run_schedule

logger = logging.getLogger(__name__)


@shared_task(name="healthcare.tasks.send_hospital_work_reminders")
def send_hospital_work_reminders():
    """Generic work-queue reminders; not an emergency paging or clinical alarm system."""
    from datetime import timedelta
    from types import SimpleNamespace
    from django.db import transaction
    from accounts.models import Membership
    from accounts.workspace_access import workspace_is_operational
    from admin_console.services import entitlements_for
    from notifications.models import Notification
    from tenants.models import Branch
    from .hospital_models import HospitalCareTask
    from .hospital_extended_models import HospitalMedicationAdministration
    from .delivery_models import HealthcareRoleGrant
    from .administration_api import clinical_rows
    from .hospital_workflows import restrict_rows
    sources = [("care-tasks", HospitalCareTask.objects.filter(status__in=["OPEN", "IN_PROGRESS"], due_at__lt=timezone.now()).order_by("due_at")[:250]),
               ("medication-administrations", HospitalMedicationAdministration.objects.filter(status="PENDING").order_by("recorded_at")[:250])]
    for resource, rows in sources:
        for record in rows:
            member_ids = (list(Membership.objects.filter(pk=record.assignee_id).values_list("pk", flat=True)) if resource == "care-tasks" else
                list(HealthcareRoleGrant.objects.filter(branch=record.branch, department=record.department, role__in=["NURSE", "PRACTITIONER"]).exclude(
                    membership__user_id=record.created_by_id).values_list("membership_id", flat=True).distinct()[:50]))
            due = getattr(record, "due_at", getattr(record, "recorded_at", record.created_at))
            if due < timezone.now()-timedelta(hours=24):
                member_ids += list(HealthcareRoleGrant.objects.filter(branch=record.branch, department=record.department,
                    role="ADMINISTRATOR").values_list("membership_id", flat=True)[:50])
            for member_id in set(member_ids):
                try:
                    with transaction.atomic():
                        member = Membership.objects.select_for_update().select_related("tenant", "user").get(pk=member_id)
                        Branch.objects.select_for_update().get(pk=record.branch_id)
                        tenant = member.tenant
                        if (not member.is_active or not member.user.is_active or not workspace_is_operational(tenant)
                            or not tenant.settings.get("healthcare_modules", {}).get("operations")
                            or not entitlements_for(tenant)["features"].get("healthcare", {}).get("enabled")):
                            continue
                        context = SimpleNamespace(tenant=tenant, membership=member, user=member.user,
                            query_params={"branch": str(record.branch_id)}, headers={}, META={})
                        roles = {"ADMINISTRATOR", "NURSE", "PRACTITIONER", "PATIENT_SERVICES"}
                        if not restrict_rows(clinical_rows(type(record), context, roles), context, resource).filter(pk=record.pk,
                            status__in=["OPEN", "IN_PROGRESS"] if resource == "care-tasks" else ["PENDING"]).exists():
                            continue
                        key = f"{resource}:{record.pk}:{timezone.localdate().isoformat()}"
                        if Notification.objects.filter(tenant=tenant, recipient=member.user, payload__hospital_work=key).exists():
                            continue
                        Notification.objects.create(tenant=tenant, recipient=member.user, channel="IN_APP", status="DELIVERED",
                            payload={"title": "Hospital work awaiting review", "body": "Review your authorized hospital work queue. This reminder does not replace local clinical escalation procedures.",
                                "link": "/healthcare/hospital", "category": "healthcare_work", "hospital_work": key})
                except Exception:
                    logger.exception("Hospital work reminder failed for record %s", record.pk)


@shared_task(name="healthcare.tasks.evaluate_automations")
def evaluate_automations():
    from .automation import run_rule
    from .models import HealthcareAutomation

    for pk in HealthcareAutomation.objects.using("default").filter(enabled=True).values_list("pk", flat=True).iterator():
        try:
            run_rule(pk)
        except Exception:
            logger.exception("Healthcare automation %s failed", pk)


@shared_task(name="healthcare.tasks.generate_due_reports")
def generate_due_reports():
    now = timezone.now()
    due = list(ReportSchedule.objects.using("default").filter(next_run__lte=now).order_by("next_run").values_list("pk", flat=True)[:100])
    for pk in due:
        try:
            run_schedule(pk, now)
        except Exception:
            logger.exception("Healthcare report schedule %s failed", pk)


@shared_task(name="healthcare.tasks.synchronize_sources")
def synchronize_sources():
    from datetime import timedelta
    from types import SimpleNamespace
    from uuid import uuid5
    from django.db import transaction
    from rest_framework.exceptions import APIException
    from accounts.models import Membership
    from accounts.workspace_access import workspace_is_operational
    from admin_console.services import entitlements_for
    from .delivery_models import HealthcareConnection, HealthcareSyncJob
    from .extension_api import scoped
    from .integration_api import stage, apply_job, pull_records

    now = timezone.now()
    for pk in HealthcareConnection.objects.filter(enabled=True, next_run__lte=now).order_by("next_run").values_list("pk", flat=True)[:50]:
        try:
            with transaction.atomic():
                row = HealthcareConnection.objects.select_related("branch__tenant", "created_by").get(pk=pk)
                owner = Membership.objects.filter(tenant=row.branch.tenant, user=row.created_by).select_for_update().first()
                row = HealthcareConnection.objects.select_for_update().select_related("branch__tenant", "created_by").get(pk=pk)
                if not row.enabled or row.next_run > now:
                    continue
                tenant = row.branch.tenant
                member = Membership.objects.filter(tenant=tenant, user=row.created_by, is_active=True, user__is_active=True,
                                                  role__in=["OWNER", "FINANCE"]).first()
                context = SimpleNamespace(tenant=tenant, membership=member, user=row.created_by,
                    query_params={"branch": str(row.branch_id)}, headers={}, META={})
                permitted = (member and row.branch.active and workspace_is_operational(tenant)
                    and tenant.settings.get("healthcare_modules", {}).get("integrations")
                    and entitlements_for(tenant)["features"].get("healthcare", {}).get("enabled")
                    and scoped(HealthcareConnection, context).filter(pk=pk).exists())
                if not permitted:
                    row.enabled, row.status, row.last_error = False, "ACCESS_REVOKED", "The synchronization owner's current access no longer permits scheduled imports."
                else:
                    key = uuid5(row.pk, row.next_run.isoformat())
                    try:
                        job = stage(row, row.created_by, key, pull_records(row))
                        apply_job(job.pk)
                        row.consecutive_failures, row.last_error, row.status, row.last_run = 0, "", "STAGED_AND_APPLIED", now
                        job.refresh_from_db()
                        if job.status != "APPLIED":
                            row.status = "SOURCE_REVIEW_REQUIRED"
                    except APIException:
                        row.consecutive_failures += 1
                        row.last_error = "Source retrieval or validation failed. Check approved destination, credentials and field mappings. Provider response bodies are not retained."
                        row.status = "DEAD_LETTER" if row.consecutive_failures >= 5 else "RETRY"
                        if row.consecutive_failures >= 5:
                            row.enabled = False
                            HealthcareSyncJob.objects.get_or_create(connection=row, idempotency_key=key, defaults={
                                "branch": row.branch, "department": row.department, "created_by": row.created_by,
                                "checksum": "", "records": [], "status": "DEAD_LETTER", "error": row.last_error})
                row.next_run = now + timedelta(minutes=min(10080, max(row.interval_minutes, 2**row.consecutive_failures)))
                row.save(update_fields=["enabled", "status", "consecutive_failures", "last_error", "last_run", "next_run"])
        except Exception:
            logger.exception("Healthcare synchronization %s failed", pk)
    for pk in HealthcareSyncJob.objects.filter(status="RETRY", next_attempt__lte=now).values_list("pk", flat=True)[:50]:
        try:
            apply_job(pk)
        except APIException:
            logger.warning("Healthcare retry %s blocked by current access", pk)


@shared_task(name="healthcare.tasks.send_administrative_reminders")
def send_administrative_reminders():
    from datetime import timedelta
    from django.db import transaction
    from django.db.models import Q, F
    from accounts.models import Membership, BranchMembership
    from accounts.workspace_access import workspace_is_operational
    from admin_console.services import entitlements_for
    from notifications.models import Notification
    from .delivery_models import HealthcareAppointment, HealthcarePractitioner, HealthcareRoleGrant
    from .administration_api import consent
    from rest_framework.exceptions import ValidationError
    now = timezone.now()

    def recipient(tenant, branch, user):
        if not user or not user.is_active or not branch.active or not workspace_is_operational(tenant):
            return None
        if not tenant.settings.get("healthcare_modules", {}).get("operations") or not entitlements_for(tenant)["features"].get("healthcare", {}).get("enabled"):
            return None
        member = Membership.objects.filter(tenant=tenant, user=user, is_active=True).first()
        if not member or (member.branch_scope_enabled and not BranchMembership.objects.filter(membership=member, branch=branch, is_active=True).exists()):
            return None
        return member

    for pk in HealthcareAppointment.objects.filter(patient__portal_user__isnull=False, patient__active=True, patient__portal_user__is_active=True, branch__active=True).filter(
        Q(status="BOOKED", reminder_sent_at__isnull=True, starts_at__gt=now, starts_at__lte=now+timedelta(hours=24)) |
        Q(status="COMPLETED", follow_up_sent_at__isnull=True, follow_up_on__lte=timezone.localdate())
    ).values_list("pk", flat=True)[:500]:
        try:
            with transaction.atomic():
                from tenants.models import Branch
                from .delivery_models import HealthcarePatient
                row = HealthcareAppointment.objects.get(pk=pk)
                Branch.objects.select_for_update().get(pk=row.branch_id)
                HealthcarePatient.objects.select_for_update().get(pk=row.patient_id)
                row = HealthcareAppointment.objects.select_for_update(of=("self",)).select_related("branch__tenant", "patient__portal_user").get(pk=pk)
                if (row.status == "BOOKED" and not row.starts_at) or row.status not in {"BOOKED", "COMPLETED"}:
                    continue
                if row.status == "BOOKED" and not now < row.starts_at <= now+timedelta(hours=24):
                    continue
                if row.status == "COMPLETED" and (not row.follow_up_on or row.follow_up_on > timezone.localdate()):
                    continue
                member = recipient(row.branch.tenant, row.branch, row.patient.portal_user)
                if not member:
                    continue
                try:
                    consent(row.patient, "COMMUNICATION")
                except ValidationError:
                    continue
                field = "reminder_sent_at" if row.status == "BOOKED" else "follow_up_sent_at"
                if getattr(row, field):
                    continue
                Notification.objects.create(tenant=row.branch.tenant, recipient=member.user, channel="IN_APP", status="DELIVERED",
                    payload={"title": "Healthcare appointment reminder", "body": "Review your appointment or practitioner-recorded follow-up in patient self-service.",
                             "link": "/healthcare/portal", "category": "healthcare_appointment"})
                setattr(row, field, now)
                row.save(update_fields=[field])
        except Exception:
            logger.exception("Healthcare appointment reminder %s failed", pk)
    for pk in HealthcarePractitioner.objects.filter(active=True, employee__status="ACTIVE", employee__user__is_active=True,
        license_expires__lte=timezone.localdate()+timedelta(days=30)).filter(Q(credential_reminder_for__isnull=True) |
        ~Q(credential_reminder_for=F("license_expires"))).values_list("pk", flat=True)[:500]:
        try:
            with transaction.atomic():
                row = HealthcarePractitioner.objects.select_for_update().select_related("branch__tenant", "employee__user").get(pk=pk)
                member = recipient(row.branch.tenant, row.branch, row.employee.user)
                if not member or row.credential_reminder_for == row.license_expires:
                    continue
                if not HealthcareRoleGrant.objects.filter(membership=member, branch=row.branch, department=row.department).exists():
                    continue
                Notification.objects.create(tenant=row.branch.tenant, recipient=member.user, channel="IN_APP", status="DELIVERED",
                    payload={"title": "Professional credential review", "body": "Review your professional credential renewal with your authorized administrator.",
                             "link": "/healthcare/administration", "category": "healthcare_credential"})
                row.credential_reminder_for = row.license_expires
                row.save(update_fields=["credential_reminder_for"])
        except Exception:
            logger.exception("Healthcare credential reminder %s failed", pk)

