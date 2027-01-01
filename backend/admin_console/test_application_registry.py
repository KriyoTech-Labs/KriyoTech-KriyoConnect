import pytest
from django.core.cache import cache
from rest_framework.test import APIClient
from accounts.models import User
from tenants.models import Tenant
from .models import (AdminAuditLog, AdminStaff, ApplicationConfiguration, ApplicationDependency,
                     Feature, FeatureFlag, Plan, PlanFeature, Subscription, TenantFeatureOverride)
from .test_helpers import authenticate_staff
from .services import entitlements_for
from .configuration import ConfigurationService

pytestmark = pytest.mark.django_db


@pytest.fixture
def catalog():
    cache.clear()
    tenant = Tenant.objects.create(name='Registry tenant', workspace_key='registry-tenant')
    plan = Plan.objects.create(name='Registry plan', slug='registry-plan')
    Subscription.objects.create(tenant=tenant, plan=plan, status='ACTIVE')
    core = Feature.objects.create(key='registry_core', name='Core')
    addon = Feature.objects.create(key='registry_addon', name='Addon')
    for feature in [core, addon]:
        PlanFeature.objects.create(plan=plan, feature=feature, enabled=True)
    user = User.objects.create_user(username='registry-staff', email='registry@example.test')
    staff = AdminStaff.objects.create(user=user, role='SUPER_ADMIN')
    client = APIClient()
    authenticate_staff(client, staff)
    return client, tenant, plan, core, addon


def metadata(dependencies=()):
    return {'version': '2.0.0', 'release_status': 'BETA', 'required_permissions': ['crm.read'],
            'configuration_schema': {'type': 'object', 'properties': {'region': {'type': 'string', 'enum': ['east', 'west']}},
                                     'additionalProperties': False},
            'dependencies': list(dependencies), 'reason': 'Configure controlled application release'}


def test_audited_rollout_restricts_license_without_granting_access(catalog):
    client, tenant, plan, core, addon = catalog
    path = f'/api/v1/platform/applications/{core.key}/rollout'
    payload = {'enabled': True, 'rollout_percentage': 0, 'target_plans': [], 'target_companies': [],
               'reason': 'Stage controlled release for verification'}
    assert client.get(path).data['configured'] is False
    assert client.put(path, payload, format='json').status_code == 200
    assert entitlements_for(tenant)['features'][core.key]['enabled'] is False
    payload['rollout_percentage'] = 100
    assert client.put(path, payload, format='json').status_code == 200
    assert entitlements_for(tenant)['features'][core.key]['enabled'] is True
    payload['target_plans'] = ['unknown-plan']
    assert client.put(path, payload, format='json').status_code == 400
    assert client.get(path).data['target_plans'] == []
    assert AdminAuditLog.objects.filter(action='APPLICATION_ROLLOUT_CHANGED').count() == 2


def test_metadata_dependency_cycles_are_atomic(catalog):
    client, _, _, core, addon = catalog
    assert client.put(f'/api/v1/platform/applications/{addon.key}', metadata([core.key]), format='json').status_code == 200
    assert client.put(f'/api/v1/platform/applications/{core.key}', metadata([addon.key]), format='json').status_code == 400
    assert ApplicationDependency.objects.count() == 1
    assert AdminAuditLog.objects.filter(action='APPLICATION_METADATA_CHANGED').count() == 1


def test_dependent_apps_block_unsafe_disable_and_preserve_data(catalog):
    client, tenant, _, core, addon = catalog
    ApplicationDependency.objects.create(feature=addon, requires=core)
    path = f'/api/v1/platform/organizations/{tenant.pk}/applications/{core.key}'
    response = client.put(path, {'enabled': False, 'configuration': {}, 'reason': 'Attempt dependency removal'}, format='json')
    assert response.status_code == 400
    assert TenantFeatureOverride.objects.count() == 0
    assert entitlements_for(tenant)['features'][core.key]['enabled'] is True
    for feature in [addon, core]:
        assert client.put(f'/api/v1/platform/organizations/{tenant.pk}/applications/{feature.key}',
                          {'enabled': False, 'configuration': {}, 'reason': 'Disable applications safely'}, format='json').status_code == 200
    assert Feature.objects.filter(pk__in=[core.pk, addon.pk]).count() == 2


