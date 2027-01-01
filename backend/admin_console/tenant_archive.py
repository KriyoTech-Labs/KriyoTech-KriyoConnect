"""Background generation and authenticated download of large tenant archives."""
import logging
from datetime import timedelta
from hashlib import sha256
from tempfile import TemporaryFile
from uuid import uuid4

from asgiref.sync import sync_to_async
from botocore.exceptions import BotoCoreError, ClientError
from celery import shared_task
from django.core import signing
from django.core.files import File
from django.db import connection, transaction
from django.http import FileResponse
from django.core.handlers.asgi import ASGIRequest
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.browser_sessions import NoStoreAuth
from documents.storage import PrivateDocumentStorage
from operations.models import BulkJob
from partners.context import current_schema, schema_context
from tenants.models import Tenant
from .archive_writer import ArchiveLimitExceeded, other_schemas, write_archive
from .books_recovery import digest
from .data_management import ExportInput, require_recent_mfa
from .models import AdminAuditLog, AdminStaff
from .platform_access import capabilities_for
from .platform_services import record
from .platform_views import PlatformView

OPERATION = 'PLATFORM_TENANT_ERP_ARCHIVE'
TICKET_SALT = 'platform-tenant-archive-download-v1'
STORAGE = PrivateDocumentStorage('tenant_archives')
RETENTION = timedelta(hours=24)
WORKER_LEASE = timedelta(minutes=20)
logger = logging.getLogger(__name__)


def archive_key(job):
    return f'{current_schema()}/{job.tenant_id}/{job.pk}.zip'


def archive_status(job):
    stalled = (job.status == BulkJob.Status.COMMITTED and job.committed_at
               and timezone.now() - job.committed_at > WORKER_LEASE)
    return {
        'id': str(job.pk), 'tenant_id': str(job.tenant_id), 'status': BulkJob.Status.FAILED if stalled else job.status,
        'expires_at': job.expires_at, 'includes_files': job.preview['include_files'],
        **{key: job.result[key] for key in ('datasets', 'file_counts', 'size_bytes', 'error') if key in job.result},
        **({'error': 'The export worker timed out. Request a new export.'} if stalled else {}),
    }


def export_staff(user_id):
    staff = AdminStaff.objects.select_related('user').filter(user_id=user_id, is_active=True).first()
    return staff if staff and 'data.export' in capabilities_for(staff) else None


def fail_archive(job_id, message):
    BulkJob.objects.filter(pk=job_id, operation=OPERATION, status=BulkJob.Status.COMMITTED).update(
        status=BulkJob.Status.FAILED, result={'error': message})


@shared_task(ignore_result=True, soft_time_limit=900, time_limit=960)
def generate_tenant_archive(schema, job_id):
    with schema_context(schema):
        generate_archive(job_id)


