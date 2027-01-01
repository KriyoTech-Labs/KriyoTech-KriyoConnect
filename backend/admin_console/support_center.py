"""Customer-authored support records; separate from staff access to business data."""
import re
from datetime import timedelta
from celery import shared_task
from django.db import transaction
from django.db.models import Q
from django.core import signing
from django.utils.dateparse import parse_datetime
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from accounts.browser_sessions import NoStoreAuth
from accounts.models import Membership
from tenants.models import Tenant
from .models import AdminStaff, AdminAuditLog, PlatformSupportSLA, PlatformSupportTicket, PlatformSupportMessage, PlatformSupportEvent
from .platform_services import record
from .platform_views import PlatformView, page_response


def redact(text):
    return re.sub(r'(?i)\b(password|token|secret|credential|api[_ -]?key)\s*[:=]\s*\S+', r'\1=[REDACTED]', text)


def ticket_data(ticket):
    return {'id': str(ticket.pk), 'tenant_id': str(ticket.tenant_id), 'subject': ticket.subject,
            'category': ticket.category, 'priority': ticket.priority, 'status': ticket.status,
            'assigned_to': ticket.assigned_to_id, 'first_response_due_at': ticket.first_response_due_at,
            'resolution_due_at': ticket.resolution_due_at, 'first_response_at': ticket.first_response_at,
            'resolved_at': ticket.resolved_at, 'escalated_at': ticket.escalated_at, 'satisfaction': ticket.satisfaction,
            'created_at': ticket.created_at}


def conversation_page(request, ticket, customer=False):
    """Keyset pagination remains stable when replies arrive between reads."""
    rows = ticket.messages.all()
    if customer:
        rows = rows.filter(internal=False)
    scope = f'{ticket.pk}:{request.user.pk}:{"customer" if customer else "staff"}'
    cursor = request.query_params.get('messages_cursor')
    if cursor:
        try:
            data = signing.loads(cursor, salt='platform-support-messages', max_age=86400)
            before = parse_datetime(data['at'])
            if data['scope'] != scope or before is None or type(data['id']) is not int:
                raise ValueError
        except (signing.BadSignature, KeyError, TypeError, ValueError):
            raise serializers.ValidationError({'messages_cursor': 'Invalid or expired conversation cursor.'})
        rows = rows.filter(Q(created_at__lt=before) | Q(created_at=before, pk__lt=data['id']))
    fields = ['id', 'body', 'created_at'] if customer else ['id', 'body', 'internal', 'created_at', 'author_id']
    batch = list(rows.order_by('-created_at', '-pk').values(*fields)[:51])
    messages = batch[:50]
    next_cursor = None
    if len(batch) > 50:
        last = messages[-1]
        next_cursor = signing.dumps({'scope': scope, 'at': last['created_at'].isoformat(), 'id': last['id']}, salt='platform-support-messages')
    return {'messages': messages, 'messages_next_cursor': next_cursor}


def event_page(request, ticket, customer=False):
    rows = ticket.events.all()
    if customer:
        rows = rows.filter(internal=False)
    before = request.query_params.get('events_before')
    if before is not None:
        try:
            before = int(before)
            if not 0 < before <= 9223372036854775807:
                raise ValueError
        except (TypeError, ValueError):
            raise serializers.ValidationError({'events_before': 'A positive event identifier is required.'})
        rows = rows.filter(pk__lt=before)
    batch = list(rows.order_by('-pk').values('id', 'kind', 'before_status', 'after_status', 'created_at')[:51])
    return {'events': batch[:50], 'events_next_before': batch[49]['id'] if len(batch) > 50 else None}


class TicketCreateSerializer(serializers.Serializer):
    tenant_id = serializers.UUIDField(required=False)
    subject = serializers.CharField(max_length=200)
    category = serializers.SlugField(max_length=60, default='GENERAL')
    priority = serializers.ChoiceField(choices=['NORMAL', 'HIGH', 'CRITICAL'], default='NORMAL')
    body = serializers.CharField(max_length=12000)


class TicketUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=PlatformSupportTicket._meta.get_field('status').choices, required=False)
    assigned_to = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    body = serializers.CharField(max_length=12000, required=False)
    internal = serializers.BooleanField(default=False)
    reason = serializers.CharField(min_length=8, max_length=500)


@transaction.atomic
def create_ticket(request, tenant, data):
    now = timezone.now()
    policy = PlatformSupportSLA.objects.filter(priority=data['priority']).first()
    ticket = PlatformSupportTicket.objects.create(
        tenant=tenant, created_by=request.user, subject=redact(data['subject']), category=data['category'], priority=data['priority'],
        first_response_due_at=now+timedelta(minutes=policy.response_minutes) if policy else None,
        resolution_due_at=now+timedelta(minutes=policy.resolution_minutes) if policy else None)
    PlatformSupportMessage.objects.create(ticket=ticket, author=request.user, body=redact(data['body']))
    PlatformSupportEvent.objects.create(ticket=ticket, kind='CREATED', after_status=ticket.status)
    record(request, 'SUPPORT_TICKET_CREATED', ticket, tenant)
    return ticket


