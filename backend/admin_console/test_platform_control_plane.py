from datetime import timedelta
import uuid

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Membership, User
from tenants.models import Tenant
from .models import AdminAuditLog, AdminStaff, Feature, Plan, PlatformPermissionOverride, Subscription, SupportAccessSession
from .test_helpers import authenticate_staff

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return APIClient()


def staff_client(role='SUPER_ADMIN'):
    user = User.objects.create_user(username=str(uuid.uuid4()), email=f'{uuid.uuid4()}@example.test')
    staff = AdminStaff.objects.create(user=user, role=role)
    client = APIClient()
    authenticate_staff(client, staff)
    return client, staff


def test_anonymous_and_customer_owner_cannot_access_platform(client):
    for path in ['me', 'overview', 'organizations', 'applications', 'access', 'support-sessions', 'audit']:
        assert client.get(f'/api/v1/platform/{path}').status_code == 401
    tenant = Tenant.objects.create(name='Customer', workspace_key='customer')
    owner = User.objects.create_user(username='customer-owner')
    Membership.objects.create(tenant=tenant, user=owner, role='OWNER')
    client.force_authenticate(owner)
    assert client.get('/api/v1/platform/overview').status_code == 403
    assert client.patch('/api/v1/platform/access', {}, format='json').status_code == 403


@pytest.mark.parametrize('role,allowed,denied', [
    ('SUPPORT', 'organizations', 'audit'), ('BILLING_ADMIN', 'overview', 'access'),
    ('SECURITY_ADMIN', 'audit', 'organizations'), ('INFRA_ADMIN', 'overview', 'applications'),
    ('AUDITOR', 'audit', 'access'), ('READ_ONLY', 'applications', 'access'),
    ('ADMIN', 'organizations', 'access'),
])
def test_role_permissions_directly_on_api(role, allowed, denied):
    client, _ = staff_client(role)
    assert client.get(f'/api/v1/platform/{allowed}').status_code == 200
    assert client.get(f'/api/v1/platform/{denied}').status_code == 403


def test_mfa_and_revocation_are_enforced():
    client, staff = staff_client()
    assert client.get('/api/v1/platform/overview').status_code == 200
    staff.session_version += 1
    staff.save(update_fields=['session_version'])
    assert client.get('/api/v1/platform/overview').status_code == 401
    client.force_authenticate(staff.user)
    assert client.get('/api/v1/platform/overview').status_code == 403


def test_specialists_cannot_bypass_scope_using_legacy_urls():
    client, _ = staff_client('INFRA_ADMIN')
    assert client.get('/api/v1/admin/dashboard/summary').status_code == 403


def test_capability_override_revokes_sessions_and_is_audited():
    root, _ = staff_client()
    target_client, target = staff_client('SUPPORT')
    response = root.patch('/api/v1/platform/access', {
        'staff_id': target.pk, 'capability': 'organizations.read', 'allowed': False,
        'reason': 'Remove organization discovery access',
    }, format='json')
    assert response.status_code == 200
    assert 'organizations.read' not in response.data['capabilities']
    assert target_client.get('/api/v1/platform/me').status_code == 401
    target.refresh_from_db()
    authenticate_staff(target_client, target)
    assert target_client.get('/api/v1/platform/organizations').status_code == 403
    assert target_client.get('/api/v1/admin/companies').status_code == 403
    event = AdminAuditLog.objects.get(action='PLATFORM_CAPABILITY_CHANGED')
    assert event.metadata['sessions_revoked'] is True


def test_self_changes_and_privilege_delegation_denied():
    root, staff = staff_client()
    for capability in ['access.manage', 'overview.read']:
        assert root.patch('/api/v1/platform/access', {
            'staff_id': staff.pk, 'capability': capability, 'allowed': True, 'reason': 'Invalid self modification',
        }, format='json').status_code == 400


def test_readonly_cannot_gain_writes_even_with_database_override():
    client, staff = staff_client('AUDITOR')
    PlatformPermissionOverride.objects.create(staff=staff, capability='support.request', allowed=True)
    assert client.post('/api/v1/platform/support-sessions', {}, format='json').status_code == 403


