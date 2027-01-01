from datetime import timedelta
from unittest.mock import patch
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from .models import OrganizationGovernance, PlatformSupportAttachment
from .support_attachments import purge_expired_support_attachments
from .test_support_center import support, new_ticket
from hr.receipt_scanning import InfectedReceipt, ReceiptScannerUnavailable

pytestmark = pytest.mark.django_db


def pdf():
    return SimpleUploadedFile('evidence.pdf', b'%PDF-1.7\nsynthetic support evidence', content_type='application/pdf')


@pytest.mark.django_db(transaction=True)
def test_private_scanned_attachment_access_and_internal_isolation(support, settings, tmp_path):
    settings.SUPPORT_PRIVATE_ROOT = tmp_path / 'support'
    tenant, customer, agent = support
    ticket_id = new_ticket(tenant, customer)
    path = f'/api/v1/platform/tickets/{ticket_id}/attachments'
    with patch('contracts.document_api.scan_receipt', return_value=True):
        result = agent.post(path, {'file': pdf(), 'internal': True}, format='multipart')
    assert result.status_code == 201
    row = PlatformSupportAttachment.objects.get(pk=result.data['id'])
    assert 'private_file' not in result.data
    with pytest.raises(ValueError, match='authenticated'):
        _ = row.private_file.url
    customer_path = f'/api/v1/support/tickets/{ticket_id}/attachments'
    assert customer.get(customer_path, HTTP_X_WORKSPACE=tenant.workspace_key).data['count'] == 0
    assert customer.get(f'{customer_path}/{row.pk}', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 404
    response = agent.get(f'{path}/{row.pk}')
    assert response.status_code == 200
    assert 'private' in response['Cache-Control'] and 'no-store' in response['Cache-Control']
    assert response['Content-Disposition'].startswith('attachment;')
    assert b''.join(response.streaming_content).startswith(b'%PDF-')
    assert customer.post(customer_path, {'file': pdf(), 'internal': True}, format='multipart', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 400


def test_scanner_failures_store_nothing_and_duplicate_upload_is_idempotent(support, settings, tmp_path):
    settings.SUPPORT_PRIVATE_ROOT = tmp_path / 'support'
    tenant, customer, _ = support
    ticket_id = new_ticket(tenant, customer)
    path = f'/api/v1/support/tickets/{ticket_id}/attachments'
    for error, expected in [(ReceiptScannerUnavailable(), 503), (InfectedReceipt(), 400)]:
        with patch('contracts.document_api.scan_receipt', side_effect=error):
            assert customer.post(path, {'file': pdf()}, format='multipart', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == expected
        assert not PlatformSupportAttachment.objects.exists()
    with patch('contracts.document_api.scan_receipt', return_value=True):
        first = customer.post(path, {'file': pdf()}, format='multipart', HTTP_X_WORKSPACE=tenant.workspace_key)
        second = customer.post(path, {'file': pdf()}, format='multipart', HTTP_X_WORKSPACE=tenant.workspace_key)
    assert first.status_code == 201 and second.status_code == 200
    assert first.data['id'] == second.data['id']


def test_attachment_retention_respects_hold_and_never_shortens_promise(support, settings, tmp_path):
    settings.SUPPORT_PRIVATE_ROOT = tmp_path / 'support'
    tenant, customer, _ = support
    ticket_id = new_ticket(tenant, customer)
    path = f'/api/v1/support/tickets/{ticket_id}/attachments'
    with patch('contracts.document_api.scan_receipt', return_value=True):
        result = customer.post(path, {'file': pdf()}, format='multipart', HTTP_X_WORKSPACE=tenant.workspace_key)
    row = PlatformSupportAttachment.objects.get(pk=result.data['id'])
    old = timezone.now()-timedelta(days=400)
    PlatformSupportAttachment.objects.filter(pk=row.pk).update(created_at=old, retain_until=timezone.now()-timedelta(days=1))
    policy, _ = OrganizationGovernance.objects.update_or_create(tenant=tenant, defaults={'legal_hold': True})
    assert purge_expired_support_attachments() == 0
    policy.legal_hold, policy.retention_days = False, 500
    policy.save()
    assert purge_expired_support_attachments() == 0
    row.refresh_from_db()
    promised = row.retain_until
    policy.retention_days = 30
    policy.save()
    assert purge_expired_support_attachments() == 0
    row.refresh_from_db()
    assert row.retain_until == promised
    PlatformSupportAttachment.objects.filter(pk=row.pk).update(retain_until=timezone.now()-timedelta(days=1))
    assert purge_expired_support_attachments() == 1
    row.refresh_from_db()
    assert row.purged_at and not row.private_file
    assert customer.get(f'{path}/{row.pk}', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 404
    assert purge_expired_support_attachments() == 0
