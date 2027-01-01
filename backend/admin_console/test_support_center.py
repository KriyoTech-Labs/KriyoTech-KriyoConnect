from datetime import timedelta
import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from accounts.models import User, Membership
from tenants.models import Tenant
from .models import AdminStaff, AdminAuditLog, PlatformSupportTicket
from .support_center import escalate_support_tickets
from .test_helpers import authenticate_staff

pytestmark = pytest.mark.django_db


def test_platform_knowledge_only_publishes_reviewed_articles_and_analytics(support):
    tenant, customer, agent = support
    new_ticket(tenant, customer)
    payload = {'title': 'Workspace help', 'category': 'SETUP', 'body': 'Safe operator instructions',
               'published': False, 'reason': 'Review customer-facing support instructions'}
    response = agent.post('/api/v1/platform/support-articles', payload, format='json')
    assert response.status_code == 201
    article_id = response.data['id']
    path = '/api/v1/support/articles'
    assert customer.get(path, HTTP_X_WORKSPACE=tenant.workspace_key).data['count'] == 0
    payload['published'] = True
    assert agent.put(f'/api/v1/platform/support-articles/{article_id}', payload, format='json').status_code == 200
    assert customer.get(path, HTTP_X_WORKSPACE=tenant.workspace_key).data['count'] == 1
    assert customer.get(path).status_code == 404
    result = agent.get('/api/v1/platform/support-analytics')
    assert result.status_code == 200
    assert result.data['total'] == 1
    assert result.data['mean_resolution_minutes'] is None


@pytest.fixture
def support():
    tenant = Tenant.objects.create(name='Support customer', workspace_key='support-customer')
    owner = User.objects.create_user(username='support-owner', email='support-owner@example.test')
    Membership.objects.create(user=owner, tenant=tenant, role='OWNER')
    customer = APIClient()
    customer.force_authenticate(owner)
    user = User.objects.create_user(username='support-agent', email='support-agent@example.test')
    staff = AdminStaff.objects.create(user=user, role='SUPPORT')
    agent = APIClient()
    authenticate_staff(agent, staff)
    return tenant, customer, agent


def new_ticket(tenant, customer):
    response = customer.post('/api/v1/support/tickets', {'subject': 'Help with setup', 'body': 'Cannot configure a module password=private-value', 'priority': 'HIGH'}, format='json', HTTP_X_WORKSPACE=tenant.workspace_key)
    assert response.status_code == 201
    return response.data['id']


def test_customer_ticket_isolation_and_private_notes(support):
    tenant, customer, agent = support
    ticket_id = new_ticket(tenant, customer)
    assert agent.patch(f'/api/v1/platform/tickets/{ticket_id}', {'body': 'Private staff escalation', 'internal': True, 'reason': 'Record internal support escalation'}, format='json').status_code == 200
    public = customer.get(f'/api/v1/support/tickets/{ticket_id}', HTTP_X_WORKSPACE=tenant.workspace_key)
    assert 'Private staff escalation' not in str(public.data)
    assert 'private-value' not in str(public.data)
    assert '[REDACTED]' in str(public.data)
    other = Tenant.objects.create(name='Other support tenant', workspace_key='other-support-tenant')
    Membership.objects.create(user=customer.handler._force_user, tenant=other, role='OWNER')
    assert customer.get(f'/api/v1/support/tickets/{ticket_id}', HTTP_X_WORKSPACE=other.workspace_key).status_code == 404
    assert customer.get('/api/v1/support/tickets', HTTP_X_WORKSPACE=other.workspace_key).data['count'] == 0


def test_sla_policy_snapshot_and_idempotent_escalation(support):
    tenant, customer, agent = support
    assert agent.put('/api/v1/platform/support-slas', {'priority': 'HIGH', 'response_minutes': 10, 'resolution_minutes': 20, 'reason': 'Configure contracted support SLA'}, format='json').status_code == 200
    ticket_id = new_ticket(tenant, customer)
    ticket = PlatformSupportTicket.objects.get(pk=ticket_id)
    assert ticket.first_response_due_at > timezone.now()
    PlatformSupportTicket.objects.filter(pk=ticket_id).update(first_response_due_at=timezone.now()-timedelta(seconds=1))
    assert escalate_support_tickets() == 1
    assert escalate_support_tickets() == 0
    assert AdminAuditLog.objects.filter(action='SUPPORT_SLA_BREACHED').count() == 1


