from unittest.mock import patch
import pytest
from cryptography.fernet import Fernet
from django.test import override_settings
from erp.adapters import Adapter
from erp.models import ERPConnection, ERPSyncRun
from erp.security import ERPError, credentials
from .models import AdminAuditLog, PlatformIntegrationCounter, PlatformIntegrationPolicy, WebhookEndpoint, WebhookDelivery
from .test_platform_subscriptions import contract

pytestmark = pytest.mark.django_db


def test_global_disablement_cannot_be_overridden_by_tenant_and_blocks_network(contract):
    _, _, _, tenant, _, _ = contract
    connection = ERPConnection.objects.create(tenant=tenant, provider='ERPNEXT', name='Guarded ERP')
    PlatformIntegrationPolicy.objects.create(provider='erp.ERPNEXT', available=False)
    PlatformIntegrationPolicy.objects.create(provider='erp.ERPNEXT', tenant=tenant, available=True)
    with patch('erp.adapters.request') as request, pytest.raises(ERPError):
        Adapter(connection)._request('https://erp.example.test')
    request.assert_not_called()


def test_rate_limit_is_applied_before_each_adapter_request(contract):
    _, _, _, tenant, _, _ = contract
    connection = ERPConnection.objects.create(tenant=tenant, provider='ERPNEXT', name='Rate-limited ERP')
    PlatformIntegrationPolicy.objects.create(provider='erp.ERPNEXT', tenant=tenant, requests_per_minute=1)
    with patch('erp.adapters.request', return_value={'ok': True}) as request:
        adapter = Adapter(connection)
        assert adapter._request('https://erp.example.test') == {'ok': True}
        with pytest.raises(ERPError):
            adapter._request('https://erp.example.test')
        assert request.call_count == 1
    assert PlatformIntegrationCounter.objects.get().used == 1


def test_policy_updates_are_confirmed_revision_guarded_and_audited(contract):
    client, _, _, tenant, _, _ = contract
    payload = {'provider': 'erp.ERPNEXT', 'tenant_id': None, 'available': False, 'requests_per_minute': 10,
               'revision': 0, 'confirm': False, 'reason': 'Restrict approved provider availability'}
    assert client.put('/api/v1/platform/integration-providers', payload, format='json').status_code == 400
    payload['confirm'] = True
    assert client.put('/api/v1/platform/integration-providers', payload, format='json').status_code == 200
    assert client.put('/api/v1/platform/integration-providers', payload, format='json').status_code == 409
    assert AdminAuditLog.objects.filter(action='INTEGRATION_POLICY_CHANGED').count() == 1
    result = client.get(f'/api/v1/platform/integration-providers?tenant_id={tenant.pk}')
    assert result.status_code == 200
    assert next(row for row in result.data['results'] if row['provider'] == 'erp.ERPNEXT')['effective']['available'] is False


def test_credential_rotation_uses_encryption_and_requires_retest(contract):
    client, _, _, tenant, _, _ = contract
    connection = ERPConnection.objects.create(tenant=tenant, provider='ERPNEXT', name='Rotation ERP', enabled=True)
    path = f'/api/v1/platform/organizations/{tenant.pk}/integrations/{connection.pk}/rotate'
    payload = {'expected_updated_at': connection.updated_at.isoformat(), 'confirm': True, 'reason': 'Rotate approved ERP integration credentials',
               'credentials': {'api_key': 'synthetic-new-key', 'api_secret': 'synthetic-new-secret'}}
    with override_settings(ERP_CREDENTIALS_KEY=Fernet.generate_key().decode()):
        response = client.post(path, payload, format='json')
        assert response.status_code == 200
        connection.refresh_from_db()
        assert credentials(connection) == payload['credentials']
        assert 'synthetic-new-key' not in connection.encrypted_credentials
        assert not connection.enabled and connection.tested_at is None
        assert 'synthetic-new' not in str(response.data)
        assert client.post(path, payload, format='json').status_code == 409


def test_webhook_health_excludes_signing_secrets_payloads_and_response_bodies(contract):
    client = contract[0]
    endpoint = WebhookEndpoint.objects.create(name='Observed webhook', url='https://example.test/hook', secret='never-expose-this-secret')
    WebhookDelivery.objects.create(webhook=endpoint, event_type='payment.paid', payload={'token': 'private-event-payload'}, response_body='private-response-body')
    result = client.get('/api/v1/platform/integration-webhook-deliveries')
    assert result.status_code == 200
    assert all(value not in str(result.data) for value in ['never-expose', 'private-event', 'private-response'])


def test_inbound_retry_is_idempotent_preserves_original_actor_and_refuses_outbound(contract, django_capture_on_commit_callbacks):
    import uuid
    from accounts.models import Membership, User
    client, _, _, tenant, _, _ = contract
    user = User.objects.create_user(username='erp-retry-owner', email='erp-retry-owner@example.test')
    Membership.objects.create(user=user, tenant=tenant, role='OWNER')
    connection = ERPConnection.objects.create(tenant=tenant, provider='ERPNEXT', name='Retry ERP', enabled=True, created_by=user)
    original = ERPSyncRun.objects.create(connection=connection, resource='suppliers', status='FAILED', requested_by=user)
    path = f'/api/v1/platform/organizations/{tenant.pk}/integration-sync-runs/{original.pk}/retry'
    values = {'request_key': str(uuid.uuid4()), 'confirm': True, 'reason': 'Retry failed customer-authorized inbound read'}
    with patch('erp.access.has_feature', return_value=True), patch('erp.tasks.pull_records.apply_async') as dispatch, django_capture_on_commit_callbacks(execute=True):
        first = client.post(path, values, format='json')
        assert first.status_code == 202
        second = client.post(path, values, format='json')
        assert second.status_code == 200 and second.data['run_id'] == first.data['run_id']
    assert dispatch.call_count == 1
    assert ERPSyncRun.objects.get(pk=first.data['run_id']).requested_by_id == user.pk
    original.direction = 'OUTBOUND'
    original.save()
    values['request_key'] = str(uuid.uuid4())
    assert client.post(path, values, format='json').status_code == 400
