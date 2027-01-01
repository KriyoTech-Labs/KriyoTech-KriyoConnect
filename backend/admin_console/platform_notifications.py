"""Scheduled, bounded, idempotent delivery through the existing notification inbox."""
from celery import shared_task
from django.db import transaction
from django.db.models import Exists, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from accounts.models import Membership
from tenants.models import Tenant
from notifications.models import Notification, NotificationPreference
from .models import AdminAuditLog, Announcement, Feature, Subscription
from .platform_services import record
from .platform_views import PlatformView, page_response


def announcement_targets(announcement):
    latest = Subscription.objects.filter(tenant_id=OuterRef('pk')).order_by('-created_at', '-pk')
    rows = Tenant.objects.filter(is_deleted=False).annotate(
        platform_plan=Subquery(latest.values('plan__slug')[:1]), platform_status=Subquery(latest.values('status')[:1]))
    if announcement.audience in {'ACTIVE', 'TRIAL'}:
        rows = rows.filter(platform_status=announcement.audience)
    elif announcement.audience == 'PAST_DUE':
        rows = rows.filter(platform_status__in=['PAST_DUE', 'GRACE_PERIOD'])
    elif announcement.audience == 'SPECIFIC_PLANS':
        rows = rows.filter(platform_plan__in=announcement.target_plans)
    elif announcement.audience == 'SPECIFIC_TENANTS':
        rows = rows.filter(pk__in=announcement.target_tenant_ids)
    elif announcement.audience != 'ALL':
        return rows.none()
    if announcement.target_industries:
        rows = rows.filter(settings__industry__in=announcement.target_industries)
    return rows


@transaction.atomic
def deliver_announcement(announcement_id, batch_size=200):
    announcement = Announcement.objects.select_for_update().get(pk=announcement_id)
    now = timezone.now()
    if announcement.delivery_completed_at:
        return {'delivered': 0, 'suppressed': 0, 'completed': True}
    if not announcement.is_active or announcement.publish_at > now or announcement.expires_at and announcement.expires_at <= now:
        raise serializers.ValidationError('The announcement is not in an active publication window.')
    notified = Notification.objects.filter(tenant_id=OuterRef('tenant_id'), recipient_id=OuterRef('user_id'), payload__announcement_id=str(announcement.pk))
    targets = Membership.objects.filter(tenant__in=announcement_targets(announcement), is_active=True, user__is_active=True,
                                        branch_scope_enabled=False).annotate(already_notified=Exists(notified)).filter(already_notified=False).select_related('tenant').order_by('pk')
    sent, suppressed, decisions = 0, 0, {}
    for membership in targets[:max(1, min(1000, batch_size))]:
        preferences = NotificationPreference.objects.filter(tenant=membership.tenant, user_id=membership.user_id).values_list('preferences', flat=True).first() or {}
        if not isinstance(preferences, dict):
            preferences = {}
        allowed = preferences.get('announcements', True) is not False
        if announcement.target_applications:
            from .services import entitlements_for
            if membership.tenant_id not in decisions:
                decisions[membership.tenant_id] = entitlements_for(membership.tenant)['features']
            allowed = allowed and all(decisions[membership.tenant_id].get(key, {}).get('enabled') for key in announcement.target_applications)
        link = announcement.action_url if announcement.action_url.startswith('/') and not announcement.action_url.startswith('//') else '/notifications'
        Notification.objects.create(tenant=membership.tenant, recipient_id=membership.user_id, channel='IN_APP', status='DELIVERED' if allowed else 'SUPPRESSED',
            payload={'announcement_id': str(announcement.pk), 'category': 'announcement', 'title': announcement.title if allowed else '',
                     'body': announcement.body if allowed else '', 'priority': announcement.priority, 'link': link})
        sent += int(allowed)
        suppressed += int(not allowed)
    completed = not targets.exists()
    if completed:
        announcement.delivery_completed_at = now
        announcement.save(update_fields=['delivery_completed_at', 'updated_at'])
    AdminAuditLog.objects.create(action='ANNOUNCEMENT_DELIVERY_BATCH', object_type='Announcement', object_id=str(announcement.pk),
                                 metadata={'delivered': sent, 'suppressed': suppressed, 'completed': completed})
    return {'delivered': sent, 'suppressed': suppressed, 'completed': completed}


