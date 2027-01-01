import pytest
from django.core.exceptions import ValidationError
from accounts.models import Membership, User
from tenants.models import Tenant, Branch, LegalCompany
from .test_platform_subscriptions import contract

pytestmark = pytest.mark.django_db


def test_legal_companies_and_branches_cannot_cross_tenants(contract):
    client, _, _, tenant, _, _ = contract
    other = Tenant.objects.create(name='Other legal tenant', workspace_key='other-legal-tenant')
    company = LegalCompany.objects.create(tenant=tenant, name='Company', code='company')
    branch = Branch.objects.create(tenant=other, name='Other branch', code='other')
    payload = {'branch_id': str(branch.pk), 'company_id': str(company.pk), 'reason': 'Attempt invalid cross tenant assignment'}
    assert client.patch(f'/api/v1/platform/organizations/{other.pk}/structure', payload, format='json').status_code == 404
    branch.legal_company = company
    with pytest.raises(ValidationError):
        branch.save()


def test_legal_company_creation_and_timezone_validation(contract):
    client, _, _, tenant, _, _ = contract
    path = f'/api/v1/platform/organizations/{tenant.pk}/legal-companies'
    payload = {'name': 'Legal entity', 'code': 'legal', 'timezone': 'invalid/timezone', 'reason': 'Register company legal entity'}
    assert client.post(path, payload, format='json').status_code == 400
    payload['timezone'] = 'Asia/Kolkata'
    assert client.post(path, payload, format='json').status_code == 201
    assert client.post(path, payload, format='json').status_code == 400
    assert client.get(path).data['count'] == 1


def test_published_seat_and_branch_limits_are_enforced_in_model_workflows(contract):
    client, plan, _, tenant, subscription, _ = contract
    version = client.post(f'/api/v1/platform/plans/{plan.pk}/versions', {'limits': {'users': 1, 'branches': 1, 'companies': 1}, 'reason': 'Publish limited resource contract'}, format='json').data
    assert client.post(f'/api/v1/platform/organizations/{tenant.pk}/subscription-version', {'subscription_id': str(subscription.pk), 'version_id': version['id'], 'reason': 'Bind limited resource contract'}, format='json').status_code == 200
    first = User.objects.create_user(username='quota-seat-one', email='quota-seat-one@example.test')
    second = User.objects.create_user(username='quota-seat-two', email='quota-seat-two@example.test')
    Membership.objects.create(tenant=tenant, user=first, role='OWNER')
    from rest_framework.exceptions import PermissionDenied
    with pytest.raises(PermissionDenied):
        Membership.objects.create(tenant=tenant, user=second, role='FINANCE')
    assert Branch.objects.filter(tenant=tenant, active=True).count() == 1  # owner provisioning creates the default branch
    with pytest.raises(PermissionDenied):
        Branch.objects.create(tenant=tenant, name='Second', code='second')
    LegalCompany.objects.create(tenant=tenant, name='First', code='first')
    with pytest.raises(PermissionDenied):
        LegalCompany.objects.create(tenant=tenant, name='Second', code='second')


def test_branch_crud_keeps_a_default_and_rejects_stale_edits(contract):
    client, _, _, tenant, _, _ = contract
    path = f'/api/v1/platform/organizations/{tenant.pk}/structure'
    payload = {'name': 'First branch', 'code': 'first', 'company_id': None, 'active': True, 'is_default': True,
               'reason': 'Register reviewed organization branch'}
    first = client.post(path, payload, format='json')
    assert first.status_code == 201
    second = client.post(path, {**payload, 'name': 'Second branch', 'code': 'second'}, format='json')
    assert second.status_code == 201
    assert Branch.objects.filter(tenant=tenant, is_default=True).count() == 1
    assert Branch.objects.get(pk=second.data['id']).is_default
    payload.update(branch_id=second.data['id'], etag=second.data['etag'], name='Renamed default', code='second')
    assert client.put(path, payload, format='json').status_code == 200
    assert client.put(path, payload, format='json').status_code == 409
    current = client.get(path).data['results']
    current = next(row for row in current if row['id'] == second.data['id'])
    payload.update(etag=current['etag'], active=False)
    assert client.put(path, payload, format='json').status_code == 400


def test_accounting_history_prevents_legal_company_reassignment(contract):
    from ledger.models import Account
    client, _, _, tenant, _, _ = contract
    company = LegalCompany.objects.create(tenant=tenant, name='Original entity', code='original')
    other = LegalCompany.objects.create(tenant=tenant, name='Other entity', code='other')
    branch = Branch.objects.create(tenant=tenant, name='Accounting branch', code='books', legal_company=company)
    Account.objects.create(tenant=tenant, branch=branch, code='1000', name='Cash', account_type='ASSET', normal_balance='DEBIT')
    response = client.patch(f'/api/v1/platform/organizations/{tenant.pk}/structure', {'branch_id': str(branch.pk),
        'company_id': str(other.pk), 'reason': 'Attempt prohibited historical books reassignment'}, format='json')
    assert response.status_code == 400
    branch.refresh_from_db()
    assert branch.legal_company_id == company.pk
