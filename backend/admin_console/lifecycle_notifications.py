"""Opt-in reviewed templates and bounded in-app lifecycle delivery."""
from datetime import timedelta
from string import Template
from celery import shared_task
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from accounts.models import Membership
from notifications.models import Notification, NotificationPreference
from tenants.models import Tenant
from .data_management import require_recent_mfa
from .models import NotificationTemplate, PlatformSetting, Subscription, AdminAuditLog
from .platform_services import record
from .platform_views import PlatformView, page_response, filter_organization

CATALOG = {
    'trial-ending': ('TRIAL_ENDING', 'Trial ending for ${organization}', 'Your trial ends on ${deadline}. Contact your organization administrator to review the subscription.'),
    'renewal-due': ('SUBSCRIPTION_CHANGE', 'Subscription period ending for ${organization}', 'Your current subscription period ends on ${deadline}. Review your renewal or cancellation arrangements.'),
    'payment-action': ('BILLING_ALERT', 'Subscription action required for ${organization}', 'Your subscription requires attention. Contact your billing administrator to review the account.'),
    'onboarding': ('CUSTOM', 'Welcome to ${organization}', 'Your organization workspace ${workspace} is ready for onboarding. Contact your administrator for access and configuration.'),
}


def checked_text(value):
    template = Template(value)
    if not template.is_valid() or set(template.get_identifiers()) - {'organization', 'deadline', 'workspace'}:
        raise serializers.ValidationError('Use only ${organization}, ${deadline} and ${workspace}; $$ escapes a dollar sign.')
    if '{{' in value or '{%' in value:
        raise serializers.ValidationError('Executable template syntax is not supported.')
    return template


def template_data(key, row=None):
    default = CATALOG[key]
    return {'key': key, 'title': row.title_template if row else default[1],
            'body': row.body_template if row else default[2], 'enabled': bool(row and row.is_active),
            'updated_at': row.updated_at if row else None, 'channel': 'IN_APP'}


class TemplateInput(serializers.Serializer):
    key = serializers.ChoiceField(choices=list(CATALOG))
    title = serializers.CharField(max_length=200)
    body = serializers.CharField(max_length=4000)
    enabled = serializers.BooleanField()
    expected_updated_at = serializers.DateTimeField(allow_null=True)
    reason = serializers.CharField(min_length=8, max_length=500)
    confirm = serializers.BooleanField()

    def validate(self, data):
        checked_text(data['title'])
        checked_text(data['body'])
        return data


class LifecycleTemplates(PlatformView):
    capabilities = {'GET': 'notifications.read', 'PUT': 'notifications.manage'}

    def get(self, request):
        rows = {row.name.removeprefix('platform-lifecycle-'): row for row in NotificationTemplate.objects.filter(name__in=['platform-lifecycle-'+key for key in CATALOG])}
        return Response([template_data(key, rows.get(key)) for key in CATALOG])

    @extend_schema(request=TemplateInput)
    @transaction.atomic
    def put(self, request):
        require_recent_mfa(request)
        form = TemplateInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        if not data['confirm']:
            raise serializers.ValidationError('Confirm the reviewed customer-facing template.')
        # A stable row serializes first-time creation as well as updates.
        lock, _ = PlatformSetting.objects.get_or_create(key='lifecycle-template-lock', defaults={'value': {}})
        PlatformSetting.objects.select_for_update().get(pk=lock.pk)
        row = NotificationTemplate.objects.filter(name='platform-lifecycle-'+data['key']).first()
        if (row.updated_at if row else None) != data['expected_updated_at']:
            return Response({'detail': 'The template changed. Reload before saving.'}, status=409)
        row, _ = NotificationTemplate.objects.update_or_create(name='platform-lifecycle-'+data['key'], defaults={
            'type': CATALOG[data['key']][0], 'title_template': data['title'], 'body_template': data['body'],
            'default_channel': 'IN_APP', 'default_channels': ['IN_APP'], 'is_active': data['enabled'],
            'action_url_template': '', 'action_label_template': '', 'created_by': request.user})
        record(request, 'LIFECYCLE_TEMPLATE_REVIEWED', row, reason=data['reason'], metadata={'key': data['key'], 'enabled': data['enabled']})
        return Response(template_data(data['key'], row))


class LifecycleDeliveries(PlatformView):
    capabilities = {'GET': 'notifications.read'}

    def get(self, request):
        rows = filter_organization(request, Notification.objects.filter(payload__category='subscription_lifecycle')).order_by('-created_at', '-pk')
        return page_response(request, rows, lambda row: {'id': str(row.pk), 'tenant_id': str(row.tenant_id),
            'status': row.status, 'template': row.payload.get('template'), 'created_at': row.created_at, 'channel': row.channel})


