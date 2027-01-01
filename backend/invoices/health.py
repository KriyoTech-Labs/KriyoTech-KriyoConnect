"""Scoped, Decimal-based read-only invoice reconciliation evidence."""
from decimal import Decimal

from django.db.models import Case, CharField, Count, DecimalField, ExpressionWrapper, F, Q, Value, When
from django.db.models.functions import Abs

from config.branch_scope import scope_to_selected_branch
from .models import Invoice

# Preserve the existing two-cent tolerance, using Decimal throughout.
TOTAL_TOLERANCE = Decimal('0.02')
LOCKED_STATUSES = ('APPROVED', 'PAYMENT_READY', 'EXPORTED')


def visible_invoices(request):
    return scope_to_selected_branch(Invoice.objects.filter(tenant=request.tenant), request).select_related('vendor')


def health_queryset(queryset):
    money = DecimalField(max_digits=20, decimal_places=2)
    return queryset.annotate(
        calculated=ExpressionWrapper(F('taxable_total') + F('gst_total') - F('tds_total'), output_field=money),
    ).annotate(
        health_difference=ExpressionWrapper(F('calculated') - F('invoice_total'), output_field=money),
    ).annotate(
        health_abs_difference=Abs('health_difference'),
    ).annotate(
        health_status=Case(
            When(health_abs_difference__lte=TOTAL_TOLERANCE, then=Value('reconciled')),
            When(Q(status__in=LOCKED_STATUSES) & Q(financial_locked_at__isnull=False), then=Value('problematic')),
            default=Value('needs_attention'), output_field=CharField(),
        ),
    )


def summary(queryset):
    result = queryset.aggregate(
        total_invoices=Count('pk'),
        reconciled=Count('pk', filter=Q(health_status='reconciled')),
        needs_attention=Count('pk', filter=Q(health_status='needs_attention')),
        problematic=Count('pk', filter=Q(health_status='problematic')),
    )
    total = result['total_invoices']
    # This is a percentage of record counts, never a monetary calculation.
    result['reconciliation_rate'] = round(result['reconciled'] / total * 100, 1) if total else 0
    return result


def record(invoice, *, dashboard=False):
    vendor = invoice.vendor
    data = {
        'invoice_id': str(invoice.pk), 'invoice_number': invoice.invoice_number,
        'status': invoice.status, 'reconciliation_status': invoice.health_status,
        'calculated_total': str(invoice.calculated), 'invoice_total': str(invoice.invoice_total),
        'difference': str(invoice.health_difference), 'payment_status': invoice.payment_status,
        'vendor': str(vendor.pk) if vendor and vendor.tenant_id == invoice.tenant_id else None,
    }
    if dashboard:
        data.update(internal_reconciliation_status=invoice.health_status,
                    difference_abs=str(invoice.health_abs_difference))
    return data


def top_discrepancies(queryset, *, dashboard=False):
    rows = queryset.exclude(health_status='reconciled').order_by('-health_abs_difference', 'pk')[:10]
    if dashboard:
        return [record(row, dashboard=True) for row in rows]
    return [{
        'invoice_id': str(row.pk), 'invoice_number': row.invoice_number,
        'difference': str(row.health_abs_difference), 'calculated': str(row.calculated),
        'invoice_total': str(row.invoice_total),
    } for row in rows]
