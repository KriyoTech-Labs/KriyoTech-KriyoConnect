from datetime import date
from decimal import Decimal
from http import HTTPStatus

import pytest
from rest_framework.test import APIClient

from accounts.models import BranchMembership, Membership, User
from inventory.models import StockBalance, StockItem
from ledger.models import JournalEntry
from tenants.models import Branch, Tenant


@pytest.mark.django_db
def test_warehouse_search_and_balances_respect_tenant_and_branch_scope():
    tenant = Tenant.objects.create(name='Warehouse test', workspace_key='warehouse-test')
    other_tenant = Tenant.objects.create(name='Other warehouse', workspace_key='warehouse-other')
    main = tenant.branches.get(is_default=True)
    other = Branch.objects.create(tenant=tenant, name='Other depot', code='other')
    user = User.objects.create_user(username='store-register')
    membership = Membership.objects.create(
        user=user, tenant=tenant, role=Membership.Role.STORE, branch_scope_enabled=True
    )
    BranchMembership.objects.create(membership=membership, branch=main)
    item = StockItem.objects.create(tenant=tenant, branch=main, code='A1', name='Oil filter')
    StockItem.objects.create(tenant=tenant, branch=other, code='B1', name='Air filter')
    StockItem.objects.create(tenant=other_tenant, code='C1', name='Other filter')
    StockBalance.objects.create(tenant=tenant, branch=main, stock_item=item, quantity_on_hand=Decimal('8.25'))
    client = APIClient()
    client.force_authenticate(user=user)

    items = client.get('/api/v1/warehouse/items', {'search': 'filter'}, HTTP_X_WORKSPACE=tenant.workspace_key)
    assert items.status_code == HTTPStatus.OK
    assert [row['code'] for row in items.data['results']] == ['A1']
    balance = client.get(
        '/api/v1/warehouse/balances', HTTP_X_WORKSPACE=tenant.workspace_key, HTTP_X_BRANCH=str(main.id)
    )
    assert balance.status_code == HTTPStatus.OK
    assert balance.data['results'][0]['quantity_available'] == '8.250000'
    assert (
        client.get(
            '/api/v1/warehouse/items', HTTP_X_WORKSPACE=tenant.workspace_key, HTTP_X_BRANCH=str(other.id)
        ).status_code
        == HTTPStatus.FORBIDDEN
    )
    assert (
        client.get('/api/v1/accounting/accounts', HTTP_X_WORKSPACE=tenant.workspace_key).status_code
        == HTTPStatus.FORBIDDEN
    )


@pytest.mark.django_db
def test_accounting_returns_exact_decimal_totals_and_cannot_post():
    tenant = Tenant.objects.create(name='Ledger test', workspace_key='ledger-test')
    user = User.objects.create_user(username='ledger-register')
    Membership.objects.create(user=user, tenant=tenant, role=Membership.Role.FINANCE)
    JournalEntry.objects.create(
        tenant=tenant,
        entry_number='JE-001',
        date=date(2026, 1, 1),
        description='Opening journal',
        period='2026-01',
        fiscal_year=2026,
        total_debit=Decimal('90071992547409.93'),
        total_credit=Decimal('90071992547409.93'),
    )
    client = APIClient()
    client.force_authenticate(user=user)

    response = client.get('/api/v1/accounting/journal', HTTP_X_WORKSPACE=tenant.workspace_key)
    assert response.status_code == HTTPStatus.OK
    assert response.data['results'][0]['total_debit'] == '90071992547409.93'
    assert (
        client.post('/api/v1/accounting/journal', {}, format='json', HTTP_X_WORKSPACE=tenant.workspace_key).status_code
        == HTTPStatus.METHOD_NOT_ALLOWED
    )


@pytest.mark.django_db
def test_company_activity_scopes_entries_and_excludes_unrecorded_currency():
    from ledger.models import Account
    from ledger.services import create_journal_entry, create_reversing_entry
    from tenants.models import LegalCompany

    tenant = Tenant.objects.create(name='Company books', workspace_key='company-books')
    user = User.objects.create_user(username='company-finance')
    membership = Membership.objects.create(user=user, tenant=tenant, role='FINANCE')
    company = LegalCompany.objects.create(tenant=tenant, name='Dollar books', code='usd', currency='USD')
    other = LegalCompany.objects.create(tenant=tenant, name='Euro books', code='eur', currency='EUR')
    branch = Branch.objects.create(tenant=tenant, name='Dollar branch', code='usd', legal_company=company)
    other_branch = Branch.objects.create(tenant=tenant, name='Euro branch', code='eur', legal_company=other)
    entries = []
    for current, source in [(branch, 'MANUAL'), (other_branch, 'MANUAL'), (branch, 'IMPORT')]:
        cash, _ = Account.objects.get_or_create(tenant=tenant, branch=current, code='1000', defaults={'name': 'Cash', 'account_type': 'ASSET'})
        income, _ = Account.objects.get_or_create(tenant=tenant, branch=current, code='4000', defaults={'name': 'Income', 'account_type': 'REVENUE'})
        entry = create_journal_entry(tenant, current, date(2026, 1, 10), 'Sale', '', [
            {'account': cash, 'debit': Decimal('12.34')}, {'account': income, 'credit': Decimal('12.34')},
        ], source=source, created_by=user)
        entry.post(user)
        entries.append(entry)
    reversal = create_reversing_entry(entries[0], user, 'Reviewed correction', posting_date=date(2026, 1, 11))
    assert (reversal.book_company_id, reversal.book_currency) == (company.pk, 'USD')
    assert entries[2].book_currency == ''
    from django.db import DatabaseError, connection, transaction
    if connection.vendor == 'postgresql':
        with pytest.raises(DatabaseError, match='book identity is immutable'), transaction.atomic():
            JournalEntry._base_manager.filter(pk=entries[0].pk).update(book_currency='EUR')
    membership.branch_scope_enabled = True
    membership.save(update_fields=['branch_scope_enabled'])
    BranchMembership.objects.create(membership=membership, branch=branch)
    client = APIClient()
    client.force_authenticate(user=user)
    headers = {'HTTP_X_WORKSPACE': tenant.workspace_key}
    assert client.get('/api/v1/accounting/companies', **headers).data['count'] == 1
    params = {'company': str(company.pk), 'start': '2026-01-01', 'end': '2026-01-31'}
    report = client.get('/api/v1/accounting/company-activity', params, **headers)
    assert report.status_code == 200
    assert report.data['unrecorded_entries'] == 1
    assert report.data['currencies'] == [{'currency': 'USD', 'entries': 2, 'debit': '24.68', 'credit': '24.68'}]
    assert client.get('/api/v1/accounting/company-activity', {**params, 'company': str(other.pk)}, **headers).status_code == 404
    assert client.get(f'/api/v1/accounting/journal/{entries[1].pk}', {'company': str(company.pk)}, **headers).status_code == 404
