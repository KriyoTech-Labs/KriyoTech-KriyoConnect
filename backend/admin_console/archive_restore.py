"""Stage ZIP64 sources and hand verified selections to the existing planners."""
import json
import logging
from datetime import timedelta
from hashlib import sha256
from tempfile import TemporaryFile
from uuid import uuid4

from celery import shared_task
from django.core.files import File
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from documents.storage import PrivateDocumentStorage
from operations.models import BulkJob
from partners.context import current_schema, schema_context
from tenants.models import Tenant
from .archive_projection import ArchiveProjection, selection_key, selection_serializer
from .archive_reader import ArchiveReader, archive_byte_limit
from .books_recovery import EXPORT, MAX_SNAPSHOT_BYTES, digest, export_data
from .data_management import require_recent_mfa
from .models import AdminAuditLog, AdminStaff
from .platform_access import capabilities_for
from .platform_services import record
from .platform_views import PlatformView
from .tenant_archive import OPERATION as ARCHIVE, STORAGE as ARCHIVE_STORAGE, archive_key
from .archive_writer import other_schemas

UPLOAD = 'PLATFORM_ZIP_RESTORE_SOURCE'
STORAGE = PrivateDocumentStorage('tenant_archive_restore')
CHUNK_SIZE = 8 * 1024 ** 2
STAGE_TTL = timedelta(hours=2)
WORKER_TTL = timedelta(minutes=20)
logger = logging.getLogger(__name__)


def private_root(tenant_id, job_id):
    return f'{current_schema()}/{tenant_id}/{job_id}'


def upload_part(job, offset):
    return f'{private_root(job.tenant_id, job.pk)}/parts/{offset}'


def uploaded_zip(job):
    return f'{private_root(job.tenant_id, job.pk)}/source.zip'


def projected_document(job, document_id):
    return f'{private_root(job.tenant_id, job.pk)}/documents/{document_id}'


def attach_projected_document(job, row, document, name):
    checksum = sha256()
    size = 0
    try:
        with STORAGE.open(projected_document(job, row['id']), 'rb') as source, TemporaryFile() as verified:
            while chunk := source.read(CHUNK_SIZE):
                size += len(chunk)
                if size > row['size_bytes']:
                    raise ValidationError('The staged document changed. Preview the archive selection again.')
                checksum.update(chunk)
                verified.write(chunk)
            if size != row['size_bytes'] or checksum.hexdigest() != row['checksum_sha256']:
                raise ValidationError('The staged document changed. Preview the archive selection again.')
            verified.seek(0)
            document.file.save(name, File(verified, name=name), save=False)
    except OSError as error:
        raise ValidationError('The staged document is unavailable. Preview the archive selection again.') from error


def save_exact(key, stream):
    stored = STORAGE.save(key, File(stream, name='verified-data'))
    if stored != key:
        STORAGE.delete(stored)
        raise ValidationError('Could not reserve private storage for this archive.')


def discard(key):
    try:
        STORAGE.delete(key)
    except Exception:
        logger.exception('Could not discard private archive restore data.')


def restore_staff(user_id):
    staff = AdminStaff.objects.select_related('user').filter(user_id=user_id, is_active=True).first()
    return staff if staff and 'data.restore' in capabilities_for(staff) else None


def source_state(job):
    stalled = worker_stalled(job)
    return {'id': str(job.pk), 'scope': 'tenant_zip_archive', 'status': job.status, 'expires_at': job.expires_at,
            'received': job.preview.get('received', 0), 'chunk_size': CHUNK_SIZE,
            **{key: job.result[key] for key in ('error', 'archive_created_at') if key in job.result},
            **({'status': BulkJob.Status.FAILED, 'error': 'Archive verification timed out.'} if stalled else {})}


def worker_stalled(job):
    return (job.status == BulkJob.Status.COMMITTED and job.committed_at
            and timezone.now() - job.committed_at > WORKER_TTL)


def own_source(request, source_id, *, lock=False):
    rows = BulkJob.objects.filter(operation=UPLOAD, created_by=request.user, expires_at__gt=timezone.now())
    return get_object_or_404(rows.select_for_update() if lock else rows, pk=source_id)


