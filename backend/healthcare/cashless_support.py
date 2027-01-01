from types import SimpleNamespace
from celery import shared_task
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from .cashless_api import CashlessAPI, cases, BILLING, ResponsePage
from .cashless_models import CashlessCase, CashlessRequest, CashlessFollowup
from .delivery_models import HealthcarePatient, HealthcareEncounter, HealthcareRoleGrant
from .hospital_extended_models import HospitalPatientInvoice
from .hospital_extended_workflows import patient_group
from .administration_api import clinical_rows
from .claim_views import policies_for


class CashlessOptions(CashlessAPI):
    def get(self, request):
        kind = serializers.ChoiceField(choices=["patients", "encounters", "policies", "invoices", "assignees"]).run_validation(request.query_params.get("kind"))
        patient = None
        case = None
        if request.query_params.get("case"):
            case = get_object_or_404(cases(request), pk=serializers.UUIDField().run_validation(request.query_params["case"]))
            patient = case.patient
        elif request.query_params.get("patient"):
            patient = get_object_or_404(clinical_rows(HealthcarePatient, request, BILLING), pk=serializers.UUIDField().run_validation(request.query_params["patient"]))
        if kind in {"encounters", "policies", "invoices", "assignees"} and patient is None:
            raise ValidationError("Choose a patient registration first.")
        if kind == "patients":
            rows, field = clinical_rows(HealthcarePatient, request, BILLING).filter(active=True), "reference"
        elif kind == "encounters":
            rows, field = clinical_rows(HealthcareEncounter, request, BILLING).filter(patient_id__in=patient_group(patient), branch=patient.branch, department=patient.department), "reference"
        elif kind == "policies":
            rows, field = policies_for(request).filter(branch=patient.branch, department=case.department if case else patient.department, insurer__active=True), "policy_reference"
        elif kind == "invoices":
            rows, field = clinical_rows(HospitalPatientInvoice, request, BILLING).filter(patient_id__in=patient_group(patient), branch=patient.branch, department=case.department if case else patient.department,
                status="POSTED", journal__status="POSTED"), "reference"
            if case:
                rows = rows.filter(encounter=case.encounter, currency=case.currency)
        else:
            from accounts.models import Membership, BranchMembership
            from .models import DepartmentScope, DepartmentGrant
            from django.db.models import Exists, OuterRef, Q
            rows = Membership.objects.filter(tenant=request.tenant, is_active=True, user__is_active=True, role__in=["OWNER", "FINANCE"],
                pk__in=HealthcareRoleGrant.objects.filter(branch=patient.branch, department=patient.department, role="BILLING").values("membership_id")).select_related("user")
            rows = rows.annotate(has_policy=Exists(DepartmentScope.objects.filter(membership_id=OuterRef("pk"))),
                permitted_department=Exists(DepartmentGrant.objects.filter(scope__membership_id=OuterRef("pk"), branch=patient.branch, department=patient.department)),
                permitted_branch=Exists(BranchMembership.objects.filter(membership_id=OuterRef("pk"), branch=patient.branch, is_active=True))).filter(
                    Q(has_policy=False) | Q(permitted_department=True)).filter(Q(branch_scope_enabled=False) | Q(permitted_branch=True))
            if case and case.department != patient.department:
                rows = rows.filter(pk__in=HealthcareRoleGrant.objects.filter(branch=patient.branch, department=case.department, role="BILLING").values("membership_id")).annotate(
                    permitted_original_department=Exists(DepartmentGrant.objects.filter(scope__membership_id=OuterRef("pk"), branch=patient.branch, department=case.department))).filter(
                        Q(has_policy=False) | Q(permitted_original_department=True))
            if search := request.query_params.get("search", "").strip()[:100]:
                rows = rows.filter(user__email__icontains=search)
            return ResponsePage(request, rows.order_by("user__email", "pk"), lambda row: {"id": row.pk, "label": row.user.email})
        if search := request.query_params.get("search", "").strip()[:100]:
            rows = rows.filter(**{field+"__icontains": search})
        return ResponsePage(request, rows.order_by(field, "pk"), lambda row: {"id": row.pk, "label": getattr(row, field)})


