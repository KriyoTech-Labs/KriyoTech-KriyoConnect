"""Provider policy and safe observations over existing connector records."""
import json
import os
import hashlib
from datetime import timedelta
from celery import shared_task
from django.conf import settings
from django.core.validators import MaxLengthValidator
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from erp.catalog import CATALOG
from erp.models import ERPConnection, ERPRecord, ERPSyncRun
from tenants.models import Tenant
from .models import PlatformIntegrationCounter, PlatformIntegrationPolicy, WebhookDelivery
from .organization_governance import recent_mfa
from .platform_services import record
from .platform_views import PlatformView, filter_organization, page_response

CONTROLLED = [*('erp.'+key for key in CATALOG), 'ai.nvidia']


class IntegrationPolicyDenied(Exception):
    pass


def effective_policy(provider, tenant):
    rows = list(PlatformIntegrationPolicy.objects.filter(provider=provider).filter(Q(tenant__isnull=True) | Q(tenant=tenant)))
    limits = [row.requests_per_minute for row in rows if row.requests_per_minute]
    return {'available': all(row.available for row in rows), 'requests_per_minute': min(limits) if limits else 0}


@transaction.atomic
def reserve_integration_call(provider, tenant):
    policy = effective_policy(provider, tenant)
    if not policy['available']:
        raise IntegrationPolicyDenied('This integration is disabled by platform policy.')
    limit = policy['requests_per_minute']
    if not limit:
        return
    minute = timezone.now().replace(second=0, microsecond=0)
    counter, _ = PlatformIntegrationCounter.objects.get_or_create(provider=provider, tenant=tenant, window=minute)
    counter = PlatformIntegrationCounter.objects.select_for_update().get(pk=counter.pk)
    if counter.used >= limit:
        raise IntegrationPolicyDenied('The organization integration request rate limit was reached. Retry in the next minute.')
    counter.used += 1
    counter.save(update_fields=['used'])


