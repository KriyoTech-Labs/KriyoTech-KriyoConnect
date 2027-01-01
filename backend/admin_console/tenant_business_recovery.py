"""Versioned tenant business datasets and dependency-checked selective recovery."""
from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from datetime import date
from hashlib import sha256
from pathlib import PurePosixPath
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.core.files.base import ContentFile
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from accounts.models import BranchMembership, Membership
from contracts.models import Contract
from documents.models import Document
from fleet.models import FleetCustomer
from invoices.models import Invoice, InvoiceLine
from inventory.models import StockBalance, StockItem, StockLocation, StockMovement, StockTake, StockTakeLine
from inventory.warehouse_models import WarehouseLine, WarehouseLot, WarehouseWork
from operations.models import BulkJob
from payments.models import Payment as SupplierPayment, PaymentAllocation
from procurement.models import GRN, GRNLine, PurchaseOrder, PurchaseOrderLine, PurchaseOrderRevision
from tenants.models import Branch, LegalCompany, Tenant
from vendors.models import Vendor
from sales_crm.models import Company as SalesCompany, Contact as SalesContact, Lead, Opportunity, SalesPipeline, SalesPipelineStage
from .archive_projection import enforce_selection
from .books_recovery import EXPORT, AccountingExports, bounded, digest
from .data_management import ExportInput, require_recent_mfa
from .erp_snapshot import BINARY_LIMIT, DATASETS, FILES, UNVERIFIED_FILE_FIELDS, dataset_rows, export_erp_files
from .models import BillingInvoice, Subscription
from .platform_services import record
from .platform_subscriptions import enforce_resource_budget
from .stock_recovery import BALANCE_FIELDS, MOVEMENT_FIELDS
from .platform_views import PlatformView

RESTORE = 'PLATFORM_BUSINESS_RECORD_RESTORE'
VENDOR_FIELDS = ('name', 'gstin', 'external_code', 'contact_email', 'contact_phone', 'email_domains', 'payment_terms_days')
PO_LINE_FIELDS = ('line_no', 'item_code', 'description', 'hsn_sac', 'quantity', 'uom', 'rate', 'taxable_value', 'gst_rate')
COMPANY_FIELDS = ('code', 'name', 'currency', 'timezone', 'language', 'is_active')
BRANCH_FIELDS = ('code', 'name', 'legal_company_id', 'active')
INVOICE_FIELDS = ('branch_id', 'vendor_id', 'document_id', 'supplier_name', 'supplier_gstin', 'supplier_address',
    'buyer_name', 'buyer_gstin', 'buyer_address', 'invoice_number', 'invoice_date', 'due_date', 'po_number', 'category',
    'status', 'payment_status', 'version', 'financial_locked_at', 'taxable_total', 'gst_total', 'tds_total', 'invoice_total')
INVOICE_LINE_FIELDS = ('line_no', 'item_code', 'description', 'hsn_sac', 'quantity', 'uom', 'rate', 'taxable_value',
    'gst_rate', 'gst_amount', 'cgst_rate', 'cgst_amount', 'sgst_rate', 'sgst_amount', 'igst_rate', 'igst_amount', 'tds_amount')
RECEIPT_FIELDS = ('number', 'received_at', 'vendor_id', 'branch_id', 'purchase_order_id', 'quality_status',
    'service_accepted', 'service_acceptance_reference', 'quality_note')
RECEIPT_LINE_FIELDS = ('purchase_order_line_id', 'item_code', 'description', 'uom', 'quantity_received')


class BusinessExportInput(ExportInput):
    include_documents = serializers.BooleanField(default=False)


def export_documents(tenant):
    from partners.context import current_schema

    prefix = [] if current_schema() == 'public' else ['resellers', current_schema()]
    budget = BINARY_LIMIT
    result = {}
    for document in Document.objects.filter(tenant=tenant).order_by('pk').iterator(chunk_size=100):
        parts = PurePosixPath(document.file.name or '').parts
        expected = (*prefix, str(tenant.pk), str(document.pk))
        if tuple(parts[:-1]) != expected or not parts or parts[-1] in {'..', '.'} or '\\' in document.file.name:
            raise ValidationError('A document storage path could not be verified for the tenant.')
        if document.size_bytes > budget:
            raise ValidationError('Document contents exceed the 8 MiB snapshot limit.')
        try:
            with document.file.open('rb') as source:
                content = source.read(document.size_bytes + 1)
        except (FileNotFoundError, OSError, ValueError) as error:
            raise ValidationError('A registered document could not be read from storage.') from error
        if len(content) != document.size_bytes or sha256(content).hexdigest() != document.checksum_sha256:
            raise ValidationError('A document does not match its recorded size and checksum.')
        budget -= len(content)
        result[str(document.pk)] = b64encode(content).decode('ascii')
    return result, budget