def test_real_metrics_count_tenants_once_not_subscription_history():
    client, _ = staff_client()
    plan = Plan.objects.create(name='Metrics plan', slug='metrics-plan')
    tenant = Tenant.objects.create(name='Metrics tenant', workspace_key='metrics-tenant')
    Subscription.objects.create(tenant=tenant, plan=plan, status='TRIAL')
    Subscription.objects.create(tenant=tenant, plan=plan, status='ACTIVE')
    data = client.get('/api/v1/platform/overview').data
    assert data['organizations'] == 1
    assert data['active'] == 1
    assert data['trial'] == 0


def test_organization_and_application_pagination_and_validation():
    client, _ = staff_client('READ_ONLY')
    for index in range(3):
        Tenant.objects.create(name=f'Org {index}', workspace_key=f'org-{index}')
    Feature.objects.create(key='crm-test', name='CRM', description='Customer records')
    response = client.get('/api/v1/platform/organizations?page_size=2')
    assert response.data['count'] == 3
    assert len(response.data['results']) == 2
    assert client.get('/api/v1/platform/organizations?q=Org%202').data['count'] == 1
    assert client.get('/api/v1/platform/applications?q=CRM').data['count'] == 1
    for query in ['page_size=101', 'page=-1', 'status=BOGUS']:
        assert client.get(f'/api/v1/platform/organizations?{query}').status_code == 400


@pytest.fixture
def support_records():
    client, staff = staff_client('SUPPORT')
    tenant = Tenant.objects.create(name='Consent tenant', workspace_key='consent-tenant')
    other = Tenant.objects.create(name='Other tenant', workspace_key='other-tenant')
    owner = User.objects.create_user(username='consenting-owner')
    Membership.objects.create(user=owner, tenant=tenant, role='OWNER')
    owner_client = APIClient()
    owner_client.force_authenticate(owner)
    response = client.post('/api/v1/platform/support-sessions', {
        'tenant_id': str(tenant.pk), 'justification': 'Investigate missing module configuration', 'minutes': 30,
    }, format='json')
    assert response.status_code == 201
    return client, staff, tenant, other, owner_client, response.data['id']


def test_support_requires_consent_and_cannot_read_other_tenants(support_records):
    client, _, tenant, other, owner_client, session_id = support_records
    path = f'/api/v1/platform/support-sessions/{session_id}'
    assert client.get(path).status_code == 403
    decision = {'session_id': session_id, 'approve': True}
    assert owner_client.post('/api/v1/support-access/consent', decision, format='json').status_code == 404
    assert owner_client.post('/api/v1/support-access/consent', decision, format='json', HTTP_X_WORKSPACE=other.workspace_key).status_code == 404
    response = owner_client.post('/api/v1/support-access/consent', decision, format='json', HTTP_X_WORKSPACE=tenant.workspace_key)
    assert response.status_code == 200
    data = client.get(path).data
    assert data['id'] == str(tenant.pk)
    assert data['read_only'] is True
    assert 'access' not in data and 'refresh' not in data
    stranger, _ = staff_client('SUPPORT')
    assert stranger.get(path).status_code == 404
    assert client.patch(path, {'name': 'changed'}, format='json').status_code == 403
    assert AdminAuditLog.objects.filter(action='SUPPORT_SUMMARY_VIEWED', tenant=tenant).exists()


