import uuid

from django.db import models, transaction

from accounts.models import User
from tenants.models import Tenant


def tenant_document_path(instance, filename):
    from partners.context import current_schema

    prefix = '' if current_schema() == 'public' else f'resellers/{current_schema()}/'
    return f'{prefix}{instance.tenant_id}/{instance.id}/{filename}'


class Document(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE)
    file = models.FileField(upload_to=tenant_document_path, max_length=512)
    filename = models.CharField(max_length=255)
    media_type = models.CharField(max_length=100)
    checksum_sha256 = models.CharField(max_length=64, db_index=True)
    size_bytes = models.PositiveBigIntegerField()
    uploaded_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    @transaction.atomic
    def save(self, *args, **kwargs):
        Tenant.objects.select_for_update().get(pk=self.tenant_id)
        from admin_console.platform_subscriptions import enforce_resource_budget, tracked_storage_bytes
        if self._state.adding or not type(self).objects.filter(pk=self.pk, tenant_id=self.tenant_id, size_bytes=self.size_bytes).exists():
            enforce_resource_budget(self.tenant_id, 'storage_bytes', tracked_storage_bytes(self.tenant_id, exclude=self.pk)+self.size_bytes)
        if self._state.adding:
            from admin_console.platform_subscriptions import meter_operation
            meter_operation(self.tenant_id, 'documents', self.pk, 1)
        return super().save(*args, **kwargs)
