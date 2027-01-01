"""Control-plane extensions; Tenant, Feature and billing models stay canonical."""
import uuid

from django.conf import settings
from django.db import models
from documents.storage import PrivateDocumentStorage
from .support_storage import attachment_path


class PlatformPermissionOverride(models.Model):
    staff = models.ForeignKey('admin_console.AdminStaff', on_delete=models.CASCADE, related_name='platform_overrides')
    capability = models.CharField(max_length=64)
    allowed = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['staff', 'capability'], name='unique_staff_capability')]


class SupportAccessSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    staff = models.ForeignKey('admin_console.AdminStaff', on_delete=models.PROTECT)
    tenant = models.ForeignKey('tenants.Tenant', on_delete=models.PROTECT)
    justification = models.CharField(max_length=500)
    expires_at = models.DateTimeField(db_index=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT)
    approved_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        indexes = [models.Index(fields=['tenant', 'staff', 'expires_at'], name='support_tenant_staff_expiry')]


class PlatformProvisionRequest(models.Model):
    staff = models.ForeignKey('admin_console.AdminStaff', on_delete=models.PROTECT)
    key = models.UUIDField()
    fingerprint = models.CharField(max_length=64)
    response = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['staff', 'key'], name='unique_staff_provision_key')]


class ApplicationMetadata(models.Model):
    feature = models.OneToOneField('admin_console.Feature', on_delete=models.CASCADE, related_name='application_metadata')
    version = models.CharField(max_length=40, blank=True)
    release_status = models.CharField(max_length=16, choices=[('STABLE', 'Stable'), ('BETA', 'Beta'), ('DEPRECATED', 'Deprecated')], default='STABLE')
    required_permissions = models.JSONField(default=list)
    configuration_schema = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)


class ApplicationDependency(models.Model):
    feature = models.ForeignKey('admin_console.Feature', on_delete=models.CASCADE, related_name='application_dependencies')
    requires = models.ForeignKey('admin_console.Feature', on_delete=models.PROTECT, related_name='application_dependents')

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['feature', 'requires'], name='unique_application_dependency'),
            models.CheckConstraint(condition=~models.Q(feature=models.F('requires')), name='application_no_self_dependency'),
        ]


class ApplicationConfiguration(models.Model):
    tenant = models.ForeignKey('tenants.Tenant', on_delete=models.CASCADE)
    feature = models.ForeignKey('admin_console.Feature', on_delete=models.PROTECT)
    configuration = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['tenant', 'feature'], name='unique_tenant_app_configuration')]


class PlanVersion(models.Model):
    plan = models.ForeignKey('admin_console.Plan', on_delete=models.PROTECT, related_name='versions')
    number = models.PositiveIntegerField()
    definition = models.JSONField()
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    published_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-number']
        constraints = [models.UniqueConstraint(fields=['plan', 'number'], name='unique_plan_version_number')]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValueError('Published plan versions are immutable.')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError('Published plan versions are immutable.')


class UsageEvent(models.Model):
    tenant = models.ForeignKey('tenants.Tenant', on_delete=models.PROTECT)
    metric = models.SlugField(max_length=60)
    event_key = models.UUIDField()
    quantity = models.PositiveBigIntegerField()
    period_start = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['tenant', 'metric', 'event_key'], name='unique_usage_event_key')]
        indexes = [models.Index(fields=['tenant', 'metric', 'period_start'], name='usage_event_tenant_period')]


class PlatformSupportSLA(models.Model):
    priority = models.CharField(max_length=12, unique=True, choices=[('NORMAL', 'Normal'), ('HIGH', 'High'), ('CRITICAL', 'Critical')])
    response_minutes = models.PositiveIntegerField()
    resolution_minutes = models.PositiveIntegerField()


