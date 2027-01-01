from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from accounts.models import User, Membership
from .models import AdminStaff
from .platform_services import record
from .platform_views import PlatformView, page_response


class AccountAction(serializers.Serializer):
    user_id = serializers.UUIDField()
    action = serializers.ChoiceField(choices=['activate', 'suspend', 'revoke_sessions'])
    reason = serializers.CharField(min_length=8, max_length=500)


class GlobalUsers(PlatformView):
    capabilities = {'GET': 'users.read', 'PATCH': 'users.manage'}

    def get(self, request):
        from .platform_views import filter_organization
        memberships = Membership.objects.select_related('tenant').order_by('tenant__name', 'pk')
        scope = serializers.UUIDField().run_validation(request.query_params['tenant_id']) if request.query_params.get('tenant_id') else None
        if scope:
            memberships = memberships.filter(tenant_id=scope)
        rows = User.objects.select_related('admin_staff_profile').annotate(
            membership_count=Count('memberships', filter=Q(memberships__tenant_id=scope) if scope else Q())
        ).prefetch_related(Prefetch('memberships', queryset=memberships[:20], to_attr='platform_memberships')).order_by('email', 'pk')
        rows = filter_organization(request, rows, 'memberships__tenant_id').distinct()
        if request.query_params.get('q'):
            query = request.query_params['q'][:200]
            rows = rows.filter(Q(email__icontains=query) | Q(first_name__icontains=query) | Q(last_name__icontains=query))
        return page_response(request, rows, lambda row: {
            'id': str(row.pk), 'email': row.email, 'name': row.get_full_name(), 'active': row.is_active,
            'membership_count': row.membership_count, 'last_login': row.last_login,
            'platform_staff': hasattr(row, 'admin_staff_profile'),
            'memberships': [{'organization': membership.tenant.name, 'tenant_id': str(membership.tenant_id),
                             'role': membership.role, 'active': membership.is_active} for membership in row.platform_memberships]})

    @extend_schema(request=AccountAction)
    @transaction.atomic
    def patch(self, request):
        form = AccountAction(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        target = get_object_or_404(User.objects.select_for_update(), pk=data['user_id'])
        if target.pk == request.user.pk or AdminStaff.objects.filter(user=target).exists():
            raise serializers.ValidationError('Use Super Admin staff management for platform accounts. Self changes are prohibited.')
        before = target.is_active
        if data['action'] in {'activate', 'suspend'}:
            target.is_active = data['action'] == 'activate'
        target.session_version += 1
        target.save(update_fields=['is_active', 'session_version'])
        record(request, 'GLOBAL_USER_ACCESS_CHANGED', target, reason=data['reason'],
               metadata={'action': data['action'], 'before_active': before, 'active': target.is_active, 'sessions_revoked': True})
        return Response({'id': str(target.pk), 'active': target.is_active, 'sessions_revoked': True})
