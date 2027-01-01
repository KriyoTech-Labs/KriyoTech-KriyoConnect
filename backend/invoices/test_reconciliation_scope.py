"""Read-only invoice health must not leak branches or round financial evidence."""
from decimal import Decimal
from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from accounts.models import BranchMembership, Membership, User
from invoices.models import Invoice
from tenants.models import Branch, Tenant
from vendors.models import Vendor


@pytest.fixture
def health_workspace(db):
    tenant = Tenant.objects.create(name='Invoice health', workspace_key='invoice-health')
    branch = tenant.branches.get(is_default=True)
    hidden = Branch.objects.create(tenant=tenant, code='hidden', name='Hidden branch')
    foreign = Tenant.objects.create(name='Foreign health', workspace_key='foreign-invoice-health')
    user = User.objects.create_user(username='health-finance', email='health-finance@example.test')
    membership = Membership.objects.create(tenant=tenant, user=user, role='FINANCE', branch_scope_enabled=True)
    BranchMembership.objects.create(membership=membership, branch=branch)
    vendor = Vendor.objects.create(tenant=tenant, name='Health supplier')
    client = APIClient()
    client.force_authenticate(user)
    client.credentials(HTTP_X_WORKSPACE=tenant.workspace_key)
    return SimpleNamespace(tenant=tenant, branch=branch, hidden=hidden, foreign=foreign, vendor=vendor, client=client)


def source(s, number, *, branch=None, total='100.00', difference='0', status='REVIEW_REQUIRED', locked=True):
    row = Invoice.objects.create(tenant=s.tenant, branch=branch or s.branch, vendor=s.vendor,
        invoice_number=number, taxable_total=Decimal(total), invoice_total=Decimal(total), status=status)
    # Legacy source discrepancies must be readable without weakening save/approval validation.
    updates = {'taxable_total': Decimal(total) + Decimal(difference)}
    if not locked:
        updates['financial_locked_at'] = None
    Invoice.objects.filter(pk=row.pk).update(**updates)
    return row


def test_health_detail_enforces_branch_tenant_and_vendor_ownership(health_workspace):
    s = health_workspace
    visible = source(s, 'VISIBLE')
    hidden = source(s, 'HIDDEN', branch=s.hidden)
    foreign = Invoice.objects.create(tenant=s.foreign, invoice_number='FOREIGN')
    for row in [hidden, foreign]:
        assert s.client.get(f'/api/v1/invoices/{row.pk}/reconciliation-status').status_code == 404
    foreign_vendor = Vendor.objects.create(tenant=s.foreign, name='Foreign supplier')
    Invoice.objects.filter(pk=visible.pk).update(vendor=foreign_vendor)
    result = s.client.get(f'/api/v1/invoices/{visible.pk}/reconciliation-status')
    assert result.status_code == 200
    assert result.data['vendor'] is None
    assert 'no-store' in result['Cache-Control']


def test_summary_and_dashboard_share_exact_tolerance_and_scope(health_workspace):
    s = health_workspace
    source(s, 'EXACT')
    boundary = source(s, 'BOUNDARY', difference='0.02')
    source(s, 'MISMATCH', difference='0.03')
    source(s, 'LOCKED', difference='0.03', status='APPROVED')
    source(s, 'LEGACY-UNLOCKED', difference='0.03', status='APPROVED', locked=False)
    source(s, 'HIDDEN', branch=s.hidden, difference='999')
    for path in ['/api/v1/invoices/reconciliation-status', '/api/v1/invoices/dashboard/invoices']:
        result = s.client.get(path)
        assert result.status_code == 200, result.data
        summary = result.data['summary']
        assert summary['total_invoices'] == 5
        assert summary['reconciled'] == 2
        assert summary['needs_attention'] == 2
        assert summary['problematic'] == 1
        assert summary['reconciliation_rate'] == 40.0
        assert 'HIDDEN' not in str(result.data)
    detail = s.client.get(f'/api/v1/invoices/{boundary.pk}/reconciliation-status')
    assert detail.data['reconciliation_status'] == 'reconciled'
    assert Decimal(detail.data['difference']) == Decimal('0.02')


def test_health_summary_preserves_large_decimal_evidence(health_workspace):
    s = health_workspace
    row = source(s, 'EXACT-CENTS', total='90071992547409.93', difference='0.03')
    result = s.client.get('/api/v1/invoices/reconciliation-status')
    assert result.status_code == 200
    top = next(item for item in result.data['top_discrepancies'] if item['invoice_id'] == str(row.pk))
    assert top['invoice_total'] == '90071992547409.93'
    assert top['calculated'] == '90071992547409.96'
    assert top['difference'] == '0.03'


def test_health_payload_is_bounded_but_summary_counts_all_rows(health_workspace):
    s = health_workspace
    Invoice.objects.bulk_create([Invoice(tenant=s.tenant, branch=s.branch, vendor=s.vendor,
        invoice_number=f'BULK-{index}', invoice_total=Decimal('100'), taxable_total=Decimal('100'))
        for index in range(205)])
    for path, rows_key in [('/api/v1/invoices/reconciliation-status', 'invoices'),
                           ('/api/v1/invoices/dashboard/invoices', 'top_discrepancies')]:
        response = s.client.get(path)
        assert response.status_code == 200
        assert response.data['summary']['total_invoices'] == 205
        assert response.data['summary']['reconciled'] == 205
        assert len(response.data[rows_key]) <= 200