class Tickets(PlatformView):
    capabilities = {'GET': 'support.read', 'POST': 'support.manage'}

    def get(self, request):
        rows = PlatformSupportTicket.objects.filter(tenant__is_deleted=False).order_by('-created_at', '-pk')
        from .platform_views import filter_organization
        rows = filter_organization(request, rows)
        query = request.query_params.get('q', '')[:200]
        if query:
            rows = rows.filter(Q(subject__icontains=query) | Q(tenant__name__icontains=query))
        if request.query_params.get('status'):
            if request.query_params['status'] not in dict(PlatformSupportTicket._meta.get_field('status').choices):
                raise serializers.ValidationError('Unknown ticket status.')
            rows = rows.filter(status=request.query_params['status'])
        return page_response(request, rows, ticket_data)

    @extend_schema(request=TicketCreateSerializer)
    def post(self, request):
        form = TicketCreateSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        tenant = get_object_or_404(Tenant, pk=form.validated_data.get('tenant_id'), is_deleted=False)
        return Response(ticket_data(create_ticket(request, tenant, form.validated_data)), status=201)


class TicketDetail(PlatformView):
    capabilities = {'GET': 'support.read', 'PATCH': 'support.manage'}

    def get(self, request, ticket_id):
        ticket = get_object_or_404(PlatformSupportTicket, pk=ticket_id, tenant__is_deleted=False)
        record(request, 'SUPPORT_TICKET_VIEWED', ticket, ticket.tenant)
        return Response({**ticket_data(ticket), **conversation_page(request, ticket), **event_page(request, ticket)})

    @extend_schema(request=TicketUpdateSerializer)
    @transaction.atomic
    def patch(self, request, ticket_id):
        form = TicketUpdateSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        ticket = get_object_or_404(PlatformSupportTicket.objects.select_for_update(), pk=ticket_id, tenant__is_deleted=False)
        data = form.validated_data
        old_assignee = ticket.assigned_to_id
        if 'assigned_to' in data:
            assignee = get_object_or_404(AdminStaff, pk=data['assigned_to'], is_active=True, user__is_active=True) if data['assigned_to'] else None
            from .platform_access import capabilities_for
            if assignee and 'support.read' not in capabilities_for(assignee):
                raise serializers.ValidationError('Assignee must have support read capability.')
            ticket.assigned_to = assignee
        old_status = ticket.status
        status = data.get('status', ticket.status)
        transitions = {'OPEN': {'OPEN', 'IN_PROGRESS', 'WAITING', 'RESOLVED'}, 'IN_PROGRESS': {'IN_PROGRESS', 'WAITING', 'RESOLVED'},
                       'WAITING': {'WAITING', 'IN_PROGRESS', 'RESOLVED'}, 'RESOLVED': {'RESOLVED', 'IN_PROGRESS', 'CLOSED'}, 'CLOSED': {'CLOSED'}}
        if status not in transitions[ticket.status]:
            raise serializers.ValidationError('Ticket lifecycle transition is not allowed.')
        ticket.status = status
        if data.get('body'):
            PlatformSupportMessage.objects.create(ticket=ticket, author=request.user, body=redact(data['body']), internal=data['internal'])
            if not data['internal'] and not ticket.first_response_at:
                ticket.first_response_at = timezone.now()
        if status == 'RESOLVED' and old_status != status:
            ticket.resolved_at = timezone.now()
        elif status == 'IN_PROGRESS' and old_status == 'RESOLVED':
            ticket.resolved_at = None
        ticket.save()
        if old_status != status:
            PlatformSupportEvent.objects.create(ticket=ticket, kind='STATUS_CHANGED', before_status=old_status, after_status=status)
        if old_assignee != ticket.assigned_to_id:
            PlatformSupportEvent.objects.create(ticket=ticket, kind='ASSIGNED', internal=True)
        record(request, 'SUPPORT_TICKET_UPDATED', ticket, ticket.tenant, data['reason'], {'before_status': old_status, 'after_status': status})
        return Response(ticket_data(ticket))


class SLAInput(serializers.Serializer):
    priority = serializers.ChoiceField(choices=['NORMAL', 'HIGH', 'CRITICAL'])
    response_minutes = serializers.IntegerField(min_value=1, max_value=525600)
    resolution_minutes = serializers.IntegerField(min_value=1, max_value=525600)
    reason = serializers.CharField(min_length=8, max_length=500)

    def validate(self, data):
        if data['response_minutes'] > data['resolution_minutes']:
            raise serializers.ValidationError('Response deadline must not exceed resolution deadline.')
        return data


