"""Review explicit legacy journal identities without modifying posted entries."""
import hashlib
import json
from collections import Counter
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from audit.models import AuditLog
from .company_books import CompanyBooks, lock_company_for_write, validated
from .models import CompanyBook, HistoricalJournalEvidence, JournalEntry


class ReviewInput(serializers.Serializer):
    journal_id = serializers.UUIDField()
    currency = serializers.RegexField(r'^[A-Z]{3}$')


class ApplyInput(ReviewInput):
    fingerprint = serializers.RegexField(r'^[a-f0-9]{64}$')
    evidence_reference = serializers.RegexField(r'^[A-Za-z0-9][A-Za-z0-9._:/-]{7,199}$')
    confirm = serializers.BooleanField()


def reviewed_group(company, journal_id, currency):
    book = get_object_or_404(CompanyBook, pk=company.pk)
    if currency != company.currency:
        raise ValidationError('Only same-currency history is supported. Review foreign-currency entries separately.')
    base = JournalEntry.objects.filter(tenant_id=company.tenant_id, branch__legal_company=company)
    journal = get_object_or_404(base, pk=journal_id)
    original = get_object_or_404(base, pk=journal.original_entry_id) if journal.original_entry_id else journal
    entries = [original, *list(base.filter(original_entry=original).order_by('pk')[:2])]
    if len(entries) > 2 or (original.status == 'REVERSED') != (len(entries) == 2):
        raise ValidationError('Resolve the original and reversal relationship before attribution.')
    rows = []
    for entry in entries:
        if entry.status not in {'POSTED', 'REVERSED'} or entry.date >= book.starts_on or entry.book_company_id or entry.book_currency:
            raise ValidationError('Choose an unclassified posted legacy journal before company book activation.')
        lines = list(entry.lines.select_related('account').order_by('line_number')[:1001])
        if not 2 <= len(lines) <= 1000 or any(
            line.tenant_id != company.tenant_id or line.account.tenant_id != company.tenant_id
            or line.account.legal_company_id or line.account.branch_id not in {None, entry.branch_id} for line in lines
        ):
            raise ValidationError('Resolve legacy journal line scope before attribution.')
        debit, credit = sum(line.debit for line in lines), sum(line.credit for line in lines)
        if debit != credit or debit <= 0 or entry.total_debit != debit or entry.total_credit != credit:
            raise ValidationError('Resolve legacy journal totals before attribution.')
        rows.append({'id': str(entry.pk), 'branch_id': str(entry.branch_id), 'date': str(entry.date),
                     'number': entry.entry_number, 'status': entry.status, 'debit': str(debit), 'credit': str(credit),
                     'lines': [(str(line.account_id), str(line.debit), str(line.credit)) for line in lines]})
    if len(rows) == 2:
        original_row, reversal_row = rows
        reversed_lines = Counter((account, credit, debit) for account, debit, credit in original_row['lines'])
        if (original_row['branch_id'] != reversal_row['branch_id'] or reversal_row['status'] != 'POSTED'
                or reversal_row['date'] < original_row['date'] or Counter(reversal_row['lines']) != reversed_lines):
            raise ValidationError('The reversal must match the original journal lines and branch.')
    fingerprint = hashlib.sha256(json.dumps([str(company.pk), currency, rows], sort_keys=True).encode()).hexdigest()
    return entries, fingerprint, [{key: value for key, value in row.items() if key != 'lines'} for row in rows]


class HistoricalCompanyBooks(CompanyBooks):
    @extend_schema(parameters=[ReviewInput])
    def get(self, request, company_id):
        company = self.company(request, company_id)
        data = validated(ReviewInput, request.query_params)
        _, fingerprint, rows = reviewed_group(company, data['journal_id'], data['currency'])
        return Response({'fingerprint': fingerprint, 'journals': rows, 'currency': data['currency']})

    @extend_schema(request=ApplyInput)
    @transaction.atomic
    def post(self, request, company_id):
        company = self.company(request, company_id)
        lock_company_for_write(request, company, {'OWNER'})
        data = validated(ApplyInput, request.data)
        if not data['confirm']:
            raise ValidationError('Confirm that the source records prove ownership and currency.')
        entries, fingerprint, rows = reviewed_group(company, data['journal_id'], data['currency'])
        if fingerprint != data['fingerprint']:
            return Response({'detail': 'Journal evidence changed. Review a new preview.'}, status=409)
        existing = list(HistoricalJournalEvidence.objects.filter(journal__in=entries))
        if existing:
            if len(existing) != len(entries) or any(row.fingerprint != fingerprint or row.evidence_reference != data['evidence_reference'] for row in existing):
                return Response({'detail': 'These journals already have different historical evidence.'}, status=409)
            return Response({'journals': rows, 'currency': data['currency']})
        for entry in entries:
            HistoricalJournalEvidence.objects.create(journal=entry, legal_company=company, currency=data['currency'],
                fingerprint=fingerprint, evidence_reference=data['evidence_reference'], reviewed_by=request.user)
        AuditLog.objects.create(tenant=company.tenant, actor=request.user, action='HISTORICAL_BOOK_EVIDENCE_CONFIRMED',
            object_type='LegalCompany', object_id=str(company.pk), metadata={'journals': [row['id'] for row in rows], 'currency': data['currency']})
        return Response({'journals': rows, 'currency': data['currency']}, status=201)