def generate_archive(job_id):
    with transaction.atomic():
        job = BulkJob.objects.select_for_update().filter(pk=job_id, operation=OPERATION,
            status=BulkJob.Status.COMMITTED, committed_at__isnull=True, expires_at__gt=timezone.now()).first()
        if job is None:
            return
        if not export_staff(job.created_by_id):
            fail_archive(job.pk, 'Export permission has been revoked.')
            return
        job.committed_at = timezone.now()
        job.save(update_fields=['committed_at'])
    key = archive_key(job)
    stored = None
    published = False
    try:
        with TemporaryFile() as archive:
            standalone = not connection.in_atomic_block
            with transaction.atomic():
                if connection.vendor == 'postgresql' and standalone:
                    with connection.cursor() as cursor:
                        cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                tenant = Tenant.objects.get(pk=job.tenant_id)
                summary = write_archive(archive, tenant, job.preview['include_files'])
            archive.seek(0)
            stored = STORAGE.save(key, File(archive, name='archive.zip'))
        with transaction.atomic():
            current = BulkJob.objects.select_for_update().filter(pk=job.pk, status=BulkJob.Status.COMMITTED,
                expires_at__gt=timezone.now()).first()
            if current and export_staff(current.created_by_id) and stored == key:
                current.result = {**summary, 'stored': True}
                current.expires_at = timezone.now() + RETENTION
                current.status = BulkJob.Status.COMPLETED
                current.save(update_fields=['result', 'expires_at', 'status'])
                AdminAuditLog.objects.create(actor_id=job.created_by_id, tenant_id=job.tenant_id,
                    action='TENANT_ERP_ARCHIVE_COMPLETED', object_type='BulkJob', object_id=str(job.pk), metadata=summary)
                ready = True
            else:
                ready = False
                fail_archive(job.pk, 'Export was no longer available to publish.')
        published = ready
    except ArchiveLimitExceeded as error:
        fail_archive(job.pk, str(error))
    except Exception:
        logger.exception('Tenant ERP archive generation failed for job %s', job.pk)
        fail_archive(job.pk, 'Archive generation failed. Request a new export or contact platform operations.')
    finally:
        if not published:
            # Delete only this job's object. An interrupted write may have
            # created the deterministic key before the storage call returned.
            for object_key in {stored, key} - {None}:
                try:
                    STORAGE.delete(object_key)
                except Exception:
                    logger.exception('Could not discard archive output for job %s', job.pk)


def queue_archive(schema, job_id):
    try:
        generate_tenant_archive.delay(schema, str(job_id))
    except Exception:
        logger.exception('Could not queue tenant archive job %s', job_id)
        fail_archive(job_id, 'The export worker is unavailable. Request a new export.')


@shared_task(ignore_result=True)
def purge_expired_tenant_archives():
    schemas = [current_schema(), *other_schemas()]
    for schema in schemas:
        try:
            with schema_context(schema), transaction.atomic():
                jobs = BulkJob.objects.select_for_update(skip_locked=True).filter(operation=OPERATION,
                    expires_at__lte=timezone.now(), result__purged__isnull=True).order_by('expires_at')[:100]
                for job in jobs:
                    try:
                        STORAGE.delete(archive_key(job))
                    except Exception:
                        logger.exception('Could not purge expired archive %s', job.pk)
                        continue
                    job.result = {'purged': True}
                    job.save(update_fields=['result'])
        except Exception:
            logger.exception('Could not check archive retention in schema %s', schema)


class ArchiveInput(ExportInput):
    include_files = serializers.BooleanField(default=True)


class TenantArchiveExports(PlatformView):
    capabilities = {'GET': 'data.export', 'POST': 'data.export'}

    def get(self, request):
        tenant_id = serializers.UUIDField().run_validation(request.query_params.get('tenant_id'))
        jobs = BulkJob.objects.filter(operation=OPERATION, created_by=request.user, tenant_id=tenant_id,
            expires_at__gt=timezone.now()).order_by('-created_at', '-pk')[:10]
        return Response({'results': [archive_status(job) for job in jobs]})

    @extend_schema(request=ArchiveInput)
    @transaction.atomic
    def post(self, request):
        require_recent_mfa(request)
        form = ArchiveInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        if not data['confirm']:
            raise ValidationError('Confirm the tenant ERP archive export.')
        AdminStaff.objects.select_for_update().get(pk=request.admin_staff.pk)
        if not export_staff(request.user.pk):
            raise PermissionDenied('Export permission is required.')
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=data['tenant_id'])
        key = digest([OPERATION, str(request.user.pk), str(data['idempotency_key'])])
        job = BulkJob.objects.filter(preview_token=key).first()
        if job:
            if (job.tenant_id != tenant.pk or job.preview['include_files'] != data['include_files']
                    or job.expires_at <= timezone.now()):
                return Response({'detail': 'The request key is already in use by another export.'}, status=409)
            return Response(archive_status(job))
        pending = BulkJob.objects.filter(tenant=tenant, operation=OPERATION, status=BulkJob.Status.COMMITTED,
                                         expires_at__gt=timezone.now())
        pending.filter(committed_at__lt=timezone.now()-WORKER_LEASE).update(
            status=BulkJob.Status.FAILED, result={'error': 'The export worker timed out. Request a new export.'})
        if pending.exists():
            return Response({'detail': 'An export is already running for this tenant.'}, status=409)
        job = BulkJob.objects.create(tenant=tenant, created_by=request.user, operation=OPERATION, preview_token=key,
            status=BulkJob.Status.COMMITTED, preview={'include_files': data['include_files']},
            expires_at=timezone.now()+timedelta(hours=2))
        record(request, 'TENANT_ERP_ARCHIVE_REQUESTED', job, tenant, data['reason'], {'include_files': data['include_files']})
        schema = current_schema()
        transaction.on_commit(lambda: queue_archive(schema, job.pk))
        return Response(archive_status(job), status=202)


