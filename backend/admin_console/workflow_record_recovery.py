"""Insert verified historical records without running operational workflows."""
from decimal import Decimal

from django.core.exceptions import ValidationError as ModelValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from documents.models import Document
from inventory.models import StockMovement
from invoices.models import Invoice, InvoiceLine
from operations.models import BulkJob
from payments.models import Payment, PaymentAllocation
from procurement.models import GRN, GRNLine, PurchaseOrder, PurchaseOrderLine
from procurement.services import receipt_balance
from settlements.models import SourceAccount
from tenants.models import Branch, Tenant
from vendors.models import Vendor
from .archive_projection import enforce_selection
from .books_recovery import EXPORT, digest
from .data_management import require_recent_mfa
from .platform_services import record
from .platform_views import PlatformView
from .stock_recovery import receipt_movements, recover_stock
from .tenant_business_recovery import INVOICE_FIELDS, INVOICE_LINE_FIELDS, RECEIPT_FIELDS, RECEIPT_LINE_FIELDS

OPERATION = 'PLATFORM_WORKFLOW_RECORD_RESTORE'
PAYMENT_FIELDS = ('branch_id', 'vendor_id', 'amount', 'currency', 'mode', 'paid_at', 'cancelled_at',
                  'source_account_id', 'reference_number', 'idempotency_key')


class WorkflowRestoreInput(serializers.Serializer):
    export_id = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=['paid_invoice', 'goods_receipt'])
    record_id = serializers.UUIDField()
    confirm = serializers.BooleanField(default=False)
    fingerprint = serializers.RegexField(r'^[a-f0-9]{64}$', required=False)
    reason = serializers.CharField(min_length=8, max_length=500)


def require_original(payload, dataset, identifier):
    row = next((item for item in payload.get(dataset, []) if item['id'] == identifier), None)
    if row is None:
        raise ValidationError(f'The original record is missing from {dataset}.')
    return row


def require_fields(row, fields):
    if not set(fields).issubset(row):
        raise ValidationError('A current business snapshot with complete recovery fields is required.')
    return {name: row[name] for name in fields}


def require_match(rows, original, fields, message):
    live = rows.filter(pk=original['id']).values(*fields).first()
    if live is None or digest(live) != digest(require_fields(original, fields)):
        raise ValidationError(message)


def require_scope(tenant, payload, row):
    if not row['branch_id'] or not row['vendor_id']:
        raise ValidationError('Recovery requires an original branch and vendor.')
    require_match(Branch.objects.filter(tenant=tenant, active=True),
        require_original(payload, 'branches', row['branch_id']), ('code', 'legal_company_id'),
        'The original active branch and company are required.')
    require_match(Vendor.objects.filter(tenant=tenant, branch_id=row['branch_id']),
        require_original(payload, 'vendors', row['vendor_id']), ('name', 'gstin', 'external_code'),
        'The original vendor identity is required in the same branch.')


