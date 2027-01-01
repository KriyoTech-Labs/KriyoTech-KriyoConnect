from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from .platform_services import record
from .platform_views import PlatformView, page_response


class Integrations(PlatformView):
    capabilities = {'GET': 'integrations.read'}

    def get(self, request):
        from erp.models import ERPConnection
        rows = ERPConnection.objects.filter(tenant__is_deleted=False).select_related('tenant').order_by('tenant__name', 'name', 'pk')
        from .platform_views import filter_organization
        rows = filter_organization(request, rows)
        if request.query_params.get('q'):
            from django.db.models import Q
            q = request.query_params['q'][:120]
            rows = rows.filter(Q(name__icontains=q) | Q(provider__icontains=q) | Q(tenant__name__icontains=q))
        return page_response(request, rows, lambda row: {'id': str(row.pk), 'organization': row.tenant.name,
            'tenant_id': str(row.tenant_id), 'updated_at': row.updated_at,
            'provider': row.provider, 'name': row.name, 'enabled': row.enabled, 'tested_at': row.tested_at,
            'credentials_configured': bool(row.encrypted_credentials), 'has_error': bool(row.last_error)})


class ToggleJob(serializers.Serializer):
    task_id = serializers.IntegerField(min_value=1)
    enabled = serializers.BooleanField()
    reason = serializers.CharField(min_length=8, max_length=500)


class Automation(PlatformView):
    capabilities = {'GET': 'automation.read', 'PATCH': 'automation.manage'}

    def get(self, request):
        from django_celery_beat.models import PeriodicTask
        rows = PeriodicTask.objects.order_by('name', 'pk')
        if request.query_params.get('q'):
            rows = rows.filter(name__icontains=request.query_params['q'][:120])
        return page_response(request, rows, lambda row: {'id': row.pk, 'name': row.name, 'task': row.task,
            'enabled': row.enabled, 'last_run_at': row.last_run_at, 'run_count': row.total_run_count})

    @extend_schema(request=ToggleJob)
    @transaction.atomic
    def patch(self, request):
        from celery import current_app
        from django_celery_beat.models import PeriodicTask
        form = ToggleJob(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        task = get_object_or_404(PeriodicTask.objects.select_for_update(), pk=data['task_id'])
        if data['enabled'] and task.task not in current_app.tasks:
            raise serializers.ValidationError('Only a task already registered by the application may be enabled.')
        before = task.enabled
        task.enabled = data['enabled']
        task.save(update_fields=['enabled'])
        record(request, 'SCHEDULED_TASK_TOGGLED', task, reason=data['reason'], metadata={'before': before, 'enabled': task.enabled})
        return Response({'id': task.pk, 'enabled': task.enabled})


class AIAgents(PlatformView):
    capabilities = {'GET': 'automation.read', 'PATCH': 'automation.manage'}

    def get(self, request):
        from hr.models import AIAgent
        rows = AIAgent.objects.filter(tenant__is_deleted=False).select_related('tenant').order_by('agent_name', 'pk')
        if request.query_params.get('q'):
            rows = rows.filter(agent_name__icontains=request.query_params['q'][:120])
        return page_response(request, rows, lambda row: {'id': str(row.pk), 'organization': row.tenant.name,
            'name': row.agent_name, 'provider': row.model_provider, 'model': row.model_name,
            'active': row.is_active, 'human_approval': row.require_human_approval, 'status': row.execution_status})

    @transaction.atomic
    def patch(self, request):
        from hr.models import AIAgent
        class Policy(serializers.Serializer):
            agent_id = serializers.UUIDField()
            active = serializers.BooleanField()
            human_approval = serializers.BooleanField()
            reason = serializers.CharField(min_length=8, max_length=500)
        form = Policy(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        agent = get_object_or_404(AIAgent.objects.select_for_update(), pk=data['agent_id'], tenant__is_deleted=False)
        agent.is_active, agent.require_human_approval = data['active'], data['human_approval']
        agent.auto_approve = not agent.require_human_approval
        agent.save(update_fields=['is_active', 'require_human_approval', 'auto_approve', 'updated_at'])
        record(request, 'AI_AGENT_POLICY_CHANGED', agent, agent.tenant, data['reason'],
               {'active': agent.is_active, 'human_approval': agent.require_human_approval})
        return Response({'id': str(agent.pk), 'active': agent.is_active, 'human_approval': agent.require_human_approval})


class AIExecutions(PlatformView):
    capabilities = {'GET': 'automation.read'}

    def get(self, request):
        from hr.models import AgentExecution
        rows = AgentExecution.objects.filter(tenant__is_deleted=False).select_related('agent').order_by('-started_at', '-pk')
        return page_response(request, rows, lambda row: {'id': str(row.pk), 'tenant_id': str(row.tenant_id),
            'agent': row.agent.agent_name, 'status': row.status, 'started_at': row.started_at,
            'input_tokens': row.input_tokens if row.validated_input.get('usage_reported', bool(row.total_tokens)) else None,
            'output_tokens': row.output_tokens if row.validated_input.get('usage_reported', bool(row.total_tokens)) else None,
            'total_tokens': row.total_tokens if row.validated_input.get('usage_reported', bool(row.total_tokens)) else None,
            'usage_reported': row.validated_input.get('usage_reported', bool(row.total_tokens))})