@shared_task
def deliver_lifecycle_notifications():
    now = timezone.now()
    templates = {key: NotificationTemplate.objects.filter(name='platform-lifecycle-'+key, is_active=True).first() for key in CATALOG}
    if not any(templates.values()):
        return {'delivered': 0, 'suppressed': 0, 'organizations': 0}
    sent, suppressed, processed = 0, 0, 0
    # The cursor advances past already-notified organizations, avoiding starvation.
    with transaction.atomic():
        state, _ = PlatformSetting.objects.get_or_create(key='lifecycle-delivery-cursor', defaults={'value': ''})
        state = PlatformSetting.objects.select_for_update().get(pk=state.pk)
        rows = Tenant.objects.filter(is_deleted=False).order_by('pk')
        if state.value:
            try:
                import uuid
                rows = rows.filter(pk__gt=uuid.UUID(str(state.value)))
            except ValueError:
                state.value = ''
        candidates = list(rows.values_list('pk', flat=True)[:100])
        for tenant_id in candidates:
            tenant = Tenant.objects.select_for_update().get(pk=tenant_id)
            if tenant.is_deleted:
                continue
            sub = Subscription.objects.filter(tenant=tenant).order_by('-created_at', '-pk').first()
            processed += 1
            if not sub:
                continue
            events = []
            if sub.status == 'TRIAL' and sub.trial_ends_at and now < sub.trial_ends_at <= now+timedelta(days=3):
                events.append(('trial-ending', sub.trial_ends_at.isoformat()))
            if sub.status == 'ACTIVE' and sub.current_period_end and now < sub.current_period_end <= now+timedelta(days=7):
                events.append(('renewal-due', sub.current_period_end.isoformat()))
            if sub.status in ['PAST_DUE', 'GRACE_PERIOD']:
                events.append(('payment-action', sub.current_period_end.isoformat() if sub.current_period_end else sub.created_at.isoformat()))
            if sub.status in ['ONBOARDING', 'TRIAL'] and sub.created_at >= now-timedelta(days=7):
                events.append(('onboarding', sub.created_at.isoformat()))
            owners = Membership.objects.filter(tenant=tenant, role='OWNER', is_active=True, user__is_active=True,
                                               branch_scope_enabled=False, user__admin_staff_profile__isnull=True)
            for key, deadline in events:
                template = templates[key]
                if not template:
                    continue
                try:
                    title = checked_text(template.title_template).substitute(organization=tenant.name, workspace=tenant.workspace_key, deadline=deadline)
                    body = checked_text(template.body_template).substitute(organization=tenant.name, workspace=tenant.workspace_key, deadline=deadline)
                except (serializers.ValidationError, ValueError):
                    continue  # Invalid legacy/operator template never executes.
                delivery_key = f'{sub.pk}:{key}:{deadline}'
                # One owner notice per event, with a hard batch bound on recipients.
                notified = Notification.objects.filter(tenant=tenant, recipient_id=OuterRef('user_id'), payload__lifecycle_key=delivery_key)
                pending = owners.annotate(notified=Exists(notified)).filter(notified=False)
                for owner in pending.order_by('pk')[:100]:
                    preferences = NotificationPreference.objects.filter(tenant=tenant, user_id=owner.user_id).values_list('preferences', flat=True).first() or {}
                    allowed = not isinstance(preferences, dict) or preferences.get('subscription_lifecycle', True) is not False
                    Notification.objects.create(tenant=tenant, recipient_id=owner.user_id, channel='IN_APP', status='DELIVERED' if allowed else 'SUPPRESSED',
                        payload={'category': 'subscription_lifecycle', 'template': key, 'lifecycle_key': delivery_key,
                                 'title': title[:200] if allowed else '', 'body': body if allowed else '', 'link': '/notifications'})
                    sent += int(allowed)
                    suppressed += int(not allowed)
        state.value = str(candidates[-1]) if len(candidates) == 100 else ''
        state.save(update_fields=['value', 'updated_at'])
        if sent or suppressed:
            AdminAuditLog.objects.create(action='LIFECYCLE_NOTIFICATION_BATCH', metadata={'delivered': sent, 'suppressed': suppressed, 'organizations': processed})
    return {'delivered': sent, 'suppressed': suppressed, 'organizations': processed}
