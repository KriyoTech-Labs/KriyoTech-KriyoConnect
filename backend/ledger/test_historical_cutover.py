from datetime import date
from decimal import Decimal
import uuid

import pytest
from rest_framework.test import APIClient

from accounts.models import Membership, User
from tenants.models import Branch, LegalCompany, Tenant
from .models import Account, CompanyBook, FiscalPeriod, JournalEntry
from .services import create_journal_entry


@pytest.mark.django_db
def test_reviewed_opening_requires_classification_exact_mapping_and_confirmation():
    tenant = Tenant.objects.create(name='Cutover customer', workspace_key='cutover-customer')
    owner = User.objects.create_user(email='cutover@example.test', username='cutover-owner')
    Membership.objects.create(tenant=tenant, user=owner, role='OWNER')
    company = LegalCompany.objects.create(tenant=tenant, code='main', name='Company')
    branch = Branch.objects.create(tenant=tenant, legal_company=company, name='Office', code='office')
    old_cash = Account.objects.create(tenant=tenant, branch=branch, code='100', name='Legacy cash', account_type='ASSET')
    old_equity = Account.objects.create(tenant=tenant, branch=branch, code='300', name='Legacy equity', account_type='EQUITY')
    cash = Account.objects.create(tenant=tenant, legal_company=company, code='100', name='Cash', account_type='ASSET')
    equity = Account.objects.create(tenant=tenant, legal_company=company, code='300', name='Equity', account_type='EQUITY')
    historical = create_journal_entry(tenant, branch, date(2026, 3, 15), 'Imported opening', '', [
        {'account': old_cash, 'debit': Decimal('100.01')}, {'account': old_equity, 'credit': Decimal('100.01')},
    ], source='IMPORT', created_by=owner).post(owner)
    CompanyBook.objects.create(legal_company=company, starts_on=date(2026, 4, 1))
    FiscalPeriod.objects.create(tenant=tenant, legal_company=company, name='April', fiscal_year=2027,
                               period_start=date(2026, 4, 1), period_end=date(2026, 4, 30))
    client = APIClient()
    client.force_authenticate(owner)
    client.credentials(HTTP_X_WORKSPACE=tenant.workspace_key)
    path = f'/api/v1/accounting/companies/{company.pk}'
    assert client.get(path+'/historical-opening').status_code == 400
    review = {'journal_id': str(historical.pk), 'currency': company.currency}
    preflight = client.get(path+'/historical-books', review)
    assert client.post(path+'/historical-books', {**review, 'fingerprint': preflight.data['fingerprint'],
        'evidence_reference': 'legacy-register-001', 'confirm': True}, format='json').status_code == 201
    assert len(client.get(path+'/historical-opening').data['accounts']) == 2
    payload = {'branch_id': str(branch.pk), 'request_key': str(uuid.uuid4()), 'reason': 'Match legacy cutover trial balance',
               'evidence_reference': 'closing-trial-001', 'mapping': [
                   {'source': str(old_cash.pk), 'target': str(cash.pk), 'expected_net': '100.01'},
                   {'source': str(old_equity.pk), 'target': str(equity.pk), 'expected_net': '-100.01'}]}
    path += '/historical-opening'
    incorrect = {**payload, 'mapping': [{**payload['mapping'][0], 'expected_net': '100.02'}, payload['mapping'][1]]}
    assert client.post(path, incorrect, format='json').status_code == 400
    preview = client.post(path, payload, format='json')
    assert preview.status_code == 200, preview.data
    assert JournalEntry.objects.count() == 1
    assert client.post(path, {**payload, 'confirm': True, 'fingerprint': '0'*64}, format='json').status_code == 409
    commit = {**payload, 'confirm': True, 'fingerprint': preview.data['fingerprint']}
    result = client.post(path, commit, format='json')
    assert result.status_code == 201, result.data
    assert client.post(path, commit, format='json').data['journal_id'] == result.data['journal_id']
    assert JournalEntry.objects.get(pk=result.data['journal_id']).total_debit == Decimal('100.01')
    historical.refresh_from_db()
    assert historical.book_company_id is None and JournalEntry.objects.count() == 2
