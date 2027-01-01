import uuid
import json
from datetime import date
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from ledger.models import Account, FiscalPeriod, JournalEntry, CompanyBook
from tenants.models import LegalCompany, Tenant
from operations.models import BulkJob
from .models import AdminStaff
from .test_helpers import authenticate_staff


@pytest.mark.django_db
def test_tenant_accounting_export_and_insert_only_setup_restore():
    staff = AdminStaff.objects.create(user=User.objects.create_user(username='restore-admin', email='restore@example.test'), role='SUPER_ADMIN')
    client = APIClient()
    authenticate_staff(client, staff)
    tenant = Tenant.objects.create(name='Restore workspace', workspace_key='restore-workspace')
    foreign = Tenant.objects.create(name='Foreign workspace', workspace_key='foreign-restore')
    source = LegalCompany.objects.create(tenant=tenant, code='source', name='Source')
    target = LegalCompany.objects.create(tenant=tenant, code='target', name='Target')
    other = LegalCompany.objects.create(tenant=foreign, code='foreign', name='Foreign secret company')
    root = Account.objects.create(tenant=tenant, legal_company=source, code='100', name='Cash', account_type='ASSET')
    bank = Account.objects.create(tenant=tenant, legal_company=source, parent=root, code='110', name='Bank',
                                  account_type='ASSET', allow_manual_entry=False)
    period = FiscalPeriod.objects.create(tenant=tenant, legal_company=source, name='April', fiscal_year=2026,
                                        period_start=date(2026, 4, 1), period_end=date(2026, 4, 30), month=4)
    export = client.post('/api/v1/platform/accounting-exports', {'tenant_id': str(tenant.pk), 'idempotency_key': str(uuid.uuid4()),
        'reason': 'Reviewed recovery validation', 'confirm': True}, format='json')
    assert export.status_code == 201, export.data
    snapshot = client.get(f'/api/v1/platform/accounting-exports/{export.data["id"]}/download')
    assert snapshot.status_code == 200 and 'Foreign secret company' not in snapshot.content.decode()
    BulkJob.objects.filter(pk=export.data['id']).update(expires_at=timezone.now(), result={})
    def stage(content, tenant_id=tenant.pk):
        return client.post('/api/v1/platform/accounting-exports/stage', {'tenant_id': str(tenant_id), 'reason': 'Stage reviewed accounting backup',
            'confirm': True, 'snapshot': SimpleUploadedFile('accounting.json', content, content_type='application/json')}, format='multipart')
    tampered = snapshot.json()
    tampered['companies'][0]['currency'] = 'USD'
    assert stage(json.dumps(tampered).encode()).status_code == 400
    assert stage(snapshot.content, foreign.pk).status_code == 400
    staged = stage(snapshot.content)
    assert staged.status_code == 201, staged.data
    endpoint = '/api/v1/platform/accounting-setup-restore'
    options = {'export_id': staged.data['id'], 'source_company_id': str(source.pk), 'target_company_id': str(target.pk),
               'sections': ['chart', 'calendar'], 'reason': 'Verify scoped recovery into empty company'}
    assert client.post(endpoint, {**options, 'target_company_id': str(other.pk)}, format='json').status_code == 404
    preview = client.post(endpoint, options, format='json')
    assert preview.status_code == 200 and preview.data['account_count'] == 2
    assert not preview.data['preserves_record_ids']
    assert not Account.objects.filter(legal_company=target).exists()
    assert client.post(endpoint, {**options, 'confirm': True, 'fingerprint': '0'*64}, format='json').status_code == 409
    apply = {**options, 'confirm': True, 'fingerprint': preview.data['fingerprint']}
    with patch.object(FiscalPeriod, 'save', side_effect=ValidationError('simulated rollback')):
        failed = client.post(endpoint, apply, format='json')
        assert failed.status_code == 400 and 'simulated rollback' in str(failed.data)
    assert not Account.objects.filter(legal_company=target).exists()
    restored = client.post(endpoint, apply, format='json')
    assert restored.status_code == 201, restored.data
    assert client.post(endpoint, apply, format='json').status_code == 200
    assert Account.objects.get(legal_company=target, code='110').parent.legal_company_id == target.pk
    assert FiscalPeriod.objects.get(legal_company=target).status == 'OPEN'
    assert not CompanyBook.objects.filter(pk=target.pk).exists()
    assert not JournalEntry.objects.exists()

    root_id, bank_id, period_id = root.pk, bank.pk, period.pk
    bank.delete()
    root.delete()
    period.delete()
    original = {**options, 'target_company_id': str(source.pk)}
    preview = client.post(endpoint, original, format='json')
    assert preview.status_code == 200 and preview.data['preserves_record_ids']
    restored = client.post(endpoint, {**original, 'confirm': True, 'fingerprint': preview.data['fingerprint']}, format='json')
    assert restored.status_code == 201, restored.data
    recovered_bank = Account.objects.get(legal_company=source, code='110')
    assert not recovered_bank.allow_manual_entry
    assert recovered_bank.parent_id == root_id and recovered_bank.pk == bank_id
    assert FiscalPeriod.objects.get(pk=period_id, legal_company=source).month == 4
