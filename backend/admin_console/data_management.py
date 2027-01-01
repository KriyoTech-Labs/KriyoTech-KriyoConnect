import hashlib
import json
from datetime import timedelta
from celery import shared_task
from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.db.models import Sum
from django.db.migrations.recorder import MigrationRecorder
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from accounts.models import Membership
from documents.models import Document
from operations.models import BulkJob
from tenants.models import Tenant, LegalCompany, Branch
from .models import AdminStaff
from .platform_services import record
from .platform_views import PlatformView, page_response


@shared_task
def purge_expired_platform_exports():
    # Keep operation/idempotency history; remove only expired generated payloads.
    with transaction.atomic():
        jobs = BulkJob.objects.select_for_update().filter(operation__in=['PLATFORM_METADATA_EXPORT', 'PLATFORM_ACCOUNTING_EXPORT'],
            expires_at__lte=timezone.now()).exclude(result={}).order_by('pk')[:100]
        count = 0
        from .models import AdminAuditLog
        for job in jobs:
            job.result = {}
            job.save(update_fields=['result'])
            action = 'TENANT_ACCOUNTING_EXPORT_PURGED' if job.operation == 'PLATFORM_ACCOUNTING_EXPORT' else 'ORGANIZATION_METADATA_EXPORT_PURGED'
            AdminAuditLog.objects.create(action=action, tenant=job.tenant, object_type='BulkJob',
                object_id=str(job.pk), metadata={'scope': 'expired_generated_payload'})
            count += 1
    return count


class DatabaseOverview(PlatformView):
    capabilities = {'GET': 'database.read'}

    def get(self, request):
        size, sessions = None, None
        recorder = MigrationRecorder(connection)
        migration_count = recorder.migration_qs.count() if recorder.has_table() else None
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_database_size(current_database())')
                size = cursor.fetchone()[0]
                cursor.execute('SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()')
                sessions = cursor.fetchone()[0]
        return Response({'backend': connection.vendor, 'database_bytes': size, 'database_sessions': sessions,
            'applied_migration_count': migration_count,
            'tracked_document_bytes': Document.objects.aggregate(value=Sum('size_bytes'))['value'] or 0,
            'tenant_restore_available': False, 'as_of': timezone.now()})


class BackupHistory(PlatformView):
    capabilities = {'GET': 'database.read'}

    def get(self, request):
        identifier = getattr(settings, 'PLATFORM_RDS_INSTANCE_IDENTIFIER', '')
        if not identifier:
            return Response({'status': 'NOT_CONFIGURED', 'snapshots': [], 'source': 'AWS RDS'})
        import boto3
        from botocore.config import Config
        from botocore.exceptions import BotoCoreError, ClientError
        try:
            client = boto3.client('rds', config=Config(connect_timeout=3, read_timeout=5, retries={'max_attempts': 1}))
            snapshots = client.describe_db_snapshots(DBInstanceIdentifier=identifier, MaxRecords=100).get('DBSnapshots', [])
        except (BotoCoreError, ClientError):
            return Response({'status': 'UNAVAILABLE', 'snapshots': [], 'source': 'AWS RDS'}, status=503)
        return Response({'status': 'OBSERVED', 'source': 'AWS RDS', 'snapshots': [
            {'identifier': row['DBSnapshotIdentifier'], 'status': row['Status'], 'created_at': row.get('SnapshotCreateTime'),
             'encrypted': row.get('Encrypted'), 'type': row.get('SnapshotType')}
            for row in snapshots]})


def require_recent_mfa(request):
    verified_at = request.auth.get('admin_mfa_at') if request.auth else None
    if type(verified_at) is not int or not 0 <= timezone.now().timestamp() - verified_at < 600:
        raise PermissionDenied('Sign in again and complete MFA within the last ten minutes before this sensitive operation.')


class ExportInput(serializers.Serializer):
    tenant_id = serializers.UUIDField()
    idempotency_key = serializers.UUIDField()
    confirm = serializers.BooleanField()
    reason = serializers.CharField(min_length=8, max_length=500)


