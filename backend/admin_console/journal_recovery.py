"""Recover one missing manual journal for review by its workspace owner."""
from datetime import date
from decimal import Decimal
from django.core.exceptions import ValidationError as ModelValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from ledger.models import Account, JournalEntry, JournalEntryLine
from ledger.posting import check_open_period, company_period
from ledger.recovery import JOURNAL_RECOVERY, LINE_FIELDS, WORKFLOW_FIELDS, draft_fingerprint, workflow_digest, workflow_evidence
from operations.models import BulkJob
from tenants.models import Branch, Tenant
from .archive_projection import enforce_selection
from .books_recovery import EXPORT, digest
from .data_management import require_recent_mfa
from .platform_services import record
from .platform_views import PlatformView

class JournalRecoveryInput(serializers.Serializer):
    export_id = serializers.UUIDField()
    journal_id = serializers.UUIDField()
    confirm = serializers.BooleanField(default=False)
    fingerprint = serializers.RegexField(r'^[a-f0-9]{64}$', required=False)
    reason = serializers.CharField(min_length=8, max_length=500)


class JournalRecovery(PlatformView):
    capabilities = {'POST': 'data.restore'}

    @extend_schema(request=JournalRecoveryInput)
    @transaction.atomic
    def post(self, request):
        require_recent_mfa(request)
        form = JournalRecoveryInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        candidate = get_object_or_404(BulkJob, operation=EXPORT, pk=data['export_id'], created_by=request.user)
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=candidate.tenant_id, is_deleted=False)
        journal_id = str(data['journal_id'])
        key = digest([JOURNAL_RECOVERY, str(candidate.pk), journal_id])
        previous = BulkJob.objects.filter(operation=JOURNAL_RECOVERY, preview_token=key, tenant=tenant).first()
        if previous and data['confirm'] and previous.preview['fingerprint'] == data.get('fingerprint'):
            return Response(previous.result)
        snapshot = get_object_or_404(BulkJob.objects.select_for_update(), pk=candidate.pk, expires_at__gt=timezone.now())
        enforce_selection(snapshot, 'journal', data)
        payload = snapshot.result
        if payload.get('tenant_id') != str(tenant.pk):
            raise ValidationError('The backup does not match the tenant.')
        row = next((item for item in payload.get('journals', []) if item['id'] == journal_id), None)
        if not row or row['status'] != 'POSTED' or row['original_entry_id'] or not row['book_company_id'] or not row['book_currency']:
            raise ValidationError('Choose an eligible posted company journal from a current backup.')
        source_type = row.get('source_object_type')
        manual = row['source'] == 'MANUAL' and source_type in {'', 'CompanyManualPosting'}
        if not manual and (row['source'], source_type) not in WORKFLOW_FIELDS:
            raise ValidationError('Choose a standalone manual journal or a supported workflow-linked journal.')
        if any(item['original_entry_id'] == journal_id for item in payload['journals']):
            raise ValidationError('Recover reversals and their originals through a reviewed accounting procedure.')
        branch = get_object_or_404(Branch.objects.select_related('legal_company'), pk=row['branch_id'], tenant=tenant,
                                   legal_company_id=row['book_company_id'], legal_company__is_active=True, active=True)
        if branch.legal_company.currency != row['book_currency']:
            raise ValidationError('The original company currency must match the current book.')
        if (JournalEntry.objects.filter(pk=journal_id).exists()
                or JournalEntry.objects.filter(tenant=tenant, branch=branch, entry_number=row['entry_number']).exists()
                or row.get('source_object_id') and JournalEntry.objects.filter(tenant=tenant, source_object_type=row['source_object_type'], source_object_id=row['source_object_id']).exists()):
            raise ValidationError('The journal or its posting reference already exists.')
        posted_date = date.fromisoformat(row['date'])
        entry = JournalEntry(id=journal_id, tenant=tenant, branch=branch, entry_number=row['entry_number'], date=posted_date,
            period=posted_date.strftime('%Y-%m'), fiscal_year=row['fiscal_year'], reference=row['reference'],
            description=row['description'], source=row['source'], source_object_type=source_type,
            source_object_id=row.get('source_object_id'), created_by=request.user)
        source_fingerprint = None
        try:
            check_open_period(entry)
            fiscal = company_period(entry, 'default')
            if not manual:
                dataset, fields, source_fingerprint = workflow_evidence(entry, row['book_currency'])
                source = next((item for item in payload.get(dataset, []) if item['id'] == row['source_object_id']), None)
                if not source or not set(fields).issubset(source) or workflow_digest(
                        {name: source[name] for name in fields}) != source_fingerprint:
                    raise ValidationError('The workflow record must match the same business snapshot.')
        except ModelValidationError as error:
            raise ValidationError(error.messages) from error
        if not fiscal or fiscal.fiscal_year != entry.fiscal_year:
            raise ValidationError('The original open fiscal year is required for draft recovery.')
        lines = sorted((item for item in payload['journal_lines'] if item['journal_entry_id'] == journal_id), key=lambda item: item['line_number'])
        accounts = {str(item.pk): item for item in Account.objects.filter(tenant=tenant, legal_company=branch.legal_company,
            pk__in={item['account_id'] for item in lines}, is_active=True).filter(**({'allow_manual_entry': True} if manual else {}))}
        originals = {item['id']: item for item in payload['accounts']}
        for line in lines:
            account = accounts.get(line['account_id'])
            original = originals.get(line['account_id'])
            if not account or not original or (account.code, account.account_type) != (original['code'], original['account_type']):
                raise ValidationError('The original company chart accounts and classifications must exist.')
        if (not 2 <= len(lines) <= 1000 or any(not item.get('id') for item in lines)
                or JournalEntryLine.objects.filter(pk__in=[item['id'] for item in lines]).exists()):
            raise ValidationError('The original journal lines cannot be restored safely.')
        debit = sum(Decimal(item['debit']) for item in lines)
        credit = sum(Decimal(item['credit']) for item in lines)
        if debit != credit or debit <= 0 or debit != Decimal(row['total_debit']) or credit != Decimal(row['total_credit']):
            raise ValidationError('The backup journal totals do not reconcile.')
        line_payload = [{field: item[field] for field in LINE_FIELDS} for item in lines]
        fingerprint = digest([key, row, line_payload, source_fingerprint])
        result = {'fingerprint': fingerprint, 'journal_id': journal_id, 'entry_number': entry.entry_number, 'date': row['date'],
                  'company_id': row['book_company_id'], 'currency': row['book_currency'], 'total_debit': str(debit),
                  'line_count': len(lines), 'source': row['source'], 'source_object_id': row.get('source_object_id')}
        if not data['confirm']:
            return Response(result)
        if data.get('fingerprint') != fingerprint:
            return Response({'detail': 'The journal preview changed. Review it again.'}, status=409)
        entry.total_debit, entry.total_credit = debit, credit
        try:
            entry.save(force_insert=True)
            for item in line_payload:
                JournalEntryLine.objects.create(tenant=tenant, journal_entry=entry, **item)
        except ModelValidationError as error:
            raise ValidationError(error.messages) from error
        result.update(restored=True, status='DRAFT')
        entry.refresh_from_db()
        restoration = BulkJob.objects.create(tenant=tenant, created_by=request.user, operation=JOURNAL_RECOVERY, status='COMPLETED',
            preview_token=key, expires_at=snapshot.expires_at,
            preview={'fingerprint': fingerprint, 'draft_fingerprint': draft_fingerprint(entry),
                     'source_fingerprint': source_fingerprint, 'fiscal_year': entry.fiscal_year}, result=result)
        record(request, 'TENANT_JOURNAL_RECOVERY_DRAFT_CREATED', restoration, tenant, data['reason'], {'journal_id': journal_id})
        return Response(result, status=201)