class SupportSLAs(PlatformView):
    capabilities = {'GET': 'support.read', 'PUT': 'support.manage'}

    def get(self, request):
        return Response(list(PlatformSupportSLA.objects.order_by('priority').values('priority', 'response_minutes', 'resolution_minutes')))

    @extend_schema(request=SLAInput)
    @transaction.atomic
    def put(self, request):
        form = SLAInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = dict(form.validated_data)
        reason, priority = data.pop('reason'), data.pop('priority')
        policy, _ = PlatformSupportSLA.objects.update_or_create(priority=priority, defaults=data)
        record(request, 'SUPPORT_SLA_CONFIGURED', policy, reason=reason, metadata={'priority': priority, **data})
        return Response({'priority': policy.priority, **data})


class SupportAssignees(PlatformView):
    capabilities = {'GET': 'support.read'}

    def get(self, request):
        from .platform_access import capabilities_for
        rows = AdminStaff.objects.filter(is_active=True, user__is_active=True).select_related('user').prefetch_related('platform_overrides').order_by('user__email')
        return Response([{'id': row.pk, 'name': row.user.get_full_name() or row.user.email}
                         for row in rows if 'support.read' in capabilities_for(row)])


class CustomerTickets(NoStoreAuth, APIView):
    permission_classes = [IsAuthenticated]

    def rows(self, request):
        membership = get_object_or_404(Membership, user=request.user, is_active=True, tenant__is_deleted=False,
                                       tenant__workspace_key=request.headers.get('X-Workspace', ''), branch_scope_enabled=False)
        rows = PlatformSupportTicket.objects.filter(tenant=membership.tenant)
        if membership.role != 'OWNER':
            rows = rows.filter(created_by=request.user)
        return membership, rows

    def get(self, request, ticket_id=None):
        _, rows = self.rows(request)
        if ticket_id:
            ticket = get_object_or_404(rows, pk=ticket_id)
            return Response({**ticket_data(ticket), **conversation_page(request, ticket, customer=True), **event_page(request, ticket, customer=True)})
        return page_response(request, rows.order_by('-created_at', '-pk'), ticket_data)

    @extend_schema(request=TicketCreateSerializer)
    def post(self, request, ticket_id=None):
        if ticket_id:
            from rest_framework.exceptions import MethodNotAllowed
            raise MethodNotAllowed('POST')
        membership, _ = self.rows(request)
        form = TicketCreateSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        return Response(ticket_data(create_ticket(request, membership.tenant, form.validated_data)), status=201)

    @transaction.atomic
    def patch(self, request, ticket_id=None):
        if ticket_id is None:
            from rest_framework.exceptions import MethodNotAllowed
            raise MethodNotAllowed('PATCH')
        _, rows = self.rows(request)
        ticket = get_object_or_404(rows.select_for_update(), pk=ticket_id)
        class Reply(serializers.Serializer):
            body = serializers.CharField(max_length=12000, required=False)
            satisfaction = serializers.IntegerField(min_value=1, max_value=5, required=False)
        form = Reply(data=request.data)
        form.is_valid(raise_exception=True)
        if not form.validated_data:
            raise serializers.ValidationError('A reply or satisfaction rating is required.')
        if form.validated_data.get('body'):
            if ticket.status == 'CLOSED':
                raise serializers.ValidationError('This ticket is closed.')
            PlatformSupportMessage.objects.create(ticket=ticket, author=request.user, body=redact(form.validated_data['body']))
        if 'satisfaction' in form.validated_data:
            if ticket.status not in {'RESOLVED', 'CLOSED'}:
                raise serializers.ValidationError('Ratings are accepted after resolution.')
            ticket.satisfaction = form.validated_data['satisfaction']
            ticket.save(update_fields=['satisfaction', 'updated_at'])
        record(request, 'CUSTOMER_SUPPORT_TICKET_UPDATED', ticket, ticket.tenant)
        return Response(ticket_data(ticket))


@shared_task
def escalate_support_tickets():
    now = timezone.now()
    due = PlatformSupportTicket.objects.exclude(status__in=['RESOLVED', 'CLOSED']).filter(escalated_at__isnull=True).filter(
        Q(first_response_at__isnull=True, first_response_due_at__lte=now) | Q(resolution_due_at__lte=now))
    count = 0
    for ticket in due.order_by('created_at')[:100]:
        with transaction.atomic():
            changed = PlatformSupportTicket.objects.filter(pk=ticket.pk, escalated_at__isnull=True).exclude(status__in=['RESOLVED', 'CLOSED']).filter(Q(first_response_at__isnull=True, first_response_due_at__lte=now) | Q(resolution_due_at__lte=now)).update(escalated_at=now)
            if changed:
                PlatformSupportEvent.objects.create(ticket=ticket, kind='SLA_BREACHED', internal=True)
                AdminAuditLog.objects.create(action='SUPPORT_SLA_BREACHED', tenant=ticket.tenant, object_type='PlatformSupportTicket', object_id=str(ticket.pk))
                count += 1
    return count
