"""Tenant-locked profile, verification, access and retention workflows."""
from drf_spectacular.utils import extend_schema
import hashlib
import secrets
from datetime import timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from celery import shared_task
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from accounts.browser_sessions import NoStoreAuth
from accounts.models import Invitation, Membership, User
from tenants.models import Tenant
from .models import (AdminAuditLog, AdminStaff, InvitationDelivery, OrganizationGovernance, OrganizationOffboarding, Subscription, SupportAccessSession)
from .platform_access import capabilities_for
from .platform_services import record
from .platform_views import PlatformView, page_response

PROFILE_FIELDS = ('industry', 'currency', 'timezone', 'language', 'contact_email', 'phone', 'city', 'state', 'gstin')


def locked_governance(tenant_id, revision=None, *, allow_archived=False):
    tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id)
    if tenant.is_deleted and not allow_archived:
        raise ValidationError('This organization is archived. Restore it before changing its configuration.')
    governance, _ = OrganizationGovernance.objects.get_or_create(tenant=tenant)
    if revision is not None and governance.revision != revision:
        from rest_framework.exceptions import APIException
        error = APIException('Organization configuration changed. Refresh before saving.')
        error.status_code = 409
        raise error
    return tenant, governance


def advance(governance):
    governance.revision += 1
    governance.save()


def require_capability(request, capability):
    if capability not in capabilities_for(request.admin_staff):
        raise PermissionDenied('The required platform capability is not assigned.')


def recent_mfa(request):
    from .data_management import require_recent_mfa
    require_recent_mfa(request)


def governance_data(tenant):
    governance = OrganizationGovernance.objects.filter(tenant=tenant).first()
    return {'id': str(tenant.pk), 'name': tenant.name, 'workspace_key': tenant.workspace_key, 'archived': tenant.is_deleted,
            'revision': governance.revision if governance else 0,
            'profile': {key: tenant.settings.get(key, '') for key in PROFILE_FIELDS},
            'verification_status': governance.verification_status if governance else 'PENDING',
            'verification_reference': governance.verification_reference if governance else '',
            'verified_at': governance.verified_at if governance else None,
            'retention_days': governance.retention_days if governance else 365, 'legal_hold': governance.legal_hold if governance else False}


class RevisionInput(serializers.Serializer):
    revision = serializers.IntegerField(min_value=0)
    reason = serializers.CharField(min_length=8, max_length=500)


class ProfileInput(RevisionInput):
    name = serializers.CharField(max_length=200)
    industry = serializers.CharField(max_length=80, allow_blank=True)
    currency = serializers.RegexField(r'^[A-Z]{3}$')
    timezone = serializers.CharField(max_length=64)
    language = serializers.RegexField(r'^[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*$')
    contact_email = serializers.EmailField(allow_blank=True)
    phone = serializers.CharField(max_length=40, allow_blank=True)
    city = serializers.CharField(max_length=100, allow_blank=True)
    state = serializers.CharField(max_length=100, allow_blank=True)
    gstin = serializers.CharField(max_length=30, allow_blank=True)

    def validate_timezone(self, value):
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError):
            raise ValidationError('Choose an IANA timezone.') from None
        return value


class OrganizationProfile(PlatformView):
    capabilities = {'GET': 'organizations.read', 'PUT': 'organizations.manage'}

    def get(self, request, tenant_id):
        return Response(governance_data(get_object_or_404(Tenant, pk=tenant_id)))

    @extend_schema(request=ProfileInput)
    @transaction.atomic
    def put(self, request, tenant_id):
        form = ProfileInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        tenant, governance = locked_governance(tenant_id, values['revision'])
        changed = [key for key in PROFILE_FIELDS if tenant.settings.get(key, '') != values[key]]
        if tenant.name != values['name']:
            changed.append('name')
        tenant.name = values['name']
        tenant.settings = {**tenant.settings, **{key: values[key] for key in PROFILE_FIELDS}}
        tenant.save(update_fields=['name', 'settings'])
        if any(key in changed for key in ('name', 'gstin', 'contact_email')):
            governance.verification_status = 'PENDING'
            governance.verified_by = None
            governance.verified_at = None
            governance.verification_reference = ''
        advance(governance)
        record(request, 'ORGANIZATION_PROFILE_CHANGED', governance, tenant, values['reason'], {'changed_fields': changed})
        return Response(governance_data(tenant))


