from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from accounts.models import BranchMembership, Membership
from accounts.workspace_access import workspace_is_operational
from admin_console.services import entitlements_for
from audit.models import AuditLog
from contracts.models import Contract, ContractStatus
from contracts.services import contract_terms

from .models import HealthcareAutomation, HealthcareReviewTask, MedicalAsset, RevenueException
from .scope import department_scope, lock_department_scope, require_departments, scope_to_departments, scope_to_selected_branch
from .views import FINANCE, HealthcareAPI, inputs, page

WRITERS = FINANCE | {"STORE"}
TRIGGERS = {
    "REVENUE_EXCEPTION": "Revenue exception detected",
    "MAINTENANCE_DUE": "Asset maintenance due",
    "CALIBRATION_DUE": "Asset calibration due",
    "CONTRACT_EXPIRING": "Contract expiring",
    "INVOICE_UNMATCHED": "Supplier invoice unmatched", "CLAIM_REJECTED": "Claim rejected",
    "CLAIM_OVERDUE": "Claim settlement overdue", "SETTLEMENT_RECEIVED": "Confirmed settlement received",
    "STOCK_LOW": "Shared branch stock below reorder level", "BATCH_EXPIRING": "Shared branch batch expiring",
    "CREDENTIAL_EXPIRING": "Professional credential expiring", "APPOINTMENT_CREATED": "Appointment created",
    "SYNC_FAILED": "Synchronization failed", "ASSET_BREAKDOWN": "Open asset downtime", "WORK_ORDER_OVERDUE": "Maintenance work overdue",
    "PRICE_MISMATCH": "Procurement price mismatch",
}


def rules_for(request):
    return scope_to_departments(scope_to_selected_branch(
        HealthcareAutomation.objects.using("default").filter(branch__tenant=request.tenant, branch__active=True), request,
    ), request)


def assignee_access(rule):
    member = rule.assignee
    if not member.is_active or not member.user.is_active or member.tenant_id != rule.branch.tenant_id:
        return False
    if member.role not in WRITERS:
        return False
    if rule.trigger in {"REVENUE_EXCEPTION", "CONTRACT_EXPIRING", "INVOICE_UNMATCHED", "CLAIM_REJECTED", "CLAIM_OVERDUE", "SETTLEMENT_RECEIVED", "PRICE_MISMATCH", "SYNC_FAILED"} and member.role not in FINANCE:
        return False
    request = type("ScopeRequest", (), {"membership": member, "tenant": member.tenant})()
    if member.branch_scope_enabled and not BranchMembership.objects.using("default").filter(
        membership=member, branch_id=rule.branch_id, is_active=True, branch__active=True,
    ).exists():
        return False
    scope = department_scope(request)
    if rule.trigger in {"STOCK_LOW", "BATCH_EXPIRING"} and scope is not None:
        return False
    if rule.trigger in {"CREDENTIAL_EXPIRING", "APPOINTMENT_CREATED"}:
        from .delivery_models import HealthcareRoleGrant
        if not member.tenant.settings.get("healthcare_modules", {}).get("operations") or not HealthcareRoleGrant.objects.filter(
            membership=member, branch=rule.branch, department=rule.department, role__in=["ADMINISTRATOR", "PRACTITIONER", "NURSE", "RECEPTION"]).exists():
            return False
    return scope is None or scope.grants.filter(branch_id=rule.branch_id, department=rule.department).exists()


def sources(rule):
    from .automation_sources import additional_sources
    extra = additional_sources(rule)
    if extra is not None:
        return extra
    if rule.trigger == "REVENUE_EXCEPTION":
        rows = RevenueException.objects.using("default").filter(
            event__branch=rule.branch, event__department=rule.department,
            status__in=["DETECTED", "UNDER_REVIEW"],
        )
        if rule.minimum_difference is not None:
            rows = rows.filter(difference__gte=rule.minimum_difference)
        return rows.order_by("created_at", "pk").values_list("pk", flat=True)
    if rule.trigger == "CONTRACT_EXPIRING":
        contracts = Contract.objects.using("default").filter(
            tenant_id=rule.branch.tenant_id, branch=rule.branch, department=rule.department,
            status=ContractStatus.APPROVED, approved_by__isnull=False,
        ).prefetch_related("rates", "amendments").order_by("pk")
        today = timezone.localdate()
        return [(contract.pk, expiry) for contract in contracts
                if (expiry := contract_terms(contract, today)["expiry_date"])
                and expiry <= today + timedelta(days=rule.lookahead_days)]
    field = "next_maintenance" if rule.trigger == "MAINTENANCE_DUE" else "next_calibration"
    return MedicalAsset.objects.using("default").filter(
        branch=rule.branch, department=rule.department, status=MedicalAsset.Status.ACTIVE,
        **{f"{field}__lte": timezone.localdate() + timedelta(days=rule.lookahead_days)},
    ).order_by(field, "pk").values_list("pk", field)


