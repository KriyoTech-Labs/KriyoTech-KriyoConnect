"""Catalog metadata and backend entitlement gates; no executable plugins."""
import hashlib
import json
import re

from django.core.cache import cache
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError

from tenants.models import Tenant
from .models import (ApplicationConfiguration, ApplicationDependency, ApplicationMetadata,
                     Feature, FeatureFlag)
from .platform_services import record

SECRET_KEYS = re.compile(r'password|secret|token|credential|private.?key|api.?key', re.I)
SCHEMA_KEYS = {'type', 'properties', 'required', 'additionalProperties', 'items', 'enum',
               'minimum', 'maximum', 'minLength', 'maxLength', 'description'}
TYPES = {'object', 'array', 'string', 'integer', 'number', 'boolean', 'null'}


def validate_schema(schema, depth=0):
    if depth > 8 or not isinstance(schema, dict) or len(json.dumps(schema)) > 32768:
        raise ValidationError('Configuration schemas must be objects with at most 8 nesting levels and 32 KiB.')
    if set(schema) - SCHEMA_KEYS or schema.get('type', 'object') not in TYPES:
        raise ValidationError('Unsupported configuration schema keyword or type.')
    properties = schema.get('properties', {})
    required = schema.get('required', [])
    if (not isinstance(properties, dict) or len(properties) > 100 or not isinstance(required, list)
            or any(not isinstance(key, str) or key not in properties for key in required)):
        raise ValidationError('Invalid schema properties or required fields.')
    if 'additionalProperties' in schema and type(schema['additionalProperties']) is not bool:
        raise ValidationError('additionalProperties must be a boolean.')
    for key, value in properties.items():
        if SECRET_KEYS.search(key):
            raise ValidationError('Application configuration cannot contain credential fields; use an integration secret store.')
        validate_schema(value, depth + 1)
    if 'items' in schema:
        validate_schema(schema['items'], depth + 1)
    for key in ('minimum', 'maximum', 'minLength', 'maxLength'):
        if key in schema and (type(schema[key]) not in (int, float) or schema[key] < 0 and key.endswith('Length')):
            raise ValidationError('Invalid numeric schema bound.')
    if 'enum' in schema and (not isinstance(schema['enum'], list) or len(schema['enum']) > 100):
        raise ValidationError('Schema enum must be a list of at most 100 values.')


def validate_configuration(value, schema, depth=0):
    if depth > 8 or len(json.dumps(value)) > 32768:
        raise ValidationError('Configuration exceeds the supported size or nesting depth.')
    kind = schema.get('type', 'object')
    checks = {'object': lambda: isinstance(value, dict), 'array': lambda: isinstance(value, list),
              'string': lambda: isinstance(value, str), 'integer': lambda: type(value) is int,
              'number': lambda: type(value) in (int, float), 'boolean': lambda: type(value) is bool,
              'null': lambda: value is None}
    if not checks[kind]() or 'enum' in schema and value not in schema['enum']:
        raise ValidationError('Configuration does not match the declared type or allowed values.')
    if isinstance(value, dict):
        properties = schema.get('properties', {})
        if set(schema.get('required', [])) - set(value):
            raise ValidationError('Required configuration fields are missing.')
        for key, item in value.items():
            if SECRET_KEYS.search(key):
                raise ValidationError('Credentials are prohibited in application configuration.')
            if key not in properties and schema.get('additionalProperties', False) is False:
                raise ValidationError(f'Unknown configuration field: {key}')
            validate_configuration(item, properties.get(key, {'type': infer_type(item)}), depth + 1)
    elif isinstance(value, list):
        if len(value) > 100:
            raise ValidationError('Configuration arrays may have at most 100 items.')
        for item in value:
            validate_configuration(item, schema.get('items', {'type': infer_type(item)}), depth + 1)
    elif isinstance(value, str):
        if not schema.get('minLength', 0) <= len(value) <= schema.get('maxLength', 4096):
            raise ValidationError('Configuration string is outside the allowed length.')
    elif type(value) in (int, float):
        if value < schema.get('minimum', float('-inf')) or value > schema.get('maximum', float('inf')):
            raise ValidationError('Configuration number is outside the allowed range.')


def infer_type(value):
    return {dict: 'object', list: 'array', str: 'string', int: 'integer', float: 'number', bool: 'boolean', type(None): 'null'}[type(value)]


def invalidate_configuration():
    # A generation token invalidates tenant caches without enumerating tenants.
    import uuid
    cache.set('config:generation', uuid.uuid4().hex, timeout=None)


def dependency_order(edges):
    graph = {}
    for feature, requires in edges:
        graph.setdefault(feature, set()).add(requires)
        graph.setdefault(requires, set())
    order = []
    while graph:
        ready = sorted(key for key, dependencies in graph.items() if not dependencies)
        if not ready:
            raise ValidationError('Application dependencies contain a cycle.')
        order.extend(ready)
        for key in ready:
            del graph[key]
        for dependencies in graph.values():
            dependencies.difference_update(ready)
    return order


