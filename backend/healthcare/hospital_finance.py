"""Patient accounting reuses ERP balanced journals and independent posting."""
import json
from decimal import Decimal
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from ledger.models import Account, FiscalPeriod, JournalEntry
from ledger.services import create_journal_entry
from . import hospital_extended_models as e

FINANCE = {"OWNER", "FINANCE"}
ZERO = Decimal("0")


def online_reservation(invoice, receipt=None):
    """Online orders reserve the same balance used by ordinary finance entry."""
    from .frontdesk_models import PatientPaymentAttempt
    rows = PatientPaymentAttempt.objects.filter(invoice=invoice, status__in=["CREATING", "READY", "CAPTURED"]).exclude(receipt__status="POSTED")
    if receipt and receipt.pk:
        rows = rows.exclude(receipt=receipt)
    return Decimal(rows.aggregate(total=Sum("amount_minor"))["total"] or 0) / 100


def captured_receipt(row):
    from .frontdesk_models import PatientPaymentAttempt
    return PatientPaymentAttempt.objects.filter(receipt=row, status="CAPTURED").exists()


def access(request, write=False):
    if request.membership.role not in (FINANCE if write else FINANCE | {"AUDITOR"}):
        raise PermissionDenied("Patient accounting also requires an existing ERP finance role.")


def amount(value, positive=False):
    return serializers.DecimalField(max_digits=18, decimal_places=2,
        min_value=Decimal("0.01") if positive else ZERO).run_validation(value)


def identity_ids(patient):
    from .hospital_extended_workflows import patient_group
    return set(patient_group(patient))


def profile(branch, department):
    return get_object_or_404(e.HospitalFinanceProfile, branch=branch, department=department)


def validate_accounts(row):
    types = {"receivable": "ASSET", "cash": "ASSET", "bank": "ASSET", "revenue": "REVENUE", "deposits": "LIABILITY", "tax": "LIABILITY"}
    ids = []
    for key, kind in types.items():
        account = getattr(row, key)
        if account.tenant_id != row.branch.tenant_id or account.branch_id not in {None, row.branch_id} or not account.is_active or not account.allow_manual_entry or account.account_type != kind:
            raise ValidationError(f"Choose an active ERP {kind.lower()} account with manual entries enabled for {key} in this branch.")
        ids.append(account.pk)
    if len(set(ids)) != len(ids):
        raise ValidationError("Use distinct patient-accounting accounts.")


def total_money(rows):
    return rows.filter(status="POSTED", journal__status="POSTED").aggregate(total=Sum("amount"))["total"] or ZERO


def paid(invoice):
    rows = e.HospitalPatientMoney.objects.filter(invoice=invoice)
    from .cashless_services import invoice_collected
    return total_money(rows.filter(kind__in=["RECEIPT", "APPLY_DEPOSIT"])) - total_money(rows.filter(kind="REFUND")) + invoice_collected(invoice)


def remaining(source):
    return source.amount - total_money(e.HospitalPatientMoney.objects.filter(source=source))


