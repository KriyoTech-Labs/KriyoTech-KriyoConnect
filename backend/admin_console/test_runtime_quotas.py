import uuid
from datetime import timedelta
from unittest.mock import Mock, patch
import pytest
import requests
from django.test import override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from accounts.models import Membership, User
from documents.models import Document
from erp.models import ERPConnection
from communications.models import WhatsAppEndpoint
from hr.ai_execution import run_completion
from hr.models import AIAgent, AgentExecution
from .models import KriyoHRSubscription, PlatformUsageReservation, TenantUsage, UsageEvent
from .usage_reservations import reserve_ai_capacity, settle_ai_capacity
from .test_platform_subscriptions import contract

pytestmark = pytest.mark.django_db


def limits(contract, values):
    client, plan, _, tenant, subscription, _ = contract
    version = client.post(f'/api/v1/platform/plans/{plan.pk}/versions', {'limits': values, 'reason': 'Publish measured resource budgets'}, format='json').data['id']
    result = client.post(f'/api/v1/platform/organizations/{tenant.pk}/subscription-version', {'subscription_id': str(subscription.pk),
        'version_id': version, 'reason': 'Bind reviewed runtime resource limits'}, format='json')
    assert result.status_code == 200, result.data


def execution(contract):
    tenant = contract[3]
    user = User.objects.create_user(username='runtime-owner', email='runtime-owner@example.test')
    Membership.objects.create(tenant=tenant, user=user, role='OWNER')
    KriyoHRSubscription.objects.create(tenant=tenant, status='ACTIVE', current_period_end=timezone.now()+timedelta(days=30))
    agent = AIAgent.objects.create(tenant=tenant, agent_name='Budgeted assistant', instructions='Safe synthetic instructions', require_human_approval=False)
    row = AgentExecution.objects.create(tenant=tenant, agent=agent, requested_by=user, task_id=str(uuid.uuid4()), status='running',
        natural_language_input='Synthetic task', validated_input={'model_name': agent.model_name, 'instructions': agent.instructions, 'max_tokens': 128, 'temperature': 0.5})
    return row


def test_storage_and_connection_budgets_apply_at_model_writes(contract):
    limits(contract, {'storage_bytes': 10, 'integration_connections': 1})
    tenant = contract[3]
    Document.objects.create(tenant=tenant, filename='synthetic.txt', file='synthetic-key', media_type='text/plain', checksum_sha256='synthetic', size_bytes=8)
    with pytest.raises(PermissionDenied):
        Document.objects.create(tenant=tenant, filename='excess.txt', file='excess-key', media_type='text/plain', checksum_sha256='synthetic', size_bytes=3)
    assert Document.objects.filter(tenant=tenant).count() == 1
    ERPConnection.objects.create(tenant=tenant, provider='ERPNEXT', name='Budgeted integration')
    with pytest.raises(PermissionDenied):
        WhatsAppEndpoint.objects.create(tenant=tenant, phone_number_id='synthetic-budget-number')
    assert not WhatsAppEndpoint.objects.filter(tenant=tenant).exists()


def test_capacity_holds_budget_then_settles_exact_measured_usage_once(contract):
    limits(contract, {'ai_tokens': 100})
    tenant = contract[3]
    key = uuid.uuid4()
    reservation = reserve_ai_capacity(tenant.pk, key, 80)
    assert reserve_ai_capacity(tenant.pk, key, 80).pk == reservation.pk
    with pytest.raises(PermissionDenied):
        reserve_ai_capacity(tenant.pk, uuid.uuid4(), 30)
    assert settle_ai_capacity(reservation.pk, 20).status == 'SETTLED'
    assert settle_ai_capacity(reservation.pk, 20).status == 'SETTLED'
    counter = TenantUsage.objects.get(tenant=tenant, metric='ai_tokens')
    assert counter.used_count == 20 and counter.reserved_count == 0
    assert UsageEvent.objects.filter(tenant=tenant, metric='ai_tokens').count() == 1


def test_uncertain_usage_is_not_automatically_released_and_requires_evidence(contract):
    client, _, _, tenant, _, _ = contract
    limits(contract, {'ai_tokens': 100})
    reservation = reserve_ai_capacity(tenant.pk, uuid.uuid4(), 90)
    assert settle_ai_capacity(reservation.pk).status == 'UNCERTAIN'
    assert TenantUsage.objects.get(metric='ai_tokens', tenant=tenant).reserved_count == 90
    payload = {'reservation_id': str(reservation.pk), 'actual_quantity': 30, 'evidence_reference': 'reviewed-provider-usage',
        'confirm': False, 'reason': 'Reconcile provider usage statement'}
    assert client.post('/api/v1/platform/usage-reservations', payload, format='json').status_code == 400
    payload['confirm'] = True
    assert client.post('/api/v1/platform/usage-reservations', payload, format='json').status_code == 200
    assert TenantUsage.objects.get(metric='ai_tokens', tenant=tenant).reserved_count == 0


@override_settings(NVIDIA_API_KEY='synthetic-provider-key')
def test_ai_execution_reserves_then_settles_and_cannot_be_executed_twice(contract):
    limits(contract, {'ai_tokens': 10000, 'automation_executions': 1})
    row = execution(contract)
    response = Mock()
    response.json.return_value = {'choices': [{'message': {'content': 'Synthetic response'}}], 'usage': {'prompt_tokens': 12, 'completion_tokens': 8}}
    with patch('hr.ai_execution.requests.post', return_value=response) as provider:
        run_completion(row)
        run_completion(row)
        assert provider.call_count == 1
    row.refresh_from_db()
    assert row.status == 'completed' and row.total_tokens == 20
    assert TenantUsage.objects.get(tenant=row.tenant, metric='ai_tokens').used_count == 20
    assert TenantUsage.objects.get(tenant=row.tenant, metric='automation_executions').used_count == 1
    assert PlatformUsageReservation.objects.get(tenant=row.tenant).status == 'SETTLED'
    second = AgentExecution.objects.create(tenant=row.tenant, agent=row.agent, requested_by=row.requested_by, status='running', task_id=str(uuid.uuid4()),
        natural_language_input='Second task', validated_input={'model_name': row.agent.model_name, 'instructions': 'Synthetic', 'max_tokens': 128, 'temperature': 0.5})
    with patch('hr.ai_execution.requests.post') as provider:
        run_completion(second)
        provider.assert_not_called()
    second.refresh_from_db()
    assert second.status == 'failed'


@override_settings(NVIDIA_API_KEY='synthetic-provider-key')
def test_provider_timeout_keeps_reserved_capacity_for_reconciliation(contract):
    limits(contract, {'ai_tokens': 10000})
    row = execution(contract)
    with patch('hr.ai_execution.requests.post', side_effect=requests.Timeout):
        run_completion(row)
    row.refresh_from_db()
    assert row.status == 'failed'
    assert PlatformUsageReservation.objects.get(tenant=row.tenant).status == 'UNCERTAIN'
    assert TenantUsage.objects.get(tenant=row.tenant, metric='ai_tokens').reserved_count > 0
