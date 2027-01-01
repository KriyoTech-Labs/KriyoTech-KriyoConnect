from datetime import timedelta
from types import SimpleNamespace

from django.db.models import F, Sum
from django.utils import timezone

from notifications.models import Notification


def additional_sources(rule):
    today = timezone.localdate()
    end = today + timedelta(days=rule.lookahead_days)
    branch, department = rule.branch, rule.department
    if rule.trigger == "PRICE_MISMATCH":
        from rule_reconciliation.models import RuleResult
        from .models import HealthcareInvoice
        invoices = HealthcareInvoice.objects.filter(invoice__branch=branch, department=department).values("invoice_id")
        from django.db.models import OuterRef, Subquery
        from rule_reconciliation.models import RuleRun
        latest = RuleRun.objects.filter(reconciliation_id=OuterRef("run__reconciliation_id")).order_by("-run_number").values("pk")[:1]
        rows = RuleResult.objects.filter(tenant=branch.tenant, rule_code="PO_MATCH", status="FAIL",
            run__reconciliation__invoice_id__in=invoices, run__reconciliation__branch=branch,
            run_id=Subquery(latest))
        return [(row.pk, row.created_at.date()) for row in rows if "RATE_VARIANCE" in row.evidence.get("exceptions", [])]
    if rule.trigger in {"CLAIM_REJECTED", "CLAIM_OVERDUE", "SETTLEMENT_RECEIVED"}:
        from admin_console.services import entitlements_for
        if not entitlements_for(branch.tenant)["features"].get("healthcare_claims", {}).get("enabled"):
            return []
        from .claim_models import InsuranceClaim, ClaimSettlement
        claims = InsuranceClaim.objects.filter(policy__branch=branch, policy__department=department)
        if rule.trigger == "CLAIM_REJECTED":
            return list(claims.filter(status="REJECTED").values_list("pk", "created_at__date"))
        if rule.trigger == "CLAIM_OVERDUE":
            from .claim_views import with_receipts
            return list(with_receipts(claims.filter(status="SUBMITTED", first_submitted_on__lte=today-timedelta(days=rule.lookahead_days))).filter(
                received__lt=F("billed_amount")-F("contractual_deduction")).values_list("pk", "first_submitted_on"))
        return list(ClaimSettlement.objects.filter(claim__in=claims, confirmed_at__isnull=False, journal__status="POSTED").values_list("pk", "received_on"))
    if rule.trigger == "INVOICE_UNMATCHED":
        from .models import HealthcareInvoice
        from rule_reconciliation.models import RuleReconciliation
        rows = HealthcareInvoice.objects.filter(invoice__branch=branch, department=department)
        matched = RuleReconciliation.objects.filter(tenant=branch.tenant, branch=branch, status="MATCHED").values("invoice_id")
        return list(rows.exclude(invoice_id__in=matched).values_list("invoice_id", "invoice__invoice_date"))
    if rule.trigger in {"STOCK_LOW", "BATCH_EXPIRING"}:
        from inventory.models import WarehouseLot, StockBalance
        if rule.trigger == "BATCH_EXPIRING":
            return list(WarehouseLot.objects.filter(balance__branch=branch, balance__tenant=branch.tenant, balance__client__isnull=True,
                expiry__lte=end, quantity__gt=0).values_list("pk", "expiry"))
        from .inventory import stock_snapshot
        context = SimpleNamespace(tenant=branch.tenant, membership=rule.assignee, user=rule.assignee.user,
                                  query_params={"branch": str(branch.pk)}, headers={}, META={})
        return [(row["id"], today) for row in stock_snapshot(context, 30, limit=None)["low_stock"]]
    if rule.trigger in {"CREDENTIAL_EXPIRING", "APPOINTMENT_CREATED"}:
        from .delivery_models import HealthcarePractitioner, HealthcareAppointment
        if not branch.tenant.settings.get("healthcare_modules", {}).get("operations"):
            return []
        if rule.trigger == "CREDENTIAL_EXPIRING":
            return list(HealthcarePractitioner.objects.filter(branch=branch, department=department, active=True, license_expires__lte=end).values_list("pk", "license_expires"))
        return list(HealthcareAppointment.objects.filter(branch=branch, department=department, status__in=["BOOKED", "WAITLIST"]).values_list("pk", "created_at__date"))
    if rule.trigger == "SYNC_FAILED":
        from .delivery_models import HealthcareSyncJob
        return list(HealthcareSyncJob.objects.filter(branch=branch, department=department, status__in=["RETRY", "DEAD_LETTER"]).values_list("pk", "created_at__date"))
    if rule.trigger == "ASSET_BREAKDOWN":
        from .delivery_models import AssetActivity
        return list(AssetActivity.objects.filter(branch=branch, department=department, kind="DOWNTIME", ended_at__isnull=True).values_list("pk", "started_at__date"))
    if rule.trigger == "WORK_ORDER_OVERDUE":
        from .models import AssetWorkOrder
        return list(AssetWorkOrder.objects.filter(asset__branch=branch, asset__department=department, scheduled_date__lt=today,
            status__in=["OPEN", "IN_PROGRESS"]).values_list("pk", "scheduled_date"))
    return None


def notify_task(task, member):
    Notification.objects.create(tenant=member.tenant, recipient=member.user, channel="IN_APP", status="DELIVERED",
        payload={"title": "Healthcare review requires attention", "body": "Open the Healthcare Automation Center to review tasks within your current access.",
                 "category": "healthcare_review", "link": "/healthcare/automation"})


def escalate_tasks(rule):
    if not rule.escalate_to_id:
        return
    from .automation import assignee_access
    from .models import HealthcareAutomation, HealthcareReviewTask
    probe = HealthcareAutomation(branch=rule.branch, department=rule.department, trigger=rule.trigger, assignee=rule.escalate_to)
    if not assignee_access(probe):
        return
    for task in HealthcareReviewTask.objects.select_for_update().filter(rule=rule, status="OPEN", escalated_at__isnull=True,
        due_on__lte=timezone.localdate()-timedelta(days=rule.escalate_after_days)):
        notify_task(task, rule.escalate_to)
        task.assignee, task.escalated_at, task.version = rule.escalate_to, timezone.now(), task.version+1
        task.save(update_fields=["assignee", "escalated_at", "version"])
        from audit.models import AuditLog
        AuditLog.objects.create(tenant=rule.branch.tenant, branch=rule.branch, action="healthcare.automation.escalated",
            object_type="healthcare_automation", object_id=str(rule.pk), metadata={"task": str(task.pk), "version": task.version})


def generate_rule_report(rule):
    from admin_console.services import entitlements_for
    from .models import ReportSchedule
    from .reporting import can_report, run_schedule, schedule_context
    context = schedule_context(rule.assignee)
    if not can_report(context, entitlements_for(rule.branch.tenant, include_products=True), rule.report):
        return
    if not ReportSchedule.objects.filter(membership=rule.assignee, report=rule.report, interval_days=1).exists() and ReportSchedule.objects.filter(membership=rule.assignee).count() >= 10:
        return
    schedule, _ = ReportSchedule.objects.get_or_create(membership=rule.assignee, report=rule.report, interval_days=1,
                                                      defaults={"next_run": timezone.now()})
    run_schedule(schedule.pk, timezone.now())
