import logging

from celery import shared_task
from django.utils import timezone

from .models import ReportSchedule
from .reporting import run_schedule

logger = logging.getLogger(__name__)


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

