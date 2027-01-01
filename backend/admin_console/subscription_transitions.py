"""Frozen renewal changes: no access grant until verified captured payment."""
from drf_spectacular.utils import extend_schema
import hashlib
import json
from datetime import datetime, time, timedelta
from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from tenants.models import Tenant
from .billing import GatewayError, GatewayUnavailable
from .models import AdminAuditLog, BillingInvoice, Payment, PlanVersion, Subscription, SubscriptionTransition
from .organization_governance import recent_mfa
from .payment_providers import get_payment_provider
from .platform_services import record
from .platform_views import PlatformView, page_response

OPEN = ['SCHEDULED', 'CREATING', 'ORDERED', 'RECONCILE', 'HELD']
PRICE_FIELDS = {'MONTHLY': 'monthly_price', 'QUARTERLY': 'quarterly_price', 'SEMI_ANNUAL': 'semi_annual_price', 'ANNUAL': 'annual_price'}


def transition_data(row):
    return {'id': str(row.pk), 'subscription_id': str(row.subscription_id), 'target_version_id': str(row.target_version_id),
            'status': row.status, 'amount_minor_units': row.amount, 'currency': row.currency, 'billing_cycle': row.billing_cycle,
            'available_at': row.available_at, 'expires_at': row.expires_at, 'payment_id': str(row.payment_id) if row.payment_id else None,
            'hold_code': row.hold_code, 'created_at': row.created_at}


def resource_check(tenant, definition):
    from .platform_subscriptions import reserved_user_count, integration_connection_count, tracked_storage_bytes
    from tenants.models import Branch, LegalCompany
    limits = definition.get('limits', {})
    limits = {**limits, 'users': limits.get('users', definition.get('user_limit'))}
    counts = {'users': reserved_user_count(tenant),
        'branches': Branch.objects.filter(tenant=tenant, active=True).count(), 'companies': LegalCompany.objects.filter(tenant=tenant, is_active=True).count(),
        'storage_bytes': tracked_storage_bytes(tenant.pk), 'integration_connections': integration_connection_count(tenant.pk)}
    if any(limits.get(metric) is not None and count > limits[metric] for metric, count in counts.items()):
        raise ValidationError('Active resources or reserved invitations exceed the target contract limits.')


def source_matches(row, subscription):
    return (subscription.plan_id == row.source_plan_id and subscription.plan_version_id == row.source_version_id
            and subscription.current_period_end == row.source_period_end)


class TransitionInput(serializers.Serializer):
    subscription_id = serializers.UUIDField()
    target_version_id = serializers.IntegerField(min_value=1)
    billing_cycle = serializers.ChoiceField(choices=Subscription.Cycle.choices)
    request_key = serializers.UUIDField()
    reason = serializers.CharField(min_length=8, max_length=500)
    confirm = serializers.BooleanField()


class SubscriptionTransitionsPatchInput(serializers.Serializer):
    transition_id = serializers.UUIDField()
    reason = serializers.CharField(min_length=8, max_length=500)
    confirm = serializers.BooleanField()


