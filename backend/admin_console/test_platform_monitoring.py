from datetime import timedelta
from unittest.mock import patch

import pytest
from django.test import RequestFactory, override_settings
from django.http import HttpResponse
from django.core.cache import cache
from django.utils import timezone

from .models import PlatformUserActivity
from .platform_telemetry import PlatformActivityMiddleware, activity_context, expire_platform_activity
from .test_platform_subscriptions import contract

pytestmark = pytest.mark.django_db


@override_settings(PLATFORM_ACTIVITY_ENABLED=True, PLATFORM_ACTIVITY_RETENTION_DAYS=90)
def test_daily_activity_is_deduplicated_and_overview_counts_distinct_users(contract):
    client, _, _, tenant, _, _ = contract
    user = client.get('/api/v1/platform/users').data['results'][0]['id']
    from accounts.models import User
    actor = User.objects.get(pk=user)
    request = RequestFactory().get('/api/v1/invoices')
    request.user = actor
    activity_context(request, tenant, 'invoice_upload')
    middleware = PlatformActivityMiddleware(lambda request: HttpResponse())
    cache.clear()
    middleware(request)
    middleware(request)
    assert PlatformUserActivity.objects.filter(user=actor, tenant=tenant).count() == 1
    overview = client.get('/api/v1/platform/overview').data
    assert overview['daily_active_users'] == 1
    assert overview['monthly_active_users'] == 1
    PlatformUserActivity.objects.create(user=actor, tenant=tenant, day=timezone.localdate()-timedelta(days=91))
    assert expire_platform_activity() == 1
    assert PlatformUserActivity.objects.filter(user=actor, tenant=tenant).count() == 1


@override_settings(PLATFORM_ACTIVITY_ENABLED=False)
def test_collection_disabled_and_denied_requests_do_not_record_activity(contract):
    client, _, _, tenant, _, _ = contract
    response = client.get('/api/v1/platform/overview')
    assert response.data['daily_active_users'] is None
    assert not PlatformUserActivity.objects.exists()
    request = RequestFactory().get('/api/v1/invoices')
    request.user = tenant.memberships.first().user if tenant.memberships.exists() else None
    activity_context(request, tenant)
    with override_settings(PLATFORM_ACTIVITY_ENABLED=True):
        PlatformActivityMiddleware(lambda request: HttpResponse(status=403))(request)
    assert not PlatformUserActivity.objects.exists()


def test_monitoring_uses_bounded_fixed_queries_and_null_for_missing_data(contract):
    client = contract[0]
    with override_settings(PLATFORM_PROMETHEUS_URL=''):
        assert client.get('/api/v1/platform/monitoring').data['status'] == 'NOT_CONFIGURED'
    with override_settings(PLATFORM_PROMETHEUS_URL='https://monitor.example.test'), patch(
        'admin_console.platform_monitoring.query_prometheus', return_value=[{'metric': {'module': 'invoice_upload'}, 'value': [0, 'NaN']}]
    ) as query:
        response = client.get('/api/v1/platform/monitoring')
        assert response.status_code == 200
        assert all(value is None for value in response.data['metrics'].values())
        assert query.call_count == 4
    with override_settings(PLATFORM_PROMETHEUS_URL='https://monitor.example.test'), patch(
        'admin_console.platform_monitoring.query_prometheus', side_effect=OSError('private host details')
    ):
        response = client.get('/api/v1/platform/monitoring')
        assert response.status_code == 503
        assert 'private host' not in str(response.data)