class IntegrationProviders(PlatformView):
    capabilities = {'GET': 'integrations.read', 'PUT': 'integrations.manage'}

    def get(self, request):
        tenant_id = serializers.UUIDField().run_validation(request.query_params['tenant_id']) if request.query_params.get('tenant_id') else None
        tenant = get_object_or_404(Tenant, pk=tenant_id) if tenant_id else None
        policies = {row.provider: row for row in PlatformIntegrationPolicy.objects.filter(tenant=tenant)}
        rows = []
        for provider, name in [*[(f'erp.{key}', values['name']) for key, values in CATALOG.items()], ('ai.nvidia', 'NVIDIA AI')]:
            policy = policies.get(provider)
            effective = effective_policy(provider, tenant) if tenant else {'available': policy.available if policy else True, 'requests_per_minute': policy.requests_per_minute if policy else 0}
            connections = ERPConnection.objects.filter(provider=provider[4:], tenant__is_deleted=False) if provider.startswith('erp.') else None
            if connections is not None and tenant:
                connections = connections.filter(tenant=tenant)
            rows.append({'provider': provider, 'name': name, 'runtime_controls': True, 'revision': policy.revision if policy else 0,
                'available': policy.available if policy else True, 'requests_per_minute': policy.requests_per_minute if policy else 0,
                'effective': effective, 'connection_count': connections.count() if connections is not None else None,
                'configuration_present': bool(settings.NVIDIA_API_KEY) if provider == 'ai.nvidia' else bool(settings.ERP_CREDENTIALS_KEY or settings.WEBHOOK_FERNET_KEY),
                'secret_fields': list(CATALOG[provider[4:]]['secret_fields']) if provider.startswith('erp.') else [],
                'limited_calls_24h': PlatformIntegrationCounter.objects.filter(provider=provider, window__gte=timezone.now()-timedelta(days=1), **({'tenant': tenant} if tenant else {})).aggregate(total=Sum('used'))['total'],
                'usage_scope': 'Only calls with configured rate limits are counted here.'})
        return Response({'results': rows, 'scope': str(tenant.pk) if tenant else 'GLOBAL',
            'other_sources': [{'provider': 'razorpay', 'name': 'Razorpay', 'configuration_present': bool(settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET), 'runtime_controls': False},
                             {'provider': 'whatsapp', 'name': 'WhatsApp Cloud API', 'configuration_present': bool(os.getenv('WHATSAPP_ACCESS_TOKEN')), 'runtime_controls': False},
                             {'provider': 'smtp', 'name': 'SMTP transport', 'configuration_present': bool(settings.EMAIL_HOST), 'runtime_controls': False}]})

    @transaction.atomic
    def put(self, request):
        class Input(serializers.Serializer):
            provider = serializers.ChoiceField(choices=CONTROLLED)
            tenant_id = serializers.UUIDField(allow_null=True)
            available = serializers.BooleanField()
            requests_per_minute = serializers.IntegerField(min_value=0, max_value=100000)
            revision = serializers.IntegerField(min_value=0)
            confirm = serializers.BooleanField()
            reason = serializers.CharField(min_length=8, max_length=500)
        form = Input(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        recent_mfa(request)
        if not values['confirm']:
            raise ValidationError('Confirm the integration availability and request policy.')
        tenant = get_object_or_404(Tenant, pk=values['tenant_id'], is_deleted=False) if values['tenant_id'] else None
        policy, _ = PlatformIntegrationPolicy.objects.get_or_create(provider=values['provider'], tenant=tenant)
        policy = PlatformIntegrationPolicy.objects.select_for_update().get(pk=policy.pk)
        if policy.revision != values['revision']:
            return Response({'detail': 'Integration policy changed. Refresh before saving.'}, status=409)
        before = {'available': policy.available, 'requests_per_minute': policy.requests_per_minute}
        policy.available, policy.requests_per_minute = values['available'], values['requests_per_minute']
        policy.revision += 1
        policy.save()
        record(request, 'INTEGRATION_POLICY_CHANGED', policy, tenant, values['reason'], {'provider': policy.provider, 'before': before, 'available': policy.available, 'requests_per_minute': policy.requests_per_minute})
        return Response({'revision': policy.revision})


class IntegrationCredentialRotation(PlatformView):
    capabilities = {'POST': 'integrations.manage'}

    @transaction.atomic
    def post(self, request, tenant_id, connection_id):
        class Input(serializers.Serializer):
            expected_updated_at = serializers.DateTimeField()
            credentials = serializers.DictField(child=serializers.CharField(max_length=10000, trim_whitespace=False), validators=[MaxLengthValidator(20)])
            reason = serializers.CharField(min_length=8, max_length=500)
            confirm = serializers.BooleanField()
        form = Input(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        recent_mfa(request)
        if not values['confirm']:
            raise ValidationError('Confirm encrypted credential replacement.')
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id, is_deleted=False)
        connection = get_object_or_404(ERPConnection.objects.select_for_update(), tenant=tenant, pk=connection_id)
        if connection.updated_at != values['expected_updated_at']:
            return Response({'detail': 'Connection changed. Reload its current state before rotating credentials.'}, status=409)
        if connection.provider not in CATALOG:
            raise ValidationError('This connector has no supported credential schema.')
        required = set(CATALOG[connection.provider]['secret_fields'])
        if not required or set(values['credentials']) != required or any(not value for value in values['credentials'].values()) or len(json.dumps(values['credentials'])) > 20000:
            raise ValidationError('Provide exactly the required new credential fields for this connector.')
        from erp.security import encrypt, ERPError
        try:
            encrypted = encrypt(values['credentials'])
        except ERPError:
            return Response({'detail': 'Encrypted credential storage is not configured correctly.'}, status=503)
        connection.encrypted_credentials, connection.enabled, connection.tested_at, connection.last_error = encrypted, False, None, ''
        connection.save(update_fields=['encrypted_credentials', 'enabled', 'tested_at', 'last_error', 'updated_at'])
        record(request, 'INTEGRATION_CREDENTIALS_ROTATED', connection, tenant, values['reason'], {'provider': connection.provider, 'retest_required': True})
        return Response({'id': str(connection.pk), 'updated_at': connection.updated_at, 'enabled': False, 'retest_required': True})


class IntegrationSyncRuns(PlatformView):
    capabilities = {'GET': 'integrations.read'}

    def get(self, request):
        rows = ERPSyncRun.objects.filter(connection__tenant__is_deleted=False).select_related('connection__tenant').order_by('-created_at', '-pk')
        rows = filter_organization(request, rows, 'connection__tenant_id')
        return page_response(request, rows, lambda row: {'id': str(row.pk), 'connection_id': str(row.connection_id), 'organization': row.connection.tenant.name,
            'tenant_id': str(row.connection.tenant_id),
            'provider': row.connection.provider, 'resource': row.resource, 'direction': row.direction, 'status': row.status,
            'records': row.record_count, 'has_error': bool(row.error), 'created_at': row.created_at, 'finished_at': row.finished_at})


class IntegrationRetry(PlatformView):
    capabilities = {'POST': 'integrations.manage'}

    @transaction.atomic
    def post(self, request, tenant_id, run_id):
        class Input(serializers.Serializer):
            request_key = serializers.UUIDField()
            reason = serializers.CharField(min_length=8, max_length=500)
            confirm = serializers.BooleanField()
        form = Input(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        recent_mfa(request)
        if not values['confirm']:
            raise ValidationError('Confirm a fresh inbound import attempt.')
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id, is_deleted=False)
        from operations.models import BulkJob
        key = hashlib.sha256(f'integration-retry:{request.admin_staff.pk}:{values["request_key"]}'.encode()).hexdigest()
        previous = BulkJob.objects.filter(preview_token=key, operation='PLATFORM_INTEGRATION_RETRY').first()
        if previous:
            if previous.tenant_id != tenant.pk or previous.target_ids != [str(run_id)] or previous.preview.get('reason') != values['reason']:
                return Response({'detail': 'This request key belongs to another integration retry.'}, status=409)
            return Response(previous.result)
        original = get_object_or_404(ERPSyncRun.objects.select_related('connection'), pk=run_id, connection__tenant=tenant)
        connection = ERPConnection.objects.select_for_update().get(pk=original.connection_id)
        if original.status != 'FAILED' or original.direction != 'INBOUND':
            raise ValidationError('Only failed inbound reads can be retried. Ambiguous outbound writes require reconciliation.')
        from erp.access import validate_background_access
        from erp.security import ERPError
        try:
            validate_background_access(connection, actor=original.requested_by)
        except ERPError:
            raise ValidationError('The original integration owner, entitlement or connection is no longer eligible.') from None
        if not effective_policy('erp.'+connection.provider, tenant)['available']:
            raise ValidationError('This provider is disabled by platform policy.')
        existing = ERPSyncRun.objects.filter(connection=connection, resource=original.resource, page=original.page, status__in=['QUEUED', 'RUNNING']).first()
        run = existing or ERPSyncRun.objects.create(connection=connection, resource=original.resource, page=original.page,
            direction='INBOUND', requested_by=original.requested_by)
        result = {'run_id': str(run.pk), 'reused': bool(existing)}
        BulkJob.objects.create(tenant=tenant, created_by=request.user, operation='PLATFORM_INTEGRATION_RETRY', status='COMPLETED',
            target_ids=[str(original.pk)], preview={'reason': values['reason']}, preview_token=key, expires_at=timezone.now()+timedelta(days=7), result=result)
        if not existing:
            def dispatch():
                from kombu.exceptions import KombuError
                from redis.exceptions import RedisError
                from erp.tasks import pull_records
                try:
                    pull_records.apply_async(args=[str(run.pk)], ignore_result=True, retry=False)
                except (KombuError, RedisError, OSError):
                    ERPSyncRun.objects.filter(pk=run.pk, status='QUEUED').update(status='FAILED', error='The import could not be queued. Review worker availability before requesting a fresh retry.', finished_at=timezone.now())
            transaction.on_commit(dispatch)
        record(request, 'INTEGRATION_INBOUND_RETRY_REQUESTED', run, tenant, values['reason'], {'original_run_id': str(original.pk), 'reused': bool(existing)})
        return Response(result, status=202)


class IntegrationUncertainWrites(PlatformView):
    capabilities = {'GET': 'integrations.read'}

    def get(self, request):
        rows = ERPRecord.objects.filter(connection__tenant__is_deleted=False, direction='OUTBOUND', status='UNKNOWN').select_related('connection__tenant').order_by('-updated_at', '-pk')
        rows = filter_organization(request, rows, 'connection__tenant_id')
        return page_response(request, rows, lambda row: {'id': str(row.pk), 'organization': row.connection.tenant.name,
            'resource': row.resource, 'status': row.status, 'updated_at': row.updated_at, 'automatic_retry_allowed': False})


class IntegrationWebhookDeliveries(PlatformView):
    capabilities = {'GET': 'integrations.read'}

    def get(self, request):
        rows = WebhookDelivery.objects.select_related('webhook').order_by('-requested_at', '-pk')
        return page_response(request, rows, lambda row: {'id': str(row.pk), 'webhook': row.webhook.name, 'event_type': row.event_type,
            'status': row.status, 'attempts': row.attempt, 'http_status': row.response_status, 'requested_at': row.requested_at,
            'completed_at': row.completed_at, 'next_retry_at': row.next_retry_at})


@shared_task
def expire_integration_counters():
    cutoff = timezone.now()-timedelta(days=90)
    ids = list(PlatformIntegrationCounter.objects.filter(window__lt=cutoff).order_by('pk').values_list('pk', flat=True)[:10000])
    deleted, _ = PlatformIntegrationCounter.objects.filter(pk__in=ids).delete()
    return deleted