def test_resolution_rating_and_customer_cannot_change_staff_fields(support):
    tenant, customer, agent = support
    ticket_id = new_ticket(tenant, customer)
    assert customer.patch(f'/api/v1/support/tickets/{ticket_id}', {'status': 'CLOSED'}, format='json', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 400
    assert agent.patch(f'/api/v1/platform/tickets/{ticket_id}', {'status': 'RESOLVED', 'body': 'Configuration guidance provided', 'reason': 'Resolve customer setup request'}, format='json').status_code == 200
    response = customer.patch(f'/api/v1/support/tickets/{ticket_id}', {'satisfaction': 5}, format='json', HTTP_X_WORKSPACE=tenant.workspace_key)
    assert response.status_code == 200
    assert response.data['satisfaction'] == 5
    assert agent.patch(f'/api/v1/platform/tickets/{ticket_id}', {'status': 'OPEN', 'reason': 'Invalid lifecycle transition'}, format='json').status_code == 400


def test_ticket_route_methods_fail_cleanly(support):
    tenant, customer, _ = support
    ticket_id = new_ticket(tenant, customer)
    assert customer.post(f'/api/v1/support/tickets/{ticket_id}', {}, format='json', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 405
    assert customer.patch('/api/v1/support/tickets', {}, format='json', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 405


def test_conversation_cursor_survives_new_replies_and_cannot_cross_scope(support):
    from .models import PlatformSupportMessage
    tenant, customer, agent = support
    ticket_id = new_ticket(tenant, customer)
    author = customer.handler._force_user
    PlatformSupportMessage.objects.bulk_create([
        PlatformSupportMessage(ticket_id=ticket_id, author=author, body=f'Public reply {number}')
        for number in range(110)
    ])
    PlatformSupportMessage.objects.create(ticket_id=ticket_id, author=author, body='Staff-only evidence', internal=True)
    path = f'/api/v1/support/tickets/{ticket_id}'
    first = customer.get(path, HTTP_X_WORKSPACE=tenant.workspace_key)
    assert len(first.data['messages']) == 50
    cursor = first.data['messages_next_cursor']
    PlatformSupportMessage.objects.create(ticket_id=ticket_id, author=author, body='New concurrent reply')
    second = customer.get(path, {'messages_cursor': cursor}, HTTP_X_WORKSPACE=tenant.workspace_key)
    third = customer.get(path, {'messages_cursor': second.data['messages_next_cursor']}, HTTP_X_WORKSPACE=tenant.workspace_key)
    combined = first.data['messages'] + second.data['messages'] + third.data['messages']
    assert len(combined) == 111
    assert len({row['id'] for row in combined}) == 111
    assert third.data['messages_next_cursor'] is None
    assert 'Staff-only evidence' not in str(combined)
    assert customer.get(path, {'messages_cursor': cursor+'corrupted'}, HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 400
    other_ticket = new_ticket(tenant, customer)
    assert customer.get(f'/api/v1/support/tickets/{other_ticket}', {'messages_cursor': cursor}, HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 400
    assert agent.get(f'/api/v1/platform/tickets/{ticket_id}', {'messages_cursor': cursor}).status_code == 400


def test_resolution_timeline_records_reopen_and_hides_private_escalations(support):
    from .models import PlatformSupportEvent
    tenant, customer, agent = support
    ticket_id = new_ticket(tenant, customer)
    path = f'/api/v1/platform/tickets/{ticket_id}'
    for status in ['RESOLVED', 'IN_PROGRESS', 'RESOLVED', 'CLOSED']:
        assert agent.patch(path, {'status': status, 'reason': 'Reviewed resolution lifecycle'}, format='json').status_code == 200
    count = PlatformSupportEvent.objects.filter(ticket_id=ticket_id).count()
    assert agent.patch(path, {'status': 'CLOSED', 'reason': 'Idempotent closed ticket review'}, format='json').status_code == 200
    assert PlatformSupportEvent.objects.filter(ticket_id=ticket_id).count() == count
    PlatformSupportEvent.objects.create(ticket_id=ticket_id, kind='SLA_BREACHED', internal=True)
    result = customer.get(f'/api/v1/support/tickets/{ticket_id}', HTTP_X_WORKSPACE=tenant.workspace_key)
    assert [row['after_status'] for row in result.data['events']] == ['CLOSED', 'RESOLVED', 'IN_PROGRESS', 'RESOLVED', 'OPEN']
    assert 'SLA_BREACHED' not in str(result.data)
    assert agent.get(path).data['events'][0]['kind'] == 'SLA_BREACHED'
    assert customer.get(f'/api/v1/support/tickets/{ticket_id}', {'events_before': 'invalid'}, HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 400
    event = PlatformSupportEvent.objects.filter(ticket_id=ticket_id).first()
    with pytest.raises(ValueError, match='append-only'):
        event.delete()
