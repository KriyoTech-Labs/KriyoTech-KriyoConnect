import uuid
from django.utils import timezone
import pytest
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken
from accounts.models import User, Membership
from tenants.models import Tenant
from partners.authentication import CredentialRefreshToken
from .models import AdminStaff
from .test_helpers import authenticate_staff
from .test_platform_subscriptions import contract

pytestmark = pytest.mark.django_db


def test_organization_user_drilldown_does_not_include_other_memberships(contract):
    client, _, _, tenant, _, _ = contract
    other = Tenant.objects.create(name='Other scoped organization', workspace_key='other-scoped-organization')
    user = User.objects.create_user(username='scoped-person', email='scoped-person@example.test')
    Membership.objects.create(user=user, tenant=tenant, role='OWNER')
    Membership.objects.create(user=user, tenant=other, role='FINANCE')
    result = client.get(f'/api/v1/platform/users?tenant_id={tenant.pk}').data['results']
    assert len(result) == 1
    assert result[0]['membership_count'] == 1
    assert [row['tenant_id'] for row in result[0]['memberships']] == [str(tenant.pk)]
    assert client.get('/api/v1/platform/users?tenant_id=invalid').status_code == 400


def test_expired_export_payload_is_purged_without_removing_history(contract):
    from datetime import timedelta
    from operations.models import BulkJob
    from .data_management import purge_expired_platform_exports
    client, _, _, tenant, _, _ = contract
    response = client.post('/api/v1/platform/exports', {'tenant_id': str(tenant.pk), 'idempotency_key': str(uuid.uuid4()),
        'confirm': True, 'reason': 'Verify generated export retention'}, format='json')
    assert response.status_code == 201
    job = BulkJob.objects.get(pk=response.data['id'])
    job.expires_at = timezone.now()-timedelta(seconds=1)
    job.save(update_fields=['expires_at'])
    assert purge_expired_platform_exports() == 1
    assert purge_expired_platform_exports() == 0
    job.refresh_from_db()
    assert job.result == {}
    assert client.get(f'/api/v1/platform/exports/{job.pk}/download').status_code == 404