class SourceInput(serializers.Serializer):
    tenant_id = serializers.UUIDField()
    archive_id = serializers.UUIDField(required=False)
    size_bytes = serializers.IntegerField(min_value=1, required=False)
    reason = serializers.CharField(min_length=8, max_length=500)


class ArchiveRestoreSource(PlatformView):
    capabilities = {'POST': 'data.restore'}

    def post(self, request):
        require_recent_mfa(request)
        form = SourceInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        if ('archive_id' in values) == ('size_bytes' in values):
            raise ValidationError('Choose one completed archive or one ZIP file to upload.')
        tenant = get_object_or_404(Tenant, pk=values['tenant_id'], is_deleted=False)
        expires = timezone.now() + STAGE_TTL
        preview = {}
        status = BulkJob.Status.PREVIEW
        if 'archive_id' in values:
            source = get_object_or_404(BulkJob, pk=values['archive_id'], operation=ARCHIVE, tenant=tenant,
                created_by=request.user, status=BulkJob.Status.COMPLETED, expires_at__gt=timezone.now())
            preview['archive_id'] = str(source.pk)
            expires = min(expires, source.expires_at)
            status = BulkJob.Status.COMMITTED
        else:
            size = values['size_bytes']
            if size > archive_byte_limit() + 128 * 1024 ** 2:
                raise ValidationError('The ZIP file exceeds this installation’s archive capacity.')
            preview.update(size_bytes=size, received=0)
        with transaction.atomic():
            get_object_or_404(Tenant.objects.select_for_update(), pk=tenant.pk, is_deleted=False)
            job = BulkJob.objects.create(tenant=tenant, created_by=request.user, operation=UPLOAD,
                status=status, expires_at=expires, preview=preview, preview_token=digest([UPLOAD, str(uuid4())]))
            record(request, 'TENANT_ZIP_RESTORE_SOURCE_REQUESTED', job, tenant, values['reason'],
                   {'archive_id': preview.get('archive_id')})
            if status == BulkJob.Status.COMMITTED:
                schema = current_schema()
                transaction.on_commit(lambda: queue_assembly(schema, job.pk))
        return Response(source_state(job), status=202 if status == BulkJob.Status.COMMITTED else 201)


class ChunkInput(serializers.Serializer):
    offset = serializers.IntegerField(min_value=0)
    chunk = serializers.FileField()


def queue_assembly(schema, job_id):
    try:
        assemble_restore_archive.delay(schema, str(job_id))
    except Exception:
        logger.exception('Could not queue verification of archive restore source %s', job_id)
        BulkJob.objects.filter(pk=job_id, status=BulkJob.Status.COMMITTED).update(
            status=BulkJob.Status.FAILED, result={'error': 'The archive worker is unavailable.'})


def source_storage(source):
    if 'archive_id' in source.preview:
        original = BulkJob.objects.filter(pk=source.preview['archive_id'], tenant_id=source.tenant_id, operation=ARCHIVE,
            created_by=source.created_by, status=BulkJob.Status.COMPLETED, expires_at__gt=timezone.now()).first()
        if not original:
            raise ValidationError('The completed archive is no longer available.')
        return ARCHIVE_STORAGE, archive_key(original)
    return STORAGE, uploaded_zip(source)


def verified_manifest(input_file, tenant_id):
    with ArchiveReader(input_file, tenant_id) as reader:
        return {'archive_created_at': reader.manifest['created_at'], 'manifest': reader.fingerprint}


class ArchiveRestoreUpload(PlatformView):
    capabilities = {'GET': 'data.restore', 'POST': 'data.restore'}

    def get(self, request, source_id):
        return Response(source_state(own_source(request, source_id)))

    @transaction.atomic
    def post(self, request, source_id):
        require_recent_mfa(request)
        job = own_source(request, source_id, lock=True)
        if job.status != BulkJob.Status.PREVIEW:
            return Response(source_state(job))
        if job.preview['received'] != job.preview['size_bytes']:
            raise ValidationError('Finish uploading all archive parts before verifying.')
        job.status = BulkJob.Status.COMMITTED
        job.save(update_fields=['status'])
        schema = current_schema()
        transaction.on_commit(lambda: queue_assembly(schema, job.pk))
        return Response(source_state(job), status=202)


