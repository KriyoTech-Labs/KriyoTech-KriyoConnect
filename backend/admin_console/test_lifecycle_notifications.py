from datetime import timedelta
import pytest
from django.utils import timezone
from accounts.models import Membership, User
from notifications.models import Notification, NotificationPreference
from .models import Subscription, AdminStaff
from .lifecycle_notifications import deliver_lifecycle_notifications
from .test_platform_subscriptions import contract

pytestmark = pytest.mark.django_db


def enable(client, key):
    data = next(row for row in client.get('/api/v1/platform/notification-templates').data if row['key'] == key)
    response = client.put('/api/v1/platform/notification-templates', {
        **{name: data[name] for name in ['key', 'title', 'body']}, 'expected_updated_at': data['updated_at'],
        'enabled': True, 'confirm': True, 'reason': 'Enable reviewed lifecycle notice template'}, format='json')
    assert response.status_code == 200
    return response.data


def test_lifecycle_templates_are_opt_in_plain_text_and_revision_guarded(contract):
    client = contract[0]
    assert not any(row['enabled'] for row in client.get('/api/v1/platform/notification-templates').data)
    assert deliver_lifecycle_notifications()['delivered'] == 0
    template = enable(client, 'trial-ending')
    payload = {'key': 'trial-ending', 'title': '${untrusted}', 'body': 'Reviewed text', 'enabled': True,
               'expected_updated_at': template['updated_at'], 'confirm': True, 'reason': 'Review allowed placeholder variables'}
    assert client.put('/api/v1/platform/notification-templates', payload, format='json').status_code == 400
    payload.update(title='{{ application.call() }}')
    assert client.put('/api/v1/platform/notification-templates', payload, format='json').status_code == 400
    payload.update(title='Reviewed title', expected_updated_at=None)
    assert client.put('/api/v1/platform/notification-templates', payload, format='json').status_code == 409


def test_trial_notice_scope_preferences_retries_and_extended_trial(contract):
    client, _, _, tenant, sub, _ = contract
    owner = User.objects.create_user(username='notice-owner', email='notice-owner@example.invalid')
    muted = User.objects.create_user(username='notice-muted', email='notice-muted@example.invalid')
    for user in [owner, muted]:
        Membership.objects.create(tenant=tenant, user=user, role='OWNER')
    NotificationPreference.objects.create(tenant=tenant, user=muted, preferences={'subscription_lifecycle': False})
    employee = User.objects.create_user(username='notice-employee')
    Membership.objects.create(tenant=tenant, user=employee, role='EMPLOYEE')
    staff = AdminStaff.objects.get(role='SUPER_ADMIN')
    Membership.objects.create(tenant=tenant, user=staff.user, role='OWNER')
    sub.trial_ends_at = timezone.now()+timedelta(days=2)
    sub.save(update_fields=['trial_ends_at'])
    enable(client, 'trial-ending')
    result = deliver_lifecycle_notifications()
    assert result['delivered'] == 1 and result['suppressed'] == 1
    assert Notification.objects.filter(recipient=employee).count() == 0
    assert Notification.objects.filter(recipient=staff.user).count() == 0
    assert deliver_lifecycle_notifications()['delivered'] == 0
    assert Notification.objects.get(recipient=muted).payload['body'] == ''
    sub.trial_ends_at += timedelta(hours=1)
    sub.save(update_fields=['trial_ends_at'])
    assert deliver_lifecycle_notifications()['delivered'] == 1
    tenant.is_deleted = True
    tenant.save(update_fields=['is_deleted'])
    assert deliver_lifecycle_notifications()['delivered'] == 0
    assert client.get(f'/api/v1/platform/notification-deliveries?tenant_id={tenant.pk}').data['count'] == 4


def test_old_subscription_and_cancelled_terms_do_not_generate_renewal(contract):
    client, plan, _, tenant, sub, _ = contract
    user = User.objects.create_user(username='renewal-notice-owner')
    Membership.objects.create(user=user, tenant=tenant, role='OWNER')
    sub.status, sub.current_period_end = 'ACTIVE', timezone.now()+timedelta(days=2)
    sub.save(update_fields=['status', 'current_period_end'])
    enable(client, 'renewal-due')
    Subscription.objects.create(tenant=tenant, plan=plan, status='CANCELLED')
    assert deliver_lifecycle_notifications()['delivered'] == 0