def invoice_recovery(tenant, payload, identifier):
    row = require_original(payload, 'supplier_invoices', identifier)
    invoice_fields = require_fields(row, INVOICE_FIELDS)
    if (row['payment_status'] != 'PAID' or row['status'] not in {'APPROVED', 'PAYMENT_READY', 'EXPORTED'}
            or not row['financial_locked_at'] or not row['invoice_number'] or Decimal(row['invoice_total']) <= 0):
        raise ValidationError('Select a finalized, financially locked paid supplier invoice.')
    require_scope(tenant, payload, row)
    if Invoice.objects.filter(pk=identifier).exists() or Invoice.objects.filter(
            tenant=tenant, vendor_id=row['vendor_id'], invoice_number__iexact=row['invoice_number']).exists():
        raise ValidationError('An invoice with the original ID or vendor invoice number already exists.')
    if row['document_id']:
        require_match(Document.objects.filter(tenant=tenant), require_original(payload, 'document_register', row['document_id']),
                      ('checksum_sha256', 'size_bytes'), 'Restore the original verified invoice document first.')
    if row['po_number']:
        order = next((item for item in payload['purchase_orders'] if item['number'] == row['po_number']), None)
        if not order:
            raise ValidationError('The linked purchase order is absent from this snapshot.')
        require_match(PurchaseOrder.objects.filter(tenant=tenant), order, ('number', 'vendor_id', 'branch_id'),
                      'The original linked purchase order is required.')
    lines = [item for item in payload['supplier_invoice_lines'] if item['invoice_id'] == identifier]
    allocations = [item for item in payload['supplier_payment_allocations'] if item['invoice_id'] == identifier]
    if len(lines) > 1000 or not 1 <= len(allocations) <= 100:
        raise ValidationError('The invoice requires a bounded set of original payment allocations.')
    if InvoiceLine.objects.filter(pk__in=[item['id'] for item in lines]).exists() or PaymentAllocation.objects.filter(
            pk__in=[item['id'] for item in allocations]).exists():
        raise ValidationError('One or more original invoice lines or allocations already exist.')
    if sum(Decimal(item['amount']) for item in allocations) != Decimal(row['invoice_total']):
        raise ValidationError('Original payment allocations must exactly settle this invoice.')
    recovered_payments = []
    payment_evidence = []
    for payment_id in sorted({item['payment_id'] for item in allocations}):
        payment = require_original(payload, 'supplier_payments', payment_id)
        if (payment['cancelled_at'] or payment['branch_id'] != row['branch_id'] or payment['vendor_id'] != row['vendor_id']
                or any(item['branch_id'] != row['branch_id'] or Decimal(item['amount']) <= 0
                       for item in allocations if item['payment_id'] == payment_id)):
            raise ValidationError('Original allocations must use active payments in the original branch and vendor.')
        recovered_amount = sum(Decimal(item['amount']) for item in allocations if item['payment_id'] == payment_id)
        original_amount = Decimal(payment['amount'])
        live_payments = Payment.objects.select_for_update().filter(pk=payment_id)
        payment_fields = PAYMENT_FIELDS if 'idempotency_key' in payment else tuple(
            name for name in PAYMENT_FIELDS if name != 'idempotency_key')
        if live_payments.exists():
            require_match(live_payments.filter(tenant=tenant), payment, payment_fields,
                          'The original recorded payment differs from the snapshot.')
            live_amounts = PaymentAllocation.objects.filter(payment_id=payment_id).values_list('amount', flat=True)
            if sum(live_amounts) + recovered_amount > original_amount:
                raise ValidationError('Restoring the allocations would exceed the original payment amount.')
        else:
            payment_values = require_fields(payment, payment_fields)
            if (original_amount != recovered_amount or any(item['invoice_id'] != identifier
                    for item in payload['supplier_payment_allocations'] if item['payment_id'] == payment_id)):
                raise ValidationError('A missing payment shared with other invoices requires separate reconciliation.')
            if not payment['reference_number'] or not payment['currency']:
                raise ValidationError('A missing payment requires original currency and an external payment reference.')
            if Payment.objects.filter(tenant=tenant, reference_number__iexact=payment['reference_number']).exists() or (
                    payment.get('idempotency_key') and Payment.objects.filter(tenant=tenant, idempotency_key=payment['idempotency_key']).exists()):
                raise ValidationError('An existing payment already uses the original reference or key.')
            if payment['source_account_id']:
                account = require_original(payload, 'settlement_source_accounts', payment['source_account_id'])
                require_match(SourceAccount.objects.filter(tenant=tenant), account,
                    ('branch_id', 'name', 'kind', 'provider', 'currency'), 'The original payment source account is required.')
            recovered_payments.append(Payment(tenant=tenant, id=payment_id, **payment_values))
        payment_evidence.append(payment)

    invoice = Invoice(tenant=tenant, id=identifier, **invoice_fields)
    invoice.full_clean()
    records = [(Invoice, [invoice]), (Payment, recovered_payments), (InvoiceLine, [
        InvoiceLine(tenant=tenant, invoice_id=identifier, id=item['id'], **require_fields(item, INVOICE_LINE_FIELDS))
        for item in lines]), (PaymentAllocation, [
        PaymentAllocation(tenant=tenant, invoice_id=identifier, id=item['id'], branch_id=item['branch_id'],
                          payment_id=item['payment_id'], amount=item['amount']) for item in allocations])]
    return records, [row, lines, allocations, payment_evidence, [item.pk for item in recovered_payments]], {
        'number': row['invoice_number'], 'line_count': len(lines), 'allocation_count': len(allocations),
        'payment_count': len(recovered_payments), 'total': row['invoice_total']}