class MetadataExports(PlatformView):
    capabilities = {'GET': 'data.export', 'POST': 'data.export'}

    def get(self, request):
        rows = BulkJob.objects.filter(operation='PLATFORM_METADATA_EXPORT', created_by=request.user).order_by('-created_at', '-pk')
        return page_response(request, rows, lambda row: {'id': str(row.pk), 'tenant_id': str(row.tenant_id), 'status': row.status,
                                                        'expires_at': row.expires_at, 'created_at': row.created_at})

    @extend_schema(request=ExportInput)
    @transaction.atomic
    def post(self, request):
        require_recent_mfa(request)
        form = ExportInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        if not data['confirm']:
            raise ValidationError('Explicit confirmation is required for an organizational metadata export.')
        AdminStaff.objects.select_for_update().get(pk=request.admin_staff.pk)
        tenant = get_object_or_404(Tenant, pk=data['tenant_id'], is_deleted=False)
        key = hashlib.sha256(f'{request.admin_staff.pk}:{data["idempotency_key"]}'.encode()).hexdigest()
        previous = BulkJob.objects.filter(preview_token=key).first()
        if previous:
            if previous.tenant_id != tenant.pk or previous.preview.get('reason') != data['reason']:
                return Response({'detail': 'Idempotency key was used for another export request.'}, status=409)
            if previous.expires_at <= timezone.now():
                return Response({'detail': 'This export expired. Request a new export with a new key.'}, status=409)
            return Response({'id': str(previous.pk), 'scope': 'organization_metadata', 'expires_at': previous.expires_at})
        if Membership.objects.filter(tenant=tenant).count() > 10000 or Branch.objects.filter(tenant=tenant).count() > 1000 or LegalCompany.objects.filter(tenant=tenant).count() > 1000:
            raise ValidationError('This metadata export exceeds the synchronous export limit. Use an approved offline export procedure.')
        payload = {'scope': 'organization_metadata', 'tenant': {'id': str(tenant.pk), 'name': tenant.name, 'workspace_key': tenant.workspace_key},
            'memberships': list(Membership.objects.filter(tenant=tenant).values('id', 'user__email', 'role', 'is_active', 'branch_scope_enabled')),
            'companies': list(LegalCompany.objects.filter(tenant=tenant).values('id', 'name', 'code', 'currency', 'timezone', 'language', 'is_active')),
            'branches': list(Branch.objects.filter(tenant=tenant).values('id', 'name', 'code', 'active', 'legal_company_id'))}
        payload = json.loads(json.dumps(payload, cls=DjangoJSONEncoder))
        job = BulkJob.objects.create(tenant=tenant, created_by=request.user, operation='PLATFORM_METADATA_EXPORT', status='COMPLETED',
            preview_token=key, expires_at=timezone.now()+timedelta(minutes=10), preview={'reason': data['reason']}, result=payload)
        record(request, 'ORGANIZATION_METADATA_EXPORTED', job, tenant, data['reason'], {'scope': 'organization_metadata'})
        return Response({'id': str(job.pk), 'scope': 'organization_metadata', 'expires_at': job.expires_at}, status=201)


class MetadataDownload(PlatformView):
    capabilities = {'GET': 'data.export'}

    def get(self, request, export_id):
        require_recent_mfa(request)
        job = get_object_or_404(BulkJob, pk=export_id, operation='PLATFORM_METADATA_EXPORT', created_by=request.user,
                               expires_at__gt=timezone.now(), tenant__is_deleted=False)
        record(request, 'ORGANIZATION_METADATA_EXPORT_DOWNLOADED', job, job.tenant)
        response = HttpResponse(json.dumps(job.result, cls=DjangoJSONEncoder), content_type='application/json')
        response['Content-Disposition'] = f'attachment; filename="organization-{job.tenant_id}-metadata.json"'
        response['Cache-Control'] = 'no-store'
        return response
