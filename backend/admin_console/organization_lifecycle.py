"""Audited operational holds that cannot grant a new commercial state."""
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from tenants.models import Tenant
from .models import AdminAuditLog, Subscription
from .platform_services import record
from .platform_views import PlatformView


class LifecycleInput(serializers.Serializer):
    action = serializers.ChoiceField(choices=['suspend', 'resume'])
    subscription_id = serializers.UUIDField()
    expected_status = serializers.ChoiceField(choices=Subscription.Status.choices)
    confirm = serializers.BooleanField()
    reason = serializers.CharField(min_length=8, max_length=500)


class OrganizationLifecycle(PlatformView):
    capabilities = {'POST': 'organizations.manage'}

    @transaction.atomic
    @extend_schema(request=LifecycleInput)
    def post(self, request, tenant_id):
        form = LifecycleInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        if not values['confirm']:
            raise serializers.ValidationError('Confirm the organization access change.')
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id, is_deleted=False)
        subscription = Subscription.objects.select_for_update().filter(tenant=tenant).order_by('-created_at', '-pk').first()
        if not subscription or subscription.pk != values['subscription_id'] or subscription.status != values['expected_status']:
            return Response({'detail': 'The organization subscription changed. Refresh before continuing.'}, status=409)
        before = subscription.status
        if values['action'] == 'suspend':
            if before in {'SUSPENDED', 'CANCELLED', 'CHURNED'}:
                raise serializers.ValidationError('This organization cannot enter an operational hold from its current state.')
            after = 'SUSPENDED'
        else:
            hold = AdminAuditLog.objects.filter(action='PLATFORM_ORGANIZATION_LIFECYCLE_CHANGED', tenant=tenant,
                object_type='Subscription', object_id=str(subscription.pk)).order_by('-created_at', '-pk').first()
            if before != 'SUSPENDED' or not hold or hold.metadata.get('after') != 'SUSPENDED' or hold.metadata.get('before') not in {'ONBOARDING', 'TRIAL', 'ACTIVE', 'PAST_DUE', 'GRACE_PERIOD'}:
                raise serializers.ValidationError('Only an operational hold created here can be resumed. Use billing recovery for other suspensions.')
            # Dates, plan, payment evidence and expired-trial checks remain unchanged.
            after = hold.metadata['before']
        subscription.status = after
        subscription.save(update_fields=['status', 'updated_at'])
        record(request, 'PLATFORM_ORGANIZATION_LIFECYCLE_CHANGED', subscription, tenant, values['reason'], {'before': before, 'after': after})
        return Response({'status': after, 'subscription_id': str(subscription.pk)})