class ArchiveRestoreChunk(PlatformView):
    capabilities = {'POST': 'data.restore'}
    parser_classes = [MultiPartParser]

    @transaction.atomic
    def post(self, request, source_id):
        job = own_source(request, source_id, lock=True)
        if job.status != BulkJob.Status.PREVIEW:
            return Response({'detail': 'The upload is no longer accepting archive parts.'}, status=409)
        form = ChunkInput(data=request.data)
        form.is_valid(raise_exception=True)
        offset, blob = form.validated_data['offset'], form.validated_data['chunk']
        received = job.preview['received']
        size = job.preview['size_bytes']
        if offset % CHUNK_SIZE or offset >= size or blob.size != min(CHUNK_SIZE, size-offset):
            raise ValidationError('The archive part has an unexpected offset or size.')
        if offset > received:
            return Response({'detail': 'Send archive parts in order.', 'received': received}, status=409)
        if offset == received:
            key = upload_part(job, offset)
            if STORAGE.exists(key):
                STORAGE.delete(key)
            save_exact(key, blob)
            job.preview['received'] += blob.size
            job.save(update_fields=['preview'])
        return Response(source_state(job))


@shared_task(ignore_result=True, soft_time_limit=900, time_limit=960)
def assemble_restore_archive(schema, job_id):
    with schema_context(schema):
        with transaction.atomic():
            job = BulkJob.objects.select_for_update().filter(pk=job_id, operation=UPLOAD,
                status=BulkJob.Status.COMMITTED, committed_at__isnull=True, expires_at__gt=timezone.now()).first()
            if not job:
                return
            job.committed_at = timezone.now()
            job.save(update_fields=['committed_at'])
        key = uploaded_zip(job)
        published = False
        try:
            if not restore_staff(job.created_by_id):
                raise PermissionDenied('Restore permission has been revoked.')
            if 'archive_id' in job.preview:
                storage, original_key = source_storage(job)
                with storage.open(original_key, 'rb') as original:
                    result = verified_manifest(original, job.tenant_id)
            else:
                with TemporaryFile() as output:
                    for offset in range(0, job.preview['size_bytes'], CHUNK_SIZE):
                        expected = min(CHUNK_SIZE, job.preview['size_bytes']-offset)
                        with STORAGE.open(upload_part(job, offset), 'rb') as part:
                            content = part.read(expected + 1)
                        if len(content) != expected:
                            raise ValidationError('An uploaded archive part is incomplete.')
                        output.write(content)
                    result = verified_manifest(output, job.tenant_id)
                    output.seek(0)
                    save_exact(key, output)
            with transaction.atomic():
                current = BulkJob.objects.select_for_update().get(pk=job.pk)
                if current.expires_at <= timezone.now() or not restore_staff(job.created_by_id):
                    raise PermissionDenied('The archive restore session is no longer available.')
                current.status = BulkJob.Status.COMPLETED
                current.result = result
                current.save(update_fields=['status', 'result'])
                AdminAuditLog.objects.create(actor_id=job.created_by_id, tenant_id=job.tenant_id,
                    action='TENANT_ZIP_RESTORE_SOURCE_VERIFIED', object_type='BulkJob', object_id=str(job.pk))
            published = True
        except (ValidationError, PermissionDenied) as error:
            BulkJob.objects.filter(pk=job.pk).update(status=BulkJob.Status.FAILED, result={'error': str(error.detail[0])
                if isinstance(error.detail, list) else str(error.detail)})
        except Exception:
            logger.exception('Could not assemble archive restore source %s', job.pk)
            BulkJob.objects.filter(pk=job.pk).update(status=BulkJob.Status.FAILED,
                result={'error': 'Could not verify the uploaded archive.'})
        finally:
            if not published and 'archive_id' not in job.preview:
                discard(key)
            for offset in range(0, job.preview.get('received', 0), CHUNK_SIZE):
                discard(upload_part(job, offset))


class ProjectionInput(serializers.Serializer):
    kind = serializers.ChoiceField(choices=['accounting', 'business', 'workflow', 'journal'])
    selection = serializers.DictField()


