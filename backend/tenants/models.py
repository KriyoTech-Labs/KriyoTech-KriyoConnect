import uuid

from django.db import models, transaction
from django.core.exceptions import ValidationError


class Tenant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    workspace_key = models.SlugField(max_length=80, unique=True)
    settings = models.JSONField(default=dict, blank=True)
    invoice_intake_token = models.CharField(max_length=64, unique=True, null=True, blank=True, default=None)
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    @transaction.atomic
    def save(self, *args, **kwargs):
        fields = kwargs.get('update_fields')
        check_identity = not self._state.adding and (fields is None or 'name' in fields or 'settings' in fields)
        previous = type(self).objects.filter(pk=self.pk).values('name', 'settings').first() if check_identity else None
        changed = previous and (previous['name'] != self.name or any(previous['settings'].get(key, '') != self.settings.get(key, '') for key in ('gstin', 'contact_email')))
        result = super().save(*args, **kwargs)
        if changed:
            # Legacy profile editors must not leave identity verification valid.
            from admin_console.models import OrganizationGovernance
            from django.db.models import F
            OrganizationGovernance.objects.filter(tenant=self, verification_status='VERIFIED').update(
                verification_status='PENDING', verification_reference='', verified_by=None, verified_at=None, revision=F('revision')+1)
        return result


class LegalCompany(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.PROTECT, related_name='legal_companies')
    name = models.CharField(max_length=200)
    code = models.SlugField(max_length=80)
    currency = models.CharField(max_length=3, default='INR')
    timezone = models.CharField(max_length=64, default='Asia/Kolkata')
    language = models.CharField(max_length=20, default='en')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['tenant', 'code'], name='unique_tenant_legal_company_code'),
                       models.UniqueConstraint(fields=['id', 'tenant'], name='unique_legal_company_tenant_identity')]

    @transaction.atomic
    def save(self, *args, **kwargs):
        from admin_console.platform_subscriptions import enforce_resource_budget
        Tenant.objects.select_for_update().get(pk=self.tenant_id)
        if not self._state.adding:
            previous = type(self).objects.filter(pk=self.pk).values('currency', 'tenant_id').first()
            if previous and previous['tenant_id'] != self.tenant_id:
                raise ValidationError('Legal companies cannot move between organizations.')
            previous_currency = previous['currency'] if previous else None
            if previous_currency and previous_currency != self.currency:
                from ledger.models import JournalEntry
                if JournalEntry.objects.filter(branch__legal_company_id=self.pk).exists():
                    raise ValidationError('A legal company with accounting entries cannot change currency without a reviewed migration.')
        if self.is_active and not type(self).objects.filter(pk=self.pk, tenant_id=self.tenant_id, is_active=True).exists():
            enforce_resource_budget(self.tenant_id, 'companies', type(self).objects.filter(tenant_id=self.tenant_id, is_active=True).exclude(pk=self.pk).count() + 1)
        return super().save(*args, **kwargs)


class Branch(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='branches')
    legal_company = models.ForeignKey(LegalCompany, on_delete=models.PROTECT, null=True, blank=True, related_name='branches')
    name = models.CharField(max_length=120)
    code = models.SlugField(max_length=80)
    active = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['tenant', 'code'], name='uniq_tenant_branch_code'),
            models.UniqueConstraint(
                fields=['tenant'], condition=models.Q(is_default=True), name='uniq_tenant_default_branch'
            ),
        ]
        indexes = [models.Index(fields=['tenant', 'active', 'name'])]

    def __str__(self):
        return f'{self.tenant.name} · {self.name}'

    @transaction.atomic
    def save(self, *args, **kwargs):
        Tenant.objects.select_for_update().get(pk=self.tenant_id)
        fields = kwargs.get('update_fields')
        if not self._state.adding and (fields is None or 'legal_company' in fields or 'code' in fields or 'tenant' in fields):
            old = type(self).objects.filter(pk=self.pk).values('legal_company_id', 'code', 'tenant_id').first()
            if old and old['tenant_id'] != self.tenant_id:
                raise ValidationError('Branches cannot move between organizations.')
            if old and (old['legal_company_id'] != self.legal_company_id or old['code'] != self.code):
                from ledger.models import Account, FiscalPeriod, JournalEntry
                if any(model.objects.filter(branch_id=self.pk).exists() for model in (Account, FiscalPeriod, JournalEntry)):
                    raise ValidationError('A branch with accounting records cannot change legal company or code. Use a reviewed accounting migration.')
        if self.legal_company_id and not LegalCompany.objects.filter(pk=self.legal_company_id, tenant_id=self.tenant_id).exists():
            raise ValidationError('A branch legal company must belong to the same tenant.')
        if self.active and not type(self).objects.filter(pk=self.pk, tenant_id=self.tenant_id, active=True).exists():
            from admin_console.platform_subscriptions import enforce_resource_budget
            enforce_resource_budget(self.tenant_id, 'branches', type(self).objects.filter(tenant_id=self.tenant_id, active=True).exclude(pk=self.pk).count() + 1)
        return super().save(*args, **kwargs)


def default_branch_for(tenant_id):
    existing = Branch.objects.filter(tenant_id=tenant_id, is_default=True).first()
    if existing:
        return existing
    branch, _ = Branch.objects.get_or_create(
        tenant_id=tenant_id,
        code='main',
        defaults={'name': 'Main branch', 'active': True, 'is_default': True},
    )
    if not branch.is_default and not Branch.objects.filter(tenant_id=tenant_id, is_default=True).exists():
        branch.is_default = True
        branch.save(update_fields=['is_default'])
    return branch


class ProductBrandProfile(models.Model):
    """Schema-local presentation overrides. Does not contain deployment identity or secrets."""

    key = models.CharField(primary_key=True, max_length=80, default='brand')
    values = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)
