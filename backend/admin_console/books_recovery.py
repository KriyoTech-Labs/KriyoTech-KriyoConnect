"""Tenant accounting export and insert-only restoration of selected setup records."""
import hashlib
import json
from datetime import date, timedelta

from django.core.serializers.json import DjangoJSONEncoder
from django.core.exceptions import ValidationError as ModelValidationError
from django.core import signing
from django.db import IntegrityError, transaction
from django.db.models.functions import Length
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from ledger.models import Account, CompanyBook, FiscalPeriod, HistoricalJournalEvidence, JournalEntry, JournalEntryLine
from operations.models import BulkJob
from tenants.models import Branch, LegalCompany, Tenant
from .archive_projection import enforce_selection
from .data_management import ExportInput, require_recent_mfa
from .models import AdminStaff
from .platform_services import record
from .platform_views import PlatformView

EXPORT = 'PLATFORM_ACCOUNTING_EXPORT'
RESTORE = 'PLATFORM_ACCOUNTING_SETUP_RESTORE'
MAX_SNAPSHOT_BYTES = 16 * 1024 * 1024
SNAPSHOT_SIGNER = 'platform-accounting-snapshot-v1'
CHART_FIELDS = ('code', 'name', 'account_type', 'normal_balance', 'is_active')
CHART_OPTIONS = ('description', 'sub_type', 'is_system', 'allow_manual_entry', 'gst_applicable', 'gst_rate')


def digest(value):
    return hashlib.sha256(json.dumps(value, cls=DjangoJSONEncoder, sort_keys=True).encode()).hexdigest()


def bounded(rows, fields, limit):
    result = list(rows.order_by('pk').values(*fields)[:limit+1])
    if len(result) > limit:
        raise ValidationError('This snapshot exceeds the synchronous accounting export limit.')
    return result


def export_payload(tenant):
    branches = Branch.objects.filter(tenant=tenant)
    if branches.filter(legal_company__isnull=False).exclude(legal_company__tenant=tenant).exists():
        raise ValidationError('Review branch company ownership before exporting this workspace.')
    accounts = Account.objects.filter(tenant=tenant)
    journals = JournalEntry.objects.filter(tenant=tenant)
    lines = JournalEntryLine.objects.filter(tenant=tenant, journal_entry__tenant=tenant, account__tenant=tenant)
    if JournalEntryLine.objects.filter(journal_entry__tenant=tenant).exclude(tenant=tenant, account__tenant=tenant).exists():
        raise ValidationError('Review journal line ownership before exporting this workspace.')
    if journals.annotate(description_size=Length('description')).filter(description_size__gt=12000).exists():
        raise ValidationError('This snapshot contains journal descriptions beyond the synchronous export limit.')
    return {
        'schema_version': 1, 'scope': 'tenant_accounting', 'tenant_id': str(tenant.pk), 'created_at': timezone.now(),
        'companies': bounded(LegalCompany.objects.filter(tenant=tenant), ['id', 'code', 'name', 'currency', 'timezone', 'language', 'is_active'], 250),
        'branches': bounded(branches, ['id', 'code', 'name', 'legal_company_id', 'active', 'is_default'], 1000),
        'books': bounded(CompanyBook.objects.filter(legal_company__tenant=tenant), ['legal_company_id', 'starts_on'], 250),
        'accounts': bounded(accounts, ('id', 'legal_company_id', 'branch_id', 'parent_id', 'level',
            *CHART_FIELDS, *CHART_OPTIONS, 'opening_balance', 'opening_balance_date', 'opening_balance_side'), 2000),
        'periods': bounded(FiscalPeriod.objects.filter(tenant=tenant), ['id', 'legal_company_id', 'branch_id', 'name',
            'period_start', 'period_end', 'fiscal_year', 'quarter', 'month', 'status'], 2000),
        'journals': bounded(journals, ['id', 'branch_id', 'book_company_id', 'book_currency', 'entry_number', 'date', 'reference', 'description', 'status', 'source', 'source_object_type', 'source_object_id', 'fiscal_year', 'total_debit', 'total_credit', 'original_entry_id'], 5000),
        'journal_lines': bounded(lines, ['id', 'journal_entry_id', 'account_id', 'line_number', 'debit', 'credit', 'description', 'cost_center', 'project', 'department'], 20000),
        'historical_attributions': bounded(HistoricalJournalEvidence.objects.filter(journal__tenant=tenant, legal_company__tenant=tenant), ['journal_id', 'legal_company_id', 'currency', 'reviewed_at'], 5000),
    }


def export_data(job):
    return {'id': str(job.pk), 'tenant_id': str(job.tenant_id), 'expires_at': job.expires_at, 'scope': job.result.get('scope')}


