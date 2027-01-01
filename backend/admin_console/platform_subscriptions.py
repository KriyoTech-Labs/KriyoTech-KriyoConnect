"""Immutable publication and idempotent, serialized usage reservations."""
from calendar import monthrange

from django.db import transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from tenants.models import Tenant
from .models import (Plan, PlanFeature, PlanProductAccess, PlanVersion, Subscription,
                     TenantUsage, UsageEvent)
from .platform_services import record

USAGE_METRICS = {'api_requests', 'ai_tokens', 'documents', 'automation_executions', 'users', 'companies', 'branches', 'storage_bytes', 'integration_connections'}


def subscription_definition(subscription):
    version = subscription.plan_version
    if version:
        if version.plan_id != subscription.plan_id:
            # A legacy plan-change workflow must explicitly detach or replace a
            # bound version, rather than applying another plan's entitlements.
            raise PermissionDenied('Subscription plan version does not match its plan. Ask billing support to reconcile the contract.')
        return version.definition
    return None


def enforce_resource_budget(tenant_id, metric, projected_count):
    """Caller holds the tenant row lock for the entire resource mutation."""
    subscription = Subscription.objects.filter(tenant_id=tenant_id).select_related('plan_version').order_by('-created_at', '-pk').first()
    definition = subscription_definition(subscription) if subscription else None
    limit = definition.get('limits', {}).get(metric) if definition else None
    if definition and metric == 'users':
        limit = definition.get('limits', {}).get('users', definition.get('user_limit'))
    if limit is not None and projected_count > limit:
        raise PermissionDenied(f'The organization {metric} limit would be exceeded.')


def base_plan_features(subscription):
    from copy import deepcopy
    definition = subscription_definition(subscription)
    if definition is not None:
        from .models import Feature
        active = set(Feature.objects.filter(is_active=True).values_list('key', flat=True))
        return {key: {**deepcopy(value), 'source': 'plan_version'} for key, value in definition['features'].items() if key in active}
    return {row.feature.key: {'enabled': row.enabled, 'limit_value': row.limit_value,
                             'limit_period': row.limit_period, 'source': 'plan'}
            for row in PlanFeature.objects.filter(plan=subscription.plan, feature__is_active=True).select_related('feature')}


@transaction.atomic
def publish_plan(request, plan_id, limits, reason):
    plan = get_object_or_404(Plan.objects.select_for_update(), pk=plan_id, is_active=True)
    if set(limits) - USAGE_METRICS or any(type(value) is not int or value < 0 or value > 2**63 - 1 for value in limits.values()):
        raise ValidationError('Limits must contain supported usage metrics and non-negative integer quantities.')
    definition = {name: getattr(plan, name) for name in ['name', 'slug', 'currency', 'monthly_price',
                  'quarterly_price', 'semi_annual_price', 'annual_price', 'trial_days', 'user_limit']}
    definition['features'] = {row.feature.key: {'enabled': row.enabled, 'limit_value': row.limit_value,
                                              'limit_period': row.limit_period}
                              for row in PlanFeature.objects.filter(plan=plan).select_related('feature')}
    definition['products'] = dict(PlanProductAccess.objects.filter(plan=plan).values_list('product', 'enabled'))
    definition['limits'] = limits
    number = (plan.versions.aggregate(number=Max('number'))['number'] or 0) + 1
    version = PlanVersion.objects.create(plan=plan, number=number, definition=definition, published_by=request.user)
    record(request, 'PLAN_VERSION_PUBLISHED', version, reason=reason, metadata={'plan_id': str(plan.pk), 'number': number})
    return version


@transaction.atomic
def bind_plan_version(request, tenant_id, subscription_id, version_id, reason):
    tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id, is_deleted=False)
    subscription = get_object_or_404(Subscription.objects.select_for_update(), pk=subscription_id, tenant=tenant)
    version = get_object_or_404(PlanVersion, pk=version_id, plan=subscription.plan)
    if subscription.status not in {Subscription.Status.ONBOARDING, Subscription.Status.TRIAL}:
        raise ValidationError('Published terms may only be bound before paid activation. Active contract changes require a reviewed billing transition.')
    if subscription.payments.exists():
        raise ValidationError('A payment quote already exists; reconcile it before changing contract terms.')
    from accounts.models import Membership
    from tenants.models import Branch, LegalCompany
    limits = version.definition.get('limits', {})
    from .subscription_transitions import resource_check
    resource_check(tenant, version.definition)
    subscription.plan_version = version
    subscription.save(update_fields=['plan_version', 'updated_at'])
    from .application_registry import invalidate_configuration
    invalidate_configuration()
    transaction.on_commit(invalidate_configuration)
    record(request, 'SUBSCRIPTION_VERSION_BOUND', subscription, tenant, reason,
           {'version_id': version.pk, 'version_number': version.number})
    return subscription


