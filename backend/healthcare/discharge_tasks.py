from types import SimpleNamespace
from celery import shared_task
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException
from .discharge_models import DischargeTask
from . import discharge_services as s


@shared_task(name="healthcare.discharge_tasks.send_discharge_reminders")
def send_discharge_reminders():
    from tenants.models import Branch
    from notifications.models import Notification
    from accounts.workspace_access import workspace_is_operational
    from admin_console.services import entitlements_for
    delivered, today = 0, timezone.localdate()
    for item_id in DischargeTask.objects.filter(status="OPEN", due_at__lte=timezone.now()).exclude(notified_on=today).values_list("pk", flat=True).iterator():
        with transaction.atomic():
            item = DischargeTask.objects.select_related("plan__patient", "plan__encounter", "plan__branch__tenant", "assignee__user").get(pk=item_id)
            Branch.objects.select_for_update().get(pk=item.branch_id)
            item.refresh_from_db()
            plan, tenant = item.plan, item.plan.branch.tenant
            if item.status != "OPEN" or item.notified_on == today or plan.status in {"CANCELLED", "CLOSED"}:
                continue
            if not workspace_is_operational(tenant) or not tenant.settings.get("healthcare_modules", {}).get("operations") or not entitlements_for(tenant)["features"].get("healthcare", {}).get("enabled"):
                continue
            try:
                s.permission(plan)
                target = s.assigned(SimpleNamespace(user=item.assignee.user), plan, item.assignee_id)
            except APIException:
                continue
            Notification.objects.create(tenant=tenant, recipient=target.user, channel="IN_APP", status="DELIVERED", payload={
                "title": "Discharge follow-up due", "body": "An assigned transition-of-care task needs review.",
                "link": "/healthcare/discharge", "category": "healthcare_work", "dedupe_key": f"discharge:{item.pk}:{today}"})
            item.notified_on = today
            item.save(update_fields=["notified_on"])
            delivered += 1
    return delivered
