"""Canonical, tenant-serialized posting and period transitions.

No new API route is exposed. Existing callers retain model-method entry points.
"""
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import BranchMembership, Membership
from accounts.workspace_access import workspace_is_operational
from audit.models import AuditLog

from .guards import lock_books
from .models import Account, AccountBalance, CompanyBook, FiscalPeriod, JournalEntry


def _authorize(record, actor, *, owner_only=False, using='default'):
    if not actor or not actor.pk or not actor.is_active:
        raise PermissionDenied('An active workspace finance user is required.')
    membership = Membership.objects.using(using).filter(
        tenant_id=record.tenant_id, user_id=actor.pk, is_active=True,
        user__is_active=True,
    ).first()
    roles = {'OWNER'} if owner_only else {'OWNER', 'FINANCE'}
    if not membership or membership.role not in roles:
        raise PermissionDenied('The workspace role does not permit this ledger action.')
    if membership.branch_scope_enabled and (
        not record.branch_id or not BranchMembership.objects.using(using).filter(
            membership=membership, branch_id=record.branch_id, is_active=True,
        ).exists()
    ):
        raise PermissionDenied('The ledger branch is outside your assigned scope.')
    if not workspace_is_operational(record.tenant):
        raise PermissionDenied('The workspace is not available for financial changes.')


def _audit(record, actor, action, using='default', **metadata):
    AuditLog.objects.using(using).create(
        tenant_id=record.tenant_id, branch_id=record.branch_id, actor=actor,
        action=action, object_type=type(record).__name__, object_id=str(record.pk),
        metadata={'scope_branch_id': str(record.branch_id) if record.branch_id else None, **metadata},
    )


def check_open_period(entry, using='default'):
    periods = FiscalPeriod.objects.using(using).filter(
        tenant_id=entry.tenant_id, legal_company__isnull=True, period_start__lte=entry.date, period_end__gte=entry.date,
    ).filter(Q(branch_id=entry.branch_id) | Q(branch__isnull=True))
    # Existing workspaces without calendars remain compatible. Every matching
    # company-wide or branch restriction wins over an overlapping OPEN period.
    if periods.exclude(status=FiscalPeriod.Status.OPEN).exists():
        raise ValidationError('The ERP fiscal period is closed or locked.')


def company_period(entry, using):
    company_id = entry.branch.legal_company_id if entry.branch_id else None
    if not company_id:
        return None
    book = CompanyBook.objects.using(using).filter(pk=company_id, starts_on__lte=entry.date).first()
    if not book:
        return None
    period = FiscalPeriod.objects.using(using).filter(legal_company_id=company_id, tenant_id=entry.tenant_id,
        period_start__lte=entry.date, period_end__gte=entry.date, status='OPEN').first()
    if not period:
        raise ValidationError('The company requires an open fiscal period for this posting date.')
    return period


def validate_lines(entry, using='default', company_id=None):
    lines = list(entry.lines.using(using).select_for_update().order_by('pk'))
    if len(lines) < 2:
        raise ValidationError('A posted journal requires at least two lines.')
    accounts = {account.pk: account for account in Account.objects.using(using).filter(
        pk__in={line.account_id for line in lines},
    ).order_by('pk')}
    debit = credit = Decimal('0')
    for line in lines:
        account = accounts[line.account_id]
        if line.tenant_id != entry.tenant_id or account.tenant_id != entry.tenant_id:
            raise ValidationError('Journal lines and accounts must belong to the journal workspace.')
        if account.legal_company_id != company_id:
            raise ValidationError('Use posting accounts in the applicable company chart.')
        if account.branch_id not in {None, entry.branch_id} or not account.is_active:
            raise ValidationError('Use active posting accounts in the journal branch or shared company chart.')
        if entry.source == JournalEntry.Source.MANUAL and not account.allow_manual_entry:
            raise ValidationError('The account does not allow manual journal entries.')
        if not line.debit.is_finite() or not line.credit.is_finite() or not (
            line.debit > 0 and line.credit == 0 or line.credit > 0 and line.debit == 0
        ):
            raise ValidationError('Each line must contain one positive debit or credit.')
        debit += line.debit
        credit += line.credit
    if debit != credit or debit <= 0:
        raise ValidationError('Actual journal lines must have equal positive debit and credit totals.')
    for field in ('total_debit', 'total_credit'):
        JournalEntry._meta.get_field(field).run_validators(debit)
    return lines, debit, credit


