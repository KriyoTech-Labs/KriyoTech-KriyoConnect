import json
import random
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

import pytest
from django.core import signing
from django.core.files.base import ContentFile
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Membership, User
from config.models import WhiteLabelConfig
from documents.models import Document
from hr.models import HREmployee
from operations.models import BulkJob
from tenants.models import Tenant
from vendors.models import Vendor
from . import tenant_archive
from .archive_writer import MANIFEST_SALT
from .books_recovery import MAX_SNAPSHOT_BYTES, digest
from .models import AdminStaff
from .test_helpers import authenticate_staff

PATH = '/api/v1/platform/tenant-archives'


@pytest.mark.django_db(transaction=True)
def test_archive_streams_large_files_and_checks_legacy_provenance(settings, tmp_path, monkeypatch, django_capture_on_commit_callbacks):
    settings.MEDIA_ROOT = tmp_path / 'media'
    settings.TENANT_ARCHIVES_PRIVATE_ROOT = tmp_path / 'archives'
    settings.STORAGE_BACKEND = 'local'
    tenant = Tenant.objects.create(name='Archive tenant', workspace_key='archive-tenant')
    other = Tenant.objects.create(name='Unrelated tenant', workspace_key='unrelated-tenant')
    Vendor.objects.create(tenant=tenant, name='Included vendor')
    Vendor.objects.create(tenant=other, name='Unrelated vendor')
    member = User.objects.create_user(username='archive-member', email='archive-member@example.test')
    Membership.objects.create(tenant=tenant, user=member, role='FINANCE')
    HREmployee.objects.create(tenant=tenant, employee_code='ARCH-1', first_name='Included',
                              last_name='Employee', bank_account_number='excluded-account')
    platform = APIClient()
    authenticate_staff(platform, AdminStaff.objects.create(user=User.objects.create_user(
        username='archive-admin', email='archive@example.test'), role='SUPER_ADMIN'))
    other_platform = APIClient()
    authenticate_staff(other_platform, AdminStaff.objects.create(user=User.objects.create_user(
        username='archive-other', email='other-archive@example.test'), role='SUPER_ADMIN'))
    binary = random.Random(497).randbytes(17 * 1024 ** 2)
    document = Document(tenant=tenant, filename='larger-than-json.bin', media_type='application/octet-stream',
                        size_bytes=len(binary), checksum_sha256=sha256(binary).hexdigest())
    document.file.save('larger-than-json.bin', ContentFile(binary), save=False)
    document.save()
    brand = WhiteLabelConfig(tenant=tenant)
    brand.logo_light.save('brand.png', ContentFile(b'legacy tenant logo'), save=False)
    brand.logo_dark.save('ambiguous.png', ContentFile(b'multiple registrants'), save=False)
    brand.save()
    WhiteLabelConfig.objects.create(tenant=other, logo_dark=brand.logo_dark.name)

    queued = []
    monkeypatch.setattr(tenant_archive.generate_tenant_archive, 'delay', lambda schema, job_id: queued.append((schema, job_id)))
    request = {'tenant_id': str(tenant.pk), 'confirm': True, 'reason': 'Approved large tenant export',
               'idempotency_key': str(uuid4()), 'include_files': True}
    with django_capture_on_commit_callbacks(execute=True):
        response = platform.post(PATH, request, format='json')
    assert response.status_code == 202, response.data
    archive_id = response.data['id']
    assert queued == [('public', archive_id)]
    assert platform.post(PATH, request, format='json').status_code == 200
    assert other_platform.get(f'{PATH}/{archive_id}').status_code == 404
    assert platform.post(f'{PATH}/{archive_id}/ticket').status_code == 404
    tenant_archive.generate_tenant_archive(*queued[0])
    state = platform.get(f'{PATH}/{archive_id}')
    assert state.data['status'] == 'COMPLETED', state.data
    assert state.data['size_bytes'] > MAX_SNAPSHOT_BYTES
    assert state.data['file_counts'] == {'included': 2, 'omitted': 1}

    ticket = platform.post(f'{PATH}/{archive_id}/ticket').data['ticket']
    download = APIClient()
    response = download.post(f'{PATH}/{archive_id}/download', {'ticket': ticket})
    assert response.status_code == 200
    assert 'no-store' in response['Cache-Control']
    assert response['Content-Type'] == 'application/zip'
    assert download.post(f'{PATH}/{archive_id}/download', {'ticket': ticket}).status_code == 403
    with ZipFile(BytesIO(b''.join(response.streaming_content))) as exported:
        manifest = json.loads(exported.read('manifest.json'))
        expected = manifest.pop('integrity')
        assert signing.TimestampSigner(salt=MANIFEST_SALT).unsign(expected) == digest(manifest)
        assert manifest['tenant_id'] == str(tenant.pk)
        file_index = exported.read('files.ndjson')
        assert sha256(file_index).hexdigest() == manifest['file_index']['sha256']
        files = [json.loads(row) for row in file_index.splitlines()]
        assert [row['reason'] for row in files if row['status'] == 'omitted'] == ['ambiguous_legacy_key']
        for row in files:
            if row['status'] == 'included':
                assert sha256(exported.read(row['path'])).hexdigest() == row['sha256']
        assert b'excluded-account' not in exported.read('data/hr.hremployee.ndjson')
        assert b'Unrelated vendor' not in exported.read('data/vendors.vendor.ndjson')
        identity = json.loads(exported.read('data/accounts.user.ndjson'))
        assert identity['email'] == member.email and 'password' not in identity
    response.close()

    job = BulkJob.objects.get(pk=archive_id)
    key = tenant_archive.archive_key(job)
    assert tenant_archive.STORAGE.exists(key)
    BulkJob.objects.filter(pk=archive_id).update(expires_at=timezone.now()-timedelta(seconds=1))
    tenant_archive.purge_expired_tenant_archives()
    assert not tenant_archive.STORAGE.exists(key)
    assert platform.get(f'{PATH}/{archive_id}').status_code == 404