class AnnouncementInput(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    body = serializers.CharField(max_length=12000)
    audience = serializers.ChoiceField(choices=['ALL', 'ACTIVE', 'TRIAL', 'PAST_DUE', 'SPECIFIC_PLANS', 'SPECIFIC_TENANTS'], default='ALL')
    priority = serializers.ChoiceField(choices=Announcement.Priority.choices, default='INFO')
    target_plans = serializers.ListField(child=serializers.SlugField(), default=list, max_length=100)
    target_tenant_ids = serializers.ListField(child=serializers.UUIDField(), default=list, max_length=1000)
    target_industries = serializers.ListField(child=serializers.CharField(max_length=80), default=list, max_length=100)
    target_applications = serializers.ListField(child=serializers.SlugField(), default=list, max_length=100)
    publish_at = serializers.DateTimeField(default=timezone.now)
    expires_at = serializers.DateTimeField(allow_null=True, default=None)
    is_active = serializers.BooleanField(default=True)
    action_url = serializers.RegexField(r'^/(?!/)[^\\\x00-\x1f]*$', default='/notifications')
    reason = serializers.CharField(min_length=8, max_length=500)

    def validate(self, data):
        if data['expires_at'] and data['expires_at'] <= data['publish_at']:
            raise serializers.ValidationError('Expiry must be later than publication.')
        if data['audience'] == 'SPECIFIC_PLANS' and not data['target_plans'] or data['audience'] == 'SPECIFIC_TENANTS' and not data['target_tenant_ids']:
            raise serializers.ValidationError('Choose targets for the selected audience.')
        if Feature.objects.filter(key__in=data['target_applications'], is_active=True).count() != len(set(data['target_applications'])):
            raise serializers.ValidationError('Choose existing active application identifiers.')
        data['target_tenant_ids'] = [str(value) for value in data['target_tenant_ids']]
        return data


class Announcements(PlatformView):
    capabilities = {'GET': 'notifications.read', 'POST': 'notifications.manage'}

    def get(self, request):
        rows = Announcement.objects.order_by('-publish_at', '-pk')
        if request.query_params.get('q'):
            rows = rows.filter(title__icontains=request.query_params['q'][:200])
        return page_response(request, rows, lambda row: {'id': str(row.pk), 'title': row.title, 'body': row.body,
            'audience': row.audience, 'priority': row.priority, 'active': row.is_active, 'publish_at': row.publish_at,
            'expires_at': row.expires_at, 'delivery_completed_at': row.delivery_completed_at})

    @extend_schema(request=AnnouncementInput)
    @transaction.atomic
    def post(self, request):
        form = AnnouncementInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = dict(form.validated_data)
        reason = data.pop('reason')
        announcement = Announcement.objects.create(created_by=request.user, **data)
        record(request, 'ANNOUNCEMENT_SCHEDULED', announcement, reason=reason,
               metadata={'audience': announcement.audience, 'publish_at': str(announcement.publish_at)})
        return Response({'id': str(announcement.pk), 'publish_at': announcement.publish_at}, status=201)


class AnnouncementDeliveries(PlatformView):
    capabilities = {'GET': 'notifications.read', 'POST': 'notifications.manage'}

    def get(self, request, announcement_id):
        get_object_or_404(Announcement, pk=announcement_id)
        rows = Notification.objects.filter(payload__announcement_id=str(announcement_id)).order_by('-created_at', '-pk')
        return page_response(request, rows, lambda row: {'id': str(row.pk), 'tenant_id': str(row.tenant_id),
                                                       'recipient_id': str(row.recipient_id), 'status': row.status, 'created_at': row.created_at})

    @transaction.atomic
    def post(self, request, announcement_id):
        reason = serializers.CharField(min_length=8, max_length=500).run_validation(request.data.get('reason'))
        announcement = get_object_or_404(Announcement, pk=announcement_id)
        result = deliver_announcement(announcement.pk)
        record(request, 'ANNOUNCEMENT_DELIVERY_REQUESTED', announcement, reason=reason, metadata=result)
        return Response(result)


@shared_task
def deliver_due_announcements():
    now = timezone.now()
    ids = Announcement.objects.filter(is_active=True, publish_at__lte=now, delivery_completed_at__isnull=True).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now)).order_by('publish_at').values_list('pk', flat=True)[:5]
    return sum(deliver_announcement(pk)['delivered'] for pk in ids)