@transaction.atomic
def run_rule(pk, actor=None):
    rule = HealthcareAutomation.objects.select_for_update(of=("self",)).select_related(
        "branch__tenant", "assignee__tenant", "assignee__user",
    ).get(pk=pk)
    tenant = rule.branch.tenant
    enabled = entitlements_for(tenant)["features"].get("healthcare", {}).get("enabled")
    if not rule.enabled or not rule.branch.active or not enabled or not workspace_is_operational(tenant):
        return 0
    if not assignee_access(rule):
        return 0
    created = 0
    existing = set(HealthcareReviewTask.objects.filter(rule=rule).values_list("occurrence", flat=True))
    candidates = sources(rule)
    for source in candidates.iterator() if hasattr(candidates, "iterator") else candidates:
        if rule.trigger == "REVENUE_EXCEPTION":
            source_id, occurrence = str(source), str(source)
        else:
            source_id, date = source
            source_id, occurrence = str(source_id), f"{source_id}/{date.isoformat()}"
        if occurrence in existing:
            continue
        if rule.trigger == "STOCK_LOW" and HealthcareReviewTask.objects.filter(rule=rule, source_id=source_id, status="OPEN").exists():
            continue
        task, new = HealthcareReviewTask.objects.using("default").get_or_create(
            rule=rule, occurrence=occurrence, defaults={"source_id": source_id,
                "assignee": rule.assignee, "due_on": timezone.localdate() + timedelta(days=rule.due_days)},
        )
        created += new
        if new and rule.notify:
            from .automation_sources import notify_task
            notify_task(task, rule.assignee)
            task.notified_at = timezone.now()
            task.save(update_fields=["notified_at"])
        if created >= 1000:
            break
    from .automation_sources import escalate_tasks, generate_rule_report
    escalate_tasks(rule)
    if created and rule.report:
        generate_rule_report(rule)
    rule.last_run = timezone.now()
    rule.save(update_fields=["last_run"])
    AuditLog.objects.create(tenant=tenant, branch=rule.branch, actor=actor,
        action="healthcare.automation.run", object_type="healthcare_automation", object_id=str(pk),
        metadata={"created": created})
    return created


class RuleInput(serializers.Serializer):
    department = serializers.SlugField(max_length=64)
    name = serializers.CharField(max_length=100)
    trigger = serializers.ChoiceField(choices=list(TRIGGERS))
    assignee = serializers.UUIDField()
    lookahead_days = serializers.IntegerField(min_value=0, max_value=180, default=0)
    due_days = serializers.IntegerField(min_value=0, max_value=90, default=3)
    enabled = serializers.BooleanField(default=True)
    notify = serializers.BooleanField(default=False)
    escalate_after_days = serializers.IntegerField(min_value=1, max_value=90, default=7)
    escalate_to = serializers.UUIDField(required=False, allow_null=True)
    minimum_difference = serializers.DecimalField(max_digits=16, decimal_places=2, min_value=0, required=False, allow_null=True)
    report = serializers.ChoiceField(choices=["", "revenue", "exceptions", "assets", "claims", "budgets"], default="", allow_blank=True)


class Automation(HealthcareAPI):
    readers = FINANCE | {"STORE", "AUDITOR"}

    def get(self, request):
        def row(rule):
            return {"id": rule.pk, "name": rule.name, "department": rule.department,
                "trigger": rule.trigger, "assignee": rule.assignee.user.email, "enabled": rule.enabled,
                "last_run": rule.last_run, "lookahead_days": rule.lookahead_days, "due_days": rule.due_days,
                "notify": rule.notify, "escalate_after_days": rule.escalate_after_days, "report": rule.report}
        return page(request, rules_for(request).select_related("assignee__user").order_by("-pk"), row)

    @transaction.atomic
    def post(self, request):
        self.require(FINANCE)
        branch = self.branch(request)
        lock_department_scope(request)
        data = inputs(RuleInput, request.data)
        escalation_id = data.pop("escalate_to", None)
        require_departments(request, branch, {data["department"]})
        member = get_object_or_404(Membership.objects.using("default").select_related("tenant", "user"),
                                   tenant=request.tenant, pk=data.pop("assignee"), is_active=True)
        rule = HealthcareAutomation(branch=branch, assignee=member, **data)
        if not assignee_access(rule):
            raise ValidationError("The reviewer needs an active role and access to this branch and department.")
        if escalation_id:
            escalation = get_object_or_404(Membership.objects.select_related("tenant", "user"), tenant=request.tenant, pk=escalation_id, is_active=True)
            probe = HealthcareAutomation(branch=branch, department=rule.department, trigger=rule.trigger, assignee=escalation)
            if not assignee_access(probe):
                raise ValidationError("The escalation reviewer needs current access to the trigger and department.")
            rule.escalate_to = escalation
        rule.save()
        AuditLog.objects.create(tenant=request.tenant, branch=branch, actor=request.user,
            action="healthcare.automation.created", object_type="healthcare_automation", object_id=str(rule.pk))
        return Response({"id": rule.pk}, status=201)