class OrganizationVerificationPostInput(RevisionInput):
    status = serializers.ChoiceField(choices=['PENDING', 'VERIFIED', 'REJECTED'])
    evidence_reference = serializers.CharField(max_length=200, allow_blank=True)


class OrganizationVerification(PlatformView):
    capabilities = {'POST': 'organizations.verify'}

    @extend_schema(request=OrganizationVerificationPostInput)
    @transaction.atomic
    def post(self, request, tenant_id):
        form = OrganizationVerificationPostInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        recent_mfa(request)
        tenant, governance = locked_governance(tenant_id, values['revision'])
        if values['status'] == 'VERIFIED':
            if len(values['evidence_reference'].strip()) < 8:
                raise ValidationError('Record a reviewed evidence reference; do not paste sensitive documents.')
            if not Membership.objects.filter(tenant=tenant, role='OWNER', is_active=True, user__is_active=True, branch_scope_enabled=False).exists():
                raise ValidationError('An active unrestricted organization owner is required.')
        before = governance.verification_status
        governance.verification_status = values['status']
        governance.verification_reference = values['evidence_reference']
        governance.verified_by = request.user if values['status'] == 'VERIFIED' else None
        governance.verified_at = timezone.now() if values['status'] == 'VERIFIED' else None
        advance(governance)
        record(request, 'ORGANIZATION_VERIFICATION_REVIEWED', governance, tenant, values['reason'], {'before': before, 'after': governance.verification_status})
        return Response(governance_data(tenant))


class OrganizationTrialPostInput(RevisionInput):
    subscription_id = serializers.UUIDField()
    expected_trial_end = serializers.DateTimeField(allow_null=True)
    days = serializers.IntegerField(min_value=1, max_value=30)


class OrganizationTrial(PlatformView):
    capabilities = {'POST': 'organizations.manage'}

    @extend_schema(request=OrganizationTrialPostInput)
    @transaction.atomic
    def post(self, request, tenant_id):
        form = OrganizationTrialPostInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        tenant, governance = locked_governance(tenant_id, values['revision'])
        subscription = tenant.admin_subscriptions.select_for_update().order_by('-created_at', '-pk').first()
        if not subscription or subscription.status != 'TRIAL':
            raise ValidationError('Only the current trial can be extended.')
        if subscription.pk != values['subscription_id'] or subscription.trial_ends_at != values['expected_trial_end']:
            return Response({'detail': 'The trial changed. Refresh before extending it.'}, status=409)
        now = timezone.now()
        end = max(now, subscription.trial_ends_at or now)+timedelta(days=values['days'])
        if end > now+timedelta(days=90):
            raise ValidationError('A trial cannot be extended more than 90 days into the future.')
        subscription.trial_ends_at = end
        subscription.current_period_end = end
        subscription.save(update_fields=['trial_ends_at', 'current_period_end', 'updated_at'])
        advance(governance)
        record(request, 'ORGANIZATION_TRIAL_EXTENDED', subscription, tenant, values['reason'], {'days': values['days'], 'trial_ends_at': end.isoformat()})
        return Response({'revision': governance.revision, 'trial_ends_at': end})


class OrganizationAdministratorsPostInput(RevisionInput):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=Membership.Role.choices)


class OrganizationAdministratorsPatchInput(RevisionInput):
    membership_id = serializers.UUIDField()
    role = serializers.ChoiceField(choices=Membership.Role.choices)
    active = serializers.BooleanField()


