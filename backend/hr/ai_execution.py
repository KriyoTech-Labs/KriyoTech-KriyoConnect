import uuid

import requests
from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from .hr_permissions import KriyoHREntitlement
from .models import AIAgent, AgentExecution


class ExecutionInput(serializers.Serializer):
    agent_id = serializers.UUIDField()
    prompt = serializers.CharField(max_length=8000)


def execution_payload(row):
    return {
        'id': row.pk, 'agent_id': row.agent_id, 'agent_name': row.agent.agent_name,
        'prompt': row.natural_language_input, 'status': row.status,
        'output': row.ai_output.get('text', ''), 'error': row.error_message,
        'requested_by': row.requested_by_id, 'approved_by': row.approved_by_id,
        'started_at': row.started_at, 'human_approved': row.human_approved,
    }


def run_completion(row):
    import math
    from accounts.models import Membership
    from tenants.models import Tenant
    from rest_framework.exceptions import PermissionDenied, ValidationError
    from admin_console.integration_registry import reserve_integration_call, IntegrationPolicyDenied
    from admin_console.platform_subscriptions import meter_operation
    from admin_console.usage_reservations import reserve_ai_capacity, settle_ai_capacity
    from admin_console.platform_settings import setting_value
    from admin_console.kriyohr_products import subscription_access, workspace_hr_subscription
    incoming, working = row, row
    reservation, request_sent, capacity_processed = None, False, False
    try:
        with transaction.atomic():
            tenant = Tenant.objects.select_for_update().get(pk=row.tenant_id)
            working = AgentExecution.objects.select_for_update(of=('self',)).select_related('agent', 'requested_by').get(pk=row.pk)
            if working.status != 'running' or working.validated_input.get('_platform_claimed'):
                incoming.refresh_from_db()
                return incoming
            if tenant.is_deleted or setting_value('maintenance_mode'):
                raise PermissionDenied('The organization cannot start AI work at this time.')
            if (not working.requested_by or not working.requested_by.is_active or not working.agent.is_active
                    or not provider_ready(working.agent)
                    or not Membership.objects.filter(tenant=tenant, user=working.requested_by, is_active=True,
                        branch_scope_enabled=False, role__in=['OWNER', 'HR']).exists()
                    or not subscription_access(workspace_hr_subscription(tenant))):
                raise PermissionDenied('The original requester or AI product access is no longer eligible.')
            config = dict(working.validated_input)
            instructions = config['instructions']
            prompt = working.natural_language_input
            maximum = min(int(config['max_tokens']), 8192)
            temperature = float(config['temperature'])
            if not math.isfinite(temperature):
                raise ValidationError('The configured AI temperature is invalid.')
            if maximum < 1 or not isinstance(instructions, str) or len(instructions.encode('utf-8')) > 100000 or len(prompt.encode('utf-8')) > 64000:
                raise ValidationError('The configured AI request capacity is unsupported.')
            reserve_integration_call('ai.nvidia', tenant)
            meter_operation(tenant.pk, 'automation_executions', working.pk, 1)
            # Conservative byte-based input allowance plus bounded output and
            # protocol overhead. Provider-reported usage remains authoritative.
            capacity = len(instructions.encode('utf-8'))+len(prompt.encode('utf-8'))+maximum+1024
            reservation = reserve_ai_capacity(tenant.pk, working.pk, capacity)
            config['_platform_claimed'] = True
            config['usage_reported'] = False
            if reservation:
                config['_platform_reservation_id'] = str(reservation.pk)
            working.validated_input = config
            working.save(update_fields=['validated_input'])
        request_sent = True
        response = requests.post(
            'https://integrate.api.nvidia.com/v1/chat/completions',
            headers={'Authorization': f'Bearer {settings.NVIDIA_API_KEY}'},
            json={
                'model': config['model_name'],
                'messages': [
                    {'role': 'system', 'content': instructions},
                    {'role': 'user', 'content': prompt},
                ],
                'max_tokens': maximum,
                'temperature': max(0, min(temperature, 2)),
            },
            timeout=60,
            allow_redirects=False,
        )
        response.raise_for_status()
        result = response.json()
        text = result['choices'][0]['message']['content']
        if not isinstance(text, str) or not text.strip():
            raise ValueError('Empty response')
        usage = result.get('usage') or {}
        reported = (isinstance(usage, dict) and type(usage.get('prompt_tokens')) is int
            and type(usage.get('completion_tokens')) is int and usage['prompt_tokens'] >= 0
            and usage['completion_tokens'] >= 0 and usage['prompt_tokens']+usage['completion_tokens'] <= 2**31-1)
        working.input_tokens = usage['prompt_tokens'] if reported else 0
        working.output_tokens = usage['completion_tokens'] if reported else 0
        working.total_tokens = working.input_tokens+working.output_tokens
        working.validated_input['usage_reported'] = reported
        if reservation:
            settle_ai_capacity(reservation.pk, working.total_tokens if reported else None)
            capacity_processed = True
        working.ai_output = {'text': text}
        working.status = 'completed'
    except (IntegrationPolicyDenied, PermissionDenied, ValidationError) as error:
        working.status, working.ai_output = 'failed', {}
        working.error_message = str(getattr(error, 'detail', error))
        working.error_type = 'platform_policy'
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        working.status, working.ai_output = 'failed', {}
        working.error_message = 'The model provider could not complete this request.'
        working.error_type = 'provider_error'
    if reservation and not capacity_processed:
        settle_ai_capacity(reservation.pk, None if request_sent else 0)
    working.completed_at = timezone.now()
    working.save()
    incoming.refresh_from_db()
    return incoming