def export_rows(tenant, name, rows, fields, references):
    for reference, nullable in references.items():
        valid = Q(**{f'{reference}__tenant_id': tenant.pk})
        if nullable:
            valid |= Q(**{f'{reference}__isnull': True})
        if rows.exclude(valid).exists():
            raise ValidationError(f'Review cross-workspace references in {name} before taking a snapshot.')
    return bounded(rows, ('id', *fields), 20000)


class TenantBusinessExports(AccountingExports):
    scope = 'tenant_business'
    input_serializer = BusinessExportInput

    def build_payload(self, tenant, options):
        payload = super().build_payload(tenant, options)
        payload.update(schema_version=2, scope=self.scope)
        payload['workspace'] = {'name': tenant.name, 'key': tenant.workspace_key, 'archived': tenant.is_deleted}
        datasets = {
            'memberships': (Membership, ('user_id', 'user__email', 'role', 'is_active', 'branch_scope_enabled'), {}),
            'vendors': (Vendor, (*VENDOR_FIELDS, 'branch_id', 'approved'), {'branch': True}),
            'purchase_orders': (PurchaseOrder, ('number', 'order_date', 'status', 'revision', 'vendor_id', 'branch_id'), {'branch': True, 'vendor': False}),
            'purchase_order_lines': (PurchaseOrderLine, (*PO_LINE_FIELDS, 'purchase_order_id'), {'purchase_order': False}),
            'purchase_order_revisions': (PurchaseOrderRevision, ('purchase_order_id', 'revision', 'action', 'created_at'), {'purchase_order': False}),
            'goods_receipts': (GRN, RECEIPT_FIELDS, {'branch': True, 'vendor': False, 'purchase_order': True}),
            'goods_receipt_lines': (GRNLine, ('grn_id', *RECEIPT_LINE_FIELDS), {'grn': False, 'purchase_order_line': True}),
            'supplier_invoices': (Invoice, INVOICE_FIELDS, {'branch': True, 'vendor': True, 'document': True}),
            'supplier_invoice_lines': (InvoiceLine, ('invoice_id', *INVOICE_LINE_FIELDS), {'invoice': False}),
            'document_register': (Document, ('filename', 'media_type', 'size_bytes', 'checksum_sha256', 'created_at'), {}),
            'stock_items': (StockItem, ('branch_id', 'code', 'name', 'category', 'description', 'base_unit', 'purchase_unit',
                'units_per_purchase', 'part_number', 'oem_number', 'reorder_level', 'reorder_quantity', 'max_stock_level',
                'min_stock_level', 'standard_cost', 'last_purchase_cost', 'last_purchase_date', 'gst_rate', 'hsn_code',
                'preferred_vendor_id', 'is_active', 'is_stocked', 'track_serial_numbers', 'track_batch_numbers', 'expiry_tracking'),
                {'branch': True, 'preferred_vendor': True}),
            'stock_locations': (StockLocation, ('branch_id', 'code', 'name', 'location_type', 'parent_id', 'max_capacity',
                'current_utilization', 'address', 'city', 'state', 'pincode', 'is_active'), {'branch': True, 'parent': True}),
            'stock_balances': (StockBalance, BALANCE_FIELDS, {'branch': True, 'stock_item': False, 'location': True, 'client': True}),
            'stock_takes': (StockTake, ('branch_id', 'name', 'take_number', 'status', 'location_id', 'categories',
                'planned_date', 'started_at', 'completed_at', 'total_items_counted', 'total_variance_items',
                'total_variance_value'), {'branch': True, 'location': True}),
            'stock_take_lines': (StockTakeLine, ('stock_take_id', 'stock_item_id', 'location_id', 'system_quantity',
                'counted_quantity', 'variance_quantity', 'variance_value', 'unit_cost', 'counted_at'),
                {'stock_take': False, 'stock_item': False, 'location': True}),
            'warehouse_work': (WarehouseWork, ('branch_id', 'site_id', 'client_id', 'kind', 'status', 'reference',
                'planned_date', 'receiving_id', 'packing_id', 'staging_id', 'package_count', 'dispatch_reference'),
                {'branch': False, 'site': False, 'client': True, 'receiving': True, 'packing': True, 'staging': True}),
            'sales_companies': (SalesCompany, ('name', 'industry', 'website', 'city', 'country', 'gstin', 'archived'), {}),
            'sales_contacts': (SalesContact, ('company_id', 'first_name', 'last_name', 'title', 'email', 'phone'), {'company': True}),
            'sales_leads': (Lead, ('company_id', 'first_name', 'last_name', 'company_name', 'email', 'phone', 'website',
                'industry', 'city', 'state', 'country', 'source', 'business_type', 'status', 'score', 'estimated_value',
                'next_follow_up', 'last_contacted_at', 'archived', 'converted_from_lead_id'), {'company': True, 'converted_from_lead': True}),
            'sales_pipelines': (SalesPipeline, ('name', 'is_default'), {}),
            'sales_opportunities': (Opportunity, ('company_id', 'contact_id', 'pipeline_id', 'name', 'stage', 'value', 'probability', 'expected_close'), {'company': False, 'contact': True, 'pipeline': True}),
            'stock_movements': (StockMovement, MOVEMENT_FIELDS,
                {'branch': True, 'stock_item': False, 'client': True, 'from_location': True, 'to_location': True, 'from_branch': True, 'to_branch': True, 'document': True, 'original_movement': True}),
            'fleet_customers': (FleetCustomer, ('branch_id', 'name', 'status'), {'branch': True}),
            'contract_register': (Contract, ('branch_id', 'contract_number', 'title', 'counterparty', 'department', 'effective_date', 'expiry_date', 'renewal_date', 'currency', 'contract_value', 'status'), {'branch': True}),
            'supplier_payments': (SupplierPayment, ('branch_id', 'vendor_id', 'amount', 'currency', 'mode', 'paid_at', 'cancelled_at',
                'source_account_id', 'reference_number', 'idempotency_key'), {'branch': True, 'vendor': True, 'source_account': True}),
            'supplier_payment_allocations': (PaymentAllocation, ('branch_id', 'payment_id', 'invoice_id', 'amount'), {'branch': True, 'payment': False, 'invoice': False}),
            'subscriptions': (Subscription, ('plan_id', 'plan_version_id', 'status', 'billing_cycle', 'starts_at', 'current_period_end', 'trial_ends_at', 'cancel_at_period_end'), {}),
            'platform_billing_invoices': (BillingInvoice, ('invoice_number', 'plan_name', 'billing_period_start', 'billing_period_end', 'total_amount', 'currency', 'status', 'due_date', 'paid_at'), {}),
        }
        for name, (model, fields, references) in datasets.items():
            payload[name] = export_rows(tenant, name, model.objects.filter(tenant=tenant), fields, references)
        dependent_datasets = {
            'branch_memberships': (BranchMembership.objects.filter(membership__tenant=tenant),
                ('membership_id', 'branch_id', 'is_active', 'created_at'), {'branch': False}),
            'sales_pipeline_stages': (SalesPipelineStage.objects.filter(pipeline__tenant=tenant),
                ('pipeline_id', 'name', 'order', 'probability', 'is_won', 'is_lost', 'color'), {}),
            'warehouse_lines': (WarehouseLine.objects.filter(work__tenant=tenant),
                ('work_id', 'item_id', 'bin_id', 'destination_bin_id', 'held_at_id', 'origin_line_id', 'quantity',
                 'actual', 'count_snapshot', 'unit_cost', 'batch', 'expiry', 'serials', 'disposition'),
                {'item': False, 'bin': True, 'destination_bin': True, 'held_at': True, 'origin_line__work': True}),
            'warehouse_lots': (WarehouseLot.objects.filter(balance__tenant=tenant),
                ('balance_id', 'batch', 'expiry', 'serial', 'quantity'), {}),
        }
        for name, (rows, fields, references) in dependent_datasets.items():
            payload[name] = export_rows(tenant, name, rows, fields, references)
        for name in DATASETS:
            rows, fields, references = dataset_rows(name, tenant)
            payload[name] = export_rows(tenant, name, rows, fields, references)
        if options['include_documents']:
            payload['document_contents_base64'], budget = export_documents(tenant)
            payload['erp_file_contents'] = export_erp_files(tenant, payload, budget)
        dataset_counts = {key: len(value) for key, value in payload.items() if isinstance(value, list)}
        payload['coverage'] = {'complete_tenant_backup': False, 'included_datasets': sorted(dataset_counts), 'record_counts': dataset_counts,
            'restorable': ['companies', 'branches', 'company_chart', 'fiscal_calendar', 'vendors', 'draft_purchase_orders',
                'standalone_manual_journal_drafts', 'reconciled_paid_invoices', 'accepted_goods_receipts',
                'invoice_payment_and_receipt_journal_drafts'] + (
            ['canonical_documents'] if options['include_documents'] else []),
            'includes_document_contents': options['include_documents'],
            'file_namespaces': ['canonical_documents', *FILES] if options['include_documents'] else [],
            'unverified_file_fields': list(UNVERIFIED_FILE_FIELDS),
            'excluded': ['credentials', 'provider_execution_state', 'legacy_unscoped_files', 'module_specific_records_outside_listed_datasets']}
        return payload


