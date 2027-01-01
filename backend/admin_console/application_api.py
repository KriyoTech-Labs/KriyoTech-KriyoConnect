from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.db import transaction

from tenants.models import Tenant
from .application_registry import configure_application, configure_tenant_application
from .models import ApplicationConfiguration, ApplicationMetadata, Feature, FeatureFlag, Plan
from .platform_views import PlatformView, page_response


class ApplicationMetadataSerializer(serializers.Serializer):
    version = serializers.RegexField(r'^[A-Za-z0-9][A-Za-z0-9._+-]{0,39}$', allow_blank=True)
    release_status = serializers.ChoiceField(choices=['STABLE', 'BETA', 'DEPRECATED'])
    required_permissions = serializers.ListField(child=serializers.RegexField(r'^[a-zA-Z0-9_.:-]{1,100}$'), max_length=100)
    configuration_schema = serializers.JSONField()
    dependencies = serializers.ListField(child=serializers.SlugField(max_length=80), max_length=100)
    reason = serializers.CharField(min_length=8, max_length=500)


def application_data(feature):
    metadata = getattr(feature, 'application_metadata', None)
    return {'key': feature.key, 'name': feature.name, 'description': feature.description,
            'category': feature.solution_name, 'active': feature.is_active,
            'version': metadata.version if metadata else '',
            'release_status': metadata.release_status if metadata else 'STABLE',
            'required_permissions': metadata.required_permissions if metadata else [],
            'configuration_schema': metadata.configuration_schema if metadata else {},
            'dependencies': [row.requires.key for row in feature.application_dependencies.all()]}


class ApplicationDetail(PlatformView):
    capabilities = {'GET': 'applications.read', 'PUT': 'applications.manage'}

    def get(self, request, key):
        feature = get_object_or_404(Feature.objects.select_related('application_metadata')
                                  .prefetch_related('application_dependencies__requires'), key=key)
        return Response(application_data(feature))

    @extend_schema(request=ApplicationMetadataSerializer)
    def put(self, request, key):
        form = ApplicationMetadataSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        configure_application(request, key, dict(form.validated_data))
        return self.get(request, key)


class TenantApplicationSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    configuration = serializers.JSONField(default=dict)
    reason = serializers.CharField(min_length=8, max_length=500)


class RolloutInput(serializers.Serializer):
    enabled = serializers.BooleanField()
    rollout_percentage = serializers.IntegerField(min_value=0, max_value=100)
    target_plans = serializers.ListField(child=serializers.SlugField(), max_length=100)
    target_companies = serializers.ListField(child=serializers.UUIDField(), max_length=100)
    reason = serializers.CharField(min_length=8, max_length=500)


class ApplicationRollout(PlatformView):
    capabilities = {'GET': 'applications.read', 'PUT': 'applications.manage'}

    def get(self, request, key):
        feature = get_object_or_404(Feature, key=key)
        flag = FeatureFlag.objects.filter(feature=feature).first()
        return Response({'configured': bool(flag), 'enabled': flag.enabled if flag else True,
                         'rollout_percentage': flag.rollout_percentage if flag else 100,
                         'target_plans': flag.target_plans if flag else [],
                         'target_companies': [str(pk) for pk in flag.target_companies.values_list('pk', flat=True)] if flag else []})

    @transaction.atomic
    @extend_schema(request=RolloutInput)
    def put(self, request, key):
        form = RolloutInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = dict(form.validated_data)
        reason = values.pop('reason')
        companies = values.pop('target_companies')
        if len(companies) != len(set(companies)) or len(values['target_plans']) != len(set(values['target_plans'])):
            raise serializers.ValidationError('Rollout targets must be unique.')
        if Tenant.objects.filter(pk__in=companies, is_deleted=False).count() != len(companies):
            raise serializers.ValidationError('Unknown organization target.')
        if Plan.objects.filter(slug__in=values['target_plans']).count() != len(values['target_plans']):
            raise serializers.ValidationError('Unknown plan target.')
        feature = get_object_or_404(Feature.objects.select_for_update(), key=key)
        before = self.get(request, key).data
        flag, _ = FeatureFlag.objects.update_or_create(feature=feature, defaults={**values, 'created_by': request.user})
        flag.target_companies.set(companies)
        from .platform_services import record
        after = self.get(request, key).data
        record(request, 'APPLICATION_ROLLOUT_CHANGED', flag, reason=reason, metadata={'feature': key, 'before': before, 'after': after})
        return Response(after)


class TenantApplications(PlatformView):
    capabilities = {'GET': 'applications.read', 'PUT': 'applications.manage'}

    def get(self, request, tenant_id, key=None):
        tenant = get_object_or_404(Tenant, pk=tenant_id, is_deleted=False)
        from .services import entitlements_for
        decisions = entitlements_for(tenant)['features']
        configurations = {row.feature_id: row.configuration for row in ApplicationConfiguration.objects.filter(tenant=tenant)}
        rows = Feature.objects.select_related('application_metadata').prefetch_related('application_dependencies__requires').order_by('sort_order', 'key')
        if key:
            rows = rows.filter(key=key)
        if request.query_params.get('q'):
            from django.db.models import Q
            query = request.query_params['q'][:200]
            rows = rows.filter(Q(name__icontains=query) | Q(key__icontains=query))
        return page_response(request, rows, lambda row: {
            **application_data(row), 'entitlement': decisions.get(row.key, {'enabled': False}),
            'configuration': configurations.get(row.pk, {})})

    @extend_schema(request=TenantApplicationSerializer)
    def put(self, request, tenant_id, key):
        form = TenantApplicationSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        config = configure_tenant_application(request, tenant_id, key, **form.validated_data)
        return Response({'tenant_id': str(config.tenant_id), 'key': key, 'configuration': config.configuration})