def post_entry(instance, actor, *, recovery_approved=False):
    using = instance._state.db or 'default'
    with transaction.atomic(using=using):
        lock_books(instance.tenant_id, using)
        entry = JournalEntry.objects.using(using).select_for_update().get(pk=instance.pk, tenant_id=instance.tenant_id)
        _authorize(entry, actor, using=using)
        if entry.status != JournalEntry.Status.DRAFT:
            raise ValidationError('Only draft entries can be posted.')
        recovered = None
        if entry.branch_id and entry.branch.legal_company_id:
            from operations.models import BulkJob
            from .recovery import JOURNAL_RECOVERY, workflow_evidence
            recovered = BulkJob.objects.using(using).filter(tenant_id=entry.tenant_id, operation=JOURNAL_RECOVERY,
                result__journal_id=str(entry.pk)).first()
            if recovered and not recovery_approved:
                raise ValidationError('Use owner approval to post this recovered journal.')
        check_open_period(entry, using)
        fiscal = company_period(entry, using)
        workflow_recovery = recovered and recovered.preview.get('source_fingerprint')
        if workflow_recovery:
            if (not fiscal or fiscal.fiscal_year != recovered.preview['fiscal_year']
                    or entry.branch.legal_company.currency != recovered.result['currency']):
                raise ValidationError('The original open fiscal year and book currency are required.')
            _, _, fingerprint = workflow_evidence(entry, recovered.result['currency'], using)
            if fingerprint != workflow_recovery:
                raise ValidationError('The original workflow record changed after journal recovery.')
        if fiscal and not workflow_recovery and not entry.original_entry_id and entry.source not in {JournalEntry.Source.MANUAL, JournalEntry.Source.OPENING_BALANCE}:
            raise ValidationError('This posting source has no verified company currency mapping.')
        if fiscal and entry.source == JournalEntry.Source.OPENING_BALANCE:
            start = CompanyBook.objects.using(using).get(pk=fiscal.legal_company_id).starts_on
            if entry.date != start or JournalEntry.objects.using(using).filter(book_company_id=fiscal.legal_company_id,
                    source=JournalEntry.Source.OPENING_BALANCE, status__in=['POSTED', 'REVERSED']).exists():
                raise ValidationError('A single opening journal can be posted on the company book start date.')
        _, debit, credit = validate_lines(entry, using, fiscal.legal_company_id if fiscal else None)
        entry.total_debit, entry.total_credit = debit, credit
        entry.period, entry.fiscal_year = entry.date.strftime('%Y-%m'), entry.date.year
        if fiscal:
            entry.fiscal_year = fiscal.fiscal_year
        if entry.original_entry_id:
            original = JournalEntry.objects.using(using).get(pk=entry.original_entry_id)
            if original.tenant_id != entry.tenant_id or original.branch_id != entry.branch_id:
                raise ValidationError('A reversal must use the original journal book.')
            entry.book_company_id, entry.book_currency = original.book_company_id, original.book_currency
        elif entry.branch_id and entry.branch.legal_company_id and (fiscal or entry.source == JournalEntry.Source.MANUAL):
            company = entry.branch.legal_company
            if not company.is_active or company.tenant_id != entry.tenant_id:
                raise ValidationError('Choose a branch belonging to an active legal company.')
            entry.book_company, entry.book_currency = company, company.currency
        entry.status, entry.posted_by, entry.posted_at = JournalEntry.Status.POSTED, actor, timezone.now()
        entry.save(using=using, _ledger_transition=True, update_fields=[
            'status', 'total_debit', 'total_credit', 'period', 'fiscal_year', 'posted_by', 'posted_at', 'updated_at',
            'book_company', 'book_currency',
        ])
        from .services import update_account_balances_for_entry

        update_account_balances_for_entry(entry)
        _audit(entry, actor, 'LEDGER_ENTRY_POSTED', using, debit=str(debit), credit=str(credit))
    instance.refresh_from_db(using=using)
    return instance