def receipt_recovery(tenant, payload, identifier):
    row = require_original(payload, 'goods_receipts', identifier)
    fields = require_fields(row, RECEIPT_FIELDS)
    if row['quality_status'] != 'ACCEPTED' or not row['received_at'] or not row['purchase_order_id']:
        raise ValidationError('Select an accepted, dated receipt linked to its original purchase order.')
    require_scope(tenant, payload, row)
    order = require_original(payload, 'purchase_orders', row['purchase_order_id'])
    order_scope = PurchaseOrder.objects.select_for_update().filter(tenant=tenant, branch_id=row['branch_id'],
        vendor_id=row['vendor_id'], status='APPROVED')
    require_match(order_scope, order, ('number', 'branch_id', 'vendor_id', 'status', 'revision'),
        'The original approved purchase order and revision are required.')
    existing = GRN.objects.select_for_update().filter(pk=identifier, tenant=tenant)
    receipt_exists = existing.exists()
    if receipt_exists:
        require_match(existing, row, RECEIPT_FIELDS, 'The existing receipt differs from the snapshot.')
    elif GRN.objects.filter(pk=identifier).exists() or GRN.objects.filter(tenant=tenant, number=row['number']).exists():
        raise ValidationError('A receipt with the original ID or number already exists.')
    lines = [item for item in payload['goods_receipt_lines'] if item['grn_id'] == identifier]
    if (not row['service_accepted'] and not lines) or len(lines) > 1000:
        raise ValidationError('The original receipt lines are missing, exceed the limit, or already exist.')
    live_lines = GRNLine.objects.filter(tenant=tenant, grn_id=identifier)
    if receipt_exists:
        if live_lines.count() != len(lines):
            raise ValidationError('The existing receipt lines differ from the snapshot.')
        for item in lines:
            require_match(live_lines, item, RECEIPT_LINE_FIELDS, 'The existing receipt lines differ from the snapshot.')
    elif GRNLine.objects.filter(pk__in=[item['id'] for item in lines]).exists():
        raise ValidationError('One or more original receipt lines already exist.')
    totals = {}
    for item in lines:
        quantity = Decimal(item['quantity_received'])
        if quantity <= 0 or not item['purchase_order_line_id']:
            raise ValidationError('Each restored receipt line needs a positive quantity and an original purchase order line.')
        original = require_original(payload, 'purchase_order_lines', item['purchase_order_line_id'])
        scope = PurchaseOrderLine.objects.select_for_update().filter(tenant=tenant, purchase_order_id=order['id'])
        require_match(scope, original, ('purchase_order_id', 'line_no', 'item_code', 'quantity', 'uom'),
                      'The original purchase order line is required.')
        totals[original['id']] = totals.get(original['id'], Decimal('0')) + quantity
    if not receipt_exists:
        for line in PurchaseOrderLine.objects.filter(tenant=tenant, purchase_order_id=order['id'], pk__in=totals):
            balance = receipt_balance(line)
            if balance['received'] + totals[str(line.pk)] > balance['maximum_receivable']:
                raise ValidationError('Restoring the receipt would exceed the available purchase order quantity.')
    movements = receipt_movements(payload, identifier)
    if (not row['service_accepted'] and not movements) or any(
            item['status'] != 'POSTED' or item.get('is_reversed', True) or item.get('original_movement_id')
            or item['branch_id'] != row['branch_id'] for item in movements):
        raise ValidationError('Physical receipts require their original posted stock movements.')
    live_movements = StockMovement.objects.filter(tenant=tenant, reference_type='GRN', reference_id=identifier)
    if live_movements.exclude(pk__in=[movement['id'] for movement in movements]).exists():
        raise ValidationError('The receipt now has warehouse movements absent from the backup.')
    stock_records, stock_evidence, counts = recover_stock(tenant, payload, movements)
    if receipt_exists and not counts['restored_stock_movement_count']:
        raise ValidationError('The receipt and its original movements already exist.')
    records = [] if receipt_exists else [(GRN, [GRN(tenant=tenant, id=identifier, **fields)]), (GRNLine, [
        GRNLine(tenant=tenant, grn_id=identifier, id=item['id'], **require_fields(item, RECEIPT_LINE_FIELDS)) for item in lines])]
    return [*records, *stock_records], [row, lines, movements, stock_evidence, receipt_exists], {
        'number': row['number'], 'line_count': len(lines), **counts}


