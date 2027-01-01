"""Provenance shared by the platform recovery and workspace posting flows."""
from hashlib import sha256
import json

from django.core.serializers.json import DjangoJSONEncoder
from django.core.exceptions import ValidationError

JOURNAL_RECOVERY = 'PLATFORM_JOURNAL_RECOVERY'
LINE_FIELDS = ['id', 'account_id', 'line_number', 'debit', 'credit', 'description', 'cost_center', 'project', 'department']
WORKFLOW_FIELDS = {
    ('INVOICE', 'Invoice'): ('supplier_invoices', 'invoices.Invoice',
        ('id', 'branch_id', 'vendor_id', 'invoice_number', 'invoice_date', 'invoice_total', 'payment_status', 'status')),
    ('PAYMENT', 'Payment'): ('supplier_payments', 'payments.Payment',
        ('id', 'branch_id', 'vendor_id', 'paid_at', 'amount', 'currency', 'cancelled_at', 'reference_number')),
    ('ACCRUAL', 'GRN'): ('goods_receipts', 'procurement.GRN',
        ('id', 'branch_id', 'vendor_id', 'number', 'received_at', 'purchase_order_id', 'quality_status', 'service_accepted')),
}


def workflow_digest(row):
    return sha256(json.dumps(row, cls=DjangoJSONEncoder, sort_keys=True).encode()).hexdigest()


def workflow_evidence(entry, currency, using='default'):
    from django.apps import apps

    spec = WORKFLOW_FIELDS.get((entry.source, entry.source_object_type))
    if not spec or not entry.source_object_id:
        raise ValidationError('This workflow posting source is not supported for recovery.')
    dataset, model, fields = spec
    rows = apps.get_model(model).objects.using(using).select_for_update().filter(
        pk=entry.source_object_id, tenant_id=entry.tenant_id, branch_id=entry.branch_id)
    if entry.source == 'INVOICE':
        rows = rows.filter(status__in=['APPROVED', 'PAYMENT_READY', 'EXPORTED'], financial_locked_at__isnull=False)
    elif entry.source == 'PAYMENT':
        rows = rows.filter(cancelled_at__isnull=True, currency=currency)
    else:
        rows = rows.filter(quality_status='ACCEPTED', received_at__isnull=False)
    row = rows.values(*fields).first()
    if not row or not row['vendor_id']:
        raise ValidationError('The original finalized workflow record must exist in the same tenant and branch.')
    return dataset, fields, workflow_digest(row)


def draft_fingerprint(entry):
    header = [entry.pk, entry.tenant_id, entry.branch_id, entry.entry_number, entry.date, entry.reference,
              entry.description, entry.source, entry.source_object_id, entry.source_object_type, entry.original_entry_id]
    lines = list(entry.lines.order_by('line_number').values(*LINE_FIELDS))
    return sha256(json.dumps([header, lines], cls=DjangoJSONEncoder, sort_keys=True).encode()).hexdigest()
