"""Versioned platform API; business records are not returned by these views."""
import hashlib
import json
from datetime import timedelta

from django.conf import settings
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema, extend_schema_view, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from accounts.browser_sessions import NoStoreAuth
from accounts.models import Membership, User
from tenants.models import Tenant
from .models import (AdminAuditLog, AdminStaff, BillingInvoice, Feature, Plan, PlatformProvisionRequest,
                     SecurityAlert, Subscription, SupportAccessSession, SystemHealthIncident)
from .platform_access import CAPABILITIES, ROLE_CAPABILITIES, HasPlatformCapability, capabilities_for
from .permissions import IsAdminStaff
from .platform_serializers import (PaginationSerializer, ProvisionOrganizationSerializer, CapabilityChangeSerializer,
                                   SupportRequestSerializer, SupportDecisionSerializer)
from .platform_services import change_capability, decide_support, record, request_support, support_snapshot


def page_response(request, queryset, serialize):
    form = PaginationSerializer(data=request.query_params)
    form.is_valid(raise_exception=True)
    paginator = Paginator(queryset, form.validated_data['page_size'])
    page = paginator.get_page(form.validated_data['page'])
    return Response({'count': paginator.count, 'page': page.number,
                     'results': [serialize(row) for row in page.object_list]})


def filter_organization(request, rows, field='tenant_id'):
    value = request.query_params.get('tenant_id')
    if value:
        return rows.filter(**{field: serializers.UUIDField().run_validation(value)})
    return rows


@extend_schema(tags=['Platform administration'], responses=OpenApiTypes.OBJECT)
class PlatformView(NoStoreAuth, APIView):
    permission_classes = [HasPlatformCapability]


class Identity(PlatformView):
    # Identity is available to any verified active platform staff, even with no capabilities.
    permission_classes = [IsAdminStaff]

    def get(self, request):
        return Response({'email': request.user.email, 'role': request.admin_staff.role,
                         'capabilities': sorted(capabilities_for(request.admin_staff))})


class Overview(PlatformView):
    capabilities = {'GET': 'overview.read'}

    def get(self, request):
        tenants = Tenant.objects.filter(is_deleted=False)
        latest = Subscription.objects.filter(tenant_id=OuterRef('pk')).order_by('-created_at', '-pk')
        counts = dict(tenants.annotate(lifecycle=Subquery(latest.values('status')[:1]))
                      .values('lifecycle').annotate(total=Count('pk')).values_list('lifecycle', 'total'))
        activity = {'daily_active_users': None, 'monthly_active_users': None}
        if getattr(settings, 'PLATFORM_ACTIVITY_ENABLED', False):
            from .models import PlatformUserActivity
            today = timezone.localdate()
            rows = PlatformUserActivity.objects.filter(day__lte=today)
            activity = {'daily_active_users': rows.filter(day=today).values('user_id').distinct().count(),
                        'monthly_active_users': rows.filter(day__gte=today-timedelta(days=29)).values('user_id').distinct().count()}
        return Response({'organizations': tenants.count(), 'registered_users': User.objects.count(),
                         **activity, 'activity_collection_enabled': settings.PLATFORM_ACTIVITY_ENABLED,
                         'active': counts.get('ACTIVE', 0), 'trial': counts.get('TRIAL', 0),
                         'suspended': counts.get('SUSPENDED', 0),
                         'lifecycle': {key or 'UNASSIGNED': value for key, value in counts.items()},
                         'as_of': timezone.now(),
                         'unavailable_metrics': [key for key, value in activity.items() if value is None] + ['module_adoption',
                                                 'database_utilization', 'storage_utilization']})


