from drf_spectacular.utils import extend_schema
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response

from .models import Plan, PlanVersion, TenantUsage
from .platform_views import PlatformView, page_response
from .platform_subscriptions import bind_plan_version, consume_usage, publish_plan
from .platform_services import record


class PublishVersionSerializer(serializers.Serializer):
    limits = serializers.DictField(child=serializers.IntegerField(min_value=0, max_value=2**63-1), default=dict)
    reason = serializers.CharField(min_length=8, max_length=500)


class PlanVersions(PlatformView):
    capabilities = {'GET': 'billing.read', 'POST': 'billing.manage'}

    def get(self, request, plan_id):
        get_object_or_404(Plan, pk=plan_id)
        return page_response(request, PlanVersion.objects.filter(plan_id=plan_id).order_by('-number'), lambda row: {
            'id': row.pk, 'number': row.number, 'definition': row.definition, 'published_at': row.published_at})

    @extend_schema(request=PublishVersionSerializer)
    def post(self, request, plan_id):
        form = PublishVersionSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        version = publish_plan(request, plan_id, **form.validated_data)
        return Response({'id': version.pk, 'number': version.number, 'definition': version.definition}, status=201)


class BindVersionSerializer(serializers.Serializer):
    subscription_id = serializers.UUIDField()
    version_id = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(min_length=8, max_length=500)


class BindVersion(PlatformView):
    capabilities = {'POST': 'billing.manage'}

    @extend_schema(request=BindVersionSerializer)
    def post(self, request, tenant_id):
        form = BindVersionSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        subscription = bind_plan_version(request, tenant_id, **form.validated_data)
        return Response({'subscription_id': str(subscription.pk), 'plan_version_id': subscription.plan_version_id})


class UsageReservationSerializer(serializers.Serializer):
    tenant_id = serializers.UUIDField()
    metric = serializers.ChoiceField(choices=['api_requests', 'ai_tokens', 'documents', 'automation_executions'])
    quantity = serializers.IntegerField(min_value=1, max_value=2**63-1)
    event_key = serializers.UUIDField()
    reason = serializers.CharField(min_length=8, max_length=500)


class Usage(PlatformView):
    capabilities = {'GET': 'usage.read', 'POST': 'usage.manage'}

    def get(self, request):
        rows = TenantUsage.objects.filter(tenant__is_deleted=False).select_related('tenant').order_by('-period_start', 'tenant__name', 'metric', 'pk')
        from .platform_views import filter_organization
        rows = filter_organization(request, rows)
        if request.query_params.get('q'):
            from django.db.models import Q
            query = request.query_params['q'][:200]
            rows = rows.filter(Q(tenant__name__icontains=query) | Q(metric__icontains=query))
        return page_response(request, rows, lambda row: {
            'id': row.pk, 'organization': row.tenant.name, 'tenant_id': str(row.tenant_id), 'metric': row.metric,
            'used': row.used_count, 'reserved': row.reserved_count, 'limit': row.limit_value, 'period_start': row.period_start, 'period_end': row.period_end})

    @extend_schema(request=UsageReservationSerializer)
    def post(self, request):
        form = UsageReservationSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        data = dict(form.validated_data)
        reason = data.pop('reason')
        from django.db import transaction
        with transaction.atomic():
            event, created = consume_usage(**data)
            if created:
                record(request, 'USAGE_RESERVED', event, event.tenant, reason,
                       {'metric': event.metric, 'quantity': event.quantity})
        return Response({'id': event.pk, 'created': created, 'quantity': event.quantity}, status=201 if created else 200)
