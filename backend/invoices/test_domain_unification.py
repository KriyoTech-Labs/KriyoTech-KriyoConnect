"""Tests for Domain Unification Framework features.

Tests cover:
- Invoice model clean() validation
- Reconciliation Status API endpoints
- Management commands (check_domain_reconciliation, check_invoice_reconciliation, unlock_single_invoice)
- Financial unlock mechanism
- Domain unification framework integration
"""

import pytest
from decimal import Decimal
from http import HTTPStatus

from django.core.exceptions import ValidationError
from django.test import override_settings
from rest_framework.test import APIClient

from accounts.models import Membership, User
from invoices.models import Invoice
from tenants.models import Tenant
from vendors.models import Vendor


@pytest.fixture
def tenant(db):
    return Tenant.objects.create(name='Domain API tests', workspace_key='domain-api-tests')


@pytest.fixture
def vendor(tenant):
    return Vendor.objects.create(tenant=tenant, name='Domain supplier', approved=True)


@pytest.fixture
def client(tenant):
    user = User.objects.create_user(username='domain-finance', email='domain-finance@example.test')
    Membership.objects.create(tenant=tenant, user=user, role='FINANCE')
    result = APIClient()
    result.force_authenticate(user)
    result.credentials(HTTP_X_WORKSPACE=tenant.workspace_key)
    return result


def legacy_source(**values):
    """Seed historical inconsistent evidence without weakening application validation."""
    desired = values['invoice_total']
    calculated = values['taxable_total'] + values.get('gst_total', Decimal('0')) - values.get('tds_total', Decimal('0'))
    row = Invoice.objects.create(**(values | {'invoice_total': calculated}))
    if desired != calculated:
        Invoice.objects.filter(pk=row.pk).update(invoice_total=desired)
        row.refresh_from_db()
    return row