class SubscriptionTransitions(PlatformView):
    capabilities = {'GET': 'billing.read', 'POST': 'billing.manage', 'PATCH': 'billing.manage'}

    def get(self, request, tenant_id):
        get_object_or_404(Tenant, pk=tenant_id)
        return page_response(request, SubscriptionTransition.objects.filter(tenant_id=tenant_id).order_by('-created_at', '-pk'), transition_data)

    @extend_schema(request=TransitionInput)
    @transaction.atomic
    def post(self, request, tenant_id):
        form = TransitionInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        recent_mfa(request)
        if not values['confirm']:
            raise ValidationError('Confirm the full-cycle renewal terms.')
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id, is_deleted=False)
        fingerprint = hashlib.sha256(json.dumps(values, sort_keys=True, default=str).encode()).hexdigest()
        previous = SubscriptionTransition.objects.filter(tenant=tenant, request_key=values['request_key']).first()
        if previous:
            if previous.fingerprint != fingerprint or previous.requested_by_id != request.user.pk:
                return Response({'detail': 'This request key belongs to another contract change.'}, status=409)
            return Response(transition_data(previous))
        subscription = tenant.admin_subscriptions.select_for_update().order_by('-created_at', '-pk').first()
        if not subscription or subscription.pk != values['subscription_id'] or subscription.status not in ['ONBOARDING', 'TRIAL', 'ACTIVE', 'PAST_DUE', 'GRACE_PERIOD']:
            raise ValidationError('Choose the current eligible subscription. Resolve suspensions or closure before billing changes.')
        if subscription.cancel_at_period_end or SubscriptionTransition.objects.filter(subscription=subscription, status__in=OPEN).exists():
            raise ValidationError('Resolve the pending cancellation or contract change first.')
        if Payment.objects.filter(subscription=subscription, status__in=['CREATED', 'PENDING']).exists():
            raise ValidationError('Reconcile existing unpaid checkout orders before creating another.')
        version = get_object_or_404(PlanVersion.objects.select_related('plan'), pk=values['target_version_id'], plan__is_active=True)
        amount = version.definition.get(PRICE_FIELDS[values['billing_cycle']])
        if type(amount) is not int or amount <= 0:
            raise ValidationError('The target version must have an explicit positive price for this cycle.')
        resource_check(tenant, version.definition)
        available = max(timezone.now(), subscription.current_period_end) if subscription.status == 'ACTIVE' and subscription.current_period_end else timezone.now()
        row = SubscriptionTransition.objects.create(tenant=tenant, subscription=subscription, target_version=version, request_key=values['request_key'],
            fingerprint=fingerprint, source_plan_id=subscription.plan_id, source_version_id=subscription.plan_version_id,
            source_period_end=subscription.current_period_end, billing_cycle=values['billing_cycle'], amount=amount,
            currency=version.definition['currency'], available_at=available, expires_at=available+timedelta(days=7), requested_by=request.user, reason=values['reason'])
        record(request, 'SUBSCRIPTION_TRANSITION_SCHEDULED', row, tenant, values['reason'], {'target_version': str(version.pk), 'amount_minor_units': amount, 'currency': row.currency})
        return Response(transition_data(row), status=201)

    @extend_schema(request=SubscriptionTransitionsPatchInput)
    @transaction.atomic
    def patch(self, request, tenant_id):
        form = SubscriptionTransitionsPatchInput(data=request.data)
        form.is_valid(raise_exception=True)
        recent_mfa(request)
        if not form.validated_data['confirm']:
            raise ValidationError('Confirm cancellation of the scheduled change.')
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id)
        row = get_object_or_404(SubscriptionTransition.objects.select_for_update(), tenant=tenant, pk=form.validated_data['transition_id'])
        if row.status != 'SCHEDULED' or row.payment_id:
            raise ValidationError('Only a change without a provider order can be cancelled here. Reconcile existing orders first.')
        row.status = 'CANCELLED'
        row.save(update_fields=['status'])
        record(request, 'SUBSCRIPTION_TRANSITION_CANCELLED', row, tenant, form.validated_data['reason'])
        return Response(transition_data(row))


def order_data(row):
    return {**transition_data(row), 'order_id': row.payment.razorpay_order_id, 'amount': row.amount, 'key_id': settings.RAZORPAY_KEY_ID,
            'company_name': row.tenant.name, 'plan_name': row.target_version.definition['name']}


def attach_order(row, order):
    expected_receipt = 'KT-'+row.pk.hex
    if (type(order.get('amount')) is not int or order.get('amount') != row.amount or order.get('currency') != row.currency
            or not isinstance(order.get('id'), str) or not 1 <= len(order['id']) <= 120
            or order.get('receipt') != expected_receipt):
        raise ValidationError('Provider order does not match the frozen contract quote.')
    if row.payment_id:
        if row.payment.razorpay_order_id != order['id']:
            raise ValidationError('This contract change already has another provider order.')
        return
    if Payment.objects.filter(razorpay_order_id=order['id']).exists():
        raise ValidationError('This provider order is already associated with a payment.')
    payment = Payment.objects.create(tenant=row.tenant, subscription=row.subscription, requested_plan=row.target_version.plan,
        amount=row.amount, currency=row.currency, billing_cycle=row.billing_cycle, razorpay_order_id=order['id'], payment_method='RAZORPAY')
    row.payment, row.status, row.hold_code = payment, 'ORDERED', ''
    row.save(update_fields=['payment', 'status', 'hold_code'])