def test_global_session_revocation_rejects_existing_access_and_refresh(contract):
    client, _, _, tenant, _, _ = contract
    user = User.objects.create_user(username='session-owner', email='session-owner@example.test')
    Membership.objects.create(user=user, tenant=tenant, role='OWNER')
    refresh = CredentialRefreshToken.for_user(user)
    owner = APIClient()
    owner.credentials(HTTP_AUTHORIZATION=f'Bearer {refresh.access_token}')
    assert owner.get('/api/v1/auth/me', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 200
    assert client.patch('/api/v1/platform/users', {'user_id': str(user.pk), 'action': 'revoke_sessions', 'reason': 'Revoke potentially exposed customer sessions'}, format='json').status_code == 200
    assert owner.get('/api/v1/auth/me', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 401
    assert APIClient().post('/api/v1/auth/refresh', {'refresh': str(refresh)}, format='json').status_code == 401


def test_global_account_management_never_changes_platform_staff(contract):
    client, _, _, _, _, _ = contract
    staff = AdminStaff.objects.first()
    assert client.patch('/api/v1/platform/users', {'user_id': str(staff.user_id), 'action': 'suspend', 'reason': 'Forbidden platform account change'}, format='json').status_code == 400


def test_user_directory_is_paginated_and_does_not_expose_credentials(contract):
    client, _, _, tenant, _, _ = contract
    user = User.objects.create_user(username='directory-person', email='directory-person@example.test', password='synthetic-password-only')
    Membership.objects.create(user=user, tenant=tenant, role='OWNER')
    response = client.get('/api/v1/platform/users?q=directory-person&page_size=1')
    assert response.status_code == 200
    assert response.data['count'] == 1
    assert response.data['results'][0]['memberships'][0]['tenant_id'] == str(tenant.pk)
    assert 'password' not in str(response.data)


def test_search_does_not_widen_role_access(contract):
    client, _, _, tenant, _, _ = contract
    tenant.name = 'Needle organization'
    tenant.save()
    User.objects.create_user(username='needle-user', email='needle@example.test')
    assert any(row['type'] == 'User' for row in client.get('/api/v1/platform/search?q=needle').data['results'])
    staff = AdminStaff.objects.get(role='SUPER_ADMIN')
    staff.role = 'READ_ONLY'
    staff.save()
    authenticate_staff(client, staff)
    results = client.get('/api/v1/platform/search?q=needle').data['results']
    assert any(row['type'] == 'Organization' for row in results)
    assert all(row['type'] != 'User' for row in results)


def test_metadata_export_requires_confirmation_and_is_scope_limited(contract):
    client, _, _, tenant, _, _ = contract
    tenant.settings = {'api_token': 'must-not-export', 'password': 'private-data'}
    tenant.save()
    payload = {'tenant_id': str(tenant.pk), 'idempotency_key': str(uuid.uuid4()), 'confirm': False, 'reason': 'Approved organization metadata export'}
    assert client.post('/api/v1/platform/exports', payload, format='json').status_code == 400
    payload['confirm'] = True
    first = client.post('/api/v1/platform/exports', payload, format='json')
    assert first.status_code == 201
    replay = client.post('/api/v1/platform/exports', payload, format='json')
    assert replay.status_code == 200
    assert first.data['id'] == replay.data['id']
    download = client.get(f'/api/v1/platform/exports/{first.data["id"]}/download')
    assert download.status_code == 200
    assert download.json()['scope'] == 'organization_metadata'
    assert 'must-not-export' not in download.content.decode()
    assert 'private-data' not in download.content.decode()


def test_old_mfa_assurance_cannot_create_metadata_exports(contract):
    client, _, _, tenant, _, _ = contract
    raw = client._credentials['HTTP_AUTHORIZATION'].split(' ', 1)[1]
    token = AccessToken(raw)
    token['admin_mfa_at'] = int(timezone.now().timestamp()) - 601
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
    assert client.post('/api/v1/platform/exports', {'tenant_id': str(tenant.pk), 'idempotency_key': str(uuid.uuid4()), 'confirm': True, 'reason': 'Require fresh MFA assurance'}, format='json').status_code == 403


def test_database_monitor_does_not_expose_connection_credentials(contract, settings):
    client, _, _, _, _, _ = contract
    settings.PLATFORM_RDS_INSTANCE_IDENTIFIER = ''
    data = client.get('/api/v1/platform/database').data
    assert 'database_bytes' in data
    assert 'PASSWORD' not in str(data) and 'HOST' not in str(data)
    response = client.get('/api/v1/platform/database/backups')
    assert response.status_code == 200
    assert response.data['status'] == 'NOT_CONFIGURED'


def test_platform_ip_policy_rejects_untrusted_forwarded_headers(contract):
    from .models import PlatformSetting
    client, _, _, _, _, _ = contract
    PlatformSetting.objects.create(key='platform_ip_allowlist', value=['192.0.2.0/24'])
    assert client.get('/api/v1/platform/me', HTTP_X_FORWARDED_FOR='192.0.2.1').status_code == 403
    assert client.get('/api/v1/platform/me', REMOTE_ADDR='192.0.2.1').status_code == 200
    assert APIClient().post('/api/v1/admin/auth/mfa/setup', {'mfa_pending_token': 'not-a-valid-token'}, format='json').status_code == 401


def test_platform_ip_policy_cannot_lock_out_the_current_operator(contract):
    client, _, _, _, _, _ = contract
    payload = {'key': 'platform_ip_allowlist', 'value': ['192.0.2.0/24'], 'reason': 'Configure approved platform connection sources'}
    assert client.patch('/api/v1/platform/settings', payload, format='json').status_code == 400
    payload['value'] = ['127.0.0.1/32']
    assert client.patch('/api/v1/platform/settings', payload, format='json').status_code == 200


def test_platform_mfa_maximum_age_is_enforced_dynamically(contract):
    from .models import PlatformSetting
    client, _, _, _, _, _ = contract
    PlatformSetting.objects.create(key='platform_mfa_max_age_minutes', value=5)
    token = AccessToken(client._credentials['HTTP_AUTHORIZATION'].split(' ', 1)[1])
    token['admin_mfa_at'] = int(timezone.now().timestamp()) - 301
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
    assert client.get('/api/v1/platform/me').status_code in {401, 403}
