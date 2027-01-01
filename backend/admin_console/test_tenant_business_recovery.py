from decimal import Decimal
from hashlib import sha256
import uuid
from unittest.mock import patch

import pytest
from accounts.models import BranchMembership, Membership, User
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from documents.models import Document
from hr.models import HREmployee, HREmployeeDocument
from hr.storage import hr_private_storage
from procurement.models import PurchaseOrder, PurchaseOrderLine
from sales_crm.models import SalesPipeline, SalesPipelineStage
from rest_framework.test import APIClient
from tenants.models import Branch, LegalCompany, Tenant
from vendors.models import Vendor
from .models import AdminStaff
from .test_helpers import authenticate_staff


@pytest.mark.django_db
def test_business_snapshot_and_selective_restore_preserve_scope_and_dependencies(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.STORAGES = {'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'}}
    tenant = Tenant.objects.create(name='Business customer', workspace_key='business-customer')
    other = Tenant.objects.create(name='Other customer', workspace_key='other-business-customer')
    company = LegalCompany.objects.create(tenant=tenant, name='Original books', code='original', timezone='Asia/Kathmandu')
    branch = Branch.objects.get(tenant=tenant, is_default=True)
    branch.legal_company = company
    branch.save(update_fields=['legal_company'])
    Vendor.objects.create(tenant=other, name='Other tenant vendor')
    vendor = Vendor.objects.create(tenant=tenant, name='Backup vendor', approved=True)
    order = PurchaseOrder.objects.create(tenant=tenant, vendor=vendor, number='DRAFT-1')
    revised = PurchaseOrder.objects.create(tenant=tenant, vendor=vendor, number='REVISED-1', revision=2)
    line = PurchaseOrderLine.objects.create(tenant=tenant, purchase_order=order, line_no=1,
        description='Synthetic item', quantity=1, rate=Decimal('2.40'), taxable_value=Decimal('2.40'))
    approved = PurchaseOrder.objects.create(tenant=tenant, vendor=vendor, number='APPROVED-1', status='APPROVED')
    contents = b'Synthetic tenant backup file'
    document = Document(tenant=tenant, filename='note.txt', media_type='text/plain', size_bytes=len(contents),
                        checksum_sha256=sha256(contents).hexdigest())
    document.file.save('note.txt', ContentFile(contents), save=False)
    document.save()
    document_id = document.pk
    actor = User.objects.create_user(email='business-staff@example.test', username='business-staff')
    employee = HREmployee.objects.create(tenant=tenant, employee_code='EMP-1', first_name='Example', last_name='Person',
                                         bank_account_number='Excluded sensitive value')
    hr_document = HREmployeeDocument(tenant=tenant, employee=employee, document_type='CONTRACT',
        original_filename='employee.txt', media_type='text/plain', size_bytes=len(contents),
        checksum_sha256=sha256(contents).hexdigest(), uploaded_by=actor)
    hr_files = FileSystemStorage(location=tmp_path / 'private-hr')
    with patch.object(hr_private_storage, '_backend', return_value=hr_files):
        hr_document.file.save('employee.txt', ContentFile(contents), save=False)
        hr_document.save()
    membership = Membership.objects.create(tenant=tenant, user=actor, role=Membership.Role.FINANCE)
    assignment = BranchMembership.objects.create(membership=membership, branch=branch)
    pipeline = SalesPipeline.objects.create(tenant=tenant, name='Original pipeline')
    stage = SalesPipelineStage.objects.create(pipeline=pipeline, name='Review', order=1)
    other_pipeline = SalesPipeline.objects.create(tenant=other, name='Other pipeline')
    SalesPipelineStage.objects.create(pipeline=other_pipeline, name='Other review', order=1)
    staff = AdminStaff.objects.create(user=actor, role='SUPER_ADMIN')
    client = APIClient()
    authenticate_staff(client, staff)
    payload = {'tenant_id': str(tenant.pk), 'idempotency_key': str(uuid.uuid4()), 'confirm': True,
               'include_documents': True, 'reason': 'Review business recovery'}
    with patch.object(hr_private_storage, '_backend', return_value=hr_files):
        response = client.post('/api/v1/platform/tenant-business-exports', payload, format='json')
        with patch.object(hr_private_storage, '_open', return_value=ContentFile(b'Incorrect bytes')):
            rejected = client.post('/api/v1/platform/tenant-business-exports',
                                   {**payload, 'idempotency_key': str(uuid.uuid4())}, format='json')
    assert rejected.status_code == 400
    assert response.status_code == 201, response.data
    snapshot = client.get(f'/api/v1/platform/accounting-exports/{response.data["id"]}/download').json()
    assert [row['name'] for row in snapshot['vendors']] == ['Backup vendor']
    assert snapshot['schema_version'] == 2 and snapshot['integrity']
    assert str(document_id) in snapshot['document_contents_base64']
    assert [row['id'] for row in snapshot['hr_employees']] == [str(employee.pk)]
    assert 'bank_account_number' not in snapshot['hr_employees'][0]
    assert snapshot['erp_file_contents'][f'hr_employee_documents:{hr_document.pk}']['sha256'] == sha256(contents).hexdigest()
    assert [row['id'] for row in snapshot['branch_memberships']] == [str(assignment.pk)]
    assert [row['id'] for row in snapshot['sales_pipelines']] == [str(pipeline.pk)]
    assert [row['id'] for row in snapshot['sales_pipeline_stages']] == [str(stage.pk)]
    path = '/api/v1/platform/tenant-business-restore'
    restore = {'export_id': response.data['id'], 'purchase_order_ids': [str(order.pk)], 'reason': 'Restore selected missing draft'}
    assert client.post(path, restore, format='json').status_code == 400
    assert client.post(path, {**restore, 'purchase_order_ids': [str(approved.pk)]}, format='json').status_code == 400
    assert client.post(path, {**restore, 'purchase_order_ids': [str(revised.pk)]}, format='json').status_code == 400
    PurchaseOrder.objects.filter(pk__in=[order.pk, approved.pk, revised.pk]).delete()
    Vendor.objects.filter(pk=vendor.pk).delete()
    Branch.objects.filter(pk=branch.pk).delete()
    LegalCompany.objects.filter(pk=company.pk).delete()
    document.file.delete(save=False)
    document.delete()
    assert client.post(path, restore, format='json').status_code == 400
    restore['vendor_ids'] = [str(vendor.pk)]
    restore['document_ids'] = [str(document_id)]
    assert client.post(path, restore, format='json').status_code == 400
    restore['branch_ids'] = [str(branch.pk)]
    assert client.post(path, restore, format='json').status_code == 400
    restore['company_ids'] = [str(company.pk)]
    preview = client.post(path, restore, format='json')
    assert preview.status_code == 200, preview.data
    assert preview.data['default_branch_id'] == str(branch.pk)
    replacement = Branch.objects.create(tenant=tenant, name='Live default', code='replacement', is_default=True)
    assert client.post(path, {**restore, 'confirm': True, 'fingerprint': preview.data['fingerprint']}, format='json').status_code == 409
    preview = client.post(path, restore, format='json')
    assert preview.status_code == 200, preview.data
    assert preview.data['default_branch_id'] is None
    assert not Vendor.objects.filter(pk=vendor.pk).exists()
    assert client.post(path, {**restore, 'confirm': True, 'fingerprint': '0'*64}, format='json').status_code == 409
    restore.update(confirm=True, fingerprint=preview.data['fingerprint'])
    with patch.object(Document, 'save', side_effect=RuntimeError('synthetic document database failure')):
        with pytest.raises(RuntimeError, match='synthetic document database failure'):
            client.post(path, restore, format='json')
    assert not Vendor.objects.filter(pk=vendor.pk).exists()
    assert not PurchaseOrder.objects.filter(pk=order.pk).exists()
    assert not Branch.objects.filter(pk=branch.pk).exists()
    assert not LegalCompany.objects.filter(pk=company.pk).exists()
    assert list(path.relative_to(tmp_path).parts[0] for path in tmp_path.rglob('*') if path.is_file()) == ['private-hr']
    committed = client.post(path, restore, format='json')
    assert committed.status_code == 201, committed.data
    assert not Vendor.objects.get(pk=vendor.pk).approved
    restored_branch = Branch.objects.get(pk=branch.pk)
    assert restored_branch.legal_company_id == company.pk
    assert restored_branch.legal_company.timezone == 'Asia/Kathmandu'
    assert not restored_branch.is_default
    assert Branch.objects.get(tenant=tenant, is_default=True).pk == replacement.pk
    assert PurchaseOrderLine.objects.get(pk=line.pk).taxable_value == Decimal('2.40')
    restored_document = Document.objects.get(pk=document_id, tenant=tenant)
    with restored_document.file.open('rb') as recovered:
        assert recovered.read() == contents
    assert client.post(path, restore, format='json').status_code == 200
    assert not PurchaseOrder.objects.filter(pk=approved.pk).exists()
    assert Vendor.objects.filter(tenant=other).count() == 1