class CashlessReports(CashlessAPI):
    def get(self, request):
        from .cashless_services import insurer_received
        from .hospital_finance import paid
        from .reporting import export_report
        end = serializers.DateField().run_validation(request.query_params.get("end", timezone.localdate()))
        from datetime import timedelta
        start = serializers.DateField().run_validation(request.query_params.get("start", end-timedelta(days=30)))
        if end < start or (end-start).days > 366:
            raise ValidationError("Choose a date range of at most 366 days.")
        rows = cases(request).filter(created_at__date__range=[start, end]).order_by("department", "reference")
        if rows.count() > 2000:
            raise ValidationError("Narrow this report to at most 2,000 cases.")
        data = []
        for row in rows:
            received = insurer_received(row)
            data.append([row.reference, row.department, row.policy.insurer.name, row.status, row.coverage_status, row.currency,
                str(row.insurer_amount), str(received), str(max(0, row.insurer_amount-received) if row.status != "CANCELLED" else 0),
                str(max(0, row.invoice_total-paid(row.invoice)-max(0, row.insurer_amount-received))) if row.invoice_id and row.status != "CANCELLED" else "",
                row.followups.exclude(status="RESOLVED").count(), row.followups.exclude(status="RESOLVED").filter(due_on__lt=timezone.localdate()).count(),
                row.requests.filter(status__in=["DRAFT", "SUBMITTED", "QUERY"]).count(), row.requests.filter(status__in=["DRAFT", "SUBMITTED", "QUERY"], due_on__lt=timezone.localdate()).count()])
        report = {"title": "Cashless authorization and follow-up report", "columns": ["Case", "Department", "Payer", "State", "Coverage", "Currency", "Insurer allocated", "Insurer received", "Insurer outstanding", "Patient outstanding", "Open follow-ups", "Overdue follow-ups", "Pending authorizations", "Overdue authorizations"], "rows": data, "truncated": False}
        from audit.models import AuditLog
        AuditLog.objects.create(tenant=request.tenant, actor=request.user, action="healthcare.cashless.report_read", object_type="cashless_report", object_id="aggregate")
        if request.query_params.get("output"):
            if request.query_params["output"] not in {"csv", "pdf"}:
                raise ValidationError("Choose CSV or PDF.")
            return export_report(report, "cashless", request.query_params["output"])
        return Response(report, headers={"Cache-Control": "private, no-store"})


@shared_task(name="healthcare.cashless_support.send_cashless_followups")
def send_cashless_followups():
    from accounts.models import Membership
    from notifications.models import Notification
    from .cashless_services import permission, assignee
    from accounts.workspace_access import workspace_is_operational
    from admin_console.services import entitlements_for
    delivered = 0
    today = timezone.localdate()
    for model, states in [(CashlessRequest, ["DRAFT", "SUBMITTED", "QUERY"]), (CashlessFollowup, ["OPEN", "SUBMITTED", "OVERTURNED", "UPHELD"])]:
        for item_id in model.objects.filter(status__in=states, due_on__lte=today).exclude(notified_on=today).values_list("pk", flat=True).iterator():
            with transaction.atomic():
                item = model.objects.select_related("case__branch__tenant", "assignee__user").get(pk=item_id)
                from tenants.models import Branch
                Branch.objects.select_for_update().get(pk=item.branch_id)
                item.refresh_from_db()
                if item.status not in states or item.notified_on == today or item.case.status in {"CANCELLED", "CLOSED"}:
                    continue
                tenant = item.case.branch.tenant
                features = entitlements_for(tenant)["features"]
                if not workspace_is_operational(tenant) or not tenant.settings.get("healthcare_modules", {}).get("operations") or not all(features.get(key, {}).get("enabled") for key in ["healthcare", "healthcare_claims"]):
                    continue
                try:
                    permission(item.case)
                    target = assignee(SimpleNamespace(user=item.assignee.user), item.case, item.assignee_id)
                except APIException:
                    continue
                Notification.objects.create(tenant=tenant, recipient=target.user, channel="IN_APP", status="DELIVERED", payload={
                    "title": "Insurance follow-up due", "body": "An assigned authorization or appeal needs review.",
                    "link": "/healthcare/cashless", "category": "healthcare_work", "dedupe_key": f"cashless:{model._meta.model_name}:{item.pk}:{today}"})
                item.notified_on = today
                item.save(update_fields=["notified_on"])
                delivered += 1
    return delivered
