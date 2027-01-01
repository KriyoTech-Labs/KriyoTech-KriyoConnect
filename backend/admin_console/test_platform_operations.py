import hashlib
from datetime import timedelta
import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from accounts.models import User, Membership
from notifications.models import Notification, NotificationPreference
from tenants.models import Tenant
from .models import APIKey, Announcement, Payment, PlanFeature, PlatformSetting
from .platform_notifications import deliver_announcement
from .test_platform_subscriptions import contract

pytestmark = pytest.mark.django_db


def test_revenue_separates_gross_receipts_and_dated_refunds(contract):
    from .models import PaymentRefund
    client, _, _, tenant, _, _ = contract
    payment = Payment.objects.create(tenant=tenant, amount=1000, currency='USD', status='PARTIALLY_REFUNDED', paid_at=timezone.now())
    PaymentRefund.objects.create(tenant=tenant, payment=payment, razorpay_refund_id='synthetic-report-refund',
        amount=250, status='PROCESSED', reason='Verified partial return', processed_at=timezone.now())
    result = {row['currency']: row for row in client.get('/api/v1/platform/reports/revenue').data['results']}['USD']
    assert result['cash_collected_minor_units'] == 1000
    assert result['processed_refunds_minor_units'] == 250
    assert result['net_cash_minor_units'] == 750
    PaymentRefund.objects.filter(payment=payment).update(processed_at=None)
    result = {row['currency']: row for row in client.get('/api/v1/platform/reports/revenue').data['results']}['USD']
    assert result['net_cash_minor_units'] is None
    assert result['undated_processed_refunds'] == 1


def test_announcement_delivery_is_targeted_idempotent_and_preference_aware(contract):
    client, _, feature, tenant, _, _ = contract
    tenant.settings = {'industry': 'Logistics'}
    tenant.save()
    owner = User.objects.create_user(username='announcement-owner', email='announcement-owner@example.test')
    opted_out = User.objects.create_user(username='announcement-optout', email='announcement-optout@example.test')
    for user in [owner, opted_out]:
        Membership.objects.create(tenant=tenant, user=user, role='OWNER')
    NotificationPreference.objects.create(tenant=tenant, user=opted_out, preferences={'announcements': False})
    response = client.post('/api/v1/platform/announcements', {'title': 'Maintenance notice', 'body': 'Review the maintenance window.',
        'target_industries': ['Logistics'], 'target_applications': [feature.key], 'reason': 'Schedule relevant maintenance notification'}, format='json')
    assert response.status_code == 201
    result = deliver_announcement(response.data['id'])
    assert result == {'delivered': 1, 'suppressed': 1, 'completed': True}
    assert deliver_announcement(response.data['id'])['delivered'] == 0
    assert Notification.objects.count() == 2
    customer = APIClient()
    customer.force_authenticate(opted_out)
    response = customer.get('/api/v1/notifications', HTTP_X_WORKSPACE=tenant.workspace_key)
    assert response.status_code == 200
    assert 'Maintenance notice' not in str(response.data)


def test_future_announcements_do_not_deliver_early(contract):
    client, _, _, _, _, _ = contract
    response = client.post('/api/v1/platform/announcements', {'title': 'Future notice', 'body': 'Not yet due.',
        'publish_at': (timezone.now()+timedelta(days=1)).isoformat(), 'reason': 'Schedule future maintenance notice'}, format='json')
    assert response.status_code == 201
    from rest_framework.exceptions import ValidationError
    with pytest.raises(ValidationError):
        deliver_announcement(response.data['id'])
    assert Notification.objects.count() == 0


def test_maintenance_and_registration_are_enforced_and_reversible(contract):
    client, _, _, _, _, _ = contract
    payload = {'key': 'maintenance_mode', 'value': True, 'reason': 'Enable planned read only maintenance'}
    assert client.patch('/api/v1/platform/settings', payload, format='json').status_code == 200
    assert APIClient().post('/api/v1/invoices', {}, format='json').status_code == 503
    assert client.get('/api/v1/platform/me').status_code == 200
    payload['value'] = False
    assert client.patch('/api/v1/platform/settings', payload, format='json').status_code == 200
    payload.update(key='registration_enabled', value=False)
    assert client.patch('/api/v1/platform/settings', payload, format='json').status_code == 200
    assert APIClient().post('/api/v1/onboarding/workspace', {}, format='json').status_code == 403