class OrganizationAdministrators(PlatformView):
    capabilities = {'GET': 'users.read', 'POST': 'users.manage', 'PATCH': 'users.manage'}

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id)
        members = Membership.objects.filter(tenant=tenant).select_related('user').order_by('user__email', 'pk')
        response = page_response(request, members, lambda row: {'id': str(row.pk), 'email': row.user.email,
            'role': row.role, 'active': row.is_active, 'branch_scope_enabled': row.branch_scope_enabled})
        response.data['invitations'] = list(Invitation.objects.filter(tenant=tenant, accepted_at__isnull=True)
            .order_by('-expires_at').values('id', 'email', 'role', 'expires_at')[:50])
        return response

    @extend_schema(request=OrganizationAdministratorsPostInput)
    @transaction.atomic
    def post(self, request, tenant_id):
        require_capability(request, 'organizations.manage')
        recent_mfa(request)
        form = OrganizationAdministratorsPostInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        tenant, governance = locked_governance(tenant_id, values['revision'])
        email = values['email'].lower()
        if AdminStaff.objects.filter(user__email__iexact=email).exists():
            raise ValidationError('Platform staff accounts cannot receive customer membership through this workflow.')
        if Membership.objects.filter(tenant=tenant, user__email__iexact=email).exists():
            raise ValidationError('This account already belongs to the organization. Use member access controls.')
        previous = Invitation.objects.filter(tenant=tenant, email__iexact=email, accepted_at__isnull=True).order_by('-expires_at').first()
        if previous and previous.expires_at > timezone.now():
            raise ValidationError('An unexpired invitation already exists. Resend or revoke it first.')
        # Reserve seats for pending invitations as well as active members.
        from .platform_subscriptions import effective_user_limit, reserved_user_count
        subscription = tenant.admin_subscriptions.select_related('plan', 'plan_version').order_by('-created_at', '-pk').first()
        if subscription:
            limit = effective_user_limit(subscription)
            reserved = reserved_user_count(tenant)
            if limit is not None and reserved >= limit:
                raise ValidationError('The organization has no unreserved user seats.')
        token = secrets.token_urlsafe(32)
        invitation = Invitation.objects.create(tenant=tenant, email=email, role=values['role'], invited_by=request.user,
            token_hash=hashlib.sha256(token.encode()).hexdigest(), expires_at=timezone.now()+timedelta(days=7))
        from .invitation_delivery import create_invitation_delivery
        create_invitation_delivery(invitation, token)
        advance(governance)
        record(request, 'ORGANIZATION_ADMINISTRATOR_INVITED', invitation, tenant, values['reason'], {'role': values['role']})
        return Response({'id': str(invitation.pk), 'email': email, 'role': invitation.role, 'expires_at': invitation.expires_at, 'revision': governance.revision}, status=201)

    @extend_schema(request=OrganizationAdministratorsPatchInput)
    @transaction.atomic
    def patch(self, request, tenant_id):
        require_capability(request, 'organizations.manage')
        recent_mfa(request)
        form = OrganizationAdministratorsPatchInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        tenant, governance = locked_governance(tenant_id, values['revision'])
        member = get_object_or_404(Membership.objects.select_for_update().select_related('user'), pk=values['membership_id'], tenant=tenant)
        if member.user_id == request.user.pk:
            raise ValidationError('Self changes are not allowed through platform membership administration.')
        if AdminStaff.objects.filter(user_id=member.user_id).exists():
            raise ValidationError('Platform staff membership requires separate account governance.')
        if member.role == 'OWNER' and (values['role'] != 'OWNER' or not values['active']):
            if not Membership.objects.filter(tenant=tenant, role='OWNER', is_active=True, user__is_active=True, branch_scope_enabled=False).exclude(pk=member.pk).exists():
                raise ValidationError('Assign another active unrestricted owner before removing the last owner.')
        if values['role'] == 'OWNER' and member.branch_scope_enabled:
            raise ValidationError('Resolve branch restrictions before assigning organization ownership.')
        before = {'role': member.role, 'active': member.is_active}
        member.role, member.is_active = values['role'], values['active']
        member.save(update_fields=['role', 'is_active'])
        advance(governance)
        record(request, 'ORGANIZATION_MEMBER_ACCESS_CHANGED', member, tenant, values['reason'], {'before': before, 'role': member.role, 'active': member.is_active})
        return Response({'id': str(member.pk), 'revision': governance.revision})


class OrganizationInvitationPostInput(RevisionInput):
    action = serializers.ChoiceField(choices=['resend', 'revoke'])


class OrganizationInvitation(PlatformView):
    capabilities = {'POST': 'users.manage'}

    @extend_schema(request=OrganizationInvitationPostInput)
    @transaction.atomic
    def post(self, request, tenant_id, invitation_id):
        require_capability(request, 'organizations.manage')
        recent_mfa(request)
        form = OrganizationInvitationPostInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        tenant, governance = locked_governance(tenant_id, values['revision'])
        invitation = get_object_or_404(Invitation.objects.select_for_update(), pk=invitation_id, tenant=tenant, accepted_at__isnull=True)
        if values['action'] == 'resend':
            from .invitation_delivery import reissue_invitation
            reissue_invitation(invitation)
        else:
            invitation.expires_at = timezone.now()
            invitation.save(update_fields=['expires_at'])
            InvitationDelivery.objects.filter(invitation=invitation).update(encrypted_token='', status='CANCELLED', processing_token=None)
        advance(governance)
        record(request, 'ORGANIZATION_INVITATION_'+values['action'].upper(), invitation, tenant, values['reason'])
        return Response({'revision': governance.revision})


