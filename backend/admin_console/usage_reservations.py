"""Conservative preflight capacity with measured, append-only settlement."""
from calendar import monthrange
from datetime import timedelta
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from tenants.models import Tenant
from .models import AdminAuditLog, PlatformUsageReservation, Subscription, TenantUsage, UsageEvent
from .platform_subscriptions import subscription_definition
from .platform_views import PlatformView, filter_organization, page_response
from .platform_services import record
from .organization_governance import recent_mfa


@transaction.atomic
def reserve_ai_capacity(tenant_id, event_key, capacity):
    if type(capacity) is not int or not 0 < capacity < 2**63:
        raise ValidationError('Use a supported positive AI request capacity.')
    tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id, is_deleted=False)
    previous = PlatformUsageReservation.objects.filter(tenant=tenant, event_key=event_key).first()
    if previous:
        if previous.capacity != capacity:
            raise ValidationError('This execution already reserved a different capacity.')
        return previous
    subscription = Subscription.objects.filter(tenant=tenant).select_related('plan_version', 'plan').order_by('-created_at', '-pk').first()
    definition = subscription_definition(subscription) if subscription else None
    limit = definition.get('limits', {}).get('ai_tokens') if definition else None
    if limit is None:
        return None
    from accounts.workspace_access import workspace_is_operational
    if not workspace_is_operational(tenant, subscription):
        raise PermissionDenied('This organization cannot start metered AI work.')
    today = timezone.localdate()
    counter, _ = TenantUsage.objects.get_or_create(tenant=tenant, metric='ai_tokens', period_start=today.replace(day=1),
        defaults={'period_end': today.replace(day=monthrange(today.year, today.month)[1]), 'limit_value': limit})
    counter = TenantUsage.objects.select_for_update().get(pk=counter.pk)
    if counter.used_count+counter.reserved_count+capacity > limit:
        raise PermissionDenied('The AI token budget cannot cover this request capacity. Reduce request size or output capacity.')
    if UsageEvent.objects.filter(tenant=tenant, metric='ai_tokens', event_key=event_key).exists():
        raise ValidationError('This usage key was already settled outside this reservation.')
    counter.reserved_count += capacity
    counter.limit_value = limit
    counter.save(update_fields=['reserved_count', 'limit_value', 'updated_at'])
    reservation = PlatformUsageReservation.objects.create(tenant=tenant, counter=counter, event_key=event_key, capacity=capacity)
    AdminAuditLog.objects.create(action='AI_USAGE_CAPACITY_RESERVED', tenant=tenant, object_type='PlatformUsageReservation', object_id=str(reservation.pk), metadata={'capacity': capacity})
    return reservation


@transaction.atomic
def settle_ai_capacity(reservation_id, actual_quantity=None, evidence_reference='provider_response'):
    candidate = get_object_or_404(PlatformUsageReservation, pk=reservation_id)
    Tenant.objects.select_for_update().get(pk=candidate.tenant_id)
    reservation = PlatformUsageReservation.objects.select_for_update().get(pk=reservation_id)
    if reservation.status == 'SETTLED':
        if actual_quantity is not None and reservation.actual_quantity != actual_quantity:
            raise ValidationError('A settled usage reservation cannot be revised.')
        return reservation
    if actual_quantity is None:
        reservation.status = 'UNCERTAIN'
        reservation.save(update_fields=['status', 'updated_at'])
        return reservation
    if type(actual_quantity) is not int or not 0 <= actual_quantity < 2**63:
        raise ValidationError('Provide a measured non-negative token quantity.')
    counter = TenantUsage.objects.select_for_update().get(pk=reservation.counter_id)
    if counter.reserved_count < reservation.capacity or counter.used_count+actual_quantity >= 2**63:
        raise ValidationError('The usage counter requires integrity review.')
    UsageEvent.objects.create(tenant_id=reservation.tenant_id, metric='ai_tokens', event_key=reservation.event_key,
        quantity=actual_quantity, period_start=counter.period_start)
    counter.reserved_count -= reservation.capacity
    counter.used_count += actual_quantity
    counter.save(update_fields=['reserved_count', 'used_count', 'updated_at'])
    reservation.status, reservation.actual_quantity, reservation.evidence_reference = 'SETTLED', actual_quantity, evidence_reference[:200]
    reservation.save(update_fields=['status', 'actual_quantity', 'evidence_reference', 'updated_at'])
    AdminAuditLog.objects.create(action='AI_USAGE_CAPACITY_SETTLED', tenant_id=reservation.tenant_id, object_type='PlatformUsageReservation', object_id=str(reservation.pk),
        metadata={'actual_quantity': actual_quantity, 'capacity': reservation.capacity,
                  'provider_exceeded_capacity': actual_quantity > reservation.capacity,
                  'budget_exceeded': counter.limit_value is not None and counter.used_count+counter.reserved_count > counter.limit_value})
    return reservation


