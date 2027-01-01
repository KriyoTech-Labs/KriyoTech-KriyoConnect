"""Evidence-based privacy case management; never performs business-data erasure."""
from django.db import transaction, IntegrityError
from django.db.models import Exists, OuterRef
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from accounts.browser_sessions import NoStoreAuth
from accounts.models import Membership
from config.models import ConsentRecord
from tenants.models import Tenant
from .data_management import require_recent_mfa
from .models import GDPRRequest, OrganizationGovernance
from .platform_services import record
from .platform_views import PlatformView, page_response, filter_organization
from .support_center import redact


def case_data(row):
    return {'id': str(row.pk), 'tenant_id': str(row.tenant_id), 'request_type': row.request_type,
            'status': row.status, 'revision': row.revision, 'due_at': row.due_at,
            'overdue': row.status in ['PENDING', 'IN_PROGRESS'] and row.due_at < timezone.now(),
            'created_at': row.created_at, 'completed_at': row.completed_at,
            'identity_verified': bool(row.identity_reference), 'completion_evidence_recorded': bool(row.completion_evidence),
            'data_categories': row.data_categories,
            'subject_user_id': str(row.requested_by_id) if row.requested_by_id and row.submitted_by_subject else None,
            'legal_hold': getattr(row, 'legal_hold_active', None) if hasattr(row, 'legal_hold_active') else OrganizationGovernance.objects.filter(tenant_id=row.tenant_id, legal_hold=True).exists()}


class CreateCase(serializers.Serializer):
    request_key = serializers.UUIDField()
    tenant_id = serializers.UUIDField()
    request_type = serializers.ChoiceField(choices=GDPRRequest.RequestType.choices)
    due_at = serializers.DateTimeField()
    data_categories = serializers.ListField(child=serializers.SlugField(max_length=60), min_length=1, max_length=20)
    reason = serializers.CharField(min_length=8, max_length=500)
    confirm = serializers.BooleanField()

    def validate_due_at(self, value):
        if value <= timezone.now():
            raise serializers.ValidationError('Set a future reviewed deadline.')
        return value


class UpdateCase(serializers.Serializer):
    revision = serializers.IntegerField(min_value=1)
    status = serializers.ChoiceField(choices=GDPRRequest.Status.choices)
    identity_reference = serializers.CharField(min_length=8, max_length=200, required=False)
    completion_evidence = serializers.CharField(min_length=8, max_length=200, required=False)
    due_at = serializers.DateTimeField(required=False)
    reason = serializers.CharField(min_length=8, max_length=500)
    confirm = serializers.BooleanField()


class PrivacyCases(PlatformView):
    capabilities = {'GET': 'privacy.read', 'POST': 'privacy.manage'}

    def get(self, request):
        rows = filter_organization(request, GDPRRequest.objects.annotate(legal_hold_active=Exists(
            OrganizationGovernance.objects.filter(tenant_id=OuterRef('tenant_id'), legal_hold=True)))).order_by('-created_at', '-pk')
        status = request.query_params.get('status')
        if status:
            if status not in GDPRRequest.Status.values:
                raise serializers.ValidationError('Unknown privacy request status.')
            rows = rows.filter(status=status)
        return page_response(request, rows, case_data)

    @extend_schema(request=CreateCase)
    @transaction.atomic
    def post(self, request):
        require_recent_mfa(request)
        form = CreateCase(data=request.data)
        form.is_valid(raise_exception=True)
        data = dict(form.validated_data)
        if not data.pop('confirm'):
            raise serializers.ValidationError('Confirm the reviewed privacy request.')
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=data.pop('tenant_id'))
        prior = GDPRRequest.objects.filter(request_key=data['request_key']).first()
        if prior:
            if (prior.tenant_id != tenant.pk or prior.request_type != data['request_type']
                    or prior.data_categories != data['data_categories'] or prior.due_at != data['due_at']):
                return Response({'detail': 'This request key already identifies different case terms.'}, status=409)
            return Response(case_data(prior))
        reason = redact(data.pop('reason'))
        try:
            with transaction.atomic():
                row = GDPRRequest.objects.create(tenant=tenant, requested_by=request.user, reason=reason, **data)
        except IntegrityError:
            return Response({'detail': 'This request key already identifies another case. Reload before retrying.'}, status=409)
        record(request, 'PRIVACY_CASE_CREATED', row, tenant, reason, {'request_type': row.request_type})
        return Response(case_data(row), status=201)


