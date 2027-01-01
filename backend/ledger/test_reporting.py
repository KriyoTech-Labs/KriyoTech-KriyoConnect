"""Persisted ledger regressions; these do not certify posting or fiscal compliance."""
from datetime import date
from decimal import Decimal

import pytest

from ledger.models import Account, AccountType, JournalEntry, JournalEntryLine
from ledger.services import (
    generate_balance_sheet,
    generate_profit_loss,
    generate_trial_balance,
    get_account_balance,
    get_account_balance_for_period,
)
from tenants.models import Branch, Tenant


@pytest.fixture
def books(db):
    tenant = Tenant.objects.create(name='Reporting', workspace_key='ledger-reporting')
    branch = tenant.branches.get(is_default=True)
    counter = 0

    def account(code, kind=AccountType.ASSET, **kwargs):
        return Account.objects.create(tenant=tenant, branch=branch, code=code, name=code,
                                      account_type=kind, **kwargs)

    def line(target, debit='0', credit='0', when=date(2026, 1, 10), status=JournalEntry.Status.POSTED,
             entry_tenant=None, entry_branch=None):
        nonlocal counter
        counter += 1
        owner = entry_tenant or tenant
        # Read-side fixtures intentionally model legacy posted/corrupt rows.
        # The base manager bypass is confined to tests, not a posting API.
        entry = JournalEntry(
            tenant=owner, branch=entry_branch or (branch if owner == tenant else None),
            entry_number=f'REPORT-{counter}', date=when, description='Reporting fixture',
            status=status, period=when.strftime('%Y-%m'), fiscal_year=when.year,
            total_debit=Decimal(debit), total_credit=Decimal(credit),
        )
        JournalEntry._base_manager.bulk_create([entry])
        row = JournalEntryLine(
            tenant=owner, journal_entry=entry, account=target, line_number=1,
            debit=Decimal(debit), credit=Decimal(credit),
        )
        JournalEntryLine._base_manager.bulk_create([row])
        return row

    return tenant, branch, account, line


def test_reversal_preserves_original_history_and_nets_at_reversal_date(books):
    tenant, branch, account, line = books
    cash = account('1000')
    line(cash, debit='125.37', status=JournalEntry.Status.REVERSED)
    line(cash, credit='125.37', when=date(2026, 2, 2))
    assert get_account_balance(cash, date(2026, 1, 31))['amount'] == Decimal('125.37')
    assert get_account_balance(cash, date(2026, 2, 2))['amount'] == Decimal('0')
    assert get_account_balance_for_period(cash, date(2026, 1, 1), date(2026, 1, 31))[
        'net_movement'] == Decimal('125.37')
    assert get_account_balance_for_period(cash, date(2026, 2, 1), date(2026, 2, 28))[
        'net_movement'] == Decimal('-125.37')
    trial = generate_trial_balance(tenant, branch, date(2026, 1, 31))
    assert trial['total_debits'] == Decimal('125.37')


@pytest.mark.parametrize('kind,side,expected', [
    (AccountType.REVENUE, 'credit', '40.17'),
    (AccountType.REVENUE, 'debit', '-40.17'),
    (AccountType.EXPENSE, 'debit', '40.17'),
    (AccountType.EXPENSE, 'credit', '-40.17'),
    (AccountType.COGS, 'debit', '40.17'),
    (AccountType.COGS, 'credit', '-40.17'),
])
def test_profit_loss_preserves_contra_signs(books, kind, side, expected):
    tenant, branch, account, line = books
    target = account('4000', kind)
    line(target, **{side: '40.17'})
    result = generate_profit_loss(tenant, branch, date(2026, 1, 1), date(2026, 1, 31))
    key = {AccountType.REVENUE: 'revenue', AccountType.EXPENSE: 'expense', AccountType.COGS: 'cogs'}[kind]
    total_key = {'revenue': 'total_revenue', 'expense': 'total_expenses', 'cogs': 'total_cogs'}[key]
    assert result[total_key] == Decimal(expected)
    assert result[f'{key}_lines'][0]['amount'] == Decimal(expected)
    assert result['net_profit'] == (Decimal(expected) if kind == AccountType.REVENUE else -Decimal(expected))


@pytest.mark.parametrize('kind,side,total', [
    (AccountType.ASSET, 'credit', 'total_assets'),
    (AccountType.LIABILITY, 'debit', 'total_liabilities'),
    (AccountType.EQUITY, 'debit', 'total_equity'),
])
def test_balance_sheet_preserves_contra_signs(books, kind, side, total):
    tenant, branch, account, line = books
    line(account('2000', kind), **{side: '15.29'})
    result = generate_balance_sheet(tenant, branch, date(2026, 1, 31))
    assert result[total] == Decimal('-15.29')


def test_undated_opening_balance_is_not_applied_to_arbitrary_history(books):
    _, _, account, _ = books
    cash = account('1000', opening_balance=Decimal('11.25'))
    assert get_account_balance(cash, date(2026, 1, 31))['amount'] == Decimal('0')
    cash.opening_balance_date = date(2026, 2, 1)
    cash.save(update_fields=['opening_balance_date'])
    assert get_account_balance(cash, date(2026, 1, 31))['amount'] == Decimal('0')
    assert get_account_balance(cash, date(2026, 2, 1))['amount'] == Decimal('11.25')


def test_reports_exclude_drafts_voids_other_tenants_and_branches(books):
    tenant, branch, account, line = books
    revenue = account('4000', AccountType.REVENUE)
    line(revenue, credit='99.91')
    line(revenue, credit='1000', status=JournalEntry.Status.DRAFT)
    line(revenue, credit='1000', status=JournalEntry.Status.VOIDED)
    other = Tenant.objects.create(name='Other reports', workspace_key='other-ledger-reporting')
    foreign_account = Account.objects.create(tenant=other, code='4000', name='Foreign revenue',
                                             account_type=AccountType.REVENUE)
    line(foreign_account, credit='700', entry_tenant=other)
    # Corrupt historical relations must not contaminate a valid tenant's reports.
    line(revenue, credit='800', entry_tenant=other)
    malformed = line(revenue, credit='600', entry_tenant=other)
    malformed.tenant = tenant
    JournalEntryLine._base_manager.filter(pk=malformed.pk).update(tenant=tenant)
    other_branch = Branch.objects.create(tenant=tenant, name='Other', code='other')
    branch_account = account('4001', AccountType.REVENUE)
    branch_account.branch = other_branch
    branch_account.save(update_fields=['branch'])
    line(branch_account, credit='900', entry_branch=other_branch)
    assert get_account_balance(revenue, date(2026, 1, 31))['amount'] == Decimal('99.91')
    result = generate_profit_loss(tenant, branch, date(2026, 1, 1), date(2026, 1, 31))
    assert result['total_revenue'] == Decimal('99.91')


def test_balanced_sale_and_its_reversal_balance_both_statements(books):
    tenant, branch, account, line = books
    cash, revenue = account('1000'), account('4000', AccountType.REVENUE)
    line(cash, debit='123.45', status=JournalEntry.Status.REVERSED)
    line(revenue, credit='123.45', status=JournalEntry.Status.REVERSED)
    line(cash, credit='123.45', when=date(2026, 2, 2))
    line(revenue, debit='123.45', when=date(2026, 2, 2))
    for when, expected in [(date(2026, 1, 31), Decimal('123.45')), (date(2026, 2, 28), Decimal('0'))]:
        report = generate_balance_sheet(tenant, branch, when)
        assert report['total_assets'] == expected
        assert report['total_equity'] == expected
        assert report['is_balanced']
        assert generate_trial_balance(tenant, branch, when)['is_balanced']