def line_totals(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            raise ValidationError("Invoice lines must be a JSON array of service/package lines.") from None
    if not isinstance(value, list) or not 1 <= len(value) <= 100:
        raise ValidationError("Provide 1–100 invoice lines.")
    lines, net, tax = [], ZERO, ZERO
    for item in value:
        if not isinstance(item, dict) or set(item) - {"code", "description", "quantity", "unit_price", "discount", "tax_amount", "kind"}:
            raise ValidationError("Each line accepts code, description, quantity, unit_price, discount, tax_amount and kind.")
        quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001")).run_validation(item.get("quantity"))
        price, discount, line_tax = amount(item.get("unit_price")), amount(item.get("discount", "0")), amount(item.get("tax_amount", "0"))
        value = (quantity * price).quantize(Decimal("0.01")) - discount
        if value < 0:
            raise ValidationError("A line discount cannot exceed its gross amount.")
        line = {"code": serializers.CharField(max_length=64).run_validation(item.get("code")),
            "description": serializers.CharField(max_length=160).run_validation(item.get("description")),
            "quantity": str(quantity), "unit_price": str(price), "discount": str(discount), "tax_amount": str(line_tax),
            "kind": serializers.ChoiceField(choices=["SERVICE", "PACKAGE"]).run_validation(item.get("kind", "SERVICE")), "net": str(value)}
        lines.append(line)
        net, tax = net + value, tax + line_tax
    amount(net + tax, positive=True)
    return lines, net, tax


def prepare(request, resource, data, branch, department):
    access(request, True)
    if resource in {"patient-invoices", "patient-money"}:
        data["currency"] = serializers.RegexField(r"\A[A-Z]{3}\Z").run_validation(request.tenant.settings.get("healthcare_currency", "INR"))
    if len(department) > 50:
        raise ValidationError("ERP journal department codes are limited to 50 characters.")
    if resource == "finance-profiles":
        validate_accounts(e.HospitalFinanceProfile(branch=branch, department=department, **data))
    elif resource == "cash-shifts":
        amount(data["opening_amount"])
    elif resource == "patient-invoices":
        if data["encounter"].patient_id not in identity_ids(data["patient"]) or data["issued_on"] > timezone.localdate() or data["due_on"] < data["issued_on"]:
            raise ValidationError("Use the patient's encounter, a nonfuture invoice date and a due date on or after issue.")
        validate_accounts(profile(branch, department))
        data["lines"], data["subtotal"], data["tax_amount"] = line_totals(data["lines"])
        data["total"] = data["subtotal"] + data["tax_amount"]
    elif resource == "patient-money":
        validate_money(request, e.HospitalPatientMoney(branch=branch, department=department, created_by=request.user, **data), proposing=True)
    return data


def validate_money(request, row, proposing=False):
    amount(row.amount, True)
    if row.recorded_on > timezone.localdate():
        raise ValidationError("Record financial evidence dated today or earlier.")
    if row.kind in {"RECEIPT", "APPLY_DEPOSIT"}:
        if not row.invoice_id or row.invoice.patient_id not in identity_ids(row.patient) or row.invoice.status != "POSTED" or row.invoice.journal.status != "POSTED":
            raise ValidationError("Choose this patient's currently posted invoice.")
        if row.currency != row.invoice.currency:
            raise ValidationError("Cross-currency patient accounting requires a separately approved ERP foreign-exchange workflow.")
        from .cashless_services import insurer_reserved
        if row.amount > row.invoice.total - paid(row.invoice) - online_reservation(row.invoice, row) - insurer_reserved(row.invoice):
            raise ValidationError("The amount exceeds the invoice's outstanding balance.")
    if row.kind in {"REFUND", "APPLY_DEPOSIT"}:
        source = row.source
        if not source or source.patient_id not in identity_ids(row.patient) or source.status != "POSTED" or source.journal.status != "POSTED":
            raise ValidationError("Choose the patient's posted source receipt or deposit.")
        if row.currency != source.currency:
            raise ValidationError("Source and transaction currencies must match.")
        if source.kind not in ({"DEPOSIT"} if row.kind == "APPLY_DEPOSIT" else {"DEPOSIT", "RECEIPT"}) or row.amount > remaining(source):
            raise ValidationError("This source cannot fund the requested application or refund.")
        if row.kind == "REFUND" and row.invoice_id != source.invoice_id:
            raise ValidationError("A refund must retain its original invoice link, or no invoice for a deposit refund.")
        if source.recorded_on > row.recorded_on:
            raise ValidationError("The source transaction must predate its application or refund.")
    elif row.source_id:
        raise ValidationError("Only refunds and deposit applications reference a source transaction.")
    if row.kind == "DEPOSIT" and row.invoice_id:
        raise ValidationError("Deposits are held separately; apply them to a posted invoice using deposit application.")
    if (row.kind == "APPLY_DEPOSIT") != (row.tender == "INTERNAL"):
        raise ValidationError("Use internal tender only for deposit application.")
    if row.tender == "CASH":
        shift = row.shift
        if not shift or shift.status != "OPEN" or shift.created_by_id != row.created_by_id:
            raise ValidationError("Cash requires the recording cashier's open shift.")
        if row.recorded_on < shift.created_at.date():
            raise ValidationError("A cash transaction cannot predate its cashier shift.")
        if row.kind == "REFUND":
            transactions = e.HospitalPatientMoney.objects.filter(shift=shift)
            available = shift.opening_amount + total_money(transactions.exclude(kind="REFUND")) - total_money(transactions.filter(kind="REFUND"))
            if row.amount > available:
                raise ValidationError("The refund exceeds the shift's recorded available cash.")
    elif row.shift_id:
        raise ValidationError("Only cash transactions use a cash-desk shift.")
    if row.invoice_id and row.recorded_on < row.invoice.issued_on:
        raise ValidationError("A transaction cannot predate its invoice.")


def post_lines(request, row, lines, reference=None, posting_date=None):
    from ledger.guards import lock_books
    lock_books(request.tenant.pk)
    posting_date = posting_date or getattr(row, "recorded_on", getattr(row, "issued_on", timezone.localdate()))
    periods = FiscalPeriod.objects.select_for_update().filter(tenant=request.tenant,
        period_start__lte=posting_date, period_end__gte=posting_date).filter(Q(branch=row.branch) | Q(branch__isnull=True))
    if periods.exclude(status=FiscalPeriod.Status.OPEN).exists():
        raise ValidationError("The ERP fiscal period is closed or locked.")
    for line in lines:
        line["department"] = row.department
        account = Account.objects.select_for_update().get(pk=line["account"].pk)
        if account.tenant_id != request.tenant.pk or account.branch_id not in {None, row.branch_id} or not account.is_active or not account.allow_manual_entry:
            raise ValidationError("The selected ERP posting account is no longer available.")
    journal = create_journal_entry(tenant=request.tenant, branch=row.branch,
        date=posting_date, description="Hospital patient accounting",
        reference=reference or row.reference, lines=lines, created_by=row.created_by)
    journal.source_object_type, journal.source_object_id = row._meta.model_name, row.pk
    journal.save(update_fields=["source_object_type", "source_object_id"])
    try:
        journal.post(request.user)
    except DjangoValidationError as error:
        raise ValidationError(error.messages) from error
    return journal


def actions(row, request, resource):
    from .cashless_services import invoice_allocated
    if request.membership.role not in FINANCE:
        return []
    independent = row.created_by_id != request.user.pk
    if resource == "patient-invoices":
        if row.status == "DRAFT":
            return ["CANCEL"] + (["APPROVE"] if independent else [])
        if row.status == "POSTED" and independent and not paid(row) and not online_reservation(row) and not invoice_allocated(row):
            return ["CREDIT_FULL"]
    if resource == "patient-money" and row.status == "PENDING":
        return ([] if captured_receipt(row) else ["CANCEL"]) + (["APPROVE"] if independent else [])
    if resource == "cash-shifts":
        if row.status == "OPEN" and row.created_by_id == request.user.pk:
            return ["CLOSE"]
        if row.status == "AWAITING_REVIEW" and independent:
            return ["RECONCILE"]
    return []


def apply(request, resource, row, action):
    access(request, True)
    if action not in actions(row, request, resource):
        raise PermissionDenied("This accounting transition requires current state and an independent finance reviewer.")
    config = profile(row.branch, row.department) if resource in {"patient-invoices", "patient-money"} else None
    if config:
        validate_accounts(config)
    if resource == "patient-invoices":
        if action == "APPROVE":
            lines = [{"account": config.receivable, "debit": row.total}]
            if row.subtotal:
                lines.append({"account": config.revenue, "credit": row.subtotal})
            if row.tax_amount:
                lines.append({"account": config.tax, "credit": row.tax_amount})
            row.journal, row.status = post_lines(request, row, lines), "POSTED"
        elif action == "CREDIT_FULL":
            if row.journal.status != "POSTED" or online_reservation(row) or e.HospitalPatientMoney.objects.filter(invoice=row, status="PENDING").exists():
                raise ValidationError("Resolve pending transactions and retain the posted original journal before crediting.")
            row.reversal = post_lines(request, row, [{"account": line.account, "debit": line.credit, "credit": line.debit} for line in row.journal.lines.all()], "credit:" + row.reference, posting_date=timezone.localdate())
            row.status = "CREDITED"
        else:
            row.status = "CANCELLED"
    elif resource == "patient-money":
        if action == "APPROVE":
            validate_money(request, row)
            tender_account = config.cash if row.tender == "CASH" else config.bank
            if row.kind == "REFUND":
                debit, credit = (config.deposits if row.source.kind == "DEPOSIT" else config.receivable), tender_account
            else:
                debit, credit = {"DEPOSIT": (tender_account, config.deposits), "RECEIPT": (tender_account, config.receivable),
                    "APPLY_DEPOSIT": (config.deposits, config.receivable)}[row.kind]
            row.journal = post_lines(request, row, [{"account": debit, "debit": row.amount}, {"account": credit, "credit": row.amount}])
            row.status, row.approved_by = "POSTED", request.user
        else:
            row.status = "CANCELLED"
    elif resource == "cash-shifts":
        if action == "CLOSE":
            if e.HospitalPatientMoney.objects.filter(shift=row, status="PENDING").exists():
                raise ValidationError("Resolve every pending cash transaction before closing the shift.")
            transactions = e.HospitalPatientMoney.objects.filter(shift=row)
            row.expected_amount = row.opening_amount + total_money(transactions.exclude(kind="REFUND")) - total_money(transactions.filter(kind="REFUND"))
            row.counted_amount = amount(request.data.get("counted_amount"))
            row.closed_at, row.status = timezone.now(), "AWAITING_REVIEW"
        else:
            row.reviewed_by, row.status = request.user, "CLOSED"
    return True