class PrivacyCase(PlatformView):
    capabilities = {'GET': 'privacy.read', 'PATCH': 'privacy.manage'}

    def get(self, request, case_id):
        row = get_object_or_404(GDPRRequest, pk=case_id)
        record(request, 'PRIVACY_CASE_VIEWED', row, row.tenant)
        return Response(case_data(row))


    @extend_schema(request=UpdateCase)
    @transaction.atomic
    def patch(self, request, case_id):
        require_recent_mfa(request)
        form = UpdateCase(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        candidate = get_object_or_404(GDPRRequest, pk=case_id)
        tenant = Tenant.objects.select_for_update().get(pk=candidate.tenant_id)
        row = GDPRRequest.objects.select_for_update().get(pk=case_id)
        if row.revision != data['revision']:
            return Response({'detail': 'This case changed. Reload before reviewing.'}, status=409)
        if not data['confirm']:
            raise serializers.ValidationError('Confirm the privacy case decision.')
        transitions = {'PENDING': {'IN_PROGRESS', 'REJECTED', 'CANCELLED'},
                       'IN_PROGRESS': {'IN_PROGRESS', 'COMPLETED', 'REJECTED', 'CANCELLED'}}
        if data['status'] not in transitions.get(row.status, set()):
            raise serializers.ValidationError('This privacy lifecycle transition is not allowed.')
        identity = data.get('identity_reference', row.identity_reference)
        evidence = data.get('completion_evidence', row.completion_evidence)
        if data['status'] in ['IN_PROGRESS', 'COMPLETED'] and not identity:
            raise serializers.ValidationError('Record independently reviewed identity evidence first.')
        if data['status'] in ['COMPLETED', 'REJECTED'] and not evidence:
            raise serializers.ValidationError('Record the reviewed response or fulfillment evidence first.')
        if (data['status'] == 'COMPLETED' and row.request_type == 'DELETION'
                and OrganizationGovernance.objects.filter(tenant=tenant, legal_hold=True).exists()):
            raise serializers.ValidationError('A legal hold blocks deletion fulfillment. Review the hold separately.')
        if 'due_at' in data:
            if data['due_at'] <= timezone.now():
                raise serializers.ValidationError('Set a future reviewed deadline.')
            row.due_at = data['due_at']
        before = row.status
        row.status = data['status']
        row.identity_reference, row.completion_evidence = redact(identity), redact(evidence)
        if row.status in ['COMPLETED', 'REJECTED', 'CANCELLED']:
            row.completed_at, row.completed_by = timezone.now(), request.admin_staff
        row.revision += 1
        row.save()
        record(request, 'PRIVACY_CASE_REVIEWED', row, tenant, data['reason'],
               {'before_status': before, 'after_status': row.status, 'deadline_changed': 'due_at' in data})
        return Response(case_data(row))


def current_privacy_membership(request):
    return get_object_or_404(Membership.objects.select_related('tenant'), user=request.user,
        is_active=True, tenant__is_deleted=False, tenant__workspace_key=request.headers.get('X-Workspace', ''))


class MyPrivacyRequestInput(serializers.Serializer):
    request_key = serializers.UUIDField()
    request_type = serializers.ChoiceField(choices=GDPRRequest.RequestType.choices)
    data_categories = serializers.ListField(child=serializers.ChoiceField(choices=['profile', 'membership', 'consent', 'other']),
                                            min_length=1, max_length=4)


def subject_case_data(row):
    return {'id': str(row.pk), 'request_type': row.request_type, 'status': row.status, 'created_at': row.created_at,
            'completed_at': row.completed_at, 'data_categories': row.data_categories}


class MyPrivacyCases(NoStoreAuth, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        membership = current_privacy_membership(request)
        rows = GDPRRequest.objects.filter(tenant=membership.tenant, requested_by=request.user, submitted_by_subject=True)
        return page_response(request, rows.order_by('-created_at', '-pk'), subject_case_data)

    @extend_schema(request=MyPrivacyRequestInput)
    @transaction.atomic
    def post(self, request):
        membership = current_privacy_membership(request)
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=membership.tenant_id, is_deleted=False)
        current_privacy_membership(request)
        form = MyPrivacyRequestInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        categories = sorted(set(data['data_categories']))
        own = GDPRRequest.objects.filter(tenant=tenant, requested_by=request.user, submitted_by_subject=True)
        previous = own.filter(request_key=data['request_key']).first()
        if previous:
            if previous.request_type != data['request_type'] or previous.data_categories != categories:
                return Response({'detail': 'This request key already identifies a different privacy request.'}, status=409)
            return Response(subject_case_data(previous))
        if own.filter(status__in=['PENDING', 'IN_PROGRESS'], request_type=data['request_type']).exists():
            return Response({'detail': 'A request of this type is already open in this workspace.'}, status=409)
        try:
            with transaction.atomic():
                row = GDPRRequest.objects.create(tenant=tenant, requested_by=request.user, request_key=data['request_key'],
                    request_type=data['request_type'], data_categories=categories, submitted_by_subject=True)
        except IntegrityError:
            return Response({'detail': 'This request key is already in use.'}, status=409)
        record(request, 'CUSTOMER_PRIVACY_CASE_SUBMITTED', row, tenant, metadata={'request_type': row.request_type})
        return Response(subject_case_data(row), status=201)


class MyPrivacyExport(NoStoreAuth, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        membership = current_privacy_membership(request)
        tenant = membership.tenant
        consent = list(ConsentRecord.objects.filter(tenant=tenant, user=request.user).order_by('purpose').values(
            'purpose', 'legal_basis', 'granted', 'granted_at', 'revoked_at'))
        data = {'format_version': 1, 'scope': 'own_profile_workspace_membership_and_consent',
                'generated_at': timezone.now(), 'organization': {'id': str(tenant.pk), 'name': tenant.name},
                'profile': {'email': request.user.email, 'first_name': request.user.first_name, 'last_name': request.user.last_name},
                'membership': {'role': membership.role, 'branch_scope_enabled': membership.branch_scope_enabled},
                'consent': consent}
        record(request, 'CUSTOMER_PRIVACY_EXPORT_DOWNLOADED', membership, tenant, metadata={'scope': data['scope']})
        response = JsonResponse(data)
        response['Content-Disposition'] = 'attachment; filename="my-workspace-privacy-data.json"'
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response