class AccountingExports(PlatformView):
    capabilities = {'POST': 'data.export'}
    scope = 'tenant_accounting'
    input_serializer = ExportInput

    def build_payload(self, tenant, options):
        return export_payload(tenant)

    @extend_schema(request=ExportInput)
    @transaction.atomic
    def post(self, request):
        require_recent_mfa(request)
        form = self.input_serializer(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        if not data['confirm']:
            raise ValidationError('Confirm the accounting data export.')
        AdminStaff.objects.select_for_update().get(pk=request.admin_staff.pk)
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=data['tenant_id'])
        key = digest([EXPORT, str(request.user.pk), str(data['idempotency_key'])] if self.scope == 'tenant_accounting' else
                     [EXPORT, self.scope, str(request.user.pk), str(data['idempotency_key'])])
        existing = BulkJob.objects.filter(preview_token=key).first()
        if existing:
            if (existing.tenant_id != tenant.pk or existing.expires_at <= timezone.now() or not existing.result
                    or bool(existing.preview.get('includes_documents')) != bool(data.get('include_documents'))):
                return Response({'detail': 'The export key already identifies another or expired export.'}, status=409)
            return Response(export_data(existing))
        serialized = json.dumps(self.build_payload(tenant, data), cls=DjangoJSONEncoder)
        if len(serialized) > MAX_SNAPSHOT_BYTES:
            raise ValidationError('This snapshot exceeds the 16 MiB accounting export limit.')
        payload = json.loads(serialized)
        job = BulkJob.objects.create(tenant=tenant, created_by=request.user, operation=EXPORT, status='COMPLETED',
            preview_token=key, expires_at=timezone.now()+timedelta(minutes=10), result=payload,
            preview={'includes_documents': bool(data.get('include_documents'))})
        record(request, 'TENANT_ACCOUNTING_EXPORTED' if self.scope == 'tenant_accounting' else 'TENANT_BUSINESS_EXPORTED',
               job, tenant, data['reason'], {'journals': len(payload['journals']), 'scope': self.scope})
        return Response(export_data(job), status=201)


class AccountingExportDownload(PlatformView):
    capabilities = {'GET': 'data.export'}

    def get(self, request, export_id):
        require_recent_mfa(request)
        job = get_object_or_404(BulkJob, operation=EXPORT, pk=export_id, created_by=request.user, expires_at__gt=timezone.now())
        if not job.result:
            raise ValidationError('The export payload expired.')
        if job.preview.get('archive_selection'):
            raise ValidationError('A ZIP restore selection is available only for restore.')
        record(request, 'TENANT_ACCOUNTING_EXPORT_DOWNLOADED', job, job.tenant)
        signature = signing.TimestampSigner(salt=SNAPSHOT_SIGNER).sign(digest(job.result))
        response = HttpResponse(json.dumps({**job.result, 'integrity': signature}), content_type='application/json')
        label = 'business' if job.result.get('scope') == 'tenant_business' else 'accounting'
        response['Content-Disposition'] = f'attachment; filename="tenant-{job.tenant_id}-{label}.json"'
        return response


class StageInput(serializers.Serializer):
    snapshot = serializers.FileField()
    tenant_id = serializers.UUIDField()
    reason = serializers.CharField(min_length=8, max_length=500)
    confirm = serializers.BooleanField()


class StageAccountingSnapshot(PlatformView):
    capabilities = {'POST': 'data.restore'}
    parser_classes = [MultiPartParser]

    @extend_schema(request={'multipart/form-data': StageInput})
    @transaction.atomic
    def post(self, request):
        require_recent_mfa(request)
        form = StageInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        if not data['confirm']:
            raise ValidationError('Confirm staging this accounting backup for recovery.')
        uploaded = data['snapshot']
        maximum = MAX_SNAPSHOT_BYTES + 1024
        if uploaded.size > maximum:
            raise ValidationError('The accounting backup exceeds the staging limit.')
        content = uploaded.read(maximum + 1)
        try:
            if len(content) > maximum:
                raise ValueError
            payload = json.loads(content)
            if not isinstance(payload, dict):
                raise ValueError
            signature = payload.pop('integrity', None)
            if not isinstance(signature, str) or len(signature) > 256:
                raise ValueError
            expected = signing.TimestampSigner(salt=SNAPSHOT_SIGNER).unsign(signature, max_age=timedelta(days=90))
            versions = {'tenant_accounting': 1, 'tenant_business': 2}
            if expected != digest(payload) or versions.get(payload.get('scope')) != payload.get('schema_version') or not payload.get('schema_version'):
                raise ValueError
        except (ValueError, TypeError, RecursionError, signing.BadSignature):
            raise ValidationError('Choose an intact accounting backup issued by this installation within the last 90 days.') from None
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=data['tenant_id'], is_deleted=False)
        if payload.get('tenant_id') != str(tenant.pk):
            raise ValidationError('The accounting backup belongs to a different tenant.')
        job = BulkJob.objects.create(tenant=tenant, created_by=request.user, operation=EXPORT, status='COMPLETED',
            preview_token=digest(['STAGED_ACCOUNTING', signature, str(request.user.pk), timezone.now().isoformat()]),
            expires_at=timezone.now()+timedelta(minutes=10), result=payload)
        record(request, 'TENANT_ACCOUNTING_BACKUP_STAGED', job, tenant, data['reason'])
        return Response(export_data(job), status=201)


