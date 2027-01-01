"""Materialize only the signed rows needed by the existing restore planners."""
from collections.abc import Iterable

from rest_framework.exceptions import ValidationError

from ledger.recovery import WORKFLOW_FIELDS

MODELS = {
    'companies': 'tenants.LegalCompany', 'branches': 'tenants.Branch',
    'accounts': 'ledger.Account', 'periods': 'ledger.FiscalPeriod',
    'journals': 'ledger.JournalEntry', 'journal_lines': 'ledger.JournalEntryLine',
    'vendors': 'vendors.Vendor', 'purchase_orders': 'procurement.PurchaseOrder',
    'purchase_order_lines': 'procurement.PurchaseOrderLine', 'goods_receipts': 'procurement.GRN',
    'goods_receipt_lines': 'procurement.GRNLine', 'supplier_invoices': 'invoices.Invoice',
    'supplier_invoice_lines': 'invoices.InvoiceLine', 'supplier_payments': 'payments.Payment',
    'supplier_payment_allocations': 'payments.PaymentAllocation', 'document_register': 'documents.Document',
    'stock_movements': 'inventory.StockMovement', 'settlement_source_accounts': 'settlements.SourceAccount',
    'stock_balances': 'inventory.StockBalance', 'stock_items': 'inventory.StockItem',
    'stock_locations': 'inventory.StockLocation', 'warehouse_lots': 'inventory.WarehouseLot',
}


def selection_serializer(kind):
    # Current serializers define the same limits and parameter shapes for
    # JSON and ZIP recovery. Import on use to avoid dependency cycles.
    from .books_recovery import RestoreInput
    from .journal_recovery import JournalRecoveryInput
    from .tenant_business_recovery import BusinessRestoreInput
    from .workflow_record_recovery import WorkflowRestoreInput

    return {'accounting': RestoreInput, 'business': BusinessRestoreInput,
            'workflow': WorkflowRestoreInput, 'journal': JournalRecoveryInput}[kind]


def selection_key(kind, data):
    fields = {
        'accounting': ('source_company_id', 'target_company_id', 'sections'),
        'business': ('company_ids', 'branch_ids', 'vendor_ids', 'purchase_order_ids', 'document_ids'),
        'workflow': ('kind', 'record_id'),
        'journal': ('journal_id',),
    }[kind]
    return {name: sorted(set(map(str, data[name]))) if isinstance(data[name], list) else str(data[name]) for name in fields}


def enforce_selection(job, kind, data):
    archive = job.preview.get('archive_selection')
    if archive:
        if job.status != 'COMPLETED':
            raise ValidationError('Wait until the archive selection has been verified.')
        if archive['kind'] != kind or archive['selection'] != selection_key(kind, data):
            raise ValidationError('Review a new selection from the ZIP archive before restoring these records.')


class ArchiveProjection:
    def __init__(self, reader):
        self.reader = reader
        self.payload = {name: [] for name in MODELS}
        self.payload.update(scope='tenant_business', schema_version=2, tenant_id=reader.tenant_id)

    def collect(self, name, values: Iterable, field='id', *, predicate=None):
        values = {str(item) for item in values if item is not None}
        if not values and predicate is None:
            return []
        rows = self.reader.dataset(MODELS[name],
            lambda row: str(row.get(field)) in values or predicate is not None and predicate(row))
        known = {row['id'] for row in self.payload[name]}
        self.payload[name].extend(row for row in rows if row['id'] not in known)
        return rows

    def source(self, rows, label):
        if len(rows) != 1:
            raise ValidationError(f'The selected {label} is missing or duplicated in the archive.')
        return rows[0]

    def accounting(self, data):
        company = self.source(self.collect('companies', [data['source_company_id']]), 'company')
        for section, dataset in (('chart', 'accounts'), ('calendar', 'periods')):
            if section in data['sections']:
                self.collect(dataset, [company['id']], 'legal_company_id')

    def business(self, data):
        orders = self.collect('purchase_orders', data['purchase_order_ids'])
        vendors = self.collect('vendors', data['vendor_ids'], predicate=lambda row: any(
            order['vendor_id'] == row['id'] for order in orders))
        branches = self.collect('branches', [*data['branch_ids'], *(row['branch_id'] for row in orders + vendors)])
        self.collect('companies', [*data['company_ids'], *(row['legal_company_id'] for row in branches)])
        self.collect('purchase_order_lines', data['purchase_order_ids'], 'purchase_order_id')
        self.collect('goods_receipts', data['purchase_order_ids'], 'purchase_order_id')
        self.collect('supplier_invoices', [row['number'] for row in orders], 'po_number')
        self.collect('document_register', data['document_ids'])
        for vendor in vendors:
            # Early archives intentionally omitted this delivery preference.
            vendor.setdefault('email_domains', [])

    def workflow(self, data):
        identifier = data['record_id']
        if data['kind'] == 'paid_invoice':
            row = self.source(self.collect('supplier_invoices', [identifier]), 'invoice')
            self.collect('document_register', [row.get('document_id')])
            if row.get('po_number'):
                self.collect('purchase_orders', [row['po_number']], 'number')
            self.collect('supplier_invoice_lines', [identifier], 'invoice_id')
            allocations = self.collect('supplier_payment_allocations', [identifier], 'invoice_id')
            payment_ids = [item['payment_id'] for item in allocations]
            self.collect('supplier_payment_allocations', payment_ids, 'payment_id')
            payments = self.collect('supplier_payments', payment_ids)
            self.collect('settlement_source_accounts', [item.get('source_account_id') for item in payments])
        else:
            row = self.source(self.collect('goods_receipts', [identifier]), 'receipt')
            lines = self.collect('goods_receipt_lines', [identifier], 'grn_id')
            self.collect('purchase_orders', [row.get('purchase_order_id')])
            self.collect('purchase_order_lines', [item.get('purchase_order_line_id') for item in lines])
            from .stock_recovery import movement_bucket
            movements = self.collect('stock_movements', [identifier], 'reference_id')
            buckets = {movement_bucket(item) for item in movements}
            if buckets:
                self.collect('stock_movements', [], predicate=lambda item: movement_bucket(item) in buckets)
                balances = self.collect('stock_balances', [], predicate=lambda item:
                    (item['branch_id'], item['stock_item_id'], item['location_id']) in buckets and not item['client_id'])
                self.collect('warehouse_lots', [item['id'] for item in balances], 'balance_id')
                self.collect('stock_items', [item['stock_item_id'] for item in movements])
                self.collect('stock_locations', [item.get('to_location_id') for item in movements])
                self.collect('document_register', [item.get('document_id') for item in movements])
        self.collect('branches', [row.get('branch_id')])
        self.collect('vendors', [row.get('vendor_id')])

    def journal(self, data):
        identifier = str(data['journal_id'])
        journals = self.collect('journals', [identifier], predicate=lambda row: row.get('original_entry_id') == identifier)
        journal = self.source([row for row in journals if row['id'] == identifier], 'journal')
        lines = self.collect('journal_lines', [identifier], 'journal_entry_id')
        self.collect('accounts', [item['account_id'] for item in lines])
        source = WORKFLOW_FIELDS.get((journal['source'], journal.get('source_object_type')))
        if source:
            self.collect(source[0], [journal.get('source_object_id')])