def provider_ready(agent):
    return agent.model_provider == AIAgent.ModelProviderChoices.NVIDIA and bool(settings.NVIDIA_API_KEY.strip())


class HRAIExecutions(APIView):
    permission_classes = [KriyoHREntitlement]

    def get(self, request):
        rows = AgentExecution.objects.filter(tenant=request.tenant).select_related('agent', 'requested_by', 'approved_by')[:100]
        return Response([execution_payload(row) for row in rows])

    def post(self, request):
        data = ExecutionInput(data=request.data)
        data.is_valid(raise_exception=True)
        agent = get_object_or_404(AIAgent, tenant=request.tenant, pk=data.validated_data['agent_id'], is_active=True)
        if not provider_ready(agent):
            return Response({'detail': 'Configure an NVIDIA agent and NVIDIA_API_KEY to run requests.'}, status=400)
        row = AgentExecution.objects.create(
            tenant=request.tenant, agent=agent, requested_by=request.user,
            task_id=str(uuid.uuid4()), natural_language_input=data.validated_data['prompt'],
            validated_input={'model_name': agent.model_name, 'instructions': agent.instructions,
                             'max_tokens': agent.max_tokens, 'temperature': agent.temperature},
            status='pending' if agent.require_human_approval else 'running',
        )
        if row.status == 'running':
            run_completion(row)
        return Response(execution_payload(row), status=201)


class HRAIExecutionDecision(APIView):
    permission_classes = [KriyoHREntitlement]

    def post(self, request, execution_id):
        decision = request.data.get('decision')
        if decision not in ('approve', 'reject'):
            return Response({'detail': 'Choose approve or reject.'}, status=400)
        with transaction.atomic():
            row = get_object_or_404(AgentExecution.objects.select_for_update().select_related('agent'),
                                    tenant=request.tenant, pk=execution_id)
            if row.status != 'pending':
                return Response({'detail': 'This request is no longer pending.'}, status=409)
            if row.requested_by_id == request.user.pk:
                return Response({'detail': 'Another HR administrator must review this request.'}, status=403)
            if decision == 'approve' and (not row.agent.is_active or not provider_ready(row.agent)):
                return Response({'detail': 'The agent or provider is unavailable.'}, status=400)
            row.approved_by = request.user
            row.approval_timestamp = timezone.now()
            row.human_approved = decision == 'approve'
            row.status = 'running' if decision == 'approve' else 'cancelled'
            if decision == 'reject':
                row.completed_at = timezone.now()
            row.save()
        if decision == 'approve':
            run_completion(row)
        return Response(execution_payload(row))