def archive_organization(request, tenant, governance, reason):
    if tenant.is_deleted:
        return
    tenant.is_deleted, tenant.deleted_at = True, timezone.now()
    tenant.save(update_fields=['is_deleted', 'deleted_at'])
    tenant.admin_subscriptions.update(auto_renew=False)
    # Product subscriptions have no automatic charge authorization to revoke here;
    # tenant closure is checked independently of their historical paid status.
    Invitation.objects.filter(tenant=tenant, accepted_at__isnull=True, expires_at__gt=timezone.now()).update(expires_at=timezone.now())
    InvitationDelivery.objects.filter(invitation__tenant=tenant, invitation__accepted_at__isnull=True).update(encrypted_token='', status='CANCELLED', processing_token=None)
    SupportAccessSession.objects.filter(tenant=tenant, revoked_at__isnull=True).update(revoked_at=timezone.now())
    from config.models import WhiteLabelConfig
    WhiteLabelConfig.objects.filter(tenant=tenant).update(domain_verified=False, domain_verified_at=None)
    advance(governance)
    record(request, 'ORGANIZATION_ARCHIVED', tenant, tenant, reason, {'automatic_renewal_disabled': True})


class OrganizationArchivePostInput(RevisionInput):
    action = serializers.ChoiceField(choices=['archive', 'restore'])
    confirm = serializers.BooleanField()


class OrganizationArchive(PlatformView):
    capabilities = {'POST': 'organizations.offboard'}

    @extend_schema(request=OrganizationArchivePostInput)
    @transaction.atomic
    def post(self, request, tenant_id):
        form = OrganizationArchivePostInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        recent_mfa(request)
        if not values['confirm']:
            raise ValidationError('Explicit confirmation is required.')
        tenant, governance = locked_governance(tenant_id, values['revision'], allow_archived=True)
        if values['action'] == 'archive':
            if tenant.is_deleted:
                raise ValidationError('Organization is already archived.')
            archive_organization(request, tenant, governance, values['reason'])
        else:
            if not tenant.is_deleted:
                raise ValidationError('Organization is not archived.')
            tenant.is_deleted, tenant.deleted_at = False, None
            tenant.save(update_fields=['is_deleted', 'deleted_at'])
            for workflow in OrganizationOffboarding.objects.select_for_update().filter(tenant=tenant).exclude(status='CANCELLED'):
                workflow.status = 'CANCELLED'
                workflow.save(update_fields=['status'])
                record(request, 'ORGANIZATION_OFFBOARDING_CANCELLED', workflow, tenant, values['reason'])
            advance(governance)
            record(request, 'ORGANIZATION_RESTORED', tenant, tenant, values['reason'], {'subscription_terms_preserved': True})
        return Response(governance_data(tenant))


class OrganizationRetentionPutInput(RevisionInput):
    retention_days = serializers.IntegerField(min_value=30, max_value=3650)
    legal_hold = serializers.BooleanField()


class OrganizationRetention(PlatformView):
    capabilities = {'PUT': 'organizations.offboard'}

    @extend_schema(request=OrganizationRetentionPutInput)
    @transaction.atomic
    def put(self, request, tenant_id):
        form = OrganizationRetentionPutInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        recent_mfa(request)
        tenant, governance = locked_governance(tenant_id, values['revision'], allow_archived=True)
        before = {'days': governance.retention_days, 'legal_hold': governance.legal_hold}
        governance.retention_days, governance.legal_hold = values['retention_days'], values['legal_hold']
        for workflow in OrganizationOffboarding.objects.select_for_update().filter(tenant=tenant, status__in=['RETAINED', 'ELIGIBLE']):
            proposed = workflow.archived_at+timedelta(days=values['retention_days'])
            # A shorter policy never silently shortens a retention promise already made.
            workflow.retain_until = max(workflow.retain_until or proposed, proposed)
            if values['legal_hold']:
                workflow.status = 'RETAINED'
            workflow.save(update_fields=['retain_until', 'status'])
        advance(governance)
        record(request, 'ORGANIZATION_RETENTION_CHANGED', governance, tenant, values['reason'], {'before': before, 'days': governance.retention_days, 'legal_hold': governance.legal_hold})
        return Response(governance_data(tenant))