def reverse_entry(instance, actor, reason, *, posting_date=None):
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 1000:
        raise ValidationError('A reversal requires a reason of 1 to 1000 characters.')
    using = instance._state.db or 'default'
    with transaction.atomic(using=using):
        lock_books(instance.tenant_id, using)
        original = JournalEntry.objects.using(using).select_for_update().get(pk=instance.pk, tenant_id=instance.tenant_id)
        _authorize(original, actor, using=using)
        if original.status != JournalEntry.Status.POSTED:
            raise ValidationError('Only posted entries can be reversed.')
        if hasattr(original, 'historical_book_evidence'):
            raise ValidationError('Post a reviewed correction in the company book for classified historical journals.')
        company_id = original.book_company_id if original.lines.filter(account__legal_company__isnull=False).exists() else None
        lines, _, _ = validate_lines(original, using, company_id)
        when = posting_date or timezone.localdate()
        if when < original.date:
            raise ValidationError('A reversal cannot predate its original entry.')
        from .services import create_journal_entry

        reversal = create_journal_entry(
            original.tenant, original.branch, when, f'Reversal: {original.description}. Reason: {reason}',
            f'Reversal of {original.entry_number}', [
                {'account': line.account, 'debit': line.credit, 'credit': line.debit,
                 'description': f'Reversal: {line.description}'[:500], 'cost_center': line.cost_center,
                 'project': line.project, 'department': line.department} for line in lines
            ], source=JournalEntry.Source.ADJUSTMENT, created_by=actor, using=using,
        )
        reversal.original_entry = original
        reversal.source_object_type, reversal.source_object_id = 'JournalEntry', original.pk
        reversal.save(using=using, update_fields=['original_entry', 'source_object_type', 'source_object_id'])
        post_entry(reversal, actor)
        original.status, original.reversed_by = JournalEntry.Status.REVERSED, actor
        original.reversed_at, original.reversal_reason = timezone.now(), reason.strip()
        original.save(using=using, _ledger_transition=True,
            update_fields=['status', 'reversed_by', 'reversed_at', 'reversal_reason', 'updated_at'])
        _audit(original, actor, 'LEDGER_ENTRY_REVERSED', using, reversal_id=str(reversal.pk), reason=reason.strip())
    instance.refresh_from_db(using=using)
    return reversal


def transition_period(instance, action, actor):
    using = instance._state.db or 'default'
    with transaction.atomic(using=using):
        lock_books(instance.tenant_id, using)
        period = FiscalPeriod.objects.using(using).select_for_update().get(pk=instance.pk, tenant_id=instance.tenant_id)
        _authorize(period, actor, owner_only=action != 'close', using=using)
        expected, target = {'close': ('OPEN', 'CLOSED'), 'lock': ('CLOSED', 'LOCKED'),
                            'reopen': ('CLOSED', 'OPEN')}[action]
        if period.status != expected:
            raise ValidationError(f'Only {expected.lower()} periods can be {action}d.')
        if period.legal_company_id and action == 'close' and JournalEntry.objects.using(using).filter(
                tenant_id=period.tenant_id, branch__legal_company_id=period.legal_company_id, status='DRAFT',
                date__range=(period.period_start, period.period_end)).exists():
            raise ValidationError('Post or void company drafts before closing the period.')
        period.status = target
        if action == 'close' and not period.legal_company_id:
            period.closed_by, period.closed_at = actor, timezone.now()
        elif action == 'reopen' and not period.legal_company_id:
            period.closed_by, period.closed_at = None, None
        period.save(using=using, _ledger_transition=True,
            update_fields=['status', 'closed_by', 'closed_at', 'updated_at'])
        if action == 'close':
            from .services import finalize_period_balances

            finalize_period_balances(period)
        elif action == 'reopen':
            balances = AccountBalance.objects.using(using).filter(
                tenant_id=period.tenant_id, period_start=period.period_start, period_end=period.period_end,
            )
            if period.branch_id:
                balances = balances.filter(branch_id=period.branch_id)
            for balance in balances:
                still_closed = FiscalPeriod.objects.using(using).filter(
                    tenant_id=period.tenant_id, legal_company__isnull=True, period_start__lte=balance.period_start,
                    period_end__gte=balance.period_end, status__in=['CLOSED', 'LOCKED'],
                ).filter(Q(branch_id=balance.branch_id) | Q(branch__isnull=True)).exists()
                if not still_closed:
                    AccountBalance.objects.using(using).filter(pk=balance.pk).update(
                        is_finalized=False, finalized_at=None, finalized_by=None,
                    )
        _audit(period, actor, f'LEDGER_PERIOD_{target}', using, previous=expected,
               start=str(period.period_start), end=str(period.period_end))
    instance.refresh_from_db(using=using)
    return instance
