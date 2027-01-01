"""Serialization and normal-ORM write guards for the shared ledger.

Raw SQL, Django's base manager and database-owner access remain privileged
maintenance paths. They are not substitutes for the posting services.
"""
from contextlib import contextmanager

from django.core.exceptions import ValidationError
from django.db import models, transaction


class LedgerQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError('Bulk ledger updates are disabled; use the journal or fiscal-period service.')

    def bulk_update(self, *args, **kwargs):
        raise ValidationError('Bulk ledger updates are disabled; use individually validated writes.')

    def bulk_create(self, *args, **kwargs):
        raise ValidationError('Bulk ledger creation is disabled; use individually validated drafts.')

    def delete(self):
        count, labels = 0, {}
        with transaction.atomic(using=self.db):
            for row in self.order_by('pk'):
                deleted, detail = row.delete(using=self.db)
                count += deleted
                for label, number in detail.items():
                    labels[label] = labels.get(label, 0) + number
        return count, labels


def lock_books(tenant_id, using='default'):
    """Caller must be atomic. Also serializes a first period or first number."""
    from tenants.models import Tenant

    tenant = Tenant.objects.using(using).select_for_update().get(pk=tenant_id)
    if tenant.is_deleted:
        raise ValidationError('The workspace is archived.')
    return tenant


@contextmanager
def locked_record(record, using=None):
    using = using or record._state.db or 'default'
    manager = type(record)._base_manager.using(using)
    # A newly constructed instance can still target an existing primary key.
    previous = manager.filter(pk=record.pk).first()
    tenant_id = previous.tenant_id if previous else record.tenant_id
    with transaction.atomic(using=using):
        lock_books(tenant_id, using)
        previous = manager.select_for_update().filter(pk=record.pk).first()
        if previous and previous.tenant_id != record.tenant_id:
            raise ValidationError('Ledger records cannot move between tenants.')
        yield previous, using


def validate_branch(record, using):
    from tenants.models import Branch

    if record.branch_id and not Branch.objects.using(using).filter(
        pk=record.branch_id, tenant_id=record.tenant_id, active=True,
    ).exists():
        raise ValidationError('Use an active branch in the journal workspace.')
