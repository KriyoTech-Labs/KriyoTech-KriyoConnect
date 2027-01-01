import uuid
from datetime import timedelta
from unittest.mock import patch
import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from accounts.models import User
from tenants.models import Tenant
from .models import (AdminStaff, Feature, Payment, Plan, PlanFeature, PlanVersion, Subscription, TenantUsage, UsageEvent)
from .services import entitlements_for
from .test_helpers import authenticate_staff

pytestmark = pytest.mark.django_db


@pytest.fixture
def contract():
    user = User.objects.create_user(username='contracts-admin', email='contracts-admin@example.test')
    staff = AdminStaff.objects.create(user=user, role='SUPER_ADMIN')
    client = APIClient()
    authenticate_staff(client, staff)
    plan = Plan.objects.create(name='Contract plan', slug='contract-plan', monthly_price=1234, currency='USD')
    feature = Feature.objects.create(key='contract_feature', name='Contract feature')
    PlanFeature.objects.create(plan=plan, feature=feature, enabled=True)
    tenant = Tenant.objects.create(name='Contract tenant', workspace_key='contract-tenant')
    subscription = Subscription.objects.create(tenant=tenant, plan=plan, status='TRIAL', trial_ends_at=timezone.now()+timedelta(days=10))
    response = client.post(f'/api/v1/platform/plans/{plan.pk}/versions',
                           {'limits': {'documents': 10, 'api_requests': 100}, 'reason': 'Publish initial contract terms'}, format='json')
    assert response.status_code == 201
    version_id = response.data['id']
    response = client.post(f'/api/v1/platform/organizations/{tenant.pk}/subscription-version',
                           {'subscription_id': str(subscription.pk), 'version_id': version_id, 'reason': 'Bind approved contract terms'}, format='json')
    assert response.status_code == 200
    subscription.refresh_from_db()
    return client, plan, feature, tenant, subscription, version_id


def test_bound_contract_preserves_entitlements_after_catalog_edits(contract):
    _, plan, feature, tenant, _, version_id = contract
    PlanFeature.objects.filter(plan=plan, feature=feature).update(enabled=False)
    plan.monthly_price = 9999
    plan.save()
    result = entitlements_for(tenant)['features'][feature.key]
    assert result['enabled'] is True
    assert result['source'] == 'plan_version'
    version = PlanVersion.objects.get(pk=version_id)
    assert version.definition['monthly_price'] == 1234
    version.definition = {}
    with pytest.raises(ValueError):
        version.save()


def test_checkout_uses_immutable_price_and_currency(contract):
    client, plan, _, tenant, _, _ = contract
    plan.monthly_price, plan.currency = 99999, 'INR'
    plan.save()
    with patch('admin_console.company_checkout.gateway_configured', return_value=True), patch(
        'admin_console.company_checkout.razorpay_request', return_value={'id': 'order_contract_test', 'amount': 1234, 'currency': 'USD'}
    ) as gateway:
        response = client.post(f'/api/v1/admin/companies/{tenant.pk}/checkout', {}, format='json')
    assert response.status_code == 201
    assert gateway.call_args.args[2]['amount'] == 1234
    assert gateway.call_args.args[2]['currency'] == 'USD'
    assert Payment.objects.get().currency == 'USD'


def test_usage_idempotency_limit_and_conflict_are_atomic(contract):
    client, _, _, tenant, _, _ = contract
    event_key = str(uuid.uuid4())
    payload = {'tenant_id': str(tenant.pk), 'metric': 'documents', 'quantity': 7, 'event_key': event_key, 'reason': 'Reserve metered document import'}
    assert client.post('/api/v1/platform/usage', payload, format='json').status_code == 201
    assert client.post('/api/v1/platform/usage', payload, format='json').status_code == 200
    assert TenantUsage.objects.get().used_count == 7
    payload['quantity'] = 6
    assert client.post('/api/v1/platform/usage', payload, format='json').status_code == 400
    payload['event_key'] = str(uuid.uuid4())
    assert client.post('/api/v1/platform/usage', payload, format='json').status_code == 403
    assert TenantUsage.objects.get().used_count == 7
    assert UsageEvent.objects.count() == 1


def test_bound_contract_is_tenant_and_plan_scoped(contract):
    client, _, _, _, subscription, version_id = contract
    other = Tenant.objects.create(name='Wrong tenant', workspace_key='wrong-contract-tenant')
    payload = {'subscription_id': str(subscription.pk), 'version_id': version_id, 'reason': 'Attempt cross tenant binding'}
    assert client.post(f'/api/v1/platform/organizations/{other.pk}/subscription-version', payload, format='json').status_code == 404
    subscription.status = 'ACTIVE'
    subscription.save()
    assert client.post(f'/api/v1/platform/organizations/{subscription.tenant_id}/subscription-version', payload, format='json').status_code == 400


def test_inactive_global_feature_overrides_snapshot(contract):
    _, _, feature, tenant, _, _ = contract
    feature.is_active = False
    feature.save()
    assert not entitlements_for(tenant)['features'].get(feature.key, {}).get('enabled')


def test_unsupported_usage_metric_and_negative_quota_rejected(contract):
    client, plan, _, tenant, _, _ = contract
    assert client.post(f'/api/v1/platform/plans/{plan.pk}/versions', {'limits': {'nonsense': 1}, 'reason': 'Invalid unknown usage metric'}, format='json').status_code == 400
    assert client.post('/api/v1/platform/usage', {'tenant_id': str(tenant.pk), 'metric': 'users', 'quantity': 1, 'event_key': str(uuid.uuid4()), 'reason': 'Gauge is not monthly consumption'}, format='json').status_code == 400


def test_versioned_api_budget_enforced_before_business_view(contract):
    from accounts.models import Membership
    client, plan, _, tenant, subscription, _ = contract
    version = client.post(f'/api/v1/platform/plans/{plan.pk}/versions', {'limits': {'api_requests': 1}, 'reason': 'Publish limited API contract'}, format='json').data
    assert client.post(f'/api/v1/platform/organizations/{tenant.pk}/subscription-version', {'subscription_id': str(subscription.pk), 'version_id': version['id'], 'reason': 'Bind limited API contract'}, format='json').status_code == 200
    owner = User.objects.create_user(username='quota-owner', email='quota-owner@example.test')
    Membership.objects.create(user=owner, tenant=tenant, role='OWNER')
    owner_client = APIClient()
    owner_client.force_authenticate(owner)
    assert owner_client.get('/api/v1/branches', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 200
    assert owner_client.get('/api/v1/branches', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 403
    assert owner_client.get('/api/v1/auth/me', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 200
    assert TenantUsage.objects.get(metric='api_requests').used_count == 1