class TransitionCheckoutPostInput(serializers.Serializer):
    confirm = serializers.BooleanField()
    reason = serializers.CharField(min_length=8, max_length=500)
    recover_order_id = serializers.CharField(max_length=120, required=False)


class TransitionCheckout(PlatformView):
    capabilities = {'POST': 'billing.manage'}

    @extend_schema(request=TransitionCheckoutPostInput)
    def post(self, request, tenant_id, transition_id):
        recent_mfa(request)
        form = TransitionCheckoutPostInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        if not values['confirm']:
            raise ValidationError('Confirm the full-cycle charge before checkout.')
        provider = get_payment_provider()
        if not provider.configured():
            return Response({'detail': 'The payment provider is not configured.'}, status=503)
        with transaction.atomic():
            tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id, is_deleted=False)
            row = get_object_or_404(SubscriptionTransition.objects.select_for_update(of=('self',)).select_related('subscription', 'target_version__plan', 'payment', 'tenant'), pk=transition_id, tenant=tenant)
            if row.status == 'ORDERED':
                return Response(order_data(row))
            recovering = row.status in ['RECONCILE', 'CREATING'] and bool(values.get('recover_order_id'))
            if not recovering and row.status != 'SCHEDULED':
                return Response({'detail': 'This checkout is pending or requires provider reconciliation. Do not create another charge.'}, status=409)
            if timezone.now() < row.available_at or timezone.now() > row.expires_at:
                raise ValidationError('This checkout is outside its renewal window.')
            subscription = Subscription.objects.get(pk=row.subscription_id)
            latest = Subscription.objects.filter(tenant=tenant).order_by('-created_at', '-pk').first()
            if latest.pk != subscription.pk or not source_matches(row, subscription) or subscription.cancel_at_period_end:
                raise ValidationError('Subscription terms changed. Reconcile this quote before proceeding.')
            resource_check(tenant, row.target_version.definition)
            row.status = 'CREATING'
            row.save(update_fields=['status'])
            record(request, 'SUBSCRIPTION_CHECKOUT_CLAIMED', row, tenant, values['reason'])
        try:
            order = provider.request('GET', '/orders/'+values['recover_order_id']) if recovering else provider.request('POST', '/orders',
                {'amount': row.amount, 'currency': row.currency, 'receipt': 'KT-'+row.pk.hex,
                 'notes': {'tenant_id': str(tenant.pk), 'subscription_transition_id': str(row.pk)}})
            with transaction.atomic():
                Tenant.objects.select_for_update().get(pk=tenant.pk)
                row = SubscriptionTransition.objects.select_for_update().select_related('tenant', 'subscription', 'target_version__plan').get(pk=row.pk)
                attach_order(row, order)
                record(request, 'SUBSCRIPTION_CHECKOUT_ORDERED', row, tenant, values['reason'], {'payment_id': str(row.payment_id)})
                if row.tenant.is_deleted:
                    row.status, row.hold_code = 'RECONCILE', 'ORGANIZATION_ACCESS_RESTRICTED'
                    row.save(update_fields=['status', 'hold_code'])
                    return Response({'detail': 'The organization was archived during checkout. Reconcile the order before proceeding.'}, status=409)
                return Response(order_data(row), status=201)
        except (GatewayError, GatewayUnavailable, ValidationError, KeyError, TypeError):
            with transaction.atomic():
                row = SubscriptionTransition.objects.select_for_update().get(pk=row.pk)
                if row.status == 'CREATING':
                    row.status, row.hold_code = 'RECONCILE', 'PROVIDER_ORDER_UNCERTAIN'
                    row.save(update_fields=['status', 'hold_code'])
                    record(request, 'SUBSCRIPTION_CHECKOUT_RECONCILIATION_REQUIRED', row, tenant, values['reason'])
            return Response({'detail': 'The provider order outcome requires reconciliation. Do not pay again or create a second order.', 'transition_id': str(row.pk)}, status=502)