def offboarding_data(row):
    from .support_center import redact
    return {'id': str(row.pk), 'tenant_id': str(row.tenant_id), 'status': row.status, 'created_at': row.created_at,
            'reason': redact(row.reason),
            'approved_at': row.approved_at, 'archived_at': row.archived_at, 'retain_until': row.retain_until,
            'deletion_available': False}


class OrganizationOffboardingsPostInput(RevisionInput):
    request_key = serializers.UUIDField()


class OrganizationOffboardingsPatchInput(RevisionInput):
    workflow_id = serializers.UUIDField()
    action = serializers.ChoiceField(choices=['archive', 'cancel'])
    confirm = serializers.BooleanField()


class OrganizationOffboardings(PlatformView):
    capabilities = {'GET': 'organizations.read', 'POST': 'organizations.offboard', 'PATCH': 'organizations.offboard'}

    def get(self, request, tenant_id):
        get_object_or_404(Tenant, pk=tenant_id)
        return page_response(request, OrganizationOffboarding.objects.filter(tenant_id=tenant_id).order_by('-created_at', '-pk'), offboarding_data)

    @extend_schema(request=OrganizationOffboardingsPostInput)
    @transaction.atomic
    def post(self, request, tenant_id):
        form = OrganizationOffboardingsPostInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        recent_mfa(request)
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id)
        previous = OrganizationOffboarding.objects.filter(tenant=tenant, request_key=values['request_key']).first()
        if previous:
            if previous.reason != values['reason'] or previous.requested_by_id != request.user.pk:
                return Response({'detail': 'This request key was already used for another operation.'}, status=409)
            return Response(offboarding_data(previous))
        tenant, governance = locked_governance(tenant_id, values['revision'], allow_archived=True)
        if OrganizationOffboarding.objects.filter(tenant=tenant).exclude(status='CANCELLED').exists():
            raise ValidationError('Cancel the existing offboarding workflow before creating another.')
        owners = Membership.objects.filter(tenant=tenant, role='OWNER', is_active=True, user__is_active=True, branch_scope_enabled=False).exclude(user_id__in=AdminStaff.objects.values('user_id'))
        if not owners.exists():
            raise ValidationError('Assign a dedicated active customer owner before requesting offboarding authorization.')
        workflow = OrganizationOffboarding.objects.create(tenant=tenant, request_key=values['request_key'], requested_by=request.user, reason=values['reason'])
        from notifications.models import Notification
        for member in owners:
            Notification.objects.create(tenant=tenant, recipient=member.user, channel='IN_APP', status='DELIVERED', payload={
                'category': 'support', 'title': 'Organization offboarding authorization requested', 'body': 'Review the request in your support center. No data deletion has been authorized.',
                'link': '/organization-approvals?organization='+str(tenant.pk), 'offboarding_id': str(workflow.pk)})
        advance(governance)
        record(request, 'ORGANIZATION_OFFBOARDING_REQUESTED', workflow, tenant, values['reason'])
        return Response({**offboarding_data(workflow), 'revision': governance.revision}, status=201)

    @extend_schema(request=OrganizationOffboardingsPatchInput)
    @transaction.atomic
    def patch(self, request, tenant_id):
        form = OrganizationOffboardingsPatchInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        recent_mfa(request)
        if not values['confirm']:
            raise ValidationError('Explicit confirmation is required.')
        tenant, governance = locked_governance(tenant_id, values['revision'], allow_archived=True)
        workflow = get_object_or_404(OrganizationOffboarding.objects.select_for_update(), pk=values['workflow_id'], tenant=tenant)
        if values['action'] == 'cancel':
            if workflow.status in {'RETAINED', 'ELIGIBLE'}:
                raise ValidationError('Restore the archived organization to cancel retained offboarding.')
            if workflow.status == 'CANCELLED':
                raise ValidationError('This workflow is already cancelled.')
            workflow.status = 'CANCELLED'
        else:
            if (workflow.status != 'AUTHORIZED' or not workflow.approved_at or workflow.approved_at < timezone.now()-timedelta(days=7)
                    or not Membership.objects.filter(tenant=tenant, user_id=workflow.approved_by_id, role='OWNER', is_active=True, user__is_active=True, branch_scope_enabled=False).exclude(user_id__in=AdminStaff.objects.values('user_id')).exists()):
                raise ValidationError('A current owner must authorize offboarding within the last seven days.')
            archive_organization(request, tenant, governance, values['reason'])
            workflow.status, workflow.archived_at = 'RETAINED', timezone.now()
            workflow.retain_until = workflow.archived_at+timedelta(days=governance.retention_days)
        workflow.save()
        advance(governance)
        record(request, 'ORGANIZATION_OFFBOARDING_'+values['action'].upper(), workflow, tenant, values['reason'], {'status': workflow.status, 'deletion_available': False})
        return Response({**offboarding_data(workflow), 'revision': governance.revision})


