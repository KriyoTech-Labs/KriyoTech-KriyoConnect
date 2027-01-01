import uuid
from datetime import date
from decimal import Decimal
import pytest
from django.db import connection, transaction, DatabaseError
from rest_framework.test import APIClient
from accounts.models import Membership, User
from tenants.models import Branch, LegalCompany, Tenant
from .models import Account, FiscalPeriod, HistoricalJournalEvidence, JournalEntry
from .services import create_journal_entry

pytestmark = pytest.mark.django_db


def test_company_cutover_period_posting_and_historical_evidence():
    tenant = Tenant.objects.create(name='Company books test', workspace_key='book-workspace')
    company = LegalCompany.objects.create(tenant=tenant, name='First company', code='first')
    branch = Branch.objects.create(tenant=tenant, legal_company=company, code='first', name='First branch')
    user = User.objects.create_user(username='books-owner', email='books-owner@example.test')
    Membership.objects.create(tenant=tenant, user=user, role='OWNER')
    cash = Account.objects.create(tenant=tenant, branch=branch, code='100', name='Legacy cash', account_type='ASSET')
    income = Account.objects.create(tenant=tenant, branch=branch, code='400', name='Legacy income', account_type='REVENUE')
    old = create_journal_entry(tenant, branch, date(2026, 1, 1), 'Legacy', '', [
        {'account': cash, 'debit': Decimal('8.20')}, {'account': income, 'credit': Decimal('8.20')},
    ], source='IMPORT', created_by=user).post(user)
    client = APIClient()
    client.force_authenticate(user)
    client.credentials(HTTP_X_WORKSPACE=tenant.workspace_key)
    path = f'/api/v1/accounting/companies/{company.pk}/books'
    def act(action, **data):
        return client.post(path, {'action': action, 'reason': 'Reviewed company accounting configuration', **data}, format='json')

    new_cash = act('account', code='100', name='Cash', account_type='ASSET').data['id']
    new_income = act('account', code='400', name='Revenue', account_type='REVENUE').data['id']
    stamp = Account.objects.get(pk=new_income).updated_at.isoformat()
    assert act('update_account', account_id=new_income, name='Operating revenue', is_active=True, expected_updated_at=stamp).status_code == 201
    assert act('update_account', account_id=new_income, name='Stale account name', is_active=True, expected_updated_at=stamp).status_code == 409
    assert act('account', code='100', name='Duplicate', account_type='ASSET').status_code == 400
    period = act('period', name='FY26 P1', period_start='2026-04-01', period_end='2026-04-30', fiscal_year=2027).data['id']
    assert act('period', name='Overlap', period_start='2026-04-15', period_end='2026-05-10', fiscal_year=2027).status_code == 400
    assert act('activate', starts_on='2026-04-01', confirm=True).status_code == 201
    lines = [{'account_id': new_cash, 'debit': '12.34', 'credit': '0'}, {'account_id': new_income, 'credit': '12.34', 'debit': '0'}]
    posting = {'branch_id': str(branch.pk), 'date': '2026-04-02', 'description': 'Test posting', 'request_key': str(uuid.uuid4()), 'lines': lines}
    opening = {**posting, 'date': '2026-04-01', 'request_key': str(uuid.uuid4()), 'confirm': True,
               'evidence_reference': 'reviewed-opening-sheet-001'}
    assert act('opening', **opening).status_code == 201
    assert act('opening', **opening).status_code == 200
    assert act('opening', **{**opening, 'request_key': str(uuid.uuid4())}).status_code == 400
    posted = act('post', **posting)
    assert posted.status_code == 201, posted.data
    entry = JournalEntry.objects.get(pk=posted.data['id'])
    assert (entry.book_company_id, entry.fiscal_year) == (company.pk, 2027)
    assert act('post', **posting).data['id'] == posted.data['id']
    assert act('close', period_id=period, expected_status='OPEN').status_code == 201
    assert act('post', **{**posting, 'request_key': str(uuid.uuid4())}).status_code == 400
    assert FiscalPeriod.objects.get(pk=period).status == 'CLOSED'
    historical = f'/api/v1/accounting/companies/{company.pk}/historical-books'
    review = {'journal_id': str(old.pk), 'currency': company.currency}
    preview = client.get(historical, review)
    assert preview.status_code == 200, preview.data
    assert client.post(historical, {**review, 'fingerprint': preview.data['fingerprint'], 'evidence_reference': 'legacy-register-001', 'confirm': True}, format='json').status_code == 201
    old.refresh_from_db()
    assert not old.book_currency and old.historical_book_evidence.currency == company.currency
    report = client.get('/api/v1/accounting/company-activity', {'company': str(company.pk), 'start': '2026-01-01', 'end': '2026-04-30'})
    assert report.data['currencies'][0]['debit'] == '32.88'
    trial_balance = client.get(path, {'section': 'trial-balance', 'as_of': '2026-04-30'}).data
    assert trial_balance['count'] == 2
    assert [row['net'] for row in trial_balance['results']] == ['24.68', '-24.68']
    if connection.vendor == 'postgresql':
        with pytest.raises(DatabaseError, match='append-only'), transaction.atomic():
            HistoricalJournalEvidence.objects.filter(journal=old).update(currency='USD')
        with pytest.raises(DatabaseError, match='cannot overlap'), transaction.atomic():
            FiscalPeriod._base_manager.bulk_create([FiscalPeriod(tenant=tenant, legal_company=company,
                name='Raw overlap', period_start=date(2026, 4, 5), period_end=date(2026, 4, 15), fiscal_year=2027)])
