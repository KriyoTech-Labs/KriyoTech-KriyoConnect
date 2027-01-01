from datetime import date
from decimal import Decimal
import uuid

import pytest
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from accounts.models import Membership, User
from ledger.models import Account, CompanyBook, FiscalPeriod, JournalEntry
from ledger.services import create_journal_entry
from tenants.models import Branch, LegalCompany, Tenant
from .models import AdminStaff
from .test_helpers import authenticate_staff


@pytest.mark.django_db
def test_missing_manual_journal_is_recovered_as_original_draft_then_posted_by_owner():
    tenant = Tenant.objects.create(name='Journal customer', workspace_key='journal-recovery-customer')
    owner = User.objects.create_user(email='journal-owner@example.test', username='journal-owner')
    Membership.objects.create(tenant=tenant, user=owner, role='OWNER')
    company = LegalCompany.objects.create(tenant=tenant, code='main', name='Company')
    branch = Branch.objects.create(tenant=tenant, legal_company=company, name='Office', code='office')
    cash = Account.objects.create(tenant=tenant, legal_company=company, code='100', name='Cash', account_type='ASSET')
    equity = Account.objects.create(tenant=tenant, legal_company=company, code='300', name='Equity', account_type='EQUITY')
    CompanyBook.objects.create(legal_company=company, starts_on=date(2026, 4, 1))
    FiscalPeriod.objects.create(tenant=tenant, legal_company=company, name='April', fiscal_year=2027,
                               period_start=date(2026, 4, 1), period_end=date(2026, 4, 30))
    original = create_journal_entry(tenant, branch, date(2026, 4, 15), 'Restorable manual journal', '', [
        {'account': cash, 'debit': Decimal('25.01')}, {'account': equity, 'credit': Decimal('25.01')},
    ], created_by=owner).post(owner)
    staff = AdminStaff.objects.create(user=User.objects.create_user(email='journal-staff@example.test', username='journal-staff'), role='SUPER_ADMIN')
    platform = APIClient()
    authenticate_staff(platform, staff)
    exported = platform.post('/api/v1/platform/accounting-exports', {'tenant_id': str(tenant.pk),
        'idempotency_key': str(uuid.uuid4()), 'reason': 'Review journal recovery export', 'confirm': True}, format='json')
    assert exported.status_code == 201
    path = '/api/v1/platform/journal-recovery'
    request = {'export_id': exported.data['id'], 'journal_id': str(original.pk), 'reason': 'Recover missing manual entry'}
    assert platform.post(path, request, format='json').status_code == 400
    # Simulate data loss using synthetic test records and the base manager.
    JournalEntry._base_manager.filter(pk=original.pk).delete()
    client = APIClient()
    client.force_authenticate(owner)
    client.credentials(HTTP_X_WORKSPACE=tenant.workspace_key)
    books = f'/api/v1/accounting/companies/{company.pk}/books'
    preview = platform.post(path, request, format='json')
    assert preview.status_code == 200, preview.data
    assert not JournalEntry.objects.exists()
    assert platform.post(path, {**request, 'confirm': True, 'fingerprint': '0'*64}, format='json').status_code == 409
    result = platform.post(path, {**request, 'confirm': True, 'fingerprint': preview.data['fingerprint']}, format='json')
    assert result.status_code == 201, result.data
    draft = JournalEntry.objects.get(pk=original.pk)
    assert draft.status == 'DRAFT' and not draft.book_currency
    with pytest.raises(ValidationError, match='owner approval'):
        draft.post(owner)
    listed = client.get(books, {'section': 'recovered'})
    assert listed.status_code == 200
    recovery = listed.data['results'][0]
    assert recovery['status'] == 'DRAFT'
    reviewed = client.post(books, {'action': 'post_recovered', 'journal_id': str(draft.pk), 'confirm': True,
        'fingerprint': recovery['fingerprint'], 'reason': 'Review and post restored entry'}, format='json')
    assert reviewed.status_code == 201, reviewed.data
    draft.refresh_from_db()
    assert draft.status == 'POSTED' and draft.book_currency == original.book_currency and draft.total_debit == Decimal('25.01')