class PlatformSupportTicket(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenants.Tenant', on_delete=models.PROTECT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='platform_support_tickets')
    subject = models.CharField(max_length=200)
    category = models.CharField(max_length=60, default='GENERAL')
    priority = models.CharField(max_length=12, choices=PlatformSupportSLA._meta.get_field('priority').choices, default='NORMAL')
    status = models.CharField(max_length=16, choices=[('OPEN', 'Open'), ('IN_PROGRESS', 'In progress'), ('WAITING', 'Waiting on customer'), ('RESOLVED', 'Resolved'), ('CLOSED', 'Closed')], default='OPEN')
    assigned_to = models.ForeignKey('admin_console.AdminStaff', null=True, blank=True, on_delete=models.PROTECT)
    first_response_due_at = models.DateTimeField(null=True, blank=True)
    resolution_due_at = models.DateTimeField(null=True, blank=True)
    first_response_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    escalated_at = models.DateTimeField(null=True, blank=True)
    satisfaction = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=['tenant', 'status', 'created_at'], name='platform_ticket_tenant_status')]
        constraints = [models.CheckConstraint(condition=models.Q(satisfaction__isnull=True) | models.Q(satisfaction__gte=1, satisfaction__lte=5), name='platform_ticket_rating_range')]


class PlatformSupportMessage(models.Model):
    ticket = models.ForeignKey(PlatformSupportTicket, on_delete=models.PROTECT, related_name='messages')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    body = models.TextField()
    internal = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)


class PlatformSupportEvent(models.Model):
    ticket = models.ForeignKey(PlatformSupportTicket, on_delete=models.PROTECT, related_name='events')
    kind = models.CharField(max_length=20, choices=[('CREATED', 'Created'), ('STATUS_CHANGED', 'Status changed'), ('ASSIGNED', 'Assignment changed'), ('SLA_BREACHED', 'SLA breached')])
    before_status = models.CharField(max_length=16, blank=True)
    after_status = models.CharField(max_length=16, blank=True)
    internal = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=['ticket', '-id'], name='platform_ticket_event_idx')]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError('Support events are append-only.')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError('Support events are append-only.')


class PlatformSupportAttachment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.ForeignKey(PlatformSupportTicket, on_delete=models.PROTECT, related_name='attachments')
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    private_file = models.FileField(storage=PrivateDocumentStorage('support'), upload_to=attachment_path, max_length=500)
    filename = models.CharField(max_length=255)
    media_type = models.CharField(max_length=60)
    size_bytes = models.PositiveIntegerField()
    checksum_sha256 = models.CharField(max_length=64)
    internal = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    retain_until = models.DateTimeField(db_index=True)
    purged_at = models.DateTimeField(null=True, blank=True)


class PlatformSetting(models.Model):
    key = models.CharField(max_length=60, primary_key=True)
    value = models.JSONField()
    updated_at = models.DateTimeField(auto_now=True)


class PlatformUserActivity(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    tenant = models.ForeignKey('tenants.Tenant', null=True, blank=True, on_delete=models.CASCADE)
    day = models.DateField(db_index=True)
    first_seen_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'tenant', 'day'], name='unique_user_tenant_activity_day'),
                       models.UniqueConstraint(fields=['user', 'day'], condition=models.Q(tenant__isnull=True), name='unique_platform_user_activity_day')]


class PlatformSupportArticle(models.Model):
    # HR KnowledgeBase contains private tenant AI context; never republish it.
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200)
    category = models.SlugField(max_length=60, default='GENERAL')
    body = models.TextField()
    published = models.BooleanField(default=False)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    updated_at = models.DateTimeField(auto_now=True)


class OrganizationGovernance(models.Model):
    tenant = models.OneToOneField('tenants.Tenant', primary_key=True, on_delete=models.PROTECT, related_name='platform_governance')
    revision = models.PositiveIntegerField(default=0)
    verification_status = models.CharField(max_length=12, default='PENDING', choices=[('PENDING', 'Pending'), ('VERIFIED', 'Verified'), ('REJECTED', 'Rejected')])
    verification_reference = models.CharField(max_length=200, blank=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT)
    verified_at = models.DateTimeField(null=True, blank=True)
    retention_days = models.PositiveIntegerField(default=365)
    legal_hold = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)


