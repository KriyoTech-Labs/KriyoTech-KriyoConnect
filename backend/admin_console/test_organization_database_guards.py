from datetime import date
import pytest
from django.db import DatabaseError, connection, transaction
from ledger.models import Account, JournalEntry
from tenants.models import Branch, LegalCompany, Tenant

pytestmark = pytest.mark.django_db


def require_guards():
    if connection.vendor != 'postgresql':
        pytest.skip('Requires PostgreSQL with organization book guard migrations.')
    with connection.cursor() as cursor:
        cursor.execute("SELECT EXISTS(SELECT 1 FROM pg_trigger WHERE tgname='platform_branch_books_guard' AND NOT tgisinternal)")
        if not cursor.fetchone()[0]:
            pytest.skip('Run real migrations to validate organization book guards.')


def test_database_blocks_history_reassignment_and_tenant_moves():
    require_guards()
    tenant = Tenant.objects.create(name='Book guard tenant', workspace_key='book-guard-tenant')
    other = Tenant.objects.create(name='Other guard tenant', workspace_key='other-book-guard-tenant')
    company = LegalCompany.objects.create(tenant=tenant, name='Book entity', code='books')
    branch = Branch.objects.create(tenant=tenant, name='Books', code='books')
    Account.objects.create(tenant=tenant, branch=branch, code='1000', name='Cash', account_type='ASSET')
    with pytest.raises(DatabaseError, match='accounting records'), transaction.atomic():
        Branch.objects.filter(pk=branch.pk).update(legal_company=company)
    with pytest.raises(DatabaseError, match='cannot move'), transaction.atomic():
        Branch.objects.filter(pk=branch.pk).update(tenant=other)
    with pytest.raises(DatabaseError, match='cannot move'), transaction.atomic():
        LegalCompany.objects.filter(pk=company.pk).update(tenant=other)


def test_database_blocks_currency_reinterpretation_after_entries_exist():
    require_guards()
    tenant = Tenant.objects.create(name='Currency guard tenant', workspace_key='currency-guard-tenant')
    company = LegalCompany.objects.create(tenant=tenant, name='Currency entity', code='currency', currency='INR')
    branch = Branch.objects.create(tenant=tenant, name='Currency branch', code='currency', legal_company=company)
    JournalEntry.objects.create(tenant=tenant, branch=branch, entry_number='GUARD-1', date=date(2026, 1, 1), period='2026-01', fiscal_year=2026)
    with pytest.raises(DatabaseError, match='currency requires'), transaction.atomic():
        LegalCompany.objects.filter(pk=company.pk).update(currency='USD')