def enforce_application_policy(tenant, values, plan_slug=None):
    """Mutate resolved decisions only to restrict access; never grant entitlements."""
    flags = FeatureFlag.objects.select_related('feature').prefetch_related('target_companies')
    for flag in flags:
        key = flag.feature.key
        if not values.get(key, {}).get('enabled'):
            continue
        targets = {row.pk for row in flag.target_companies.all()}
        bucket = int.from_bytes(hashlib.sha256(f'{tenant.pk}:{key}'.encode()).digest()[:8], 'big') % 10000
        allowed = (flag.enabled and 0 <= flag.rollout_percentage <= 100
                   and bucket < flag.rollout_percentage * 100
                   and (not flag.target_plans or plan_slug in flag.target_plans)
                   and (not targets or tenant.pk in targets))
        if not allowed:
            values[key] = {**values[key], 'enabled': False, 'blocked_by': 'feature_rollout'}
    edges = list(ApplicationDependency.objects.values_list('feature__key', 'requires__key'))
    try:
        dependency_order(edges)
    except ValidationError:
        for feature, requires in edges:
            for key in (feature, requires):
                if key in values:
                    values[key] = {**values[key], 'enabled': False, 'blocked_by': 'invalid_dependency_graph'}
        return values
    # Fixed point also fails closed for corrupt cycles introduced outside services.
    for _ in range(len(edges) + 1):
        changed = False
        for feature, requires in edges:
            if values.get(feature, {}).get('enabled') and not values.get(requires, {}).get('enabled'):
                values[feature] = {**values[feature], 'enabled': False, 'blocked_by': f'dependency:{requires}'}
                changed = True
        if not changed:
            break
    return values


@transaction.atomic
def configure_application(request, key, data):
    # Lock the catalog in a stable order to serialize graph edits.
    catalog = {row.key: row for row in Feature.objects.select_for_update().order_by('pk')}
    if key not in catalog:
        raise ValidationError('Unknown application identifier.')
    feature = catalog[key]
    dependencies = data.pop('dependencies')
    reason = data.pop('reason')
    if len(dependencies) != len(set(dependencies)):
        raise ValidationError('Application dependencies must be unique.')
    if any(item not in catalog or item == key or not catalog[item].is_active for item in dependencies):
        raise ValidationError('Dependencies must name other active catalog applications.')
    edges = list(ApplicationDependency.objects.exclude(feature=feature).values_list('feature__key', 'requires__key'))
    dependency_order(edges + [(key, item) for item in dependencies])
    validate_schema(data['configuration_schema'])
    if data['configuration_schema'].get('type', 'object') != 'object':
        raise ValidationError('The root application configuration schema must be an object.')
    for existing in ApplicationConfiguration.objects.filter(feature=feature).iterator():
        validate_configuration(existing.configuration, data['configuration_schema'])
    metadata, _ = ApplicationMetadata.objects.update_or_create(feature=feature, defaults=data)
    ApplicationDependency.objects.filter(feature=feature).delete()
    ApplicationDependency.objects.bulk_create([ApplicationDependency(feature=feature, requires=catalog[item]) for item in dependencies])
    record(request, 'APPLICATION_METADATA_CHANGED', metadata, reason=reason,
           metadata={'feature': key, 'dependencies': dependencies, 'release_status': metadata.release_status})
    invalidate_configuration()
    transaction.on_commit(invalidate_configuration)
    return metadata


@transaction.atomic
def configure_tenant_application(request, tenant_id, key, enabled, configuration, reason):
    # Follow the registry's catalog -> tenant lock order.
    list(Feature.objects.select_for_update().order_by('pk').values_list('pk', flat=True))
    tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id, is_deleted=False)
    feature = get_object_or_404(Feature, key=key, is_active=True)
    metadata = ApplicationMetadata.objects.filter(feature=feature).first()
    validate_configuration(configuration, metadata.configuration_schema if metadata else {})
    from .configuration import ConfigurationService
    from .services import entitlements_for
    before = entitlements_for(tenant)['features']
    if enabled and not before.get(key, {}).get('enabled'):
        subscription = tenant.admin_subscriptions.select_related('plan_version', 'plan').order_by('-created_at', '-pk').first()
        from .platform_subscriptions import base_plan_features
        from .platform_access import capabilities_for
        licensed = base_plan_features(subscription).get(key, {}).get('enabled') if subscription else False
        if not licensed and 'billing.manage' not in capabilities_for(request.admin_staff):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('Granting an application outside the plan requires billing management capability.')
    ConfigurationService().set_feature_override(tenant, key, enabled, reason=reason, created_by=request.user)
    after = entitlements_for(tenant)['features']
    if enabled and not after.get(key, {}).get('enabled'):
        raise ValidationError('Application cannot be enabled: dependency, rollout, or product subscription requirements are not met.')
    broken = [name for name, state in before.items()
              if name != key and state.get('enabled') and not after.get(name, {}).get('enabled')]
    if broken:
        raise ValidationError({'dependencies': 'Disable dependent applications first: ' + ', '.join(sorted(broken))})
    config, _ = ApplicationConfiguration.objects.update_or_create(tenant=tenant, feature=feature, defaults={'configuration': configuration})
    record(request, 'TENANT_APPLICATION_CONFIGURED', config, tenant, reason,
           {'feature': key, 'before_enabled': before.get(key, {}).get('enabled', False), 'enabled': enabled})
    return config
