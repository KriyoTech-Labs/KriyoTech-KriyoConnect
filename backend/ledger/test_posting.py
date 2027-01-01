"""Posting and close/reopen regressions, including real PostgreSQL races."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import close_old_connections, connection, connections

from accounts.models import BranchMembership, Membership, User
from audit.models import AuditLog
from ledger.models import Account, AccountBalance, FiscalPeriod, JournalEntry, JournalEntryLine
from ledger.services import create_journal_entry, create_reversing_entry
from tenants.models import Branch, Tenant


@pytest.fixture
def ledger(db):
    tenant = Tenant.objects.create(name='Posting books', workspace_key='posting-books')
    branch = tenant.branches.get(is_default=True)
    owner = User.objects.create_user(username='posting-owner', email='posting-owner@example.test')
    Membership.objects.create(user=owner, tenant=tenant, role='OWNER')
    cash = Account.objects.create(tenant=tenant, branch=branch, code='1000', name='Cash', account_type='ASSET')
    income = Account.objects.create(tenant=tenant, branch=branch, code='4000', name='Income', account_type='REVENUE')
    return tenant, branch, owner, cash, income


def draft(ledger, when=date(2026, 1, 15)):
    tenant, branch, owner, cash, income = ledger
    return create_journal_entry(tenant, branch, when, 'Sale', 'sale-ref', [
        {'account': cash, 'debit': Decimal('123.45')},
        {'account': income, 'credit': Decimal('123.45')},
    ], created_by=owner)


def period(ledger, branch='default'):
    tenant, selected, *_ = ledger
    return FiscalPeriod.objects.create(tenant=tenant, branch=selected if branch == 'default' else branch,
        name='January', period_start=date(2026, 1, 1), period_end=date(2026, 1, 31), fiscal_year=2026)


def test_post_recomputes_stale_totals_and_audits_once(ledger):
    entry = draft(ledger)
    entry.total_debit = entry.total_credit = Decimal('999')
    entry.save(update_fields=['total_debit', 'total_credit'])
    entry.post(ledger[2])
    assert entry.status == 'POSTED' and entry.total_debit == entry.total_credit == Decimal('123.45')
    assert entry.posted_by_id == ledger[2].pk and entry.posted_at
    with pytest.raises(ValidationError):
        entry.post(ledger[2])
    assert AuditLog.objects.filter(action='LEDGER_ENTRY_POSTED', object_id=str(entry.pk)).count() == 1


@pytest.mark.parametrize('kind', ['empty', 'unbalanced', 'inactive_account', 'foreign_line', 'foreign_account'])
def test_invalid_journal_never_posts(ledger, kind):
    entry = draft(ledger)
    line = entry.lines.order_by('line_number').first()
    if kind == 'empty':
        entry.lines.all().delete()
    elif kind == 'unbalanced':
        line.debit = Decimal('100')
        line.save(update_fields=['debit'])
    elif kind == 'inactive_account':
        ledger[3].is_active = False
        ledger[3].save(update_fields=['is_active'])
    else:
        other = Tenant.objects.create(name='Foreign books', workspace_key='foreign-posting-books')
        # Raw SQL deliberately models pre-existing corrupt data, bypassing ORM guards.
        prepare_uuid = Tenant._meta.get_field('id').get_db_prep_value
        with connection.cursor() as cursor:
            if kind == 'foreign_line':
                cursor.execute('UPDATE ledger_journalentryline SET tenant_id=%s WHERE id=%s', [prepare_uuid(other.pk, connection), prepare_uuid(line.pk, connection)])
            else:
                foreign = Account.objects.create(tenant=other, code='1000', name='Foreign', account_type='ASSET')
                cursor.execute('UPDATE ledger_journalentryline SET account_id=%s WHERE id=%s', [prepare_uuid(foreign.pk, connection), prepare_uuid(line.pk, connection)])
    with pytest.raises(ValidationError):
        entry.post(ledger[2])
    entry.refresh_from_db()
    assert entry.status == 'DRAFT' and not entry.posted_at
    assert not AuditLog.objects.filter(action='LEDGER_ENTRY_POSTED').exists()


def test_post_and_close_roll_back_when_side_effects_fail(ledger):
    entry = draft(ledger)
    with patch('ledger.posting._audit', side_effect=RuntimeError('audit unavailable')):
        with pytest.raises(RuntimeError):
            entry.post(ledger[2])
    entry.refresh_from_db()
    assert entry.status == 'DRAFT' and entry.posted_at is None
    fiscal = period(ledger)
    with patch('ledger.services.finalize_period_balances', side_effect=RuntimeError('snapshot unavailable')):
        with pytest.raises(RuntimeError):
            fiscal.close(ledger[2])
    fiscal.refresh_from_db()
    assert fiscal.status == 'OPEN' and fiscal.closed_at is None
    assert not AccountBalance.objects.filter(is_finalized=True).exists()


def test_close_blocks_posting_reopen_invalidates_snapshots_and_lock_is_final(ledger):
    fiscal = period(ledger)
    entry = draft(ledger)
    fiscal.close(ledger[2])
    with pytest.raises(ValidationError):
        entry.post(ledger[2])
    assert AccountBalance.objects.filter(tenant=ledger[0], is_finalized=True).count() == 2
    fiscal.reopen(ledger[2])
    assert not AccountBalance.objects.filter(tenant=ledger[0], is_finalized=True).exists()
    entry.post(ledger[2])
    fiscal.close(ledger[2])
    assert AccountBalance.objects.get(account=ledger[3]).closing_balance == Decimal('123.45')
    fiscal.lock(ledger[2])
    with pytest.raises(ValidationError):
        fiscal.reopen(ledger[2])
    assert fiscal.status == 'LOCKED'


def test_company_period_takes_precedence_and_other_branches_do_not_block(ledger):
    other_branch = Branch.objects.create(tenant=ledger[0], name='Other', code='other')
    foreign_period = period(ledger, other_branch)
    foreign_period.close(ledger[2])
    entry = draft(ledger)
    global_period = period(ledger, None)
    global_period.close(ledger[2])
    with pytest.raises(ValidationError):
        entry.post(ledger[2])
    global_period.reopen(ledger[2])
    entry.post(ledger[2])


def test_reversal_uses_current_period_and_retains_original_amounts(ledger):
    entry = draft(ledger)
    entry.post(ledger[2])
    fiscal = period(ledger)
    fiscal.close(ledger[2])
    reversal = create_reversing_entry(entry, ledger[2], 'Correction', posting_date=date(2026, 2, 2))
    entry.refresh_from_db()
    assert entry.status == 'REVERSED' and entry.total_debit == Decimal('123.45')
    assert reversal.status == 'POSTED' and reversal.date == date(2026, 2, 2)
    assert reversal.period == '2026-02' and reversal.original_entry_id == entry.pk
    assert reversal.lines.get(account=ledger[3]).credit == Decimal('123.45')
    with pytest.raises(ValidationError):
        create_reversing_entry(entry, ledger[2], 'Again', posting_date=date(2026, 2, 3))


def test_reversal_cannot_enter_closed_period_and_requires_reason(ledger):
    entry = draft(ledger)
    entry.post(ledger[2])
    fiscal = period(ledger)
    fiscal.close(ledger[2])
    for reason in ['', 'Correction']:
        with pytest.raises(ValidationError):
            create_reversing_entry(entry, ledger[2], reason, posting_date=date(2026, 1, 20))
    entry.refresh_from_db()
    assert entry.status == 'POSTED' and not entry.reversal_entries.exists()


def test_finance_role_and_branch_checks_are_enforced_in_service(ledger):
    tenant, branch, owner, *_ = ledger
    outsider = User.objects.create_user(username='posting-outsider', email='posting-outsider@example.test')
    member = Membership.objects.create(user=outsider, tenant=tenant, role='STORE')
    entry = draft(ledger)
    with pytest.raises(PermissionDenied):
        entry.post(outsider)
    member.role, member.branch_scope_enabled = 'FINANCE', True
    member.save()
    with pytest.raises(PermissionDenied):
        entry.post(outsider)
    BranchMembership.objects.create(membership=member, branch=branch)
    entry.post(outsider)
    fiscal = period(ledger)
    fiscal.close(outsider)
    with pytest.raises(PermissionDenied):
        fiscal.lock(outsider)
    with pytest.raises(PermissionDenied):
        fiscal.reopen(outsider)
    fiscal.reopen(owner)


def test_posted_headers_lines_and_closed_period_bounds_cannot_be_edited(ledger):
    entry = draft(ledger)
    entry.post(ledger[2])
    entry.description = 'Rewrite history'
    with pytest.raises(ValidationError):
        entry.save()
    with pytest.raises(ValidationError):
        entry.delete()
    line = entry.lines.first()
    line.description = 'Rewrite line'
    with pytest.raises(ValidationError):
        line.save()
    with pytest.raises(ValidationError):
        line.delete()
    with pytest.raises(ValidationError):
        entry.lines.update(debit=Decimal('7'))
    with pytest.raises(ValidationError):
        JournalEntry.objects.filter(pk=entry.pk).update(status='DRAFT')
    fiscal = period(ledger)
    fiscal.close(ledger[2])
    fiscal.period_end = date(2026, 1, 30)
    with pytest.raises(ValidationError):
        fiscal.save()
    with pytest.raises(ValidationError):
        FiscalPeriod.objects.filter(pk=fiscal.pk).update(status='OPEN')


def test_reconstructed_instance_cannot_overwrite_or_delete_posted_records(ledger):
    entry = draft(ledger)
    entry.post(ledger[2])
    replacement = JournalEntry(pk=entry.pk, tenant=ledger[0], branch=ledger[1],
        entry_number=entry.entry_number, date=entry.date, description='Overwrite', period=entry.period,
        fiscal_year=2026)
    with pytest.raises(ValidationError):
        replacement.save()
    line = entry.lines.first()
    line.journal_entry = draft(ledger)
    with pytest.raises(ValidationError):
        line.delete()


def test_serializer_cannot_post_or_change_period_status_and_creates_numbered_draft(ledger):
    from ledger.serializers import FiscalPeriodSerializer, JournalEntrySerializer

    serializer = JournalEntrySerializer(data={
        'date': '2026-01-15', 'description': 'Serialized sale', 'status': 'POSTED', 'period': '1999-12',
        'line_data': [
            {'account': str(ledger[3].pk), 'debit': '123.45', 'line_number': 1},
            {'account': str(ledger[4].pk), 'credit': '123.45', 'line_number': 2},
        ],
    }, context={'tenant': ledger[0], 'branch': ledger[1], 'request': SimpleNamespace(user=ledger[2])})
    assert serializer.is_valid(), serializer.errors
    entry = serializer.save()
    assert entry.status == 'DRAFT' and entry.entry_number == 'JE-2026-01-0001'
    assert entry.period == '2026-01' and entry.lines.count() == 2
    fiscal = FiscalPeriodSerializer(data={'name': 'January', 'period_start': '2026-01-01',
        'period_end': '2026-01-31', 'fiscal_year': 2026, 'status': 'LOCKED'})
    assert fiscal.is_valid(), fiscal.errors
    assert fiscal.save(tenant=ledger[0], branch=ledger[1]).status == 'OPEN'


def test_reversal_rolls_back_original_and_new_journal_on_audit_failure(ledger):
    entry = draft(ledger)
    entry.post(ledger[2])
    with patch('ledger.posting._audit', side_effect=RuntimeError('audit unavailable')):
        with pytest.raises(RuntimeError):
            create_reversing_entry(entry, ledger[2], 'Correction')
    entry.refresh_from_db()
    assert entry.status == 'POSTED' and not entry.reversal_entries.exists()
    assert JournalEntry.objects.count() == 1


def test_company_close_snapshots_branch_and_shared_accounts(ledger):
    shared = Account.objects.create(tenant=ledger[0], code='SHARED', name='Shared revenue', account_type='REVENUE')
    create_journal_entry(ledger[0], ledger[1], date(2026, 1, 15), 'Shared sale', '', [
        {'account': ledger[3], 'debit': Decimal('123.45')},
        {'account': shared, 'credit': Decimal('123.45')},
    ], created_by=ledger[2]).post(ledger[2])
    scoped = period(ledger)
    scoped.close(ledger[2])
    assert AccountBalance.objects.get(account=shared, branch=ledger[1]).closing_balance == Decimal('123.45')
    company = period(ledger, None)
    company.close(ledger[2])
    assert AccountBalance.objects.get(account=shared, branch=None).closing_balance == Decimal('123.45')
    company.reopen(ledger[2])
    assert AccountBalance.objects.get(account=shared, branch=ledger[1]).is_finalized
    assert not AccountBalance.objects.get(account=shared, branch=None).is_finalized


@pytest.mark.django_db(transaction=True)
def test_concurrent_line_edit_and_post_cannot_commit_an_unbalanced_posting(ledger):
    if connection.vendor != 'postgresql':
        pytest.skip('PostgreSQL row-lock test')
    entry = draft(ledger)
    def edit():
        row = JournalEntryLine.objects.get(journal_entry=entry, line_number=1)
        row.debit = Decimal('100')
        row.save(update_fields=['debit'])
    result = race([lambda: entry.post(ledger[2]), edit])
    assert sorted(result) == ['ok', 'rejected']
    entry.refresh_from_db()
    if entry.status == 'POSTED':
        assert entry.total_debit == Decimal('123.45')
        assert entry.lines.get(line_number=1).debit == Decimal('123.45')


def race(functions):
    barrier = Barrier(len(functions))
    def execute(fn):
        close_old_connections()
        try:
            barrier.wait(timeout=15)
            fn()
            return 'ok'
        except ValidationError:
            return 'rejected'
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=len(functions)) as pool:
        return list(pool.map(execute, functions))


@pytest.mark.django_db(transaction=True)
def test_concurrent_post_requests_post_once(ledger):
    if connection.vendor != 'postgresql':
        pytest.skip('PostgreSQL row-lock test')
    entry = draft(ledger)
    results = race([lambda: JournalEntry.objects.get(pk=entry.pk).post(ledger[2])] * 2)
    assert sorted(results) == ['ok', 'rejected']
    assert AuditLog.objects.filter(action='LEDGER_ENTRY_POSTED', object_id=str(entry.pk)).count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_close_and_post_produce_a_consistent_snapshot(ledger):
    if connection.vendor != 'postgresql':
        pytest.skip('PostgreSQL row-lock test')
    entry, fiscal = draft(ledger), period(ledger)
    results = race([lambda: entry.post(ledger[2]), lambda: fiscal.close(ledger[2])])
    assert results[1] == 'ok'
    entry.refresh_from_db()
    amount = AccountBalance.objects.get(account=ledger[3]).closing_balance
    assert amount == (Decimal('123.45') if entry.status == 'POSTED' else Decimal('0'))


@pytest.mark.django_db(transaction=True)
def test_concurrent_numbering_and_reversal_are_unique(ledger):
    if connection.vendor != 'postgresql':
        pytest.skip('PostgreSQL row-lock test')
    assert race([lambda: draft(ledger)] * 2) == ['ok', 'ok']
    assert len(set(JournalEntry.objects.values_list('entry_number', flat=True))) == 2
    entry = JournalEntry.objects.first()
    entry.post(ledger[2])
    results = race([lambda: create_reversing_entry(entry, ledger[2], 'Correction')] * 2)
    assert sorted(results) == ['ok', 'rejected']
    assert entry.reversal_entries.count() == 1