def settle_transition(payment):
    """Called inside the canonical verified payment transaction; True if handled."""
    Tenant.objects.select_for_update().get(pk=payment.tenant_id)
    row = SubscriptionTransition.objects.select_for_update().select_related('target_version__plan', 'tenant').filter(payment=payment).first()
    if not row:
        return False
    if row.status == 'APPLIED':
        return True
    subscription = Subscription.objects.select_for_update().get(pk=row.subscription_id)
    latest = Subscription.objects.filter(tenant=row.tenant).order_by('-created_at', '-pk').first()
    code = ''
    if payment.status != 'PAID':
        return True
    if row.status not in ['ORDERED', 'HELD'] or latest.pk != subscription.pk or not source_matches(row, subscription):
        code = 'SUBSCRIPTION_CHANGED'
    elif row.tenant.is_deleted or subscription.status in ['SUSPENDED', 'CANCELLED', 'CHURNED'] or subscription.cancel_at_period_end:
        code = 'ORGANIZATION_ACCESS_RESTRICTED'
    elif timezone.now() < row.available_at or timezone.now() > row.expires_at:
        code = 'QUOTE_WINDOW_EXPIRED'
    elif payment.amount != row.amount or payment.currency != row.currency or payment.subscription_id != row.subscription_id:
        code = 'PAYMENT_TERMS_MISMATCH'
    else:
        try:
            resource_check(row.tenant, row.target_version.definition)
        except ValidationError:
            code = 'TARGET_RESOURCE_LIMIT_EXCEEDED'
    from .billing import add_cycle
    today = timezone.localdate(payment.paid_at or timezone.now())
    start = max(today, timezone.localdate(row.available_at))
    end = add_cycle(start, row.billing_cycle)
    BillingInvoice.objects.get_or_create(invoice_number=f'KP-{today:%Y%m%d}-{str(payment.pk).replace("-", "")[:8].upper()}', defaults={
        'tenant': row.tenant, 'subscription': subscription, 'plan_name': row.target_version.definition['name'], 'billing_period_start': start,
        'billing_period_end': end, 'base_amount': payment.amount, 'total_amount': payment.amount, 'currency': payment.currency,
        'status': 'PAID', 'paid_at': payment.paid_at})
    if code:
        row.status, row.hold_code = 'HELD', code
    else:
        subscription.plan = row.target_version.plan
        subscription.plan_version = row.target_version
        subscription.billing_cycle, subscription.status = row.billing_cycle, 'ACTIVE'
        subscription.current_period_end = timezone.make_aware(datetime.combine(end, time.min))
        subscription.next_billing_at = subscription.current_period_end
        subscription.trial_ends_at, subscription.grace_ends_at = None, None
        subscription.save(update_fields=['plan', 'plan_version', 'billing_cycle', 'status', 'current_period_end', 'next_billing_at', 'trial_ends_at', 'grace_ends_at', 'updated_at'])
        row.status, row.hold_code = 'APPLIED', ''
        from .application_registry import invalidate_configuration
        transaction.on_commit(invalidate_configuration)
    row.save(update_fields=['status', 'hold_code'])
    AdminAuditLog.objects.create(action='SUBSCRIPTION_TRANSITION_'+row.status, tenant=row.tenant, object_type='SubscriptionTransition', object_id=str(row.pk),
        metadata={'payment_id': str(payment.pk), 'version_id': str(row.target_version_id), 'hold_code': code})
    return True


class TransitionVerification(PlatformView):
    capabilities = {'POST': 'billing.manage'}

    def post(self, request, tenant_id, transition_id):
        row = get_object_or_404(SubscriptionTransition, pk=transition_id, tenant_id=tenant_id, payment__isnull=False)
        if request.data.get('razorpay_order_id') != row.payment.razorpay_order_id:
            raise ValidationError('Checkout order does not belong to this contract change.')
        from .company_checkout import CompanyCheckoutVerify
        response = CompanyCheckoutVerify().post(request, tenant_id)
        if response.status_code == 200:
            row.refresh_from_db()
            response.data['transition'] = transition_data(row)
        return response