class BusinessRestoreInput(serializers.Serializer):
    export_id = serializers.UUIDField()
    company_ids = serializers.ListField(child=serializers.UUIDField(), max_length=100, default=list)
    branch_ids = serializers.ListField(child=serializers.UUIDField(), max_length=100, default=list)
    vendor_ids = serializers.ListField(child=serializers.UUIDField(), max_length=100, default=list)
    purchase_order_ids = serializers.ListField(child=serializers.UUIDField(), max_length=100, default=list)
    document_ids = serializers.ListField(child=serializers.UUIDField(), max_length=20, default=list)
    fingerprint = serializers.RegexField(r'^[a-f0-9]{64}$', required=False)
    reason = serializers.CharField(min_length=8, max_length=500)
    confirm = serializers.BooleanField(default=False)


def selected(rows, identifiers):
    ids = {str(identifier) for identifier in identifiers}
    result = [row for row in rows if row['id'] in ids]
    if len(result) != len(ids):
        raise ValidationError('One or more selected records are absent from the backup.')
    return result


class TenantBusinessRestore(PlatformView):
    capabilities = {'POST': 'data.restore'}

    def post(self, request):
        staged_files = []
        try:
            with transaction.atomic():
                return self.restore(request, staged_files)
        except Exception:
            for storage, name in staged_files:
                storage.delete(name)
            raise

    def restore(self, request, staged_files):
        require_recent_mfa(request)
        form = BusinessRestoreInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        candidate = get_object_or_404(BulkJob, operation=EXPORT, pk=data['export_id'], created_by=request.user)
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=candidate.tenant_id, is_deleted=False)
        selection = [RESTORE, str(candidate.pk), sorted(set(map(str, data['vendor_ids']))),
                     sorted(set(map(str, data['purchase_order_ids']))), sorted(set(map(str, data['document_ids'])))]
        if data['company_ids'] or data['branch_ids']:
            selection.extend(sorted(set(map(str, data[field]))) for field in ('company_ids', 'branch_ids'))
        key = digest(selection)
        previous = BulkJob.objects.filter(operation=RESTORE, preview_token=key, tenant=tenant).first()
        if previous and data['confirm'] and previous.preview['fingerprint'] == data.get('fingerprint'):
            return Response(previous.result)
        job = get_object_or_404(BulkJob.objects.select_for_update(), pk=candidate.pk, expires_at__gt=timezone.now())
        enforce_selection(job, 'business', data)
        payload = job.result
        if payload.get('scope') != 'tenant_business' or payload.get('schema_version') != 2 or payload.get('tenant_id') != str(tenant.pk):
            raise ValidationError('Choose a valid tenant business snapshot.')
        companies = selected(payload['companies'], data['company_ids'])
        branches = selected(payload['branches'], data['branch_ids'])
        vendors = selected(payload['vendors'], data['vendor_ids'])
        orders = selected(payload['purchase_orders'], data['purchase_order_ids'])
        documents = selected(payload['document_register'], data['document_ids'])
        order_ids = {row['id'] for row in orders}
        if not any((companies, branches, vendors, orders, documents)):
            raise ValidationError('Select at least one company, branch, vendor, draft purchase order or document.')
        lines = [row for row in payload['purchase_order_lines'] if row['purchase_order_id'] in order_ids]
        if len(lines) > 3000:
            raise ValidationError('Restore at most 3,000 purchase order lines at once.')
        default_branch_id = self.validate_structure(tenant, payload, companies, branches)
        self.validate_restore(tenant, payload, vendors, orders, lines, branches)
        archive_documents = job.preview.get('archive_document_ids')
        contents = self.validate_documents(payload, documents, archive_documents)
        reviewed = [key, vendors, orders, lines, documents]
        if companies or branches:
            reviewed.extend((companies, branches, default_branch_id))
        fingerprint = digest(reviewed)
        result = {'vendor_count': len(vendors), 'purchase_order_count': len(orders), 'line_count': len(lines),
                  'document_count': len(documents), 'company_count': len(companies), 'branch_count': len(branches),
                  'default_branch_id': default_branch_id, 'fingerprint': fingerprint}
        if not data['confirm']:
            return Response(result)
        if fingerprint != data.get('fingerprint'):
            return Response({'detail': 'The restore preview changed. Review a fresh preview.'}, status=409)
        try:
            with transaction.atomic():
                for row in companies:
                    LegalCompany.objects.create(tenant=tenant, id=row['id'],
                                                **{name: row[name] for name in COMPANY_FIELDS})
                for row in branches:
                    Branch.objects.create(tenant=tenant, id=row['id'], is_default=row['id'] == default_branch_id,
                                          **{name: row[name] for name in BRANCH_FIELDS})
                for row in vendors:
                    Vendor.objects.create(tenant=tenant, id=row['id'], branch_id=row['branch_id'], approved=False,
                                          **{name: row[name] for name in VENDOR_FIELDS})
                for row in orders:
                    PurchaseOrder.objects.create(tenant=tenant, id=row['id'], branch_id=row['branch_id'], vendor_id=row['vendor_id'],
                        number=row['number'], order_date=date.fromisoformat(row['order_date']) if row['order_date'] else None)
                PurchaseOrderLine.objects.bulk_create([PurchaseOrderLine(tenant=tenant, id=row['id'],
                    purchase_order_id=row['purchase_order_id'], **{name: row[name] for name in PO_LINE_FIELDS}) for row in lines])
                for row in documents:
                    document = Document(tenant=tenant, id=row['id'], filename=row['filename'], media_type=row['media_type'],
                                        size_bytes=row['size_bytes'], checksum_sha256=row['checksum_sha256'])
                    name = uuid4().hex
                    if archive_documents is None:
                        document.file.save(name, ContentFile(contents[row['id']]), save=False)
                    else:
                        from .archive_restore import attach_projected_document
                        attach_projected_document(job, row, document, name)
                    staged_files.append((document.file.storage, document.file.name))
                    document.save(force_insert=True)
        except IntegrityError:
            for storage, name in staged_files:
                storage.delete(name)
            return Response({'detail': 'A target record changed during recovery. Nothing was restored.'}, status=409)
        result['restored'] = True
        restoration = BulkJob.objects.create(tenant=tenant, created_by=request.user, operation=RESTORE, status='COMPLETED',
            preview_token=key, expires_at=job.expires_at, preview={'fingerprint': fingerprint}, result=result)
        record(request, 'TENANT_BUSINESS_RECORDS_RESTORED', restoration, tenant, data['reason'],
               {'company_ids': [row['id'] for row in companies], 'branch_ids': [row['id'] for row in branches],
                'vendor_ids': [row['id'] for row in vendors], 'purchase_order_ids': [row['id'] for row in orders],
                'document_ids': [row['id'] for row in documents]})
        return Response(result, status=201)

    @staticmethod
    def validate_documents(payload, documents, archive_documents=None):
        if Document.objects.filter(pk__in=[row['id'] for row in documents]).exists():
            raise ValidationError('A selected document ID already exists.')
        if archive_documents is not None:
            if {row['id'] for row in documents} != set(archive_documents):
                raise ValidationError('One or more selected documents are missing from the ZIP selection.')
            return {}
        decoded = {}
        source = payload.get('document_contents_base64', {})
        for row in documents:
            try:
                content = b64decode(source[row['id']], validate=True)
            except (KeyError, ValueError, TypeError, Base64Error) as error:
                raise ValidationError('The snapshot does not contain valid bytes for a selected document.') from error
            if len(content) != row['size_bytes'] or sha256(content).hexdigest() != row['checksum_sha256']:
                raise ValidationError('A selected document failed its size or checksum check.')
            decoded[row['id']] = content
        return decoded

    @staticmethod
    def validate_structure(tenant, payload, companies, branches):
        for model, rows, fields, metric, active_field in (
            (LegalCompany, companies, COMPANY_FIELDS, 'companies', 'is_active'),
            (Branch, branches, (*BRANCH_FIELDS, 'is_default'), 'branches', 'active'),
        ):
            if not rows:
                continue
            if any(not set(fields).issubset(row) for row in rows):
                raise ValidationError('Company and branch recovery requires a snapshot with complete structure metadata.')
            existing = model.objects.filter(tenant=tenant)
            if (model.objects.filter(pk__in=[row['id'] for row in rows]).exists()
                    or existing.filter(code__in=[row['code'] for row in rows]).exists()):
                raise ValidationError('A selected company or branch ID or code already exists.')
            active_count = sum(row[active_field] for row in rows)
            if active_count:
                enforce_resource_budget(tenant.pk, metric, existing.filter(**{active_field: True}).count() + active_count)

        dependencies = {row['legal_company_id'] for row in branches if row['legal_company_id']}
        missing = dependencies - {row['id'] for row in companies}
        originals = {row['id']: row for row in payload['companies'] if row['id'] in missing}
        existing = {str(row.pk): (row.code, row.currency) for row in LegalCompany.objects.filter(tenant=tenant, pk__in=missing)}
        if any(company_id not in originals or existing.get(company_id) != (
                originals[company_id]['code'], originals[company_id]['currency']) for company_id in missing):
            raise ValidationError('Select the missing legal company or resolve its identity before restoring the branch.')
        if branches and not Branch.objects.filter(tenant=tenant, is_default=True).exists():
            return next((row['id'] for row in branches if row['is_default']), None)
        return None

    @staticmethod
    def validate_restore(tenant, payload, vendors, orders, lines, branches):
        if any(row['status'] != 'DRAFT' for row in orders):
            raise ValidationError('Only draft purchase orders can be restored without replaying approvals.')
        if any(row['revision'] != 1 for row in orders):
            raise ValidationError('A purchase order with revision history needs a separate recovery review.')
        order_ids = [row['id'] for row in orders]
        if any(row['purchase_order_id'] in order_ids for row in payload['goods_receipts']):
            raise ValidationError('A purchase order with receipt history cannot be restored on its own.')
        order_numbers = {row['number'] for row in orders}
        if (any(row['po_number'] in order_numbers for row in payload['supplier_invoices'])
                or Invoice.objects.filter(tenant=tenant, po_number__in=order_numbers).exists()):
            raise ValidationError('A purchase order referenced by a supplier invoice needs a separate recovery review.')
        branch_ids = {row['branch_id'] for row in vendors + orders} - {row['id'] for row in branches if row['active']}
        original_branches = {row['id']: (row['code'], row['legal_company_id']) for row in payload['branches']}
        live_branches = {str(row.pk): (row.code, str(row.legal_company_id) if row.legal_company_id else None)
                         for row in Branch.objects.filter(pk__in=branch_ids - {None}, tenant=tenant, active=True)}
        if any(branch_id not in live_branches or live_branches[branch_id] != original_branches.get(branch_id)
               for branch_id in branch_ids):
            raise ValidationError('All restored records must have their original active branch in this tenant.')
        source_vendors = {row['id']: row for row in vendors}
        existing_vendors = {str(row.pk): row for row in Vendor.objects.filter(tenant=tenant, pk__in={row['vendor_id'] for row in orders})}
        original_vendors = {row['id']: row for row in payload['vendors']}
        for vendor in vendors:
            identity = Q(name__iexact=vendor['name'])
            if vendor['gstin']:
                identity |= Q(gstin__iexact=vendor['gstin'])
            if vendor['external_code']:
                identity |= Q(external_code__iexact=vendor['external_code'])
            if Vendor.objects.filter(tenant=tenant, branch_id=vendor['branch_id']).filter(identity).exists():
                raise ValidationError('A vendor with matching identity already exists in the original branch.')
        for order in orders:
            vendor_id = order['vendor_id']
            if vendor_id in source_vendors:
                continue
            existing = existing_vendors.get(vendor_id)
            original = original_vendors.get(vendor_id)
            if not existing or not original or (existing.name, existing.gstin, existing.external_code, str(existing.branch_id)) != (
                    original['name'], original['gstin'], original['external_code'], str(original['branch_id'])):
                raise ValidationError('Select the missing vendor or resolve its identity before restoring the order.')
        if (Vendor.objects.filter(pk__in=source_vendors).exists() or PurchaseOrder.objects.filter(pk__in=order_ids).exists()
                or PurchaseOrder.objects.filter(tenant=tenant, number__in=[row['number'] for row in orders]).exists()
                or PurchaseOrderLine.objects.filter(pk__in=[row['id'] for row in lines]).exists()):
            raise ValidationError('Existing records conflict with the restore. No existing record can be overwritten.')