class WorkflowRecordRecovery(PlatformView):
    capabilities = {'POST': 'data.restore'}

    @extend_schema(request=WorkflowRestoreInput)
    @transaction.atomic
    def post(self, request):
        require_recent_mfa(request)
        form = WorkflowRestoreInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        candidate = get_object_or_404(BulkJob, pk=data['export_id'], operation=EXPORT, created_by=request.user)
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=candidate.tenant_id, is_deleted=False)
        identifier = str(data['record_id'])
        key = digest([OPERATION, str(candidate.pk), data['kind'], identifier])
        previous = BulkJob.objects.filter(operation=OPERATION, preview_token=key, tenant=tenant).first()
        if previous and data['confirm'] and previous.preview['fingerprint'] == data.get('fingerprint'):
            return Response(previous.result)
        snapshot = get_object_or_404(BulkJob.objects.select_for_update(), pk=candidate.pk, expires_at__gt=timezone.now())
        enforce_selection(snapshot, 'workflow', data)
        payload = snapshot.result
        if payload.get('scope') != 'tenant_business' or payload.get('tenant_id') != str(tenant.pk) or payload.get('schema_version') != 2:
            raise ValidationError('Choose a valid business snapshot from this tenant.')
        planner = invoice_recovery if data['kind'] == 'paid_invoice' else receipt_recovery
        try:
            records, reviewed, summary = planner(tenant, payload, identifier)
        except ModelValidationError as error:
            raise ValidationError(error.messages) from error
        fingerprint = digest([key, reviewed])
        result = {**summary, 'record_id': identifier, 'kind': data['kind'], 'fingerprint': fingerprint}
        if not data['confirm']:
            return Response(result)
        if data.get('fingerprint') != fingerprint:
            return Response({'detail': 'Review a fresh recovery preview.'}, status=409)
        try:
            with transaction.atomic():
                # Restored facts must not run ingestion, stock, approval or payout services.
                for model, rows in records:
                    model.objects.bulk_create(rows)
        except IntegrityError:
            return Response({'detail': 'A record conflicts with the recovery. No records were inserted.'}, status=409)
        result['restored'] = True
        job = BulkJob.objects.create(tenant=tenant, created_by=request.user, operation=OPERATION, status='COMPLETED',
            preview_token=key, expires_at=snapshot.expires_at, preview={'fingerprint': fingerprint}, result=result)
        record(request, 'TENANT_WORKFLOW_RECORD_RESTORED', job, tenant, data['reason'],
               {'kind': data['kind'], 'record_id': identifier})
        return Response(result, status=201)