def reservation_data(row):
    return {'id': str(row.pk), 'tenant_id': str(row.tenant_id), 'event_key': str(row.event_key), 'capacity': row.capacity,
            'actual_quantity': row.actual_quantity, 'status': row.status, 'period_start': row.counter.period_start, 'created_at': row.created_at}


class UsageReservations(PlatformView):
    capabilities = {'GET': 'usage.read', 'POST': 'usage.manage'}

    def get(self, request):
        rows = PlatformUsageReservation.objects.select_related('counter').order_by('-created_at', '-pk')
        rows = filter_organization(request, rows)
        return page_response(request, rows, reservation_data)

    @transaction.atomic
    def post(self, request):
        class Input(serializers.Serializer):
            reservation_id = serializers.UUIDField()
            actual_quantity = serializers.IntegerField(min_value=0, max_value=2**63-1)
            evidence_reference = serializers.CharField(min_length=8, max_length=200)
            confirm = serializers.BooleanField()
            reason = serializers.CharField(min_length=8, max_length=500)
        form = Input(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        recent_mfa(request)
        if not values['confirm']:
            raise ValidationError('Confirm reconciliation against provider usage evidence.')
        row = get_object_or_404(PlatformUsageReservation.objects.select_related('counter'), pk=values['reservation_id'])
        if row.status == 'RESERVED' and row.created_at > timezone.now()-timedelta(minutes=15):
            raise ValidationError('The request may still be running. Wait for its outcome before reconciling capacity.')
        row = settle_ai_capacity(row.pk, values['actual_quantity'], values['evidence_reference'])
        record(request, 'AI_USAGE_MANUALLY_RECONCILED', row, row.tenant, values['reason'], {'actual_quantity': row.actual_quantity})
        return Response(reservation_data(row))


class ResourceBudgets(PlatformView):
    capabilities = {'GET': 'usage.read'}

    def get(self, request, tenant_id):
        from accounts.models import Membership
        from tenants.models import Branch, LegalCompany
        from .platform_subscriptions import reserved_user_count, tracked_storage_bytes, integration_connection_count
        tenant = get_object_or_404(Tenant, pk=tenant_id)
        subscription = Subscription.objects.filter(tenant=tenant).select_related('plan', 'plan_version').order_by('-created_at', '-pk').first()
        definition = subscription_definition(subscription) if subscription else None
        limits = definition.get('limits', {}) if definition else {}
        limits = {**limits, 'users': limits.get('users', definition.get('user_limit')) if definition else subscription.plan.user_limit if subscription else None}
        actual = {'users': Membership.objects.filter(tenant=tenant, is_active=True).count(), 'reserved_user_seats': reserved_user_count(tenant),
                  'branches': Branch.objects.filter(tenant=tenant, active=True).count(), 'companies': LegalCompany.objects.filter(tenant=tenant, is_active=True).count(),
                  'storage_bytes': tracked_storage_bytes(tenant.pk), 'integration_connections': integration_connection_count(tenant.pk)}
        return Response({'actual': actual, 'limits': {key: limits.get(key) for key in actual if key != 'reserved_user_seats'},
            'scope': {'storage_bytes': 'Canonical document records only', 'integration_connections': 'ERP and WhatsApp connection records'},
            'as_of': timezone.now()})