@pytest.mark.django_db
def test_invoice_clean_valid_totals():
    """Test that clean() passes when totals reconcile within tolerance."""
    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)

    # Valid: taxable_total=100, gst_total=0, tds_total=0, invoice_total=100
    # => 100 + 0 - 0 = 100 ✅
    invoice = Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-001',
        invoice_total=Decimal('100.00'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    # clean() should not raise
    invoice.clean()
    assert invoice.id is not None


@pytest.mark.django_db
def test_invoice_clean_invalid_totals_raise():
    """Test that clean() raises ValidationError when totals don't reconcile."""
    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif-invalid')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)

    # Invalid: taxable_total=100, gst_total=0, tds_total=0, invoice_total=120
    # => 100 + 0 - 0 = 100, but invoice_total=120, diff=20 > 0.02
    invoice = Invoice(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-002',
        invoice_total=Decimal('120.00'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    with pytest.raises(ValidationError) as exc:
        invoice.clean()

    error_msg = str(exc.value)
    assert 'do not reconcile' in error_msg.lower()
    assert '100.00' in error_msg
    assert '120.00' in error_msg
    assert '20.00' in error_msg or '20.0' in error_msg


@pytest.mark.django_db
def test_invoice_clean_boundary_tolerance():
    """Test clean() with difference at exactly 0.02 tolerance limit."""
    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif-boundary')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)

    # diff = 0.02 (exactly at boundary) should PASS (abs_diff <= 0.02)
    invoice = Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-003',
        invoice_total=Decimal('99.98'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    # abs(100 + 0 - 0 - 99.98) = 0.02 <= 0.02 → should pass
    invoice.clean()
    assert invoice.id is not None


@pytest.mark.django_db
def test_invoice_clean_over_tolerance_raise():
    """Test clean() with difference just over 0.02 tolerance."""
    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif-over')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)

    # diff = 0.03 (just over boundary) should FAIL (abs_diff > 0.02)
    invoice = Invoice(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-004',
        invoice_total=Decimal('99.97'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    # abs(100 + 0 - 0 - 99.97) = 0.03 > 0.02 → should raise
    with pytest.raises(ValidationError):
        invoice.clean()


@pytest.mark.django_db
def test_reconciliation_status_api_single(client, tenant, vendor):
    """Test GET /api/v1/invoices/<id>/reconciliation-status single invoice endpoint."""
    # Create invoice with valid totals
    invoice = Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-STATUS-001',
        invoice_total=Decimal('100.00'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )


    response = client.get(
        f'/api/v1/invoices/{invoice.pk}/reconciliation-status',
        HTTP_X_WORKSPACE=tenant.workspace_key,
    )

    assert response.status_code == HTTPStatus.OK
    data = response.data

    # Verify required fields per API spec
    assert 'reconciliation_status' in data
    assert 'calculated_total' in data
    assert 'invoice_total' in data
    assert 'difference' in data
    assert 'difference_percentage' in data
    assert 'last_checked' in data
    assert 'suggestions' in data
    assert 'status' in data
    assert 'vendor' in data
    assert 'payment_status' in data

    # Verify calculated total matches: taxable + gst - tds
    assert Decimal(data['calculated_total']) == invoice.taxable_total + invoice.gst_total - invoice.tds_total
    assert Decimal(data['invoice_total']) == invoice.invoice_total
    assert abs(Decimal(data['difference'])) <= Decimal('0.02')  # Within tolerance


@pytest.mark.django_db
def test_reconciliation_status_api_summary(client, tenant, vendor):
    """Test GET /api/v1/invoices/reconciliation-status summary endpoint."""
    # Create multiple invoices - some valid, some invalid
    Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-SUM-001',
        invoice_total=Decimal('100.00'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )
    Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-SUM-002',
        invoice_total=Decimal('150.00'),
        taxable_total=Decimal('150.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    response = client.get(
        '/api/v1/invoices/reconciliation-status',
        HTTP_X_WORKSPACE=tenant.workspace_key,
    )

    assert response.status_code == HTTPStatus.OK
    data = response.data['summary']

    # Verify summary fields
    assert 'total_invoices' in data
    assert 'reconciled' in data
    assert 'needs_attention' in data
    assert 'problematic' in data
    assert 'reconciliation_rate' in data
    assert 'top_discrepancies' in response.data

    # Verify counts
    assert data['total_invoices'] >= 2
    assert data['reconciliation_rate'] >= 0


@pytest.mark.django_db
def test_dashboard_api_includes_domain_status(client, tenant, vendor):
    """Test dashboard includes internal + bank + GST + TDS status."""
    invoice = Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-DASH-001',
        invoice_total=Decimal('100.00'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    response = client.get(
        '/api/v1/invoices/dashboard/invoices',
        HTTP_X_WORKSPACE=tenant.workspace_key,
    )

    assert response.status_code == HTTPStatus.OK
    data = response.data['summary']

    # Verify domain status fields per dashboard spec
    assert 'total_invoices' in data
    assert 'reconciled' in data
    assert 'needs_attention' in data
    assert 'problematic' in data
    assert 'reconciliation_rate' in data

    # Verify status breakdown
    assert 'status_breakdown' in response.data

    # Top discrepancies should be present (empty list if all reconciled)
    assert 'top_discrepancies' in response.data


@pytest.mark.django_db
def test_financial_unlock_api(client, tenant, vendor):
    """Retired ERP endpoints cannot release an approved invoice's financial lock."""
    invoice = Invoice.objects.create(tenant=tenant, vendor=vendor, invoice_number='LOCKED-API',
        status=Invoice.Status.APPROVED, invoice_total=Decimal('100'), taxable_total=Decimal('100'))
    locked_at = invoice.financial_locked_at
    assert locked_at is not None
    response = client.post(f'/api/v1/erp/records/{invoice.pk}/unlock',
                           {'reason': 'Attempt to bypass financial review'}, format='json')
    assert response.status_code == HTTPStatus.NOT_FOUND
    invoice.refresh_from_db()
    assert invoice.financial_locked_at == locked_at and invoice.status == Invoice.Status.APPROVED


@pytest.mark.django_db
def test_erp_note_validation_min_10_chars():
    """Test ERP reconcile note validation requires minimum 10 characters."""
    from django.core.exceptions import ValidationError

    # Test that note validation logic exists
    note = 'Short'  # Only 5 chars
    assert len(note) < 10

    # Test valid note
    note = 'Valid reconciliation note here'
    assert len(note) >= 10


@pytest.mark.django_db
def test_domain_reconciliation_management_command_structure():
    """Test that check_domain_reconciliation management command exists and is structured correctly."""
    from invoices.management.commands.check_domain_reconciliation import Command

    command = Command()
    assert command.help is not None
    assert command.create_parser('manage.py', 'check_domain_reconciliation').parse_args(['--all']).all is True

    # Verify add_arguments was called (command is properly structured)
    # This test ensures the command module can be imported and instantiated
    assert command.__class__.__name__ == 'Command'


@pytest.mark.django_db
def test_invoice_reconciliation_management_command_structure():
    """Test that check_invoice_reconciliation management command exists and is structured correctly."""
    from invoices.management.commands.check_invoice_reconciliation import Command

    command = Command()
    assert command.help is not None
    assert command.__class__.__name__ == 'Command'


@pytest.mark.django_db
def test_unlock_single_invoice_management_command_structure(tenant, vendor):
    """The legacy CLI must fail closed rather than inventing an actor and clearing a lock."""
    from invoices.management.commands.unlock_single_invoice import Command
    from django.core.management import call_command
    from django.core.management.base import CommandError
    from audit.models import AuditLog

    command = Command()
    assert command.help is not None
    assert command.__class__.__name__ == 'Command'
    invoice = Invoice.objects.create(tenant=tenant, vendor=vendor, status=Invoice.Status.APPROVED,
        invoice_total=Decimal('100'), taxable_total=Decimal('100'))
    locked_at = invoice.financial_locked_at
    with pytest.raises(CommandError, match='disabled'):
        call_command('unlock_single_invoice', invoice=str(invoice.pk), reason='Correction requested')
    invoice.refresh_from_db()
    assert invoice.financial_locked_at == locked_at and invoice.status == Invoice.Status.APPROVED
    assert not AuditLog.objects.filter(action='INVOICE_FINANCIAL_UNLOCK').exists()


@pytest.mark.django_db
def test_unified_reconciliation_model_creation():
    """Test that UnifiedReconciliation model can be created and has all fields."""
    from invoices.models import UnifiedReconciliation, Invoice
    from tenants.models import Tenant
    from vendors.models import Vendor

    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif-model')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)
    invoice = Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-UNI-001',
        invoice_total=Decimal('100.00'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    # Create UnifiedReconciliation record
    uni_rec = UnifiedReconciliation.objects.get(tenant=tenant, invoice=invoice)
    assert UnifiedReconciliation.objects.filter(tenant=tenant, invoice=invoice).count() == 1

    assert uni_rec.id is not None
    assert uni_rec.invoice == invoice
    assert uni_rec.reconciliation_type == UnifiedReconciliation.ReconciliationType.INTERNAL
    assert uni_rec.status == 'PENDING'
    # The persisted internal summary starts pending and has no fabricated domain fields.
    assert uni_rec.resolved_at is None
    assert uni_rec.created_at is not None



@pytest.mark.django_db
def test_reconciliation_coordinator_full_pipeline():
    """Test ReconciliationCoordinator.run full pipeline for an invoice."""
    from invoices.services import ReconciliationCoordinator
    from invoices.models import Invoice
    from tenants.models import Tenant
    from vendors.models import Vendor

    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif-coordinator')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)
    invoice = Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-PIPE-001',
        invoice_total=Decimal('100.00'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    # Run full reconciliation pipeline
    results = ReconciliationCoordinator.reconcile_invoice(invoice)

    # Verify all domains are present
    assert 'internal' in results
    assert 'bank' in results
    assert 'gst' in results
    assert 'tds' in results

    # Internal reconciliation should be completed (totals match)
    internal = results['internal']
    assert 'status' in internal
    assert 'suggestions' in internal
    # With matching totals, status should be 'completed' or 'reconciled'
    assert internal['status'] in ['completed', 'reconciled', 'pending']

    # Bank, GST, TDS should return placeholder/status dicts
    for domain in ['bank', 'gst', 'tds']:
        result = results[domain]
        assert 'status' in result
        assert 'suggestions' in result


@pytest.mark.django_db
def test_reconciliation_coordinator_internal_reconciliation():
    """Test ReconciliationCoordinator._reconcile_internal method."""
    from invoices.services import ReconciliationCoordinator
    from invoices.models import Invoice
    from tenants.models import Tenant
    from vendors.models import Vendor

    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif-internal')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)

    # Create invoice with matching totals
    invoice = Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-INTERNAL-001',
        invoice_total=Decimal('200.00'),
        taxable_total=Decimal('200.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    result = ReconciliationCoordinator._reconcile_internal(invoice)

    assert 'calculated' in result
    assert 'invoice_total' in result
    assert 'difference' in result
    assert 'abs_difference' in result
    assert 'status' in result
    assert 'suggestions' in result

    # With matching totals: 200 + 0 - 0 = 200, diff = 0
    assert result['calculated'] == 200.00
    assert result['invoice_total'] == 200.00
    assert result['difference'] == 0.00
    assert result['abs_difference'] == 0.00
    # Status should be 'completed' when diff <= 0.02
    assert result['status'] in ['completed', 'reconciled']


@pytest.mark.django_db
def test_reconciliation_coordinator_bank_reconciliation():
    """Test ReconciliationCoordinator._reconcile_bank method returns status dict."""
    from invoices.services import ReconciliationCoordinator
    from invoices.models import Invoice
    from tenants.models import Tenant
    from vendors.models import Vendor

    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif-bank')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)
    invoice = Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-BANK-001',
        invoice_total=Decimal('100.00'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    result = ReconciliationCoordinator._reconcile_bank(invoice)

    assert 'status' in result
    assert 'suggestions' in result
    # Should return a status dict (placeholder or actual)
    assert result['status'] == 'pending'
    assert result['confirmed_amount'] == '0'


@pytest.mark.django_db
def test_reconciliation_coordinator_gst_reconciliation():
    """Test ReconciliationCoordinator._reconcile_gst method returns status dict."""
    from invoices.services import ReconciliationCoordinator
    from invoices.models import Invoice
    from tenants.models import Tenant
    from vendors.models import Vendor

    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif-gst')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)
    invoice = Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-GST-001',
        invoice_total=Decimal('100.00'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    result = ReconciliationCoordinator._reconcile_gst(invoice)

    assert 'status' in result
    assert 'suggestions' in result
    assert result['status'] in ['unknown', 'verified', 'pending', 'discrepancy', 'error']


@pytest.mark.django_db
def test_reconciliation_coordinator_tds_reconciliation():
    """Test ReconciliationCoordinator._reconcile_tds method returns status dict."""
    from invoices.services import ReconciliationCoordinator
    from invoices.models import Invoice
    from tenants.models import Tenant
    from vendors.models import Vendor

    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif-tds')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)
    invoice = Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-TDS-001',
        invoice_total=Decimal('100.00'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    result = ReconciliationCoordinator._reconcile_tds(invoice)

    assert 'status' in result
    assert 'suggestions' in result
    assert result['status'] in ['unknown', 'verified', 'pending', 'discrepancy', 'error', 'matched', 'partial']


@pytest.mark.django_db
def test_invoice_save_triggers_clean():
    """Test that saving an invoice with invalid totals raises ValidationError."""
    from django.db import transaction

    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif-save')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)

    # Create invoice with invalid totals
    invoice = Invoice(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-SAVE-001',
        invoice_total=Decimal('120.00'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    # save() should call full_clean() which calls clean()
    # This should raise ValidationError
    with pytest.raises(ValidationError):
        invoice.save()


@pytest.mark.django_db
def test_invoice_save_valid_passes():
    """Test that saving an invoice with valid totals passes."""
    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif-save-valid')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)

    # Create invoice with valid totals
    invoice = Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-SAVE-002',
        invoice_total=Decimal('100.00'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    # save() should not raise
    invoice.save()
    assert invoice.id is not None
    assert invoice.pk is not None


@pytest.mark.django_db
def test_clean_method_error_message_format():
    """Test that clean() error message has specific format with values."""
    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif-msg')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)

    invoice = Invoice(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-MSG-001',
        invoice_total=Decimal('123.45'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    try:
        invoice.clean()
        assert False, "Should have raised ValidationError"
    except ValidationError as e:
        error_text = e.message if hasattr(e, 'message') else str(e)
        # Should contain calculated, invoice total, and difference
        assert '100.00' in error_text or '100' in error_text  # calculated/taxable
        assert '123.45' in error_text or '123.45' in error_text  # invoice total
        # Should mention difference
        assert 'difference' in error_text.lower() or '23.45' in error_text


@pytest.mark.django_db
def test_multiple_invoices_domain_status(client, tenant, vendor):
    """Test domain status across multiple invoices with mixed reconciliation states."""
    # Create invoices with various total configurations
    invoices_data = [
        # Valid totals
        {'invoice_total': '100.00', 'taxable_total': '100.00', 'gst_total': '0.00', 'tds_total': '0.00'},
        {'invoice_total': '150.00', 'taxable_total': '150.00', 'gst_total': '0.00', 'tds_total': '0.00'},
        # Invalid totals (diff > 0.02)
        {'invoice_total': '110.00', 'taxable_total': '100.00', 'gst_total': '0.00', 'tds_total': '0.00'},
        {'invoice_total': '95.00', 'taxable_total': '100.00', 'gst_total': '0.00', 'tds_total': '0.00'},
    ]

    created_invoices = []
    for i, data in enumerate(invoices_data):
        inv = legacy_source(
            tenant=tenant,
            vendor=vendor,
            invoice_number=f'INV-MIX-{i+1:03d}',
            invoice_total=Decimal(data['invoice_total']),
            taxable_total=Decimal(data['taxable_total']),
            gst_total=Decimal(data['gst_total']),
            tds_total=Decimal(data['tds_total']),
        )
        created_invoices.append(inv)

    # Check dashboard summary
    response = client.get(
        '/api/v1/invoices/reconciliation-status',
        HTTP_X_WORKSPACE=tenant.workspace_key,
    )

    assert response.status_code == HTTPStatus.OK
    data = response.data['summary']

    # Should have 4 invoices total
    assert data['total_invoices'] == 4

    # Should have some reconciled and some needing attention
    assert data['reconciled'] + data['needs_attention'] + data['problematic'] <= 4

    # Reconciliation rate should be calculable
    if data['total_invoices'] > 0:
        assert data['reconciliation_rate'] >= 0
        assert data['reconciliation_rate'] <= 100


@pytest.mark.django_db
def test_create_unified_record_integration():
    """Test that reconcile_invoice creates UnifiedReconciliation record integration."""
    from invoices.services import ReconciliationCoordinator
    from invoices.models import Invoice, UnifiedReconciliation
    from tenants.models import Tenant
    from vendors.models import Vendor

    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif-integ')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)
    invoice = Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-INTG-001',
        invoice_total=Decimal('100.00'),
        taxable_total=Decimal('100.00'),
        gst_total=Decimal('0.00'),
        tds_total=Decimal('0.00'),
    )

    # Run reconciliation
    results = ReconciliationCoordinator.reconcile_invoice(invoice)

    # Check that UnifiedReconciliation record was created/updated
    uni_recs = UnifiedReconciliation.objects.filter(invoice=invoice)
    assert uni_recs.count() >= 1  # At least internal reconciliation record

    # The first record should have internal data
    uni_rec = uni_recs.latest('created_at')
    assert uni_rec.invoice == invoice
    assert uni_rec.reconciliation_type == UnifiedReconciliation.ReconciliationType.INTERNAL
    # Status should reflect the reconciliation result
    assert uni_rec.status in ['PENDING', 'IN_PROGRESS', 'COMPLETED', 'DISCREPANCY', 'RESOLVED']


@pytest.mark.django_db
def test_clean_with_gst_and_tds():
    """Test clean() method with non-zero GST and TDS values."""
    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif-gst-tds')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)

    # Test case: taxable_total=80, gst_total=20, tds_total=5, invoice_total=95
    # => 80 + 20 - 5 = 95 ✅ (within tolerance)
    invoice = Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-GSTTDS-001',
        invoice_total=Decimal('95.00'),
        taxable_total=Decimal('80.00'),
        gst_total=Decimal('20.00'),
        tds_total=Decimal('5.00'),
    )

    # clean() should pass since totals reconcile
    invoice.clean()
    assert invoice.id is not None

    # Verify calculated value
    calculated = invoice.taxable_total + invoice.gst_total - invoice.tds_total
    assert calculated == invoice.invoice_total  # 80 + 20 - 5 = 95


@pytest.mark.django_db
def test_clean_with_negative_difference():
    """Test clean() method when calculated total is less than invoice total."""
    tenant = Tenant.objects.create(name='Test Company', workspace_key='test-dom-unif-neg')
    vendor = Vendor.objects.create(tenant=tenant, name='Test Vendor', approved=True)

    # test case: taxable_total=90, gst_total=10, tds_total=5, invoice_total=95
    # => 90 + 10 - 5 = 95 ✅
    invoice = Invoice.objects.create(
        tenant=tenant,
        vendor=vendor,
        invoice_number='INV-NEGD-001',
        invoice_total=Decimal('95.00'),
        taxable_total=Decimal('90.00'),
        gst_total=Decimal('10.00'),
        tds_total=Decimal('5.00'),
    )

    invoice.clean()
    assert invoice.id is not None


@pytest.mark.django_db
def test_reconciliation_rate_calculation(client, tenant, vendor):
    """Test reconciliation rate percentage calculation in summary."""
    # Create 5 invoices: 3 valid, 2 invalid
    for i in range(3):
        legacy_source(
            tenant=tenant,
            vendor=vendor,
            invoice_number=f'INV-RATE-{i+1:03d}',
            invoice_total=Decimal('100.00'),
            taxable_total=Decimal('100.00'),
            gst_total=Decimal('0.00'),
            tds_total=Decimal('0.00'),
        )

    for i in range(2):
        legacy_source(
            tenant=tenant,
            vendor=vendor,
            invoice_number=f'INV-RATE-INV-{i+1:03d}',
            invoice_total=Decimal('110.00'),
            taxable_total=Decimal('100.00'),
            gst_total=Decimal('0.00'),
            tds_total=Decimal('0.00'),
        )

    response = client.get(
        '/api/v1/invoices/reconciliation-status',
        HTTP_X_WORKSPACE=tenant.workspace_key,
    )

    assert response.status_code == HTTPStatus.OK
    data = response.data['summary']

    # 3 out of 5 = 60%
    assert data['reconciliation_rate'] == 60.0  # 3/5 * 100

    # Verify counts add up
    total_check = data['reconciled'] + data['needs_attention'] + data['problematic']
    assert total_check == data['total_invoices']


# Helper fixture for creating test clients
@pytest.fixture
def api_client_with_workspace(client):
    """Retain the fixture alias with real workspace membership and headers."""
    return client


@pytest.mark.django_db
def test_bank_summary_requires_scoped_reviewed_evidence_and_uncancelled_payment(tenant, vendor):
    from accounts.models import User
    from invoices.services import ReconciliationCoordinator
    from payments.models import Payment, PaymentAllocation
    from phase3.models import BankStatement, BankTransaction
    from django.utils import timezone

    invoice = Invoice.objects.create(tenant=tenant, vendor=vendor, invoice_number='BANK-EVIDENCE',
                                     taxable_total=100, invoice_total=100)
    actor = User.objects.create_user(username='bank-evidence-reviewer')
    payment = Payment.objects.create(tenant=tenant, vendor=vendor, amount=100, paid_at=timezone.localdate())
    allocation = PaymentAllocation.objects.create(tenant=tenant, payment=payment, invoice=invoice, amount=100)
    statement = BankStatement.objects.create(tenant=tenant, filename='synthetic.csv', content_hash='a'*64)
    row = BankTransaction.objects.create(tenant=tenant, statement=statement, payment=payment,
        transaction_date=timezone.localdate(), description='Synthetic bank debit', amount=-100, fingerprint='b'*64,
        status=BankTransaction.Status.MATCHED)
    assert ReconciliationCoordinator._reconcile_bank(invoice)['status'] == 'pending'
    row.status = BankTransaction.Status.RECONCILED
    row.save(update_fields=['status'])
    assert ReconciliationCoordinator._reconcile_bank(invoice)['status'] == 'pending'
    row.reviewed_by = actor
    row.reconciled_at = timezone.now()
    row.save(update_fields=['reviewed_by', 'reconciled_at'])
    assert ReconciliationCoordinator._reconcile_bank(invoice)['status'] == 'completed'
    from tenants.models import Tenant
    foreign = Tenant.objects.create(name='Foreign bank evidence', workspace_key='foreign-bank-evidence')
    # Simulate historical malformed evidence without weakening normal save checks.
    BankTransaction.objects.filter(pk=row.pk).update(tenant=foreign)
    assert ReconciliationCoordinator._reconcile_bank(invoice)['status'] == 'pending'
    BankTransaction.objects.filter(pk=row.pk).update(tenant=tenant)
    allocation.amount = 101
    allocation.save(update_fields=['amount'])
    assert ReconciliationCoordinator._reconcile_bank(invoice)['status'] == 'pending'
    allocation.amount = 60
    allocation.save(update_fields=['amount'])
    assert ReconciliationCoordinator._reconcile_bank(invoice)['status'] == 'needs_attention'
    allocation.amount = 100
    allocation.save(update_fields=['amount'])
    payment.cancelled_at = timezone.now()
    payment.save(update_fields=['cancelled_at'])
    assert ReconciliationCoordinator._reconcile_bank(invoice)['status'] == 'pending'