class AutomationDetail(HealthcareAPI):
    @transaction.atomic
    def post(self, request, pk):
        self.require(FINANCE)
        lock_department_scope(request)
        rule = get_object_or_404(rules_for(request), pk=pk)
        return Response({"created": run_rule(rule.pk, request.user)})

    @transaction.atomic
    def patch(self, request, pk):
        self.require(FINANCE)
        lock_department_scope(request)
        rule = get_object_or_404(rules_for(request).select_for_update(), pk=pk)
        enabled = serializers.BooleanField().run_validation(request.data.get("enabled"))
        rule.enabled = enabled
        rule.save(update_fields=["enabled"])
        AuditLog.objects.create(tenant=request.tenant, branch=rule.branch, actor=request.user,
            action="healthcare.automation.toggled", object_type="healthcare_automation", object_id=str(rule.pk),
            metadata={"enabled": enabled})
        return Response({"enabled": enabled})


class AutomationReviewers(HealthcareAPI):
    def get(self, request):
        self.require(FINANCE)
        # Directory access follows the same administration boundary as department access.
        self.department_admin()
        rows = Membership.objects.filter(tenant=request.tenant, is_active=True, user__is_active=True,
                                         role__in=WRITERS).select_related("user").order_by("user__email")
        return page(request, rows, lambda row: {"id": row.pk, "email": row.user.email, "role": row.role})


class AutomationHistory(HealthcareAPI):
    readers = FINANCE | {"STORE", "AUDITOR"}
    def get(self, request):
        from django.db.models import CharField
        from django.db.models.functions import Cast
        visible = rules_for(request).annotate(text_id=Cast("pk", output_field=CharField())).values("text_id")
        rows = AuditLog.objects.filter(tenant=request.tenant, object_type="healthcare_automation", object_id__in=visible).order_by("-created_at")
        return page(request, rows, lambda row: {"id": row.pk, "rule": row.object_id, "action": row.action,
            "created_at": row.created_at, "details": row.metadata})


def tasks_for(request):
    rules = rules_for(request)
    rows = HealthcareReviewTask.objects.using("default").filter(rule__in=rules)
    if request.membership.role not in FINANCE | {"AUDITOR"}:
        rows = rows.filter(assignee=request.membership)
    return rows


class ReviewTasks(HealthcareAPI):
    readers = FINANCE | {"STORE", "AUDITOR"}

    def get(self, request):
        return page(request, tasks_for(request).select_related("rule", "assignee__user").order_by(
            "status", "due_on", "pk",
        ), lambda row: {
            "id": row.pk, "name": row.rule.name, "trigger": row.rule.trigger,
            "source": row.source_id, "department": row.rule.department, "due_on": row.due_on,
            "assignee": row.assignee.user.email, "status": row.status, "version": row.version,
            "assignee_id": row.assignee_id,
            "reference": row.reference,
        })


class ReviewTaskDetail(HealthcareAPI):
    readers = FINANCE | {"STORE"}

    @transaction.atomic
    def patch(self, request, pk):
        lock_department_scope(request)
        task = get_object_or_404(tasks_for(request).select_for_update(of=("self",)), pk=pk)
        if task.assignee_id != request.membership.pk:
            raise PermissionDenied("The assigned reviewer must complete this task.")
        version = serializers.IntegerField(min_value=1).run_validation(request.data.get("version"))
        reference = serializers.RegexField(r"\A[A-Za-z0-9][A-Za-z0-9._:/-]*\Z", max_length=100).run_validation(
            request.data.get("reference"))
        if task.version != version or task.status != "OPEN":
            raise ValidationError("This task changed. Refresh before completing it.")
        task.status, task.reference, task.version = "COMPLETED", reference, task.version + 1
        task.save(update_fields=["status", "reference", "version"])
        AuditLog.objects.create(tenant=request.tenant, branch=task.rule.branch, actor=request.user,
            action="healthcare.review_task.completed", object_type="healthcare_review_task", object_id=str(pk),
            metadata={"reference": reference})
        return Response({"status": task.status})

