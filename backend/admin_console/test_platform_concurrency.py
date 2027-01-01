"""Real PostgreSQL races; SQLite cannot establish row-lock correctness."""
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest
from django.db import connection, close_old_connections, DatabaseError, transaction
from rest_framework.exceptions import PermissionDenied
from .models import PlatformUsageReservation, TenantUsage, PlatformIntegrationPolicy, PlatformIntegrationCounter, PlatformSupportEvent
from .usage_reservations import reserve_ai_capacity, settle_ai_capacity
from .integration_registry import reserve_integration_call, IntegrationPolicyDenied
from .test_platform_subscriptions import contract
from .test_runtime_quotas import limits

pytestmark = pytest.mark.django_db(transaction=True)


def race(*actions):
    if connection.vendor != 'postgresql':
        pytest.skip('Requires PostgreSQL row locks.')
    gate = Barrier(len(actions))
    def run(action):
        close_old_connections()
        try:
            gate.wait(timeout=10)
            return action()
        finally:
            close_old_connections()
    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        futures = [pool.submit(run, action) for action in actions]
        return [future.result(timeout=25) for future in futures]


def test_two_ai_reservations_cannot_oversubscribe_same_budget(contract):
    if connection.vendor != 'postgresql':
        pytest.skip('Requires PostgreSQL row locks.')
    limits(contract, {'ai_tokens': 100})
    tenant = contract[3]
    def reserve():
        try:
            reserve_ai_capacity(tenant.pk, uuid.uuid4(), 70)
            return 'reserved'
        except PermissionDenied:
            return 'denied'
    assert sorted(race(reserve, reserve)) == ['denied', 'reserved']
    assert TenantUsage.objects.get(tenant=tenant, metric='ai_tokens').reserved_count == 70
    assert PlatformUsageReservation.objects.filter(tenant=tenant).count() == 1


def test_retrying_same_usage_settlement_releases_capacity_once(contract):
    if connection.vendor != 'postgresql':
        pytest.skip('Requires PostgreSQL row locks.')
    limits(contract, {'ai_tokens': 100})
    tenant = contract[3]
    reservation = reserve_ai_capacity(tenant.pk, uuid.uuid4(), 80)
    def settle():
        return settle_ai_capacity(reservation.pk, 30).status
    assert race(settle, settle) == ['SETTLED', 'SETTLED']
    counter = TenantUsage.objects.get(tenant=tenant, metric='ai_tokens')
    assert counter.used_count == 30 and counter.reserved_count == 0


def test_concurrent_integration_calls_reserve_one_last_slot(contract):
    if connection.vendor != 'postgresql':
        pytest.skip('Requires PostgreSQL row locks.')
    tenant = contract[3]
    PlatformIntegrationPolicy.objects.create(provider='ai.nvidia', requests_per_minute=1)
    def reserve():
        try:
            reserve_integration_call('ai.nvidia', tenant)
            return 'reserved'
        except IntegrationPolicyDenied:
            return 'denied'
    assert sorted(race(reserve, reserve)) == ['denied', 'reserved']
    assert PlatformIntegrationCounter.objects.get(tenant=tenant, provider='ai.nvidia').used == 1


def test_postgres_support_timeline_is_append_only(contract):
    if connection.vendor != 'postgresql':
        pytest.skip('Requires migrated PostgreSQL trigger.')
    with connection.cursor() as cursor:
        cursor.execute("SELECT EXISTS(SELECT 1 FROM pg_trigger WHERE tgname='platform_support_event_no_mutation')")
        if not cursor.fetchone()[0]:
            pytest.skip('Requires real support timeline migration.')
    client, _, _, tenant, _, _ = contract
    response = client.post('/api/v1/platform/tickets', {'tenant_id': str(tenant.pk), 'subject': 'Timeline guard', 'body': 'Synthetic support request'}, format='json')
    row = PlatformSupportEvent.objects.get(ticket_id=response.data['id'])
    with pytest.raises(DatabaseError, match='append-only'), transaction.atomic():
        PlatformSupportEvent.objects.filter(pk=row.pk).update(after_status='CLOSED')
    with pytest.raises(DatabaseError, match='append-only'), transaction.atomic():
        PlatformSupportEvent.objects.filter(pk=row.pk).delete()
