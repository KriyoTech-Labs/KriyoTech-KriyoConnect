from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Membership, User
from inventory.models import StockItem, StockMovement
from invoices.models import Invoice, InvoiceLine, UnifiedReconciliation
from ledger.models import Account, CompanyBook, FiscalPeriod, JournalEntry
from ledger.services import create_journal_entry
from operations.models import BulkJob
from payments.models import Payment, PaymentAllocation, PayoutInstruction
from procurement.models import GRN, GRNLine, PurchaseOrder, PurchaseOrderLine
from tenants.models import Branch, LegalCompany, Tenant
from vendors.models import Vendor
from . import archive_restore, tenant_archive
from .models import AdminStaff
from .test_helpers import authenticate_staff


@pytest.mark.django_db
@pytest.mark.parametrize('backup_format', ['json', 'zip'])
def test_recovers_workflow_records_then_posts_verified_linked_journal_as_owner(
        backup_format, settings, tmp_path, monkeypatch, django_capture_on_commit_callbacks):
    tenant = Tenant.objects.create(name='Recovery customer', workspace_key='finance-recovery')
    company = LegalCompany.objects.create(tenant=tenant, name='Company', code='company', currency='INR')
    branch = Branch.objects.create(tenant=tenant, legal_company=company, name='Office', code='office')
    vendor = Vendor.objects.create(tenant=tenant, branch=branch, name='Original supplier')
    owner = User.objects.create_user(username='finance-recovery-owner', email='owner-recovery@example.test')
    Membership.objects.create(tenant=tenant, user=owner, role='OWNER')
    when = date(2026, 6, 12)
    amount = Decimal('100.00')
    po = PurchaseOrder.objects.create(tenant=tenant, branch=branch, vendor=vendor, number='PO-100', status='APPROVED')
    po_line = PurchaseOrderLine.objects.create(tenant=tenant, purchase_order=po, line_no=1, description='Item',
        item_code='SKU-1', quantity=5, uom='PCS', rate=20, taxable_value=100)
    receipt = GRN.objects.create(tenant=tenant, branch=branch, vendor=vendor, purchase_order=po, number='GRN-100',
                                  received_at=when, quality_status='ACCEPTED')
    receipt_line = GRNLine.objects.create(tenant=tenant, grn=receipt, purchase_order_line=po_line, description='Item',
                                         item_code='SKU-1', uom='PCS', quantity_received=5)
    item = StockItem.objects.create(tenant=tenant, branch=branch, code='SKU-1', name='Item')
    movement = StockMovement.objects.create(tenant=tenant, branch=branch, stock_item=item, movement_number='MV-100',
        date=when, movement_type='GRN_RECEIPT', status='POSTED', reference_type='GRN', reference_id=receipt.pk,
        quantity=5, unit='PCS')
    invoice = Invoice.objects.create(tenant=tenant, branch=branch, vendor=vendor, invoice_number='INV-100', invoice_date=when,
        po_number=po.number, status='PAYMENT_READY', payment_status='PAID', taxable_total=amount, invoice_total=amount)
    line = InvoiceLine.objects.create(tenant=tenant, invoice=invoice, line_no=1, description='Item', quantity=5,
                                      rate=20, taxable_value=amount)
    payment = Payment.objects.create(tenant=tenant, branch=branch, vendor=vendor, amount=amount, paid_at=when,
                                     mode='BANK_TRANSFER', currency='INR', reference_number='PAID-100')
    allocation = PaymentAllocation.objects.create(tenant=tenant, branch=branch, invoice=invoice, payment=payment, amount=amount)
    CompanyBook.objects.create(legal_company=company, starts_on=date(2026, 6, 1))
    FiscalPeriod.objects.create(tenant=tenant, legal_company=company, name='June', fiscal_year=2027,
                                period_start=date(2026, 6, 1), period_end=date(2026, 6, 30))
    cash = Account.objects.create(tenant=tenant, legal_company=company, code='100', name='Cash', account_type='ASSET')
    payable = Account.objects.create(tenant=tenant, legal_company=company, code='200', name='Payable',
                                     account_type='LIABILITY', allow_manual_entry=False)
    journal = create_journal_entry(tenant, branch, when, 'Historical payment', payment.reference_number,
        [{'account': payable, 'debit': amount}, {'account': cash, 'credit': amount}], source='PAYMENT', created_by=owner)
    # Synthetic historical entry from a pre-existing workflow integration.
    journal.source_object_type, journal.source_object_id = 'Payment', payment.pk
    journal.status, journal.fiscal_year = 'POSTED', 2027
    journal.book_company, journal.book_currency = company, company.currency
    journal.save(_ledger_transition=True)
    actor = User.objects.create_user(username='workflow-recovery-staff', email='staff-recovery@example.test')
    platform = APIClient()
    authenticate_staff(platform, AdminStaff.objects.create(user=actor, role='SUPER_ADMIN'))
    if backup_format == 'json':
        export = platform.post('/api/v1/platform/tenant-business-exports',
            {'tenant_id': str(tenant.pk), 'confirm': True, 'idempotency_key': str(uuid4()), 'reason': 'Reviewed finance recovery snapshot'},
            format='json')
        assert export.status_code == 201, export.data
        export_id = export.data['id']
    else:
        settings.TENANT_ARCHIVES_PRIVATE_ROOT = tmp_path / 'erp'
        settings.TENANT_ARCHIVE_RESTORE_PRIVATE_ROOT = tmp_path / 'restore'
        archive = BulkJob.objects.create(tenant=tenant, created_by=actor, operation=tenant_archive.OPERATION,
            status=BulkJob.Status.COMMITTED, preview={'include_files': False}, preview_token=uuid4().hex,
            expires_at=timezone.now()+tenant_archive.RETENTION)
        tenant_archive.generate_archive(archive.pk)
        monkeypatch.setattr(archive_restore.assemble_restore_archive, 'delay', archive_restore.assemble_restore_archive)
        monkeypatch.setattr(archive_restore.project_restore_archive, 'delay', archive_restore.project_restore_archive)
        with django_capture_on_commit_callbacks(execute=True):
            opened = platform.post('/api/v1/platform/archive-restore-sources', {'tenant_id': str(tenant.pk),
                'archive_id': str(archive.pk), 'reason': 'Verify the workflow ZIP archive'}, format='json')
        assert opened.status_code == 202, opened.data
        zip_source = f'/api/v1/platform/archive-restore-sources/{opened.data["id"]}'
        status = platform.get(zip_source)
        assert status.data['status'] == 'COMPLETED', status.data
        export_id = None

    def from_backup(kind, selection):
        if backup_format == 'json':
            return {**selection, 'export_id': export_id}
        with django_capture_on_commit_callbacks(execute=True):
            projected = platform.post(f'{zip_source}/selection', {'kind': kind, 'selection': selection}, format='json')
        assert projected.status_code == 202, projected.data
        status = platform.get(f'{zip_source}/selection/{projected.data["id"]}')
        assert status.data['status'] == 'COMPLETED', status.data
        return {**selection, 'export_id': projected.data['id']}

    workflow = '/api/v1/platform/workflow-record-recovery'
    invoice_input = from_backup('workflow', {'kind': 'paid_invoice', 'record_id': str(invoice.pk), 'reason': 'Recover missing paid invoice'})
    receipt_input = from_backup('workflow', {'kind': 'goods_receipt', 'record_id': str(receipt.pk), 'reason': 'Recover accepted receipt'})
    journal_input = from_backup('journal', {'journal_id': str(journal.pk), 'reason': 'Recover payment journal as a draft'})
    assert platform.post(workflow, invoice_input, format='json').status_code == 400
    assert platform.post(workflow, receipt_input, format='json').status_code == 400

    JournalEntry._base_manager.filter(pk=journal.pk).delete()
    PaymentAllocation.objects.filter(pk=allocation.pk).delete()
    Invoice.objects.filter(pk=invoice.pk).delete()
    GRN.objects.filter(pk=receipt.pk).delete()
    assert not UnifiedReconciliation.objects.filter(invoice_id=invoice.pk).exists()
    StockMovement.objects.filter(pk=movement.pk).update(is_reversed=True)
    assert platform.post(workflow, receipt_input, format='json').status_code == 400
    StockMovement.objects.filter(pk=movement.pk).update(is_reversed=False)
    with_existing_payment = platform.post(workflow, invoice_input, format='json')
    assert with_existing_payment.status_code == 200 and with_existing_payment.data['payment_count'] == 0
    Payment.objects.filter(pk=payment.pk).delete()
    assert platform.post(workflow, {**invoice_input, 'confirm': True,
        'fingerprint': with_existing_payment.data['fingerprint']}, format='json').status_code == 409
    for request in (invoice_input, receipt_input):
        preview = platform.post(workflow, request, format='json')
        assert preview.status_code == 200, preview.data
        if request is invoice_input:
            assert preview.data['payment_count'] == 1
        assert platform.post(workflow, {**request, 'confirm': True, 'fingerprint': '0'*64}, format='json').status_code == 409
        apply = {**request, 'confirm': True, 'fingerprint': preview.data['fingerprint']}
        response = platform.post(workflow, apply, format='json')
        assert response.status_code == 201, response.data
        assert platform.post(workflow, apply, format='json').status_code == 200
    assert Invoice.objects.get(pk=invoice.pk).payment_status == 'PAID'
    assert InvoiceLine.objects.get(pk=line.pk).taxable_value == amount
    assert PaymentAllocation.objects.get(pk=allocation.pk).payment_id == payment.pk
    assert Payment.objects.count() == 1 and not PayoutInstruction.objects.exists()
    assert not UnifiedReconciliation.objects.filter(invoice_id=invoice.pk).exists()
    assert GRNLine.objects.get(pk=receipt_line.pk).quantity_received == Decimal('5')
    assert list(StockMovement.objects.values_list('id', flat=True)) == [movement.pk]

    path = '/api/v1/platform/journal-recovery'
    preview = platform.post(path, journal_input, format='json')
    assert preview.status_code == 200, preview.data
    restored = platform.post(path, {**journal_input, 'confirm': True, 'fingerprint': preview.data['fingerprint']}, format='json')
    assert restored.status_code == 201, restored.data
    draft = JournalEntry.objects.get(pk=journal.pk)
    with pytest.raises(ValidationError, match='owner approval'):
        draft.post(owner)
    workspace = APIClient()
    workspace.force_authenticate(owner)
    workspace.credentials(HTTP_X_WORKSPACE=tenant.workspace_key)
    books = f'/api/v1/accounting/companies/{company.pk}/books'
    owner_preview = workspace.get(books, {'section': 'recovered'}).data['results'][0]
    post = {'action': 'post_recovered', 'journal_id': str(draft.pk), 'confirm': True,
            'fingerprint': owner_preview['fingerprint'], 'reason': 'Verify historical source and post'}
    Payment.objects.filter(pk=payment.pk).update(reference_number='CHANGED')
    assert workspace.post(books, post, format='json').status_code == 400
    Payment.objects.filter(pk=payment.pk).update(reference_number='PAID-100')
    response = workspace.post(books, post, format='json')
    assert response.status_code == 201, response.data
    draft.refresh_from_db()
    assert (draft.status, draft.book_currency, draft.source_object_id) == ('POSTED', 'INR', payment.pk)