def own_archive(request, job_id, *, status=None):
    jobs = BulkJob.objects.filter(operation=OPERATION, created_by=request.user, expires_at__gt=timezone.now())
    if status:
        jobs = jobs.select_for_update().filter(status=status)
    return get_object_or_404(jobs, pk=job_id)


class TenantArchiveStatus(PlatformView):
    capabilities = {'GET': 'data.export'}

    def get(self, request, job_id):
        return Response(archive_status(own_archive(request, job_id)))


class TenantArchiveTicket(PlatformView):
    capabilities = {'POST': 'data.export'}

    @transaction.atomic
    def post(self, request, job_id):
        require_recent_mfa(request)
        job = own_archive(request, job_id, status=BulkJob.Status.COMPLETED)
        nonce = uuid4().hex
        job.result['download_nonce'] = sha256(nonce.encode()).hexdigest()
        job.save(update_fields=['result'])
        return Response({'ticket': signing.dumps({'schema': current_schema(), 'job': str(job.pk), 'nonce': nonce}, salt=TICKET_SALT)})


class TenantArchiveDownload(NoStoreAuth, APIView):
    # The single-use ticket carries the authority for a native browser file
    # download. It is sent in the POST body and never appears in the URL.
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, job_id):
        ticket = request.data.get('ticket')
        try:
            if not isinstance(ticket, str) or len(ticket) > 1024:
                raise ValueError
            data = signing.loads(ticket, salt=TICKET_SALT, max_age=90)
            if data['job'] != str(job_id):
                raise ValueError
        except (KeyError, TypeError, ValueError, signing.BadSignature):
            raise PermissionDenied('A current archive download ticket is required.') from None
        with schema_context(data['schema']), transaction.atomic():
            job = get_object_or_404(BulkJob.objects.select_for_update().filter(operation=OPERATION,
                status=BulkJob.Status.COMPLETED, expires_at__gt=timezone.now()), pk=job_id)
            staff = export_staff(job.created_by_id)
            if not staff or job.result.get('download_nonce') != sha256(data['nonce'].encode()).hexdigest():
                raise PermissionDenied('This archive download ticket is no longer available.')
            try:
                file = STORAGE.open(archive_key(job), mode='rb')
            except (OSError, BotoCoreError, ClientError):
                return Response({'detail': 'The archive is unavailable.'}, status=503)
            try:
                job.result.pop('download_nonce')
                job.save(update_fields=['result'])
                AdminAuditLog.objects.create(actor=staff.user, actor_role=staff.role, tenant_id=job.tenant_id,
                    action='TENANT_ERP_ARCHIVE_DOWNLOADED', object_type='BulkJob', object_id=str(job.pk))
                response = FileResponse(file, as_attachment=True, filename=f'tenant-{job.tenant_id}-erp.zip',
                                        content_type='application/zip')
                response.block_size = 1024 * 1024
                if isinstance(request._request, ASGIRequest):
                    response.streaming_content = async_chunks(file)
                return response
            except Exception:
                file.close()
                raise


async def async_chunks(file):
    read = sync_to_async(file.read, thread_sensitive=False)
    try:
        while chunk := await read(1024 * 1024):
            yield chunk
    finally:
        file.close()
