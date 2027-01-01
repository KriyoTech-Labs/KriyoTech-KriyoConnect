import uuid
from datetime import timedelta
from unittest.mock import patch
import pytest
from django.test import override_settings
from django.utils import timezone
from accounts.models import Membership, User
from .billing import GatewayError
from .models import BillingInvoice, Payment, Plan, SubscriptionTransition
from .subscription_transitions import apply_due_subscription_cancellations
from .test_platform_subscriptions import contract

pytestmark = pytest.mark.django_db


def create_transition(contract, *, limits=None):
    client, _, _, tenant, subscription, _ = contract
    plan = Plan.objects.create(name='Renewal target', slug='renewal-target', currency='USD', monthly_price=5600)
    version = client.post(f'/api/v1/platform/plans/{plan.pk}/versions', {'limits': limits or {}, 'reason': 'Publish reviewed renewal contract'}, format='json').data['id']
    base = f'/api/v1/platform/organizations/{tenant.pk}/subscription-transitions'
    values = {'subscription_id': str(subscription.pk), 'target_version_id': version, 'billing_cycle': 'MONTHLY',
        'request_key': str(uuid.uuid4()), 'reason': 'Schedule reviewed full-cycle contract change', 'confirm': True}
    response = client.post(base, values, format='json')
    assert response.status_code == 201, response.data
    assert client.post(base, values, format='json').status_code == 200
    return base, SubscriptionTransition.objects.get(pk=response.data['id']), plan


def provider_order(row):
    return {'id': 'order_synthetic_transition', 'amount': row.amount, 'currency': row.currency, 'receipt': 'KT-'+row.pk.hex}


def checkout(client, base, row):
    with override_settings(RAZORPAY_KEY_ID='test-key', RAZORPAY_KEY_SECRET='test-secret'), patch(
        'admin_console.payment_providers.RazorpayProvider.request', return_value=provider_order(row)):
        response = client.post(f'{base}/{row.pk}/checkout', {'confirm': True, 'reason': 'Confirm reviewed renewal checkout'}, format='json')
    assert response.status_code == 201, response.data
    row.refresh_from_db()
    return response


def verify(client, base, row):
    with patch('admin_console.company_checkout.verify_checkout_signature', return_value=True), patch(
        'admin_console.company_checkout.razorpay_request', return_value={'id': 'payment_synthetic_transition', 'order_id': row.payment.razorpay_order_id,
            'amount': row.amount, 'currency': row.currency, 'status': 'captured'}):
        return client.post(f'{base}/{row.pk}/verify', {'razorpay_order_id': row.payment.razorpay_order_id,
            'razorpay_payment_id': 'payment_synthetic_transition', 'razorpay_signature': 'synthetic-signature'}, format='json')


def test_scheduled_changes_do_not_charge_or_grant_access_early(contract):
    client, plan, _, tenant, subscription, _ = contract
    subscription.status = 'ACTIVE'
    subscription.current_period_end = timezone.now()+timedelta(days=10)
    subscription.save()
    base, row, target = create_transition(contract)
    with override_settings(RAZORPAY_KEY_ID='test-key', RAZORPAY_KEY_SECRET='test-secret'), patch('admin_console.payment_providers.RazorpayProvider.request') as provider:
        assert client.post(f'{base}/{row.pk}/checkout', {'confirm': True, 'reason': 'Attempt early renewal checkout'}, format='json').status_code == 400
        provider.assert_not_called()
    subscription.refresh_from_db()
    assert subscription.plan_id == plan.pk
    assert not Payment.objects.exists()


def test_verified_capture_applies_frozen_version_and_is_idempotent(contract):
    client, source, _, tenant, subscription, _ = contract
    base, row, target = create_transition(contract)
    target.monthly_price, target.currency, target.name = 99000, 'INR', 'Changed catalog name'
    target.save()
    checkout(client, base, row)
    subscription.refresh_from_db()
    assert subscription.plan_id == source.pk
    response = verify(client, base, row)
    assert response.status_code == 200
    assert response.data['transition']['status'] == 'APPLIED'
    subscription.refresh_from_db()
    assert subscription.plan_version_id == row.target_version_id
    assert subscription.plan_id == target.pk
    assert Payment.objects.get().amount == 5600 and Payment.objects.get().currency == 'USD'
    invoice = BillingInvoice.objects.get()
    assert invoice.plan_name == 'Renewal target' and invoice.currency == 'USD'
    assert verify(client, base, row).status_code == 200
    assert BillingInvoice.objects.count() == 1


