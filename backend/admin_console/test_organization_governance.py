import io
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient
from accounts.models import Invitation, Membership, User
from config.models import DomainVerification, WhiteLabelConfig
from tenants.models import Tenant
from .models import AdminAuditLog, InvitationDelivery, OrganizationGovernance, OrganizationOffboarding
from .organization_governance import review_offboarding_retention
from .organization_branding import verify_organization_domain
from .test_platform_subscriptions import contract
from .test_helpers import authenticate_staff

pytestmark = pytest.mark.django_db


def profile_values(revision=0):
    return {'name': 'Reviewed customer', 'industry': 'Logistics', 'currency': 'USD', 'timezone': 'UTC', 'language': 'en',
            'contact_email': 'owner@example.test', 'phone': '', 'city': '', 'state': '', 'gstin': '',
            'revision': revision, 'reason': 'Review organization onboarding details'}


def owner_client(tenant):
    user = User.objects.create_user(username=f'owner-{uuid.uuid4()}', email=f'{uuid.uuid4()}@example.test')
    Membership.objects.create(user=user, tenant=tenant, role='OWNER')
    client = APIClient()
    client.force_authenticate(user)
    return client, user


def revision(client, tenant):
    return client.get(f'/api/v1/platform/organizations/{tenant.pk}/profile').data['revision']


def test_profile_is_allowlisted_revision_guarded_and_verification_resets(contract):
    client, _, _, tenant, _, _ = contract
    owner_client(tenant)
    tenant.settings = {'private_token': 'never-return-this-value'}
    tenant.save()
    base = f'/api/v1/platform/organizations/{tenant.pk}'
    assert 'never-return' not in str(client.get(base+'/profile').data)
    assert client.put(base+'/profile', profile_values(), format='json').status_code == 200
    assert client.put(base+'/profile', profile_values(), format='json').status_code == 409
    assert client.post(base+'/verification', {'revision': 1, 'status': 'VERIFIED', 'evidence_reference': 'approved-review-reference',
        'reason': 'Review independent onboarding evidence'}, format='json').status_code == 200
    assert client.get(base+'/profile').data['verification_status'] == 'VERIFIED'
    values = profile_values(2)
    values['name'] = 'Corrected organization name'
    assert client.put(base+'/profile', values, format='json').status_code == 200
    assert client.get(base+'/profile').data['verification_status'] == 'PENDING'
    tenant.refresh_from_db()
    assert tenant.settings['private_token'] == 'never-return-this-value'
    tenant.name = 'Legacy editor identity change'
    # Direct legacy model writes invalidate a previously reviewed identity too.
    OrganizationGovernance.objects.filter(tenant=tenant).update(verification_status='VERIFIED')
    tenant.save()
    assert client.get(base+'/profile').data['verification_status'] == 'PENDING'


def test_lifecycle_specialist_actions_and_staff_membership_do_not_widen_roles(contract):
    client, _, _, tenant, _, _ = contract
    from .models import AdminStaff
    staff = AdminStaff.objects.get(role='SUPER_ADMIN')
    base = f'/api/v1/platform/organizations/{tenant.pk}'
    assert client.post(base+'/administrators', {'revision': 0, 'email': staff.user.email, 'role': 'OWNER',
        'reason': 'Review platform identity isolation'}, format='json').status_code == 400
    staff.role = 'ADMIN'
    staff.save()
    authenticate_staff(client, staff)
    assert client.post(base+'/verification', {'revision': 0, 'status': 'VERIFIED', 'evidence_reference': 'review-reference',
        'reason': 'Review restricted verification action'}, format='json').status_code == 403
    assert client.post(base+'/archive', {'revision': 0, 'action': 'archive', 'confirm': True,
        'reason': 'Review restricted archive action'}, format='json').status_code == 403


def test_trial_extension_preserves_commercial_contract_and_rejects_stale_end(contract):
    client, _, _, tenant, subscription, _ = contract
    path = f'/api/v1/platform/organizations/{tenant.pk}/trial'
    values = {'revision': 0, 'subscription_id': str(subscription.pk), 'expected_trial_end': subscription.trial_ends_at.isoformat(),
              'days': 7, 'reason': 'Extend reviewed customer evaluation'}
    assert client.post(path, values, format='json').status_code == 200
    values['revision'] = 1
    assert client.post(path, values, format='json').status_code == 409
    subscription.refresh_from_db()
    assert subscription.plan_version_id is not None
    assert subscription.status == 'TRIAL'


