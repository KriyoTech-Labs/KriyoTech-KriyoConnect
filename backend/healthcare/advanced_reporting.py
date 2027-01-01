from decimal import Decimal

from django.db.models import Count, Sum
from django.utils import timezone

from .administration_api import clinical_rows, DESK
from .asset_views import assets_for
from .claim_views import claims_for, with_receipts
from .delivery_models import (AssetActivity, HealthcareBudget, HealthcareAppointment, HealthcareLabOrder, HealthcareDuty)
from .extension_api import scoped
from .models import AssetWorkOrder
from .views import events_for, inputs, filters_for, Filters, money, tagged_invoices


def budget_actual(request, budget):
    from .views import invoices_for
    from .scope import scope_to_departments
    rows = scope_to_departments(invoices_for(request).filter(healthcare_tag__isnull=False), request,
                               department_field="healthcare_tag__department")
    return rows.filter(branch=budget.branch, healthcare_tag__department=budget.department,
        invoice_date__range=(budget.starts_on, budget.ends_on)).exclude(status="REJECTED").exclude(payment_status="CANCELLED").aggregate(total=Sum("invoice_total"))["total"] or Decimal(0)


def date_filter(query, request, field):
    filters = inputs(Filters, request.query_params)
    department = filters.pop("department", None)
    if department:
        name = query.model.__name__
        path = {"InsuranceClaim": "policy__department", "ClaimSettlement": "claim__policy__department",
            "AssetWorkOrder": "asset__department", "PaymentAllocation": "invoice__healthcare_tag__department"}.get(name, "department")
        query = query.filter(**{path: department})
    return filters_for(query, filters, field)


