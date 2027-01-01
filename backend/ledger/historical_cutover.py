"""Reconcile a company's reviewed legacy balances to its opening journal."""
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
import json

from django.db import transaction
from django.db.models import F, Q
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from audit.models import AuditLog
from tenants.models import Branch
from .company_books import CompanyBooks, lock_company_for_write, validated
from .models import Account, CompanyBook, JournalEntry, JournalEntryLine


class Mapping(serializers.Serializer):
    source = serializers.UUIDField()
    target = serializers.UUIDField()
    expected_net = serializers.DecimalField(max_digits=18, decimal_places=2)


class CutoverInput(serializers.Serializer):
    branch_id = serializers.UUIDField()
    mapping = Mapping(many=True, min_length=1, max_length=100)
    reason = serializers.CharField(min_length=8, max_length=500)
    evidence_reference = serializers.RegexField(r'^[A-Za-z0-9][A-Za-z0-9._:/-]{7,199}$')
    request_key = serializers.UUIDField()
    fingerprint = serializers.RegexField(r'^[a-f0-9]{64}$', required=False)
    confirm = serializers.BooleanField(default=False)


def legacy_balances(company, starts_on):
    journals = JournalEntry.objects.filter(tenant_id=company.tenant_id, branch__legal_company=company,
        date__lt=starts_on, status__in=['POSTED', 'REVERSED'])
    classified = Q(book_company=company, book_currency=company.currency) | Q(
        historical_book_evidence__legal_company=company, historical_book_evidence__currency=company.currency)
    unknown = journals.exclude(classified).count()
    if unknown:
        raise ValidationError(f'Review company and currency evidence for {unknown} legacy journals before reconciliation.')
    lines = JournalEntryLine.objects.filter(journal_entry__in=journals)
    if lines.exclude(tenant_id=company.tenant_id, account__tenant_id=company.tenant_id,
                     account__legal_company__isnull=True).exists() or lines.exclude(
            Q(account__branch__isnull=True) | Q(account__branch_id=F('journal_entry__branch_id'))).exists():
        raise ValidationError('Resolve account ownership on the legacy journal lines before reconciliation.')
    totals = defaultdict(Decimal)
    journal_totals = defaultdict(lambda: [Decimal(0), Decimal(0), 0])
    for row in lines.values('journal_entry_id', 'account_id', 'debit', 'credit').iterator(chunk_size=2000):
        totals[row['account_id']] += row['debit'] - row['credit']
        journal = journal_totals[row['journal_entry_id']]
        journal[0] += row['debit']
        journal[1] += row['credit']
        journal[2] += 1
    for identifier, debit, credit in journals.values_list('pk', 'total_debit', 'total_credit').iterator(chunk_size=2000):
        actual = journal_totals[identifier]
        if actual[:2] != [debit, credit] or actual[2] < 2 or debit != credit or debit <= 0:
            raise ValidationError('A legacy journal does not reconcile to its posted debit and credit totals.')
    legacy = Account.objects.filter(tenant_id=company.tenant_id, legal_company__isnull=True).filter(
        Q(pk__in=totals) | (Q(branch__legal_company=company) & ~Q(opening_balance=0)))
    accounts = {}
    for account in legacy:
        if account.opening_balance:
            if account.opening_balance < 0 or not account.branch_id or not account.opening_balance_date:
                raise ValidationError('A shared or undated legacy opening balance requires separate reconciliation.')
            if account.opening_balance_date < starts_on:
                totals[account.pk] += account.opening_balance if account.opening_balance_side == 'DEBIT' else -account.opening_balance
        if totals[account.pk]:
            accounts[account.pk] = account
    return {pk: (account, totals[pk]) for pk, account in accounts.items()}


class HistoricalOpening(CompanyBooks):
    def get(self, request, company_id):
        company = self.company(request, company_id)
        book = get_object_or_404(CompanyBook, pk=company.pk)
        balances = legacy_balances(company, book.starts_on)
        return Response({'currency': company.currency, 'starts_on': book.starts_on, 'accounts': [
            {'id': str(pk), 'code': account.code, 'name': account.name, 'account_type': account.account_type,
             'net': format(net, '.2f')} for pk, (account, net) in sorted(balances.items(), key=lambda item: item[1][0].code)]})

    @transaction.atomic
    def post(self, request, company_id):
        company = self.company(request, company_id)
        lock_company_for_write(request, company, {'OWNER'})
        book = get_object_or_404(CompanyBook, pk=company.pk)
        data = validated(CutoverInput, request.data)
        branch = get_object_or_404(Branch, pk=data['branch_id'], tenant=request.tenant, legal_company=company, active=True)
        balances = legacy_balances(company, book.starts_on)
        sources = {row['source'] for row in data['mapping']}
        if sources != set(balances) or len(sources) != len(data['mapping']):
            raise ValidationError('Map every nonzero legacy balance exactly once.')
        targets = Account.objects.filter(tenant=request.tenant, legal_company=company, is_active=True).in_bulk(
            {row['target'] for row in data['mapping']})
        totals = defaultdict(Decimal)
        mapped = []
        for row in sorted(data['mapping'], key=lambda item: item['source']):
            source, net = balances[row['source']]
            target = targets.get(row['target'])
            if not target or source.account_type != target.account_type:
                raise ValidationError('Choose an active company account of the same type for each legacy account.')
            if net != row['expected_net']:
                raise ValidationError('The legacy balance does not agree with the reviewed amount.')
            totals[target.pk] += net
            mapped.append({'source': str(source.pk), 'target': str(target.pk), 'net': format(net, '.2f')})
        if sum(totals.values()) != 0 or sum(bool(net) for net in totals.values()) < 2:
            raise ValidationError('The reconciled opening journal must have matching positive debits and credits.')
        if any(totals[pk] and targets[pk].account_type in {'REVENUE', 'EXPENSE', 'COGS'} for pk in totals):
            raise ValidationError('Close legacy income and expense balances to equity before using the opening migration.')
        fingerprint = sha256(json.dumps([str(company.pk), company.currency, str(branch.pk), str(book.starts_on),
            mapped, data['evidence_reference'], str(data['request_key'])], sort_keys=True).encode()).hexdigest()
        result = {'fingerprint': fingerprint, 'currency': company.currency, 'mapping': mapped,
                  'total_debit': format(sum(net for net in totals.values() if net > 0), '.2f')}
        if not data['confirm']:
            return Response(result)
        if data.get('fingerprint') != fingerprint:
            return Response({'detail': 'The opening reconciliation changed. Review a fresh preview.'}, status=409)
        posting = {**data, 'date': book.starts_on, 'description': 'Reconciled legacy opening balances',
                   'lines': [{'account_id': pk, 'debit': max(net, Decimal(0)), 'credit': max(-net, Decimal(0))}
                             for pk, net in sorted(totals.items()) if net]}
        from django.core.exceptions import ValidationError as ModelValidationError
        try:
            entry, created = self.post_journal(request, company, posting, opening=True)
        except ModelValidationError as error:
            raise ValidationError(error.messages) from error
        if created:
            AuditLog.objects.create(tenant=request.tenant, branch=branch, actor=request.user,
                action='COMPANY_HISTORICAL_OPENING_RECONCILED', object_type='JournalEntry', object_id=str(entry.pk),
                metadata={'fingerprint': fingerprint, 'mapping': mapped, 'reason': data['reason']})
        return Response({**result, 'journal_id': str(entry.pk)}, status=201 if created else 200)