def test_invitation_uses_existing_outbox_and_cannot_remove_last_owner(contract):
    client, _, _, tenant, _, _ = contract
    _, owner = owner_client(tenant)
    base = f'/api/v1/platform/organizations/{tenant.pk}'
    with patch('admin_console.invitation_delivery.queue_delivery'):
        response = client.post(base+'/administrators', {'revision': 0, 'email': 'new-owner@example.test', 'role': 'OWNER',
            'reason': 'Invite nominated organization administrator'}, format='json')
    assert response.status_code == 201
    invitation = Invitation.objects.get(pk=response.data['id'])
    assert InvitationDelivery.objects.filter(invitation=invitation).exists()
    assert 'token' not in response.data
    membership = Membership.objects.get(tenant=tenant, user=owner)
    response = client.patch(base+'/administrators', {'revision': 1, 'membership_id': str(membership.pk), 'role': 'FINANCE',
        'active': True, 'reason': 'Review proposed ownership transfer'}, format='json')
    assert response.status_code == 400
    membership.refresh_from_db()
    assert membership.role == 'OWNER'
    response = client.post(base+f'/invitations/{invitation.pk}', {'revision': 1, 'action': 'revoke', 'reason': 'Withdraw administrator invitation'}, format='json')
    assert response.status_code == 200
    invitation.refresh_from_db()
    assert invitation.expires_at <= timezone.now()
    assert invitation.delivery.encrypted_token == ''


def test_archive_restore_blocks_domain_and_keeps_subscription_terms(contract):
    client, _, _, tenant, subscription, _ = contract
    brand = WhiteLabelConfig.objects.create(tenant=tenant, custom_domain='customer.example.test', domain_verified=True)
    base = f'/api/v1/platform/organizations/{tenant.pk}'
    end = subscription.trial_ends_at
    response = client.post(base+'/archive', {'revision': 0, 'action': 'archive', 'confirm': True, 'reason': 'Archive customer at authorized request'}, format='json')
    assert response.status_code == 200
    tenant.refresh_from_db()
    brand.refresh_from_db()
    assert tenant.is_deleted and not brand.domain_verified
    assert client.get('/api/v1/platform/organizations?archived=true').data['count'] == 1
    assert client.get('/api/v1/platform/organizations').data['count'] == 0
    assert client.get(base).status_code == 200
    response = client.post(base+'/archive', {'revision': 1, 'action': 'restore', 'confirm': True, 'reason': 'Restore retained organization access'}, format='json')
    assert response.status_code == 200
    subscription.refresh_from_db()
    assert subscription.trial_ends_at == end and subscription.status == 'TRIAL'


def test_offboarding_requires_tenant_owner_consent_and_respects_legal_hold(contract):
    client, _, _, tenant, _, _ = contract
    customer, _ = owner_client(tenant)
    base = f'/api/v1/platform/organizations/{tenant.pk}'
    values = {'revision': 0, 'request_key': str(uuid.uuid4()), 'reason': 'Customer requested planned offboarding'}
    result = client.post(base+'/offboarding', values, format='json')
    assert result.status_code == 201
    assert client.post(base+'/offboarding', values, format='json').status_code == 200
    workflow_id = result.data['id']
    archive = {'workflow_id': workflow_id, 'revision': 1, 'action': 'archive', 'confirm': True, 'reason': 'Complete authorized customer offboarding'}
    assert client.patch(base+'/offboarding', archive, format='json').status_code == 400
    assert customer.post('/api/v1/support/offboarding', {'workflow_id': workflow_id, 'approve': True}, format='json').status_code == 404
    other = Tenant.objects.create(name='Wrong owner scope', workspace_key='wrong-owner-scope')
    Membership.objects.create(user=customer.handler._force_user, tenant=other, role='OWNER')
    assert customer.post('/api/v1/support/offboarding', {'workflow_id': workflow_id, 'approve': True}, format='json', HTTP_X_WORKSPACE=other.workspace_key).status_code == 404
    assert customer.post('/api/v1/support/offboarding', {'workflow_id': workflow_id, 'approve': True}, format='json', HTTP_X_WORKSPACE=tenant.workspace_key).status_code == 200
    archive['revision'] = revision(client, tenant)
    assert client.patch(base+'/offboarding', archive, format='json').status_code == 200
    governance = OrganizationGovernance.objects.get(tenant=tenant)
    governance.legal_hold = True
    governance.save()
    OrganizationOffboarding.objects.filter(pk=workflow_id).update(retain_until=timezone.now()-timedelta(days=1))
    assert review_offboarding_retention() == 0
    governance.legal_hold = False
    governance.save()
    assert review_offboarding_retention() == 1
    assert review_offboarding_retention() == 0
    workflow = OrganizationOffboarding.objects.get(pk=workflow_id)
    assert workflow.status == 'ELIGIBLE'
    assert Tenant.objects.filter(pk=tenant.pk).exists()
    assert client.get(base+'/offboarding').data['results'][0]['deletion_available'] is False