@transaction.atomic
def consume_usage(tenant_id, metric, quantity, event_key, *, now=None):
    """Call in the business transaction before executing a metered operation.

    Serialized tenant locking prevents racing quota reservations. Replays return
    the original event, including across month boundaries. This never bills money.
    """
    if metric not in {'api_requests', 'ai_tokens', 'documents', 'automation_executions'} or type(quantity) is not int or not 0 < quantity <= 2**63 - 1:
        raise ValidationError('Choose a supported metric and positive integer quantity.')
    tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id, is_deleted=False)
    previous = UsageEvent.objects.filter(tenant=tenant, metric=metric, event_key=event_key).first()
    if previous:
        if previous.quantity != quantity:
            raise ValidationError('Usage idempotency key was already used with a different quantity.')
        return previous, False
    subscription = tenant.admin_subscriptions.select_related('plan_version', 'plan').order_by('-created_at', '-pk').first()
    from accounts.workspace_access import workspace_is_operational
    if not workspace_is_operational(tenant):
        raise PermissionDenied('Usage cannot be reserved for an inactive workspace.')
    definition = subscription_definition(subscription) if subscription else None
    limit = definition.get('limits', {}).get(metric) if definition else None
    day = timezone.localdate(now) if now else timezone.localdate()
    start, end = day.replace(day=1), day.replace(day=monthrange(day.year, day.month)[1])
    counter, _ = TenantUsage.objects.get_or_create(tenant=tenant, period_start=start, metric=metric,
                                                defaults={'period_end': end, 'limit_value': limit})
    if counter.used_count + counter.reserved_count + quantity > 2**63 - 1 or limit is not None and counter.used_count + counter.reserved_count + quantity > limit:
        raise PermissionDenied('The organization usage limit would be exceeded.')
    counter.used_count += quantity
    counter.limit_value = limit
    counter.save(update_fields=['used_count', 'limit_value', 'updated_at'])
    event = UsageEvent.objects.create(tenant=tenant, metric=metric, event_key=event_key, quantity=quantity, period_start=start)
    return event, True


def enforce_request_budget(request, subscription):
    """Opt-in API quotas for explicitly versioned contracts, before view execution."""
    if (getattr(request, '_platform_api_metered', False) or not subscription or not subscription.plan_version_id
            or request.path.startswith(('/api/v1/auth/', '/api/v1/billing/', '/api/v1/support-access/'))):
        return
    definition = subscription_definition(subscription)
    if 'api_requests' not in definition.get('limits', {}):
        return
    from accounts.workspace_access import workspace_is_operational
    if not workspace_is_operational(request.tenant, subscription=subscription):
        return
    import uuid
    consume_usage(request.tenant.pk, 'api_requests', 1, uuid.uuid4())
    request._platform_api_metered = True


def meter_operation(tenant_id, metric, event_key, quantity):
    subscription = Subscription.objects.filter(tenant_id=tenant_id).select_related('plan_version').order_by('-created_at', '-pk').first()
    definition = subscription_definition(subscription) if subscription else None
    if definition and metric in definition.get('limits', {}):
        return consume_usage(tenant_id, metric, quantity, event_key)
    return None


def effective_user_limit(subscription):
    definition = subscription_definition(subscription)
    return definition.get('limits', {}).get('users', definition.get('user_limit')) if definition else subscription.plan.user_limit


def reserved_user_count(tenant):
    from accounts.models import Invitation, Membership
    from django.db.models.functions import Lower
    active = Membership.objects.filter(tenant=tenant, is_active=True)
    emails = active.annotate(normalized_email=Lower('user__email')).values('normalized_email')
    pending = Invitation.objects.filter(tenant=tenant, accepted_at__isnull=True, expires_at__gt=timezone.now()).annotate(normalized_email=Lower('email'))
    return active.count()+pending.exclude(normalized_email__in=emails).values('normalized_email').distinct().count()


def integration_connection_count(tenant_id):
    from erp.models import ERPConnection
    from communications.models import WhatsAppEndpoint
    return ERPConnection.objects.filter(tenant_id=tenant_id).count()+WhatsAppEndpoint.objects.filter(tenant_id=tenant_id).count()


def tracked_storage_bytes(tenant_id, *, exclude=None):
    from documents.models import Document
    from django.db.models import Sum
    rows = Document.objects.filter(tenant_id=tenant_id)
    if exclude:
        rows = rows.exclude(pk=exclude)
    return rows.aggregate(total=Sum('size_bytes'))['total'] or 0