class OrganizationOffboarding(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenants.Tenant', on_delete=models.PROTECT, related_name='platform_offboardings')
    request_key = models.UUIDField()
    status = models.CharField(max_length=18, default='REQUESTED', choices=[('REQUESTED', 'Requested'), ('AUTHORIZED', 'Owner authorized'), ('RETAINED', 'Archived and retained'), ('ELIGIBLE', 'Retention elapsed'), ('CANCELLED', 'Cancelled')])
    reason = models.CharField(max_length=500)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    approved_at = models.DateTimeField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    retain_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['tenant', 'request_key'], name='unique_organization_offboarding_key'),
                       models.UniqueConstraint(fields=['tenant'], condition=models.Q(status__in=['REQUESTED', 'AUTHORIZED', 'RETAINED', 'ELIGIBLE']), name='unique_open_organization_offboarding')]


class SubscriptionTransition(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenants.Tenant', on_delete=models.PROTECT)
    subscription = models.ForeignKey('admin_console.Subscription', on_delete=models.PROTECT, related_name='platform_transitions')
    target_version = models.ForeignKey('admin_console.PlanVersion', on_delete=models.PROTECT)
    payment = models.OneToOneField('admin_console.Payment', null=True, blank=True, on_delete=models.PROTECT, related_name='platform_transition')
    request_key = models.UUIDField()
    fingerprint = models.CharField(max_length=64)
    source_plan_id = models.UUIDField()
    source_version_id = models.PositiveBigIntegerField(null=True, blank=True)
    source_period_end = models.DateTimeField(null=True, blank=True)
    billing_cycle = models.CharField(max_length=12)
    amount = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3)
    available_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    status = models.CharField(max_length=14, default='SCHEDULED', choices=[(value, value.title()) for value in ['SCHEDULED', 'CREATING', 'ORDERED', 'RECONCILE', 'APPLIED', 'HELD', 'CANCELLED']])
    hold_code = models.CharField(max_length=50, blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['tenant', 'request_key'], name='unique_subscription_transition_key'),
                       models.UniqueConstraint(fields=['subscription'], condition=models.Q(status__in=['SCHEDULED', 'CREATING', 'ORDERED', 'RECONCILE', 'HELD']), name='unique_pending_subscription_change')]


class PlatformIntegrationPolicy(models.Model):
    provider = models.CharField(max_length=60)
    tenant = models.ForeignKey('tenants.Tenant', null=True, blank=True, on_delete=models.PROTECT)
    available = models.BooleanField(default=True)
    requests_per_minute = models.PositiveIntegerField(default=0)
    revision = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['provider', 'tenant'], name='unique_tenant_integration_policy'),
                       models.UniqueConstraint(fields=['provider'], condition=models.Q(tenant__isnull=True), name='unique_global_integration_policy')]


class PlatformIntegrationCounter(models.Model):
    provider = models.CharField(max_length=60)
    tenant = models.ForeignKey('tenants.Tenant', on_delete=models.PROTECT)
    window = models.DateTimeField()
    used = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['provider', 'tenant', 'window'], name='unique_integration_rate_window')]
        indexes = [models.Index(fields=['window'], name='integration_counter_window')]


class PlatformUsageReservation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey('tenants.Tenant', on_delete=models.PROTECT)
    counter = models.ForeignKey('admin_console.TenantUsage', on_delete=models.PROTECT)
    event_key = models.UUIDField()
    capacity = models.PositiveBigIntegerField()
    actual_quantity = models.PositiveBigIntegerField(null=True, blank=True)
    status = models.CharField(max_length=12, default='RESERVED', choices=[('RESERVED', 'Reserved'), ('UNCERTAIN', 'Provider usage uncertain'), ('SETTLED', 'Settled')])
    evidence_reference = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['tenant', 'event_key'], name='unique_platform_usage_reservation')]