def test_uncertain_gateway_result_is_fenced_until_an_order_is_reconciled(contract):
    client = contract[0]
    base, row, _ = create_transition(contract)
    payload = {'confirm': True, 'reason': 'Confirm reviewed renewal checkout'}
    with override_settings(RAZORPAY_KEY_ID='test-key', RAZORPAY_KEY_SECRET='test-secret'), patch('admin_console.payment_providers.RazorpayProvider.request', side_effect=GatewayError('Ambiguous provider timeout')) as provider:
        assert client.post(f'{base}/{row.pk}/checkout', payload, format='json').status_code == 502
        assert client.post(f'{base}/{row.pk}/checkout', payload, format='json').status_code == 409
        assert provider.call_count == 1
    row.refresh_from_db()
    assert row.status == 'RECONCILE' and not row.payment_id
    with override_settings(RAZORPAY_KEY_ID='test-key', RAZORPAY_KEY_SECRET='test-secret'), patch('admin_console.payment_providers.RazorpayProvider.request', return_value=provider_order(row)) as provider:
        response = client.post(f'{base}/{row.pk}/checkout', {**payload, 'recover_order_id': 'order_synthetic_transition'}, format='json')
        assert response.status_code == 201
        provider.assert_called_once_with('GET', '/orders/order_synthetic_transition')
    assert Payment.objects.count() == 1


def test_captured_payment_is_held_when_resource_limits_change_then_reconciled(contract):
    client, source, _, tenant, subscription, _ = contract
    base, row, _ = create_transition(contract, limits={'users': 1})
    checkout(client, base, row)
    for number in range(2):
        user = User.objects.create_user(username=f'renewal-person-{number}', email=f'renewal-person-{number}@example.test')
        Membership.objects.create(tenant=tenant, user=user, role='FINANCE')
    response = verify(client, base, row)
    assert response.status_code == 200
    assert response.data['transition']['status'] == 'HELD'
    assert Payment.objects.get().status == 'PAID'
    subscription.refresh_from_db()
    assert subscription.plan_id == source.pk
    membership = Membership.objects.filter(tenant=tenant).first()
    membership.is_active = False
    membership.save()
    response = client.post(f'{base}/{row.pk}/reconcile', {'reason': 'Resource count resolved after captured receipt'}, format='json')
    assert response.status_code == 200 and response.data['status'] == 'APPLIED'
    assert BillingInvoice.objects.count() == 1


def test_end_of_period_cancellation_preserves_paid_time_and_blocks_writes_when_due(contract):
    client, _, _, tenant, subscription, _ = contract
    from accounts.workspace_access import workspace_is_operational, workspace_access_denial
    subscription.status = 'ACTIVE'
    subscription.current_period_end = timezone.now()+timedelta(days=10)
    subscription.save()
    path = f'/api/v1/platform/organizations/{tenant.pk}/subscription-cancellation'
    response = client.post(path, {'subscription_id': str(subscription.pk), 'expected_period_end': subscription.current_period_end.isoformat(),
        'cancel_at_period_end': True, 'confirm': True, 'reason': 'Customer requested cancellation at renewal'}, format='json')
    assert response.status_code == 200
    subscription.refresh_from_db()
    assert subscription.status == 'ACTIVE' and workspace_is_operational(tenant)
    subscription.current_period_end = timezone.now()-timedelta(seconds=1)
    subscription.save()
    assert not workspace_is_operational(tenant)
    assert workspace_access_denial(tenant, method='POST')
    assert apply_due_subscription_cancellations() == 1
    assert apply_due_subscription_cancellations() == 0
    subscription.refresh_from_db()
    assert subscription.status == 'CANCELLED'