def test_shorter_retention_never_shortens_existing_archive_promise(contract):
    client, _, _, tenant, _, _ = contract
    user = User.objects.first()
    governance = OrganizationGovernance.objects.create(tenant=tenant)
    retained = timezone.now()+timedelta(days=365)
    workflow = OrganizationOffboarding.objects.create(tenant=tenant, request_key=uuid.uuid4(), requested_by=user,
        reason='Existing retention promise', status='RETAINED', archived_at=timezone.now(), retain_until=retained)
    response = client.put(f'/api/v1/platform/organizations/{tenant.pk}/retention', {'revision': 0, 'retention_days': 30,
        'legal_hold': False, 'reason': 'Review future organization retention policy'}, format='json')
    assert response.status_code == 200
    workflow.refresh_from_db()
    assert workflow.retain_until == retained


def test_archived_customer_approvals_use_explicit_organization_without_active_workspace(contract):
    client, _, _, tenant, _, _ = contract
    customer, _ = owner_client(tenant)
    response = client.post(f'/api/v1/platform/organizations/{tenant.pk}/offboarding', {'revision': 0,
        'request_key': str(uuid.uuid4()), 'reason': 'Review retained customer organization closure'}, format='json')
    assert response.status_code == 201
    tenant.is_deleted = True
    tenant.save(update_fields=['is_deleted'])
    path = f'/api/v1/support/offboarding?organization_id={tenant.pk}'
    assert customer.get(path).status_code == 200
    assert customer.post(path, {'workflow_id': response.data['id'], 'approve': True}, format='json').status_code == 200
    assert client.get(path).status_code == 403


def test_branding_does_not_expose_credentials_or_allow_sender_override(contract):
    client, _, _, tenant, _, _ = contract
    WhiteLabelConfig.objects.create(tenant=tenant, smtp_password_encrypted='private-credential', smtp_user='private-login')
    base = f'/api/v1/platform/organizations/{tenant.pk}'
    assert 'private-' not in str(client.get(base+'/branding').data)
    values = {'revision': 0, 'reason': 'Apply reviewed customer presentation', 'company_name': 'Customer brand', 'primary_color': '#123456',
        'secondary_color': '#abcdef', 'email_from_name': 'Customer', 'email_reply_to': 'reply@example.test', 'terms_url': 'https://example.test/terms',
        'privacy_url': 'https://example.test/privacy', 'support_email': 'support@example.test', 'support_phone': ''}
    assert client.put(base+'/branding', values, format='json').status_code == 200
    assert WhiteLabelConfig.objects.get(tenant=tenant).smtp_password_encrypted == 'private-credential'
    values.update(revision=1, terms_url='http://example.test/terms')
    assert client.put(base+'/branding', values, format='json').status_code == 400


def test_brand_asset_accepts_only_valid_raster_images(contract, tmp_path):
    client, _, _, tenant, _, _ = contract
    path = f'/api/v1/platform/organizations/{tenant.pk}/brand-assets'
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        invalid = SimpleUploadedFile('active.svg', b'<svg onload="alert(1)"/>', content_type='image/svg+xml')
        assert client.post(path, {'revision': 0, 'field': 'logo_light', 'file': invalid, 'reason': 'Review invalid upload rejection'}, format='multipart').status_code == 400
        data = io.BytesIO()
        Image.new('RGB', (2, 2)).save(data, format='PNG')
        valid = SimpleUploadedFile('logo.png', data.getvalue(), content_type='image/png')
        assert client.post(path, {'revision': 0, 'field': 'logo_light', 'file': valid, 'reason': 'Upload reviewed static customer logo'}, format='multipart').status_code == 200


def test_dns_proof_is_exact_current_and_cannot_activate_archived_domain(contract):
    client, _, _, tenant, _, _ = contract
    base = f'/api/v1/platform/organizations/{tenant.pk}'
    result = client.post(base+'/domain', {'revision': 0, 'action': 'request', 'domain': 'customer.example.test', 'reason': 'Register owned customer domain'}, format='json')
    assert result.status_code == 200
    challenge = DomainVerification.objects.get(pk=result.data['verification_id'])
    with patch('dns.resolver.resolve', return_value=[SimpleNamespace(strings=[challenge.expected_value.encode()])]):
        assert verify_organization_domain(challenge.pk) is True
    assert WhiteLabelConfig.objects.get(tenant=tenant).domain_verified
    brand = WhiteLabelConfig.objects.get(tenant=tenant)
    brand.custom_domain = 'changed.example.test'
    brand.domain_verified = False
    brand.save()
    with patch('dns.resolver.resolve') as query:
        assert verify_organization_domain(challenge.pk) is False
        query.assert_not_called()
    assert client.post(base+'/domain', {'revision': revision(client, tenant), 'action': 'request', 'domain': 'https://wrong.test', 'reason': 'Reject invalid domain configuration'}, format='json').status_code == 400