def projection_input(source, request):
    form = ProjectionInput(data=request.data)
    form.is_valid(raise_exception=True)
    kind = form.validated_data['kind']
    selection = selection_serializer(kind)(data={
        **form.validated_data['selection'], 'export_id': str(source.pk), 'confirm': False,
    })
    selection.is_valid(raise_exception=True)
    return kind, selection.validated_data


class ArchiveRestoreProjection(PlatformView):
    capabilities = {'POST': 'data.restore'}

    @transaction.atomic
    def post(self, request, source_id):
        require_recent_mfa(request)
        source = own_source(request, source_id, lock=True)
        if source.status != BulkJob.Status.COMPLETED:
            raise ValidationError('Wait until the archive manifest has been verified.')
        tenant = get_object_or_404(Tenant, pk=source.tenant_id, is_deleted=False)
        kind, data = projection_input(source, request)
        scope = {'kind': kind, 'selection': selection_key(kind, data), 'source_id': str(source.pk),
                 'manifest': source.result['manifest']}
        existing = BulkJob.objects.filter(tenant=tenant, created_by=request.user, operation=EXPORT,
            expires_at__gt=timezone.now(), preview__archive_selection=scope,
            status=BulkJob.Status.COMMITTED).order_by('-created_at').first()
        if existing and not worker_stalled(existing):
            return Response(projection_status(existing))
        job = BulkJob.objects.create(tenant=tenant, created_by=request.user, operation=EXPORT,
            status=BulkJob.Status.COMMITTED, expires_at=min(source.expires_at, timezone.now()+WORKER_TTL),
            preview_token=digest([EXPORT, str(uuid4())]),
            preview={'archive_selection': scope, 'archive_document_ids': scope['selection'].get('document_ids', [])})
        record(request, 'TENANT_ZIP_RESTORE_SELECTION_REQUESTED', job, tenant, data['reason'], scope)
        schema = current_schema()
        transaction.on_commit(lambda: queue_projection(schema, job.pk))
        return Response(projection_status(job), status=202)

class ArchiveRestoreProjectionStatus(PlatformView):
    capabilities = {'GET': 'data.restore'}

    def get(self, request, source_id, selection_id):
        job = get_object_or_404(BulkJob, operation=EXPORT, created_by=request.user, pk=selection_id,
            preview__archive_selection__source_id=str(source_id), expires_at__gt=timezone.now())
        return Response(projection_status(job))

def projection_status(job):
    if worker_stalled(job):
        return {'id': str(job.pk), 'status': BulkJob.Status.FAILED, 'error': 'ZIP selection verification timed out.'}
    return {**export_data(job), 'status': job.status, 'error': job.result.get('error')}


def queue_projection(schema, job_id):
    try:
        project_restore_archive.delay(schema, str(job_id))
    except Exception:
        logger.exception('Could not queue ZIP restore selection %s', job_id)
        BulkJob.objects.filter(pk=job_id, status=BulkJob.Status.COMMITTED).update(
            status=BulkJob.Status.FAILED, result={'error': 'The archive worker is unavailable.'})


def materialize_selection(job, source):
    storage, key = source_storage(source)
    scope = job.preview['archive_selection']
    kind, data = scope['kind'], scope['selection']
    with storage.open(key, 'rb') as file, ArchiveReader(file, job.tenant_id) as reader:
        if scope['manifest'] != reader.fingerprint:
            raise ValidationError('The archive changed after staging.')
        projection = ArchiveProjection(reader)
        getattr(projection, kind)(data)
        documents = projection.payload['document_register'] if kind == 'business' else []
        document_ids = {row['id'] for row in documents}
        if document_ids != set(job.preview['archive_document_ids']):
            raise ValidationError('One or more selected documents are absent from the archive.')
        if documents:
            index = reader.rows(reader.manifest['file_index'], 'files.ndjson', lambda row:
                row['model'] == 'documents.Document' and row['record_id'] in document_ids and row['field'] == 'file')
            index_by_id = {row['record_id']: row for row in index}
            if len(index) != len(index_by_id):
                raise ValidationError('A selected document has duplicate file registrations.')
            for document in documents:
                with TemporaryFile() as output:
                    reader.copy_document(output, document, index_by_id.get(document['id']))
                    save_exact(projected_document(job, document['id']), output)
        serialized = json.dumps(projection.payload, cls=DjangoJSONEncoder)
        if len(serialized) > MAX_SNAPSHOT_BYTES:
            raise ValidationError('Select fewer records for the restore preview.')
    return json.loads(serialized)