class RestoreInput(serializers.Serializer):
    export_id = serializers.UUIDField()
    source_company_id = serializers.UUIDField()
    target_company_id = serializers.UUIDField()
    sections = serializers.ListField(child=serializers.ChoiceField(choices=['chart', 'calendar']), min_length=1, max_length=2)
    fingerprint = serializers.RegexField(r'^[a-f0-9]{64}$', required=False)
    confirm = serializers.BooleanField(default=False)
    reason = serializers.CharField(min_length=8, max_length=500)


class AccountingSetupRestore(PlatformView):
    capabilities = {'POST': 'data.restore'}

    @extend_schema(request=RestoreInput)
    @transaction.atomic
    def post(self, request):
        require_recent_mfa(request)
        form = RestoreInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        candidate = get_object_or_404(BulkJob, operation=EXPORT, pk=data['export_id'], created_by=request.user)
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=candidate.tenant_id, is_deleted=False)
        target = get_object_or_404(LegalCompany, pk=data['target_company_id'], tenant=tenant, is_active=True)
        sections = sorted(set(data['sections']))
        key = digest([RESTORE, str(candidate.pk), str(data['source_company_id']), str(target.pk), sections])
        previous = BulkJob.objects.filter(operation=RESTORE, preview_token=key, tenant=tenant).first()
        if previous and data['confirm'] and previous.preview.get('fingerprint') == data.get('fingerprint'):
            return Response(previous.result)
        job = get_object_or_404(BulkJob.objects.select_for_update(), pk=candidate.pk, expires_at__gt=timezone.now())
        enforce_selection(job, 'accounting', data)
        payload = job.result
        source_id = str(data['source_company_id'])
        source = next((row for row in payload.get('companies', []) if row['id'] == source_id), None)
        if not source or target.currency != source['currency'] or payload.get('schema_version') not in {1, 2}:
            raise ValidationError('Choose a company in this export and a matching target currency.')
        if (CompanyBook.objects.filter(pk=target.pk).exists() or JournalEntry.objects.filter(branch__legal_company=target).exists()
                or 'chart' in sections and Account.objects.filter(legal_company=target).exists()
                or 'calendar' in sections and FiscalPeriod.objects.filter(legal_company=target).exists()):
            raise ValidationError('Restore requires an inactive accounting book with empty selected sections and no journals.')
        accounts = [row for row in payload['accounts'] if row['legal_company_id'] == source_id] if 'chart' in sections else []
        periods = [row for row in payload['periods'] if row['legal_company_id'] == source_id] if 'calendar' in sections else []
        original_company = source_id == str(target.pk)
        if original_company and (Account.objects.filter(pk__in=[row['id'] for row in accounts]).exists()
                                 or FiscalPeriod.objects.filter(pk__in=[row['id'] for row in periods]).exists()):
            raise ValidationError('An original chart account or fiscal period ID already exists.')
        fingerprint = digest([key, target.currency, accounts, periods])
        result = {'account_count': len(accounts), 'period_count': len(periods), 'target_company_id': str(target.pk),
                  'preserves_record_ids': original_company, 'fingerprint': fingerprint}
        if not data['confirm']:
            return Response(result)
        if fingerprint != data.get('fingerprint'):
            return Response({'detail': 'The restore preview changed. Review a fresh preview.'}, status=409)
        if not accounts and not periods:
            raise ValidationError('The selected sections have no setup records to restore.')
        try:
            with transaction.atomic():
                restore_configuration(tenant, target, request.user, accounts, periods, original_company=original_company)
        except ModelValidationError as error:
            raise ValidationError(error.messages) from error
        except IntegrityError:
            return Response({'detail': 'A chart account or fiscal period conflicts with the restore.'}, status=409)
        result['restored'] = True
        restoration = BulkJob.objects.create(tenant=tenant, created_by=request.user, operation=RESTORE, status='COMPLETED',
            preview_token=key, expires_at=job.expires_at, preview={'fingerprint': fingerprint}, result=result)
        record(request, 'TENANT_ACCOUNTING_SETUP_RESTORED', restoration, tenant, data['reason'],
               {'target_company_id': str(target.pk), 'sections': sections})
        return Response(result, status=201)


def restore_configuration(tenant, target, actor, accounts, periods, *, original_company):
    mapping = {}
    for row in sorted(accounts, key=lambda row: (row['level'], row['code'])):
        parent = mapping.get(row['parent_id'])
        if row['parent_id'] and not parent:
            raise ValidationError('A chart parent is missing from the selected company.')
        fields = {name: row[name] for name in (*CHART_FIELDS, *CHART_OPTIONS) if name in row}
        if original_company:
            fields['id'] = row['id']
        mapping[row['id']] = Account.objects.create(tenant=tenant, legal_company=target, parent=parent,
                                                   created_by=actor, **fields)
    for row in periods:
        identity = {'id': row['id']} if original_company else {}
        FiscalPeriod.objects.create(tenant=tenant, legal_company=target, name=row['name'], fiscal_year=row['fiscal_year'],
            quarter=row.get('quarter'), month=row.get('month'), period_start=date.fromisoformat(row['period_start']),
            period_end=date.fromisoformat(row['period_end']), **identity)