def extended_report(request, report, limit):
    if report == "ledger-finance":
        from ledger.models import JournalEntryLine
        from .scope import scope_to_departments, scope_to_selected_branch
        lines = JournalEntryLine.objects.filter(tenant=request.tenant, journal_entry__tenant=request.tenant,
            account__tenant=request.tenant, journal_entry__status="POSTED", journal_entry__branch__active=True,
            account__account_type__in=["REVENUE", "EXPENSE", "COGS"])
        lines = scope_to_departments(scope_to_selected_branch(lines, request, "journal_entry__branch"), request, "journal_entry__branch")
        lines = date_filter(lines, request, "journal_entry__date")
        grouped = lines.values("journal_entry__branch__code", "department", "account__account_type").annotate(debits=Sum("debit"), credits=Sum("credit"))
        totals = {}
        for row in grouped:
            key = row["journal_entry__branch__code"], row["department"]
            values = totals.setdefault(key, [Decimal(0), Decimal(0)])
            if row["account__account_type"] == "REVENUE":
                values[0] += row["credits"]-row["debits"]
            else:
                values[1] += row["debits"]-row["credits"]
        return ["Branch", "Department", "Posted revenue", "Posted costs", "Posted contribution"], [
            [key[0], key[1], money(value[0]), money(value[1]), money(value[0]-value[1])] for key, value in list(totals.items())[:limit]]
    if report == "claims":
        rows = with_receipts(date_filter(claims_for(request), request, "service_date")).select_related("policy__insurer").order_by("service_date", "pk")[:limit]
        return ["Source", "Payer", "Department", "Service date", "State", "Expected", "Received", "Outstanding"], [
            [row.source_reference, row.policy.insurer.name, row.policy.department, str(row.service_date), row.status,
             money(row.expected_amount), money(row.received), money(max(Decimal(0), row.expected_amount-row.received))] for row in rows]
    if report == "settlements":
        from .claim_models import ClaimSettlement
        rows = date_filter(ClaimSettlement.objects.filter(claim__in=claims_for(request)), request, "received_on").select_related(
            "claim__policy", "journal").order_by("received_on", "pk")[:limit]
        return ["Reference", "Department", "Receipt date", "Amount", "Payer deduction", "Final", "ERP journal", "Journal state", "Confirmed"], [
            [row.reference, row.claim.policy.department, str(row.received_on), money(row.amount), money(row.reported_deduction),
             row.final, row.journal.entry_number, row.journal.status, bool(row.confirmed_at)] for row in rows]
    if report == "assets":
        rows = date_filter(AssetWorkOrder.objects.filter(asset__in=assets_for(request)), request, "scheduled_date").select_related(
            "asset", "supplier_invoice").order_by("scheduled_date", "pk")[:limit]
        return ["Asset", "Department", "Work type", "Scheduled", "State", "Completed", "Expenditure", "Supplier invoice"], [
            [row.asset.asset_tag, row.asset.department, row.kind, str(row.scheduled_date), row.status,
             str(row.completed_date or ""), money(row.expenditure), row.supplier_invoice.invoice_number if row.supplier_invoice_id else ""] for row in rows]
    if report == "downtime":
        rows = date_filter(scoped(AssetActivity, request), request, "started_at__date").select_related("asset").order_by("started_at")[:limit]
        return ["Asset", "Department", "Activity", "Start", "End", "Hours", "Reference"], [
            [row.asset.asset_tag, row.department, row.kind, str(row.started_at), str(row.ended_at or "Open"),
             str(round(Decimal(str(((row.ended_at or timezone.now())-row.started_at).total_seconds()))/3600, 2)), row.reference] for row in rows]
    if report == "budgets":
        rows = scoped(HealthcareBudget, request).order_by("starts_on")[:limit]
        output = []
        for row in rows:
            spent = budget_actual(request, row)
            output.append([row.department, str(row.starts_on), str(row.ends_on), money(row.amount), money(spent), money(row.amount-spent), bool(row.approved_by_id)])
        return ["Department", "From", "Until", "Budget", "Supplier expenditure", "Variance", "Approved"], output
    if report in {"cost-centers", "cashflow"}:
        revenue = events_for(request).values("branch_id", "department").annotate(billed_total=Sum("billed"), collected_total=Sum("collected"))
        invoices = tagged_invoices(request).exclude(status="REJECTED").exclude(payment_status="CANCELLED").values(
            "branch_id", "healthcare_tag__department").annotate(total=Sum("invoice_total"))
        rows = {(row["branch_id"], row["department"]): [row["billed_total"], row["collected_total"], Decimal(0)] for row in revenue}
        for row in invoices:
            key = row["branch_id"], row["healthcare_tag__department"]
            rows.setdefault(key, [Decimal(0), Decimal(0), Decimal(0)])[2] = row["total"]
        if report == "cost-centers":
            return ["Branch reference", "Department", "Billed", "Collected", "Supplier expenditure", "Contribution before other costs"], [
                [str(key[0]), key[1], money(value[0]), money(value[1]), money(value[2]), money(value[0]-value[2])] for key, value in list(rows.items())[:limit]]
        from payments.models import PaymentAllocation
        allocations = date_filter(PaymentAllocation.objects.filter(invoice__in=tagged_invoices(request), payment__cancelled_at__isnull=True), request, "payment__paid_at").values(
            "invoice__branch_id", "invoice__healthcare_tag__department").annotate(total=Sum("amount"))
        paid = {(row["invoice__branch_id"], row["invoice__healthcare_tag__department"]): row["total"] for row in allocations}
        return ["Branch reference", "Department", "Allocated collections", "Recorded supplier payments", "Recorded net movement"], [
            [str(key[0]), key[1], money(value[1]), money(paid.get(key, 0)), money(value[1]-paid.get(key, 0))] for key, value in list(rows.items())[:limit]]
    if report == "appointments":
        rows = date_filter(clinical_rows(HealthcareAppointment, request, DESK), request, "starts_at__date").values("department", "status").annotate(total=Count("pk")).order_by("department", "status")[:limit]
        return ["Department", "State", "Appointments"], [[row["department"], row["status"], row["total"]] for row in rows]
    if report == "lab-operations":
        rows = date_filter(clinical_rows(HealthcareLabOrder, request, {"LAB", "PRACTITIONER"}), request, "created_at__date").values("department", "status").annotate(total=Count("pk")).order_by("department", "status")[:limit]
        return ["Department", "State", "Orders"], [[row["department"], row["status"], row["total"]] for row in rows]
    rows = date_filter(clinical_rows(HealthcareDuty, request, DESK), request, "starts_at__date").order_by("starts_at")[:limit]
    return ["Employee reference", "Department", "From", "Until", "On call", "State"], [
        [str(row.employee_id), row.department, str(row.starts_at), str(row.ends_at), row.on_call, row.status] for row in rows]
