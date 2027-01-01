import json
import random
from datetime import date, timedelta
from hashlib import sha256
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from documents.models import Document
from ledger.models import Account, FiscalPeriod
from operations.models import BulkJob
from tenants.models import LegalCompany, Tenant
from vendors.models import Vendor
from . import archive_restore
from .archive_writer import write_archive
from .books_recovery import MAX_SNAPSHOT_BYTES
from .models import AdminStaff
from .test_helpers import authenticate_staff

SOURCES = '/api/v1/platform/archive-restore-sources'
RESTORE = '/api/v1/platform/tenant-business-restore'


@pytest.mark.django_db
def test_upload_and_restore_a_zip_and_selected_document_over_16_mib(settings, tmp_path, monkeypatch, django_capture_on_commit_callbacks):
    settings.MEDIA_ROOT = tmp_path / 'media'
    settings.TENANT_ARCHIVE_RESTORE_PRIVATE_ROOT = tmp_path / 'restore'
    settings.STORAGE_BACKEND = 'local'
    tenant = Tenant.objects.create(name='ZIP restore tenant', workspace_key='zip-restore')
    byte_content = random.Random(498).randbytes(17 * 1024 ** 2)
    document = Document(tenant=tenant, filename='large-file.bin', media_type='application/octet-stream',
                        size_bytes=len(byte_content), checksum_sha256=sha256(byte_content).hexdigest())
    document.file.save('large-file.bin', ContentFile(byte_content), save=False)
    document.save()
    doc_id = str(document.pk)
    vendor = Vendor.objects.create(tenant=tenant, name='Original vendor', email_domains=['example.test'])
    company = LegalCompany.objects.create(tenant=tenant, name='Original company', code='original')
    account = Account.objects.create(tenant=tenant, legal_company=company, code='100', name='Bank', account_type='ASSET')
    period = FiscalPeriod.objects.create(tenant=tenant, legal_company=company, name='January', fiscal_year=2027,
                                        period_start=date(2027, 1, 1), period_end=date(2027, 1, 31))
    zipped = BytesIO()
    write_archive(zipped, tenant, include_files=True)
    bundle = zipped.getvalue()
    assert len(bundle) > MAX_SNAPSHOT_BYTES
    document.delete()
    Account.objects.filter(pk=account.pk).delete()
    FiscalPeriod.objects.filter(pk=period.pk).delete()
    Vendor.objects.filter(pk=vendor.pk).delete()
    LegalCompany.objects.filter(pk=company.pk).delete()
    client = APIClient()
    authenticate_staff(client, AdminStaff.objects.create(user=User.objects.create_user(
        username='zip-restore', email='zip-restore@example.test'), role='SUPER_ADMIN'))
    queued = []
    monkeypatch.setattr(archive_restore.assemble_restore_archive, 'delay', lambda *args: queued.append(args))
    projections = []
    monkeypatch.setattr(archive_restore.project_restore_archive, 'delay', lambda *args: projections.append(args))
    opened = client.post(SOURCES, {'tenant_id': str(tenant.pk), 'size_bytes': len(bundle),
        'reason': 'Restore reviewed large ZIP archive'}, format='json')
    assert opened.status_code == 201, opened.data
    source = f'{SOURCES}/{opened.data["id"]}'
    step = opened.data['chunk_size']
    assert client.post(source).status_code == 400
    for offset in range(0, len(bundle), step):
        chunk = bundle[offset:offset+step]
        def post_part():
            return client.post(f'{source}/part', {'offset': offset, 'chunk': SimpleUploadedFile('part', chunk)}, format='multipart')
        reply = post_part()
        assert reply.status_code == 200 and reply.data['received'] == offset + len(chunk), reply.data
        if offset == 0:
            assert post_part().data['received'] == len(chunk)
    with django_capture_on_commit_callbacks(execute=True):
        assert client.post(source).status_code == 202
    archive_restore.assemble_restore_archive(*queued[0])
    assert client.get(source).data['status'] == 'COMPLETED'
    selection = {'company_ids': [str(company.pk)], 'vendor_ids': [str(vendor.pk)], 'document_ids': [doc_id],
                 'reason': 'Preview the selected ZIP records'}
    with django_capture_on_commit_callbacks(execute=True):
        projected = client.post(f'{source}/selection', {'kind': 'business', 'selection': selection}, format='json')
    assert projected.status_code == 202, projected.data
    archive_restore.project_restore_archive(*projections[0])
    status = client.get(f'{source}/selection/{projected.data["id"]}')
    assert status.data['status'] == 'COMPLETED', status.data
    restore = {**selection, 'export_id': projected.data['id']}
    preview = client.post(RESTORE, restore, format='json')
    assert preview.status_code == 200 and preview.data['document_count'] == 1, preview.data
    assert client.post(RESTORE, {**restore, 'vendor_ids': []}, format='json').status_code == 400
    assert client.post(RESTORE, {**restore, 'confirm': True, 'fingerprint': '0'*64}, format='json').status_code == 409
    assert not Vendor.objects.filter(pk=vendor.pk).exists()
    commit = {**restore, 'confirm': True, 'fingerprint': preview.data['fingerprint']}
    recovered = client.post(RESTORE, commit, format='json')
    assert recovered.status_code == 201, recovered.data
    assert client.post(RESTORE, commit, format='json').status_code == 200
    assert Vendor.objects.get(pk=vendor.pk).email_domains == ['example.test']
    with Document.objects.get(pk=doc_id).file.open('rb') as restored:
        assert sha256(restored.read()).hexdigest() == sha256(byte_content).hexdigest()
    setup = {'source_company_id': str(company.pk), 'target_company_id': str(company.pk),
             'sections': ['chart', 'calendar'], 'reason': 'Recover chart and calendar from the ZIP'}
    with django_capture_on_commit_callbacks(execute=True):
        projected = client.post(f'{source}/selection', {'kind': 'accounting', 'selection': setup}, format='json')
    assert projected.status_code == 202, projected.data
    archive_restore.project_restore_archive(*projections[1])
    setup['export_id'] = projected.data['id']
    path = '/api/v1/platform/accounting-setup-restore'
    reviewed = client.post(path, setup, format='json')
    assert reviewed.status_code == 200 and reviewed.data['preserves_record_ids'], reviewed.data
    result = client.post(path, {**setup, 'confirm': True, 'fingerprint': reviewed.data['fingerprint']}, format='json')
    assert result.status_code == 201, result.data
    assert Account.objects.filter(pk=account.pk, legal_company_id=company.pk).exists()
    assert FiscalPeriod.objects.filter(pk=period.pk, legal_company_id=company.pk).exists()
    source_job = BulkJob.objects.get(pk=opened.data['id'])
    document_job = BulkJob.objects.get(pk=restore['export_id'])
    source_key = archive_restore.uploaded_zip(source_job)
    document_key = archive_restore.projected_document(document_job, doc_id)
    assert archive_restore.STORAGE.exists(source_key)
    assert archive_restore.STORAGE.exists(document_key)
    BulkJob.objects.filter(pk__in=[source_job.pk, document_job.pk]).update(expires_at=timezone.now()-timedelta(seconds=1))
    archive_restore.purge_current_schema()
    assert not archive_restore.STORAGE.exists(source_key)
    assert not archive_restore.STORAGE.exists(document_key)
    assert Document.objects.get(pk=doc_id).file.storage.exists(Document.objects.get(pk=doc_id).file.name)