def test_dependency_enforcement_applies_to_existing_overrides(catalog):
    _, tenant, _, core, addon = catalog
    ApplicationDependency.objects.create(feature=addon, requires=core)
    TenantFeatureOverride.objects.create(tenant=tenant, feature=core, enabled=False, reason='Legacy endpoint decision')
    decisions = entitlements_for(tenant)['features']
    assert decisions[addon.key]['enabled'] is False
    assert decisions[addon.key]['blocked_by'] == f'dependency:{core.key}'


def test_flags_apply_to_backend_and_cached_configuration(catalog):
    _, tenant, plan, core, _ = catalog
    service = ConfigurationService()
    assert service.get_feature_configuration(tenant)['features'][core.key]['enabled'] is True
    flag = FeatureFlag.objects.create(feature=core, enabled=False, rollout_percentage=100)
    assert entitlements_for(tenant)['features'][core.key]['enabled'] is False
    assert service.get_feature_configuration(tenant)['features'][core.key]['enabled'] is False
    flag.enabled = True
    flag.save()
    assert service.get_feature_configuration(tenant)['features'][core.key]['enabled'] is True
    flag.rollout_percentage = 0
    flag.save()
    assert entitlements_for(tenant)['features'][core.key]['enabled'] is False
    flag.rollout_percentage, flag.target_plans = 100, ['some-other-plan']
    flag.save()
    assert entitlements_for(tenant)['features'][core.key]['enabled'] is False
    flag.target_plans = [plan.slug]
    flag.save()
    assert entitlements_for(tenant)['features'][core.key]['enabled'] is True
    other = Tenant.objects.create(name='Other', workspace_key='registry-other')
    flag.target_companies.add(other)
    assert entitlements_for(tenant)['features'][core.key]['enabled'] is False


def test_configuration_validation_and_tenant_isolation(catalog):
    client, tenant, _, core, _ = catalog
    assert client.put(f'/api/v1/platform/applications/{core.key}', metadata(), format='json').status_code == 200
    path = f'/api/v1/platform/organizations/{tenant.pk}/applications/{core.key}'
    for invalid in [{'region': 'north'}, {'api_key': 'must-not-persist'}, {'unknown': 5}]:
        assert client.put(path, {'enabled': True, 'configuration': invalid, 'reason': 'Configure regional defaults'}, format='json').status_code == 400
    assert ApplicationConfiguration.objects.count() == 0
    assert client.put(path, {'enabled': True, 'configuration': {'region': 'east'}, 'reason': 'Configure regional defaults'}, format='json').status_code == 200
    other = Tenant.objects.create(name='Other config', workspace_key='registry-other-config')
    rows = client.get(f'/api/v1/platform/organizations/{other.pk}/applications').data['results']
    assert all(row['configuration'] == {} for row in rows)
    assert 'east' not in str(AdminAuditLog.objects.filter(action='TENANT_APPLICATION_CONFIGURED').get().metadata)


def test_registry_write_permission_is_enforced(catalog):
    client, _, _, core, _ = catalog
    staff = AdminStaff.objects.get(role='SUPER_ADMIN')
    staff.role = 'SUPPORT'
    staff.save()
    assert client.put(f'/api/v1/platform/applications/{core.key}', metadata(), format='json').status_code == 403


def test_schema_cannot_define_secret_fields(catalog):
    client, _, _, core, _ = catalog
    data = metadata()
    data['configuration_schema']['properties']['password'] = {'type': 'string'}
    assert client.put(f'/api/v1/platform/applications/{core.key}', data, format='json').status_code == 400
