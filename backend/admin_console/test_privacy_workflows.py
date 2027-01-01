import uuid
from datetime import timedelta
import pytest
from django.utils import timezone
from .models import GDPRRequest, OrganizationGovernance, AdminStaff
from .test_platform_subscriptions import contract

pytestmark = pytest.mark.django_db


def create_case(contract, kind='ACCESS'):
    client, _, _, tenant, _, _ = contract
    payload = {'tenant_id': str(tenant.pk), 'request_key': str(uuid.uuid4()), 'request_type': kind,
               'due_at': (timezone.now()+timedelta(days=20)).isoformat(), 'data_categories': ['profile'],
               'reason': 'Register reviewed customer privacy request', 'confirm': True}
    response = client.post('/api/v1/platform/privacy-requests', payload, format='json')
    assert response.status_code == 201
    return response.data, payload


def test_privacy_identity_revision_evidence_and_terminal_decisions(contract):
    client = contract[0]
    case, _ = create_case(contract)
    path = f'/api/v1/platform/privacy-requests/{case["id"]}'
    data = {'revision': 1, 'status': 'IN_PROGRESS', 'reason': 'Verify subject identity independently', 'confirm': True}
    assert client.patch(path, data, format='json').status_code == 400
    data['identity_reference'] = 'reviewed-identity-record-123'
    assert client.patch(path, data, format='json').data['revision'] == 2
    assert client.patch(path, data, format='json').status_code == 409
    data.update(revision=2, status='COMPLETED')
    assert client.patch(path, data, format='json').status_code == 400
    data['completion_evidence'] = 'secure-case-response-reference-123'
    result = client.patch(path, data, format='json')
    assert result.status_code == 200
    row = GDPRRequest.objects.get(pk=case['id'])
    assert row.completed_by == AdminStaff.objects.get(user=client.get('/api/v1/platform/me').wsgi_request.user)
    assert row.completed_at is not None
    data.update(revision=3, status='IN_PROGRESS')
    assert client.patch(path, data, format='json').status_code == 400
    assert 'secure-case-response-reference' not in str(client.get(path).data)


def test_privacy_case_idempotence_scope_and_legal_hold(contract):
    client, _, _, tenant, _, _ = contract
    case, payload = create_case(contract, 'DELETION')
    assert client.post('/api/v1/platform/privacy-requests', payload, format='json').data['id'] == case['id']
    payload['request_type'] = 'ACCESS'
    assert client.post('/api/v1/platform/privacy-requests', payload, format='json').status_code == 409
    OrganizationGovernance.objects.update_or_create(tenant=tenant, defaults={'legal_hold': True})
    path = f'/api/v1/platform/privacy-requests/{case["id"]}'
    data = {'revision': 1, 'status': 'IN_PROGRESS', 'identity_reference': 'independent-subject-proof',
            'reason': 'Review request against retention obligations', 'confirm': True}
    assert client.patch(path, data, format='json').status_code == 200
    data.update(revision=2, status='COMPLETED', completion_evidence='external-fulfillment-reference')
    assert client.patch(path, data, format='json').status_code == 400
    assert client.get('/api/v1/platform/privacy-requests?tenant_id=invalid').status_code == 400
    assert client.patch(f'/api/v1/admin/security/gdpr-requests/{case["id"]}', data, format='json').status_code == 405


def test_privacy_cases_require_specialist_capability(contract):
    client = contract[0]
    create_case(contract)
    staff = AdminStaff.objects.get(role='SUPER_ADMIN')
    staff.role = 'SUPPORT'
    staff.save(update_fields=['role'])
    assert client.get('/api/v1/platform/privacy-requests').status_code == 403
    assert client.get('/api/v1/admin/security/gdpr-requests').status_code == 403
    staff.role = 'AUDITOR'
    staff.save(update_fields=['role'])
    assert client.get('/api/v1/platform/privacy-requests').status_code == 200
    assert client.post('/api/v1/platform/privacy-requests', {}, format='json').status_code == 403


def test_subject_export_only_returns_own_allowlisted_workspace_data(contract):
    from accounts.models import Membership, User
    from config.models import ConsentRecord
    from rest_framework.test import APIClient
    from tenants.models import Tenant

    tenant = contract[3]
    other = Tenant.objects.create(name='Privacy workspace elsewhere', workspace_key='privacy-elsewhere')
    user = User.objects.create_user(username='privacy-subject', email='subject@example.invalid')
    peer = User.objects.create_user(username='privacy-peer', email='peer@example.invalid')
    Membership.objects.create(user=user, tenant=tenant, role='FINANCE')
    Membership.objects.create(user=peer, tenant=tenant, role='OWNER')
    ConsentRecord.objects.create(tenant=tenant, user=user, purpose='marketing', granted=True, ip_address='192.0.2.1')
    ConsentRecord.objects.create(tenant=tenant, user=peer, purpose='analytics', granted=True)
    ConsentRecord.objects.create(tenant=other, user=user, purpose='legal', granted=True)
    client = APIClient()
    client.force_authenticate(user)
    path = '/api/v1/auth/privacy-export'
    assert client.get(path).status_code == 404
    assert client.get(path, HTTP_X_WORKSPACE=other.workspace_key).status_code == 404
    response = client.get(path, {'user_id': str(peer.pk)}, HTTP_X_WORKSPACE=tenant.workspace_key)
    assert response.status_code == 200
    assert response.json()['profile']['email'] == user.email
    assert [row['purpose'] for row in response.json()['consent']] == ['marketing']
    assert b'192.0.2.1' not in response.content and b'peer@example.invalid' not in response.content
    assert 'no-store' in response['Cache-Control']


def test_customer_intake_feeds_staff_queue_without_exposing_review_evidence(contract):
    from accounts.models import Membership, User
    from rest_framework.test import APIClient
    staff, _, _, tenant, _, _ = contract
    subject = User.objects.create_user(username='privacy-intake', email='intake@example.invalid')
    peer = User.objects.create_user(username='privacy-peer', email='peer@example.invalid')
    for user in (subject, peer):
        Membership.objects.create(user=user, tenant=tenant, role='OWNER')
    customer = APIClient()
    customer.force_authenticate(subject)
    path = '/api/v1/auth/privacy-requests'
    payload = {'request_key': str(uuid.uuid4()), 'request_type': 'ACCESS', 'data_categories': ['profile']}
    headers = {'HTTP_X_WORKSPACE': tenant.workspace_key}
    result = customer.post(path, payload, format='json', **headers)
    assert result.status_code == 201
    assert customer.post(path, payload, format='json', **headers).data['id'] == result.data['id']
    assert customer.post(path, {**payload, 'request_key': str(uuid.uuid4())}, format='json', **headers).status_code == 409
    review = staff.patch(f'/api/v1/platform/privacy-requests/{result.data["id"]}',
        {'status': 'IN_PROGRESS', 'identity_reference': 'reviewed-independent-evidence', 'revision': 1,
         'reason': 'Review the submitted subject request', 'confirm': True}, format='json')
    assert review.status_code == 200
    assert review.data['subject_user_id'] == str(subject.pk)
    own = customer.get(path, **headers).data['results'][0]
    assert own['status'] == 'IN_PROGRESS' and 'identity_reference' not in own
    customer.force_authenticate(peer)
    assert customer.get(path, **headers).data['count'] == 0