class CustomerOffboardingPostInput(serializers.Serializer):
    workflow_id = serializers.UUIDField()
    approve = serializers.BooleanField()


class CustomerOffboarding(NoStoreAuth, APIView):
    permission_classes = [IsAuthenticated]

    def owner(self, request):
        if AdminStaff.objects.filter(user=request.user).exists():
            raise PermissionDenied('Customer authorization requires a dedicated non-platform organization owner account.')
        scope = {'tenant_id': serializers.UUIDField().run_validation(request.query_params['organization_id'])} if request.query_params.get('organization_id') else {'tenant__workspace_key': request.headers.get('X-Workspace', '')}
        return get_object_or_404(Membership, user=request.user, **scope, role='OWNER',
                                is_active=True, branch_scope_enabled=False)

    def get(self, request):
        owner = self.owner(request)
        rows = OrganizationOffboarding.objects.filter(tenant=owner.tenant, status__in=['REQUESTED', 'AUTHORIZED']).order_by('-created_at', '-pk')
        return page_response(request, rows, offboarding_data)

    @extend_schema(request=CustomerOffboardingPostInput)
    @transaction.atomic
    def post(self, request):
        form = CustomerOffboardingPostInput(data=request.data)
        form.is_valid(raise_exception=True)
        owner = self.owner(request)
        # Same lock order as platform mutations: tenant, governance, workflow.
        tenant, governance = locked_governance(owner.tenant_id, allow_archived=True)
        workflow = get_object_or_404(OrganizationOffboarding.objects.select_for_update(), tenant=tenant, pk=form.validated_data['workflow_id'], status__in=['REQUESTED', 'AUTHORIZED'])
        if workflow.requested_by_id == request.user.pk:
            raise PermissionDenied('The requesting operator cannot provide customer authorization.')
        if workflow.created_at < timezone.now()-timedelta(days=7):
            raise ValidationError('This authorization request expired. Ask the operator to create a new request.')
        workflow.status = 'AUTHORIZED' if form.validated_data['approve'] else 'CANCELLED'
        workflow.approved_by = request.user if form.validated_data['approve'] else None
        workflow.approved_at = timezone.now() if form.validated_data['approve'] else None
        workflow.save(update_fields=['status', 'approved_by', 'approved_at'])
        advance(governance)
        record(request, 'CUSTOMER_OFFBOARDING_DECIDED', workflow, tenant, metadata={'approved': form.validated_data['approve']})
        return Response(offboarding_data(workflow))


@shared_task
def review_offboarding_retention():
    count = 0
    candidates = OrganizationOffboarding.objects.filter(status='RETAINED', retain_until__lte=timezone.now()).order_by('pk').values_list('tenant_id', 'pk')[:100]
    for tenant_id, workflow_id in list(candidates):
        with transaction.atomic():
            tenant, governance = locked_governance(tenant_id, allow_archived=True)
            workflow = OrganizationOffboarding.objects.select_for_update().get(pk=workflow_id)
            if workflow.status == 'RETAINED' and tenant.is_deleted and not governance.legal_hold and workflow.retain_until <= timezone.now():
                workflow.status = 'ELIGIBLE'
                workflow.save(update_fields=['status'])
                AdminAuditLog.objects.create(action='OFFBOARDING_RETENTION_ELAPSED', tenant=tenant, object_type='OrganizationOffboarding', object_id=str(workflow.pk), metadata={'deletion_available': False})
                count += 1
    return count