@shared_task(ignore_result=True, soft_time_limit=900, time_limit=960)
def project_restore_archive(schema, job_id):
    with schema_context(schema):
        with transaction.atomic():
            job = BulkJob.objects.select_for_update().filter(pk=job_id, operation=EXPORT,
                status=BulkJob.Status.COMMITTED, committed_at__isnull=True, expires_at__gt=timezone.now(),
                preview__archive_selection__isnull=False).first()
            if not job:
                return
            job.committed_at = timezone.now()
            job.save(update_fields=['committed_at'])
        published = False
        try:
            if not restore_staff(job.created_by_id):
                raise PermissionDenied('Restore permission has been revoked.')
            scope = job.preview['archive_selection']
            source = BulkJob.objects.filter(pk=scope['source_id'], operation=UPLOAD, tenant_id=job.tenant_id,
                created_by_id=job.created_by_id, status=BulkJob.Status.COMPLETED, expires_at__gt=timezone.now()).first()
            if not source or not Tenant.objects.filter(pk=job.tenant_id, is_deleted=False).exists():
                raise ValidationError('The verified source archive is no longer available.')
            payload = materialize_selection(job, source)
            with transaction.atomic():
                current = BulkJob.objects.select_for_update().get(pk=job.pk)
                if (current.expires_at <= timezone.now() or source.expires_at <= timezone.now()
                        or not restore_staff(job.created_by_id)):
                    raise PermissionDenied('The archive restore session is no longer available.')
                current.result = payload
                current.status = BulkJob.Status.COMPLETED
                current.expires_at = min(source.expires_at, timezone.now()+timedelta(minutes=10))
                current.save(update_fields=['result', 'status', 'expires_at'])
                AdminAuditLog.objects.create(actor_id=job.created_by_id, tenant_id=job.tenant_id,
                    action='TENANT_ZIP_RESTORE_SELECTION_VERIFIED', object_type='BulkJob', object_id=str(job.pk), metadata=scope)
            published = True
        except (ValidationError, PermissionDenied) as error:
            BulkJob.objects.filter(pk=job.pk).update(status=BulkJob.Status.FAILED, result={'error': str(error.detail[0])
                if isinstance(error.detail, list) else str(error.detail)})
        except Exception:
            logger.exception('Could not verify archive restore selection %s', job.pk)
            BulkJob.objects.filter(pk=job.pk).update(status=BulkJob.Status.FAILED,
                result={'error': 'Could not read or stage the selected archive data.'})
        finally:
            if not published:
                for identifier in job.preview['archive_document_ids']:
                    discard(projected_document(job, identifier))


@shared_task(ignore_result=True)
def purge_expired_archive_restore():
    for schema in [current_schema(), *other_schemas()]:
        try:
            with schema_context(schema):
                purge_current_schema()
        except Exception:
            logger.exception('Could not check ZIP restore retention in schema %s', schema)


@transaction.atomic
def purge_current_schema():
    from django.db.models import Q

    rows = BulkJob.objects.select_for_update(skip_locked=True).filter(expires_at__lte=timezone.now(),
        preview__archive_purged__isnull=True).filter(
        Q(operation=UPLOAD) | Q(operation=EXPORT, preview__archive_selection__isnull=False)).order_by('expires_at')[:100]
    for job in rows:
        try:
            if job.operation == UPLOAD and 'archive_id' not in job.preview:
                STORAGE.delete(uploaded_zip(job))
                # Include a part that reached object storage but did not commit
                # its DB offset before the request stopped.
                end = min(job.preview['size_bytes'], job.preview['received']+CHUNK_SIZE)
                for offset in range(0, end, CHUNK_SIZE):
                    STORAGE.delete(upload_part(job, offset))
            for identifier in job.preview.get('archive_document_ids', []):
                STORAGE.delete(projected_document(job, identifier))
        except Exception:
            logger.exception('Could not purge ZIP restore data for job %s', job.pk)
            continue
        job.result = {}
        job.preview['archive_purged'] = True
        job.save(update_fields=['preview', 'result'])