@pytest.mark.django_db
def test_manifest_and_selected_dataset_integrity():
    from rest_framework.exceptions import ValidationError
    from .archive_projection import ArchiveProjection
    from .archive_reader import ArchiveReader

    tenant = Tenant.objects.create(name='Signature tenant', workspace_key='signature-tenant')
    other = Tenant.objects.create(name='Foreign ZIP tenant', workspace_key='foreign-zip-tenant')
    company = LegalCompany.objects.create(tenant=tenant, name='Original', code='original')
    original = BytesIO()
    write_archive(original, tenant, include_files=False)
    with pytest.raises(ValidationError, match='tenant and reseller'):
        with ArchiveReader(original, other.pk):
            pytest.fail('A foreign ZIP was accepted.')

    def rewritten(member, update):
        result = BytesIO()
        with ZipFile(original) as source, ZipFile(result, 'w', ZIP_DEFLATED) as target:
            for name in source.namelist():
                content = source.read(name)
                target.writestr(name, update(content) if name == member else content)
        return result

    changed = rewritten('manifest.json', lambda content: json.dumps({**json.loads(content), 'tenant_id': str(other.pk)}))
    with pytest.raises(ValidationError, match='tenant and reseller'):
        with ArchiveReader(changed, other.pk):
            pytest.fail('A manipulated manifest was accepted.')

    changed = rewritten('data/tenants.legalcompany.ndjson', lambda content: content.replace(b'Original', b'Conflict'))
    with ArchiveReader(changed, tenant.pk) as reader:
        with pytest.raises(ValidationError, match='integrity'):
            ArchiveProjection(reader).accounting({'source_company_id': company.pk, 'sections': ['chart']})
