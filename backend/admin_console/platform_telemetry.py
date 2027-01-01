"""Opt-in daily activity; bounded-cardinality Prometheus module counters."""
import logging
from datetime import timedelta
from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.db import DatabaseError, transaction
from django.utils import timezone
from django_prometheus.conf import NAMESPACE
from prometheus_client import Counter
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)
MODULE_REQUESTS = Counter('kriyoconnect_module_requests', 'Successful authorized module API requests', ['module', 'method'], namespace=NAMESPACE)


def activity_context(request, tenant, feature=None):
    raw = getattr(request, '_request', request)
    raw._platform_activity_tenant_id = tenant.pk
    if feature:
        raw._platform_activity_feature = feature


class PlatformActivityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not request.path.startswith('/api/v1/') or response.status_code >= 400:
            return response
        feature = getattr(request, '_platform_activity_feature', None)
        if feature:
            MODULE_REQUESTS.labels(module=feature, method=request.method).inc()
        user = getattr(request, 'user', None)
        if not getattr(settings, 'PLATFORM_ACTIVITY_ENABLED', False) or not user or not user.is_authenticated:
            return response
        tenant_id = getattr(request, '_platform_activity_tenant_id', None)
        if tenant_id is None and not request.path.startswith(('/api/v1/platform/', '/api/v1/admin/')):
            return response
        day = timezone.localdate()
        key = f'platform:activity:{tenant_id}:{user.pk}:{day}'
        try:
            if not cache.get(key):
                from .models import PlatformUserActivity
                with transaction.atomic():
                    PlatformUserActivity.objects.get_or_create(user=user, tenant_id=tenant_id, day=day)
                    transaction.on_commit(lambda: cache.set(key, True, 86400))
        except (DatabaseError, RedisError, OSError):
            logger.warning('Platform activity observation could not be persisted.', extra={'request_id': getattr(request, '_request_id', '')})
        return response


@shared_task
def expire_platform_activity():
    if not getattr(settings, 'PLATFORM_ACTIVITY_ENABLED', False):
        return 0
    from .models import AdminAuditLog, PlatformUserActivity
    cutoff = timezone.localdate()-timedelta(days=settings.PLATFORM_ACTIVITY_RETENTION_DAYS)
    with transaction.atomic():
        ids = list(PlatformUserActivity.objects.filter(day__lt=cutoff).order_by('pk').values_list('pk', flat=True)[:10000])
        deleted, _ = PlatformUserActivity.objects.filter(pk__in=ids).delete()
        if deleted:
            AdminAuditLog.objects.create(action='PLATFORM_ACTIVITY_RETENTION_APPLIED', metadata={'deleted': deleted, 'cutoff': str(cutoff)})
    return deleted