def test_support_expiration_and_customer_revocation(support_records):
    client, _, tenant, _, owner_client, session_id = support_records
    decision = {'session_id': session_id, 'approve': True}
    owner_client.post('/api/v1/support-access/consent', decision, format='json', HTTP_X_WORKSPACE=tenant.workspace_key)
    decision['approve'] = False
    assert owner_client.post('/api/v1/support-access/consent', decision, format='json', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 200
    assert client.get(f'/api/v1/platform/support-sessions/{session_id}').status_code == 403
    SupportAccessSession.objects.filter(pk=session_id).update(revoked_at=None, expires_at=timezone.now() - timedelta(seconds=1))
    assert client.get(f'/api/v1/platform/support-sessions/{session_id}').status_code == 403


def test_support_administrator_cannot_approve_own_access(support_records):
    client, staff, tenant, _, _, session_id = support_records
    Membership.objects.create(user=staff.user, tenant=tenant, role='OWNER')
    assert client.post('/api/v1/support-access/consent', {'session_id': session_id, 'approve': True},
                       format='json', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 403


def test_retired_impersonation_issues_no_credentials():
    client, _ = staff_client()
    response = client.post(f'/api/v1/admin/companies/{uuid.uuid4()}/impersonate')
    assert response.status_code == 410
    assert 'access' not in response.data and 'refresh' not in response.data
    from partners.authentication import check_binding
    from rest_framework.exceptions import AuthenticationFailed
    with pytest.raises(AuthenticationFailed):
        check_binding({'admin_impersonating': True})


def test_provisioning_replay_and_conflicting_payload(settings):
    settings.CELERY_TASK_ALWAYS_EAGER = False
    from unittest.mock import patch
    client, _ = staff_client()
    plan = Plan.objects.create(name='Provision plan', slug='provision-plan', trial_days=14)
    payload = {'company_name': 'Idempotent organization', 'owner_name': 'Owner',
               'owner_email': 'onboarding@example.test', 'plan_id': str(plan.pk)}
    key = str(uuid.uuid4())
    with patch('admin_console.invitation_delivery.queue_delivery'):
        first = client.post('/api/v1/platform/organizations', payload, format='json', HTTP_IDEMPOTENCY_KEY=key)
        assert first.status_code == 201
        replay = client.post('/api/v1/platform/organizations', payload, format='json', HTTP_IDEMPOTENCY_KEY=key)
        assert replay.status_code == 200
        assert str(first.data['company']['id']) == replay.data['company']['id']
        payload['company_name'] = 'Changed payload'
        assert client.post('/api/v1/platform/organizations', payload, format='json', HTTP_IDEMPOTENCY_KEY=key).status_code == 409
    assert Tenant.objects.count() == 1
    assert Membership.objects.count() == 1
    assert Subscription.objects.count() == 1


def test_audit_api_never_exposes_legacy_metadata():
    client, staff = staff_client('AUDITOR')
    AdminAuditLog.objects.create(actor=staff.user, action='SECRET_TEST', metadata={'token': 'private-token'}, reason='private reason')
    response = client.get('/api/v1/platform/audit?q=SECRET_TEST')
    assert response.status_code == 200
    assert 'private-token' not in response.content.decode()
    assert 'private reason' not in response.content.decode()


@pytest.mark.parametrize('role,resource', [
    ('BILLING_ADMIN', 'billing'), ('BILLING_ADMIN', 'plans'),
    ('SECURITY_ADMIN', 'security'), ('INFRA_ADMIN', 'infrastructure'),
])
def test_specialist_read_resources_are_scoped(role, resource):
    client, _ = staff_client(role)
    assert client.get(f'/api/v1/platform/{resource}').status_code == 200
    assert client.post(f'/api/v1/platform/{resource}', {}, format='json').status_code == 403
    support, _ = staff_client('SUPPORT')
    assert support.get(f'/api/v1/platform/{resource}').status_code == 403


def test_branch_owner_cannot_authorize_tenant_wide_support(support_records):
    _, _, tenant, _, owner_client, session_id = support_records
    Membership.objects.filter(tenant=tenant).update(branch_scope_enabled=True)
    assert owner_client.post('/api/v1/support-access/consent', {'session_id': session_id, 'approve': True},
                             format='json', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 404


def test_missing_or_invalid_provision_key_never_creates_a_tenant():
    client, _ = staff_client()
    plan = Plan.objects.create(name='Key plan', slug='key-plan')
    payload = {'company_name': 'Blocked', 'owner_name': 'Owner', 'owner_email': 'blocked@example.test', 'plan_id': str(plan.pk)}
    for key in ['', 'not-a-uuid']:
        assert client.post('/api/v1/platform/organizations', payload, format='json', HTTP_IDEMPOTENCY_KEY=key).status_code == 400
    assert Tenant.objects.count() == 0


def test_postgres_audit_guard_blocks_queryset_mutation():
    from django.db import connection, transaction, DatabaseError
    if connection.vendor != 'postgresql':
        pytest.skip('Requires PostgreSQL with the real audit-trigger migration installed')
    with connection.cursor() as cursor:
        cursor.execute("SELECT EXISTS(SELECT 1 FROM pg_trigger WHERE tgname = 'platform_audit_no_mutation')")
        if not cursor.fetchone()[0]:
            pytest.skip('Run with real migrations to validate the PostgreSQL audit trigger')
    event = AdminAuditLog.objects.create(action='INTEGRITY_TEST')
    with pytest.raises(DatabaseError), transaction.atomic():
        AdminAuditLog.objects.filter(pk=event.pk).update(action='MUTATED')
    with pytest.raises(DatabaseError), transaction.atomic():
        AdminAuditLog.objects.filter(pk=event.pk).delete()


def test_platform_openapi_documents_provisioning_and_support_contracts():
    from drf_spectacular.generators import SchemaGenerator
    from .platform_urls import urlpatterns
    schema = SchemaGenerator(patterns=urlpatterns).get_schema(public=True)
    operation = schema['paths']['/organizations']['post']
    assert any(parameter['name'] == 'Idempotency-Key' and parameter['required']
               for parameter in operation['parameters'])
    assert 'requestBody' in operation
    assert 'requestBody' in schema['paths']['/support-sessions']['post']


@pytest.mark.django_db
def test_specialist_uses_existing_admin_identity_with_the_same_capabilities():
    client, _ = staff_client('SECURITY_ADMIN')
    unified = client.get('/api/v1/admin/auth/me')
    platform = client.get('/api/v1/platform/me')
    assert unified.status_code == platform.status_code == 200
    assert unified.data['role'] == 'SECURITY_ADMIN'
    assert unified.data['capabilities'] == platform.data['capabilities']
    assert 'privacy.manage' in unified.data['capabilities']
    assert 'access.manage' not in unified.data['capabilities']
    assert client.get('/api/v1/admin/dashboard/summary').status_code == 403


def test_billing_preserves_recorded_currency_and_amount():
    from .models import BillingInvoice
    client, _ = staff_client('BILLING_ADMIN')
    tenant = Tenant.objects.create(name='Billing tenant', workspace_key='billing-tenant')
    BillingInvoice.objects.create(
        tenant=tenant, invoice_number='PLATFORM-CURRENCY-1', plan_name='Historic plan',
        billing_period_start=timezone.localdate(), billing_period_end=timezone.localdate(),
        total_amount=12345, currency='USD',
    )
    result = client.get('/api/v1/platform/billing').data['results'][0]
    assert result['currency'] == 'USD'
    assert result['total_minor_units'] == 12345


def test_operational_hold_restores_original_state_without_new_trial_or_payment():
    client, _ = staff_client('ADMIN')
    tenant = Tenant.objects.create(name='Operational hold', workspace_key='operational-hold')
    plan = Plan.objects.create(name='Hold plan', slug='hold-plan')
    end = timezone.now()-timedelta(days=1)
    subscription = Subscription.objects.create(tenant=tenant, plan=plan, status='TRIAL', trial_ends_at=end)
    path = f'/api/v1/platform/organizations/{tenant.pk}/lifecycle'
    values = {'action': 'suspend', 'subscription_id': str(subscription.pk), 'expected_status': 'TRIAL', 'confirm': True,
              'reason': 'Investigate authorized operational incident'}
    assert client.post(path, values, format='json').status_code == 200
    assert client.post(path, values, format='json').status_code == 409
    values.update(action='resume', expected_status='SUSPENDED')
    assert client.post(path, values, format='json').status_code == 200
    subscription.refresh_from_db()
    assert subscription.status == 'TRIAL'
    assert subscription.trial_ends_at == end
    subscription.status = 'SUSPENDED'
    subscription.save()
    assert client.post(path, values, format='json').status_code == 400