class TransitionReconciliation(PlatformView):
    capabilities = {'POST': 'billing.manage'}

    @transaction.atomic
    def post(self, request, tenant_id, transition_id):
        recent_mfa(request)
        reason = serializers.CharField(min_length=8, max_length=500).run_validation(request.data.get('reason'))
        candidate = get_object_or_404(SubscriptionTransition, pk=transition_id, tenant_id=tenant_id, payment__isnull=False)
        payment = Payment.objects.select_for_update().get(pk=candidate.payment_id)
        if payment.status != 'PAID':
            raise ValidationError('Only an already verified paid receipt can be reconciled. Verify the payment first.')
        settle_transition(payment)
        candidate.refresh_from_db()
        record(request, 'SUBSCRIPTION_TRANSITION_RECONCILED', candidate, candidate.tenant, reason, {'status': candidate.status})
        return Response(transition_data(candidate))


class SubscriptionCancellationPostInput(serializers.Serializer):
    subscription_id = serializers.UUIDField()
    expected_period_end = serializers.DateTimeField(allow_null=True)
    cancel_at_period_end = serializers.BooleanField()
    confirm = serializers.BooleanField()
    reason = serializers.CharField(min_length=8, max_length=500)


class SubscriptionCancellation(PlatformView):
    capabilities = {'POST': 'billing.manage'}

    @extend_schema(request=SubscriptionCancellationPostInput)
    @transaction.atomic
    def post(self, request, tenant_id):
        form = SubscriptionCancellationPostInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        recent_mfa(request)
        if not values['confirm']:
            raise ValidationError('Confirm the renewal cancellation setting.')
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id, is_deleted=False)
        subscription = tenant.admin_subscriptions.select_for_update().order_by('-created_at', '-pk').first()
        if not subscription or subscription.pk != values['subscription_id'] or subscription.current_period_end != values['expected_period_end']:
            return Response({'detail': 'Subscription period changed. Refresh before continuing.'}, status=409)
        if subscription.status != 'ACTIVE' or not subscription.current_period_end:
            raise ValidationError('End-of-period cancellation applies to an active paid period.')
        if SubscriptionTransition.objects.filter(subscription=subscription, status__in=OPEN).exists():
            raise ValidationError('Resolve pending contract changes or checkout orders first.')
        if Payment.objects.filter(subscription=subscription, status__in=['CREATED', 'PENDING']).exists():
            raise ValidationError('Reconcile existing unpaid checkout orders before changing renewal cancellation.')
        subscription.cancel_at_period_end = values['cancel_at_period_end']
        subscription.cancellation_requested_at = timezone.now() if values['cancel_at_period_end'] else None
        if values['cancel_at_period_end']:
            subscription.auto_renew = False
        subscription.save(update_fields=['cancel_at_period_end', 'cancellation_requested_at', 'auto_renew', 'updated_at'])
        record(request, 'SUBSCRIPTION_RENEWAL_CANCELLATION_CHANGED', subscription, tenant, values['reason'], {'cancel_at_period_end': subscription.cancel_at_period_end})
        return Response({'cancel_at_period_end': subscription.cancel_at_period_end, 'effective_at': subscription.current_period_end})


@shared_task
def apply_due_subscription_cancellations():
    ids = list(Subscription.objects.filter(cancel_at_period_end=True, status='ACTIVE', current_period_end__lte=timezone.now()).order_by('pk').values_list('tenant_id', 'pk')[:100])
    count = 0
    for tenant_id, subscription_id in ids:
        with transaction.atomic():
            Tenant.objects.select_for_update().get(pk=tenant_id)
            subscription = Subscription.objects.select_for_update().get(pk=subscription_id)
            latest = Subscription.objects.filter(tenant_id=tenant_id).order_by('-created_at', '-pk').first()
            if latest.pk == subscription.pk and subscription.cancel_at_period_end and subscription.status == 'ACTIVE' and subscription.current_period_end <= timezone.now():
                subscription.status = 'CANCELLED'
                subscription.save(update_fields=['status', 'updated_at'])
                AdminAuditLog.objects.create(action='SUBSCRIPTION_CANCELLED_AT_PERIOD_END', tenant_id=tenant_id, object_type='Subscription', object_id=str(subscription.pk))
                count += 1
    return count