@extend_schema_view(
    get=extend_schema(parameters=[PaginationSerializer, OpenApiParameter('q', str), OpenApiParameter('status', str)]),
    post=extend_schema(request=ProvisionOrganizationSerializer, parameters=[OpenApiParameter('Idempotency-Key', OpenApiTypes.UUID, location=OpenApiParameter.HEADER, required=True)]),
)
class Organizations(PlatformView):
    capabilities = {'GET': 'organizations.read', 'POST': 'organizations.provision'}

    def get(self, request):
        latest = Subscription.objects.filter(tenant_id=OuterRef('pk')).order_by('-created_at', '-pk')
        archived = serializers.BooleanField().run_validation(request.query_params.get('archived', False))
        rows = Tenant.objects.filter(is_deleted=archived).annotate(status=Subquery(latest.values('status')[:1]))
        query = request.query_params.get('q', '')[:200]
        if query:
            rows = rows.filter(Q(name__icontains=query) | Q(workspace_key__icontains=query))
        status = request.query_params.get('status')
        if status:
            if status not in Subscription.Status.values:
                raise serializers.ValidationError({'status': 'Unknown subscription lifecycle.'})
            rows = rows.filter(status=status)
        return page_response(request, rows.order_by('name', 'pk'), lambda row: {
            'id': str(row.pk), 'name': row.name, 'workspace_key': row.workspace_key,
            'status': row.status, 'archived': row.is_deleted, 'created_at': row.created_at})

    @transaction.atomic
    def post(self, request):
        # Adapt the established onboarding workflow, including invitation outbox,
        # rather than creating another organization/subscription implementation.
        form = ProvisionOrganizationSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        key_form = serializers.UUIDField()
        key = key_form.run_validation(request.headers.get('Idempotency-Key'))
        fingerprint = hashlib.sha256(json.dumps(request.data, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        operation, _ = PlatformProvisionRequest.objects.get_or_create(
            staff=request.admin_staff, key=key, defaults={'fingerprint': fingerprint})
        operation = PlatformProvisionRequest.objects.select_for_update().get(pk=operation.pk)
        if operation.fingerprint != fingerprint:
            return Response({'detail': 'Idempotency key already used with a different payload.'}, status=409)
        if operation.response:
            return Response(operation.response, status=200, headers={'Idempotency-Replayed': 'true'})
        from .views import CompanyListCreate
        response = CompanyListCreate().post(request)
        if response.status_code != 201:
            # Keep the key reserved for this payload; no tenant was provisioned.
            return response
        operation.response = json.loads(json.dumps(response.data, default=str))
        operation.save(update_fields=['response'])
        record(request, 'PLATFORM_ORGANIZATION_PROVISIONED', operation,
               metadata={'tenant_id': response.data['company']['id']})
        return response


class OrganizationSummary(PlatformView):
    capabilities = {'GET': 'organizations.read'}

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id)
        from .services import entitlements_for
        subscription = tenant.admin_subscriptions.select_related('plan').order_by('-created_at', '-pk').first()
        return Response({'id': str(tenant.pk), 'name': tenant.name, 'workspace_key': tenant.workspace_key, 'archived': tenant.is_deleted,
                         'subscription': {'id': str(subscription.pk), 'status': subscription.status,
                                          'cancel_at_period_end': subscription.cancel_at_period_end,
                                          'trial_ends_at': subscription.trial_ends_at, 'current_period_end': subscription.current_period_end,
                                          'plan': subscription.plan.name if 'billing.read' in capabilities_for(request.admin_staff) else None} if subscription else None,
                         'users': Membership.objects.filter(tenant=tenant, is_active=True).count(),
                         'branches': tenant.branches.filter(active=True).count(),
                         'entitlements': entitlements_for(tenant) if 'applications.read' in capabilities_for(request.admin_staff) else None})


class Applications(PlatformView):
    capabilities = {'GET': 'applications.read'}

    def get(self, request):
        rows = Feature.objects.select_related('application_metadata').prefetch_related('application_dependencies__requires').order_by('sort_order', 'key')
        query = request.query_params.get('q', '')[:200]
        if query:
            rows = rows.filter(Q(name__icontains=query) | Q(key__icontains=query) | Q(solution_name__icontains=query))
        from .application_api import application_data
        return page_response(request, rows, application_data)


class ProvisioningPlans(PlatformView):
    capabilities = {'GET': 'organizations.provision'}

    def get(self, request):
        return page_response(request, Plan.objects.filter(is_active=True).order_by('name', 'pk'), lambda row: {
            'id': str(row.pk), 'name': row.name, 'trial_days': row.trial_days, 'currency': row.currency})


class Billing(PlatformView):
    capabilities = {'GET': 'billing.read'}

    def get(self, request):
        rows = BillingInvoice.objects.filter(tenant__is_deleted=False).select_related('tenant').order_by('-created_at', '-pk')
        rows = filter_organization(request, rows)
        query = request.query_params.get('q', '')[:200]
        if query:
            rows = rows.filter(Q(invoice_number__icontains=query) | Q(tenant__name__icontains=query))
        return page_response(request, rows, lambda row: {
            'id': str(row.pk), 'organization': row.tenant.name, 'invoice_number': row.invoice_number,
            'status': row.status, 'total_minor_units': row.total_amount, 'due_date': row.due_date,
            'currency': row.currency})


class Plans(PlatformView):
    capabilities = {'GET': 'billing.read'}

    def get(self, request):
        rows = Plan.objects.order_by('name', 'pk')
        query = request.query_params.get('q', '')[:200]
        if query:
            rows = rows.filter(name__icontains=query)
        return page_response(request, rows, lambda row: {
            'id': str(row.pk), 'name': row.name, 'active': row.is_active,
            'currency': row.currency, 'monthly_minor_units': row.monthly_price,
            'annual_minor_units': row.annual_price, 'trial_days': row.trial_days})


class Security(PlatformView):
    capabilities = {'GET': 'security.read'}

    def get(self, request):
        rows = SecurityAlert.objects.order_by('-created_at', '-pk')
        query = request.query_params.get('q', '')[:100]
        if query:
            rows = rows.filter(alert_type__icontains=query)
        return page_response(request, rows, lambda row: {
            'id': str(row.pk), 'alert_type': row.alert_type, 'severity': row.severity,
            'resolved': row.is_resolved, 'created_at': row.created_at})


class Infrastructure(PlatformView):
    capabilities = {'GET': 'infrastructure.read'}

    def get(self, request):
        rows = SystemHealthIncident.objects.order_by('-started_at', '-pk')
        query = request.query_params.get('q', '')[:32]
        if query:
            rows = rows.filter(service__icontains=query)
        return page_response(request, rows, lambda row: {
            'id': row.pk, 'service': row.service, 'started_at': row.started_at,
            'recovered_at': row.recovered_at, 'status': 'RECOVERED' if row.recovered_at else 'OPEN'})


@extend_schema_view(patch=extend_schema(request=CapabilityChangeSerializer))
class Access(PlatformView):
    capabilities = {'GET': 'access.manage', 'PATCH': 'access.manage'}

    def get(self, request):
        return Response({'roles': {key: sorted(value) for key, value in ROLE_CAPABILITIES.items()},
                         'capabilities': sorted(CAPABILITIES),
                         'staff': [{'id': staff.pk, 'email': staff.user.email, 'role': staff.role,
                                    'active': staff.is_active, 'capabilities': sorted(capabilities_for(staff))}
                                   for staff in AdminStaff.objects.select_related('user').prefetch_related('platform_overrides').order_by('pk')]})

    def patch(self, request):
        form = CapabilityChangeSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        get_object_or_404(AdminStaff, pk=data['staff_id'])
        target = change_capability(request, data.pop('staff_id'), **data)
        return Response({'id': target.pk, 'capabilities': sorted(capabilities_for(target)), 'sessions_revoked': True})


def session_data(row):
    now = timezone.now()
    return {'id': str(row.pk), 'tenant_id': str(row.tenant_id), 'organization': row.tenant.name,
            'requested_by': row.staff.user.email,
            'justification': row.justification, 'expires_at': row.expires_at, 'read_only': True,
            'status': 'REVOKED' if row.revoked_at else 'EXPIRED' if row.expires_at <= now else
                      'APPROVED' if row.approved_at else 'PENDING'}


@extend_schema_view(post=extend_schema(request=SupportRequestSerializer))
class SupportSessions(PlatformView):
    capabilities = {'GET': 'support.request', 'POST': 'support.request'}

    def get(self, request):
        return page_response(request, SupportAccessSession.objects.filter(staff=request.admin_staff)
                             .select_related('tenant', 'staff__user'), session_data)

    def post(self, request):
        form = SupportRequestSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        tenant = get_object_or_404(Tenant, pk=data.pop('tenant_id'), is_deleted=False)
        return Response(session_data(request_support(request, tenant, **data)), status=201)


class SupportDetail(PlatformView):
    capabilities = {'GET': 'support.request', 'DELETE': 'support.request'}

    def get(self, request, session_id):
        session = get_object_or_404(SupportAccessSession.objects.select_related('tenant'), pk=session_id,
                                    staff=request.admin_staff)
        return Response(support_snapshot(request, session))

    def delete(self, request, session_id):
        session = get_object_or_404(SupportAccessSession, pk=session_id, staff=request.admin_staff)
        decide_support(request, session, False)
        return Response(status=204)


@extend_schema_view(
    get=extend_schema(tags=['Customer support consent'], parameters=[PaginationSerializer, OpenApiParameter('X-Workspace', str, location=OpenApiParameter.HEADER, required=True)], responses=OpenApiTypes.OBJECT),
    post=extend_schema(tags=['Customer support consent'], request=SupportDecisionSerializer, parameters=[OpenApiParameter('X-Workspace', str, location=OpenApiParameter.HEADER, required=True)], responses=OpenApiTypes.OBJECT),
)
class CustomerSupportConsent(NoStoreAuth, APIView):
    permission_classes = [IsAuthenticated]

    def membership(self, request):
        # Explicit workspace required; never select the first membership implicitly.
        return get_object_or_404(Membership.objects.select_related('tenant'), user=request.user,
                                 tenant__workspace_key=request.headers.get('X-Workspace', ''),
                                 tenant__is_deleted=False, role=Membership.Role.OWNER, is_active=True,
                                 branch_scope_enabled=False)

    def get(self, request):
        membership = self.membership(request)
        return page_response(request, SupportAccessSession.objects.filter(tenant=membership.tenant)
                             .select_related('tenant', 'staff__user'), session_data)

    def post(self, request):
        form = SupportDecisionSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        membership = self.membership(request)
        session = get_object_or_404(SupportAccessSession, pk=form.validated_data['session_id'], tenant=membership.tenant)
        return Response(session_data(decide_support(request, session, form.validated_data['approve'])))


class Audit(PlatformView):
    capabilities = {'GET': 'audit.read'}

    def get(self, request):
        rows = AdminAuditLog.objects.order_by('-created_at', '-pk')
        action = request.query_params.get('q', '')[:100]
        if action:
            rows = rows.filter(action__icontains=action)
        class Filters(serializers.Serializer):
            tenant_id = serializers.UUIDField(required=False)
            actor_id = serializers.UUIDField(required=False)
            start = serializers.DateField(required=False)
            end = serializers.DateField(required=False)
        form = Filters(data=request.query_params)
        form.is_valid(raise_exception=True)
        filters = form.validated_data
        if filters.get('start') and filters.get('end') and filters['start'] > filters['end']:
            raise serializers.ValidationError('The audit date range is reversed.')
        for key in ('tenant_id', 'actor_id'):
            if key in filters:
                rows = rows.filter(**{key: filters[key]})
        if 'start' in filters:
            rows = rows.filter(created_at__date__gte=filters['start'])
        if 'end' in filters:
            rows = rows.filter(created_at__date__lte=filters['end'])
        # Deliberate allowlist: legacy metadata and reasons may contain PII/secrets.
        return page_response(request, rows, lambda row: {
            'id': str(row.pk), 'action': row.action, 'actor_id': str(row.actor_id or ''),
            'actor_role': row.actor_role, 'tenant_id': str(row.tenant_id or ''),
            'resource_type': row.object_type, 'resource_id': row.object_id, 'created_at': row.created_at})