def test_settings_reject_unknown_keys_and_invalid_types(contract):
    client, _, _, _, _, _ = contract
    for key, value in [('maintenance_mode', 'false'), ('arbitrary_server_command', 'ls'), ('privacy_url', 'javascript:alert(1)'), ('default_timezone', 'invalid-zone')]:
        assert client.patch('/api/v1/platform/settings', {'key': key, 'value': value, 'reason': 'Attempt invalid setting change'}, format='json').status_code == 400


def test_integration_inventory_never_exposes_credentials(contract):
    from erp.models import ERPConnection
    client, _, _, tenant, _, _ = contract
    ERPConnection.objects.create(tenant=tenant, provider='ERPNEXT', name='Private connection', encrypted_credentials='private-credential', config={'secret': 'private-config'}, last_error='token=private-error')
    response = client.get('/api/v1/platform/integrations')
    assert response.status_code == 200
    assert response.data['results'][0]['credentials_configured'] is True
    assert 'private-credential' not in str(response.data)
    assert 'private-config' not in str(response.data)
    assert 'private-error' not in str(response.data)


def test_only_registered_existing_jobs_can_be_enabled(contract):
    from django_celery_beat.models import PeriodicTask, IntervalSchedule
    client, _, _, _, _, _ = contract
    interval = IntervalSchedule.objects.create(every=60, period='seconds')
    job = PeriodicTask.objects.create(name='Unregistered job', task='arbitrary.not.registered', interval=interval, enabled=True)
    payload = {'task_id': job.pk, 'enabled': False, 'reason': 'Disable untrusted scheduled job'}
    assert client.patch('/api/v1/platform/automation', payload, format='json').status_code == 200
    payload['enabled'] = True
    assert client.patch('/api/v1/platform/automation', payload, format='json').status_code == 400


def test_revenue_separates_currencies_and_uses_bound_terms(contract):
    client, plan, _, tenant, subscription, _ = contract
    subscription.status = 'ACTIVE'
    subscription.save()
    plan.monthly_price = 9999
    plan.save()
    for currency, amount in [('USD', 1234), ('INR', 9000)]:
        Payment.objects.create(tenant=tenant, amount=amount, currency=currency, status='PAID', paid_at=timezone.now())
    response = client.get('/api/v1/platform/reports/revenue')
    assert response.status_code == 200
    rows = {row['currency']: row for row in response.data['results']}
    assert rows['USD']['mrr_minor_units'] == 1234
    assert rows['USD']['cash_collected_minor_units'] == 1234
    assert rows['INR']['cash_collected_minor_units'] == 9000


def test_rotated_api_key_matches_stored_hash(contract):
    client, _, _, _, _, _ = contract
    key = APIKey.objects.create(name='Rotation test', key_prefix='kt_', key_hash='old-hash', scopes=['analytics:read'])
    response = client.post(f'/api/v1/admin/api-keys/{key.pk}/rotate', {'reason': 'Rotate test integration key'}, format='json')
    assert response.status_code == 200
    key.refresh_from_db()
    assert hashlib.sha256(response.data['key'].encode()).hexdigest() == key.key_hash


def test_legacy_super_admin_permissions_are_not_granted_to_support(contract):
    from .models import AdminStaff
    from .test_helpers import authenticate_staff
    client, _, _, _, _, _ = contract
    staff = AdminStaff.objects.get(role='SUPER_ADMIN')
    staff.role = 'SUPPORT'
    staff.save()
    authenticate_staff(client, staff)
    assert client.get('/api/v1/admin/analytics/revenue/overview').status_code == 403
    assert client.post('/api/v1/admin/billing/dunning/process', {}, format='json').status_code == 403


def test_unverified_proration_never_activates_the_requested_plan(contract):
    from .models import Plan
    client, plan, _, tenant, subscription, _ = contract
    plan.currency, plan.monthly_price = 'INR', 10000
    plan.save()
    subscription.plan_version = None
    subscription.status = 'ACTIVE'
    subscription.starts_at = timezone.now()-timedelta(days=10)
    subscription.current_period_end = timezone.now()+timedelta(days=20)
    subscription.save()
    new_plan = Plan.objects.create(name='Proration upgrade', slug='proration-upgrade', currency='INR', monthly_price=20000)
    response = client.post('/api/v1/admin/billing/plan/change', {'tenant_id': str(tenant.pk), 'new_plan_id': str(new_plan.pk),
        'billing_cycle': 'MONTHLY', 'apply_proration': True, 'reason': 'Request verified paid upgrade'}, format='json')
    assert response.status_code == 202, response.data
    subscription.refresh_from_db()
    assert subscription.plan_id == plan.pk
    assert Payment.objects.get().status == 'PENDING'
