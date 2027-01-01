from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import hashlib
import json
from django.core.exceptions import ValidationError as ModelValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from tenants.models import Tenant, LegalCompany, Branch
from .platform_views import PlatformView, page_response
from .platform_services import record


class CompanySerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    code = serializers.SlugField(max_length=80)
    currency = serializers.RegexField(r'^[A-Z]{3}$', required=False)
    timezone = serializers.CharField(max_length=64, required=False)
    language = serializers.RegexField(r'^[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*$', default='en')
    reason = serializers.CharField(min_length=8, max_length=500)

    def validate_timezone(self, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise serializers.ValidationError('Choose an IANA timezone.') from None
        return value


def company_data(row):
    data = {'id': str(row.pk), 'name': row.name, 'code': row.code, 'currency': row.currency,
            'timezone': row.timezone, 'language': row.language, 'active': row.is_active}
    return {**data, 'etag': hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()}


def branch_data(row):
    data = {'id': str(row.pk), 'name': row.name, 'code': row.code, 'active': row.active,
            'company_id': str(row.legal_company_id) if row.legal_company_id else None, 'is_default': row.is_default}
    return {**data, 'etag': hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()}


class LegalCompanies(PlatformView):
    capabilities = {'GET': 'organizations.read', 'POST': 'organizations.manage', 'PATCH': 'organizations.manage'}

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id)
        response = page_response(request, LegalCompany.objects.filter(tenant=tenant).order_by('name', 'pk'), company_data)
        response.data['organization_archived'] = tenant.is_deleted
        return response

    @extend_schema(request=CompanySerializer)
    @transaction.atomic
    def post(self, request, tenant_id):
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id, is_deleted=False)
        form = CompanySerializer(data=request.data)
        form.is_valid(raise_exception=True)
        data = dict(form.validated_data)
        reason = data.pop('reason')
        from .platform_settings import setting_value
        data.setdefault('currency', setting_value('default_currency'))
        data.setdefault('timezone', setting_value('default_timezone'))
        if LegalCompany.objects.filter(tenant=tenant, code=data['code']).exists():
            raise serializers.ValidationError('Company code is already used in this tenant.')
        company = LegalCompany.objects.create(tenant=tenant, **data)
        record(request, 'LEGAL_COMPANY_CREATED', company, tenant, reason, {'code': company.code})
        return Response({'id': str(company.pk), 'name': company.name}, status=201)

    @transaction.atomic
    def patch(self, request, tenant_id):
        class Input(CompanySerializer):
            company_id = serializers.UUIDField()
            etag = serializers.CharField(min_length=64, max_length=64)
            active = serializers.BooleanField()
        form = Input(data=request.data)
        form.is_valid(raise_exception=True)
        data = dict(form.validated_data)
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id, is_deleted=False)
        company = get_object_or_404(LegalCompany.objects.select_for_update(), tenant=tenant, pk=data['company_id'])
        if company_data(company)['etag'] != data['etag']:
            return Response({'detail': 'Legal company changed. Reload before saving.'}, status=409)
        if LegalCompany.objects.filter(tenant=tenant, code=data['code']).exclude(pk=company.pk).exists():
            raise serializers.ValidationError('Company code is already in use.')
        if not data['active'] and Branch.objects.filter(legal_company=company, active=True).exists():
            raise serializers.ValidationError('Deactivate or migrate active branches before deactivating their legal company.')
        if data.get('currency', company.currency) != company.currency:
            from ledger.models import JournalEntry
            if JournalEntry.objects.filter(branch__legal_company=company).exists():
                raise serializers.ValidationError('Currency cannot change after accounting entries exist. Use a reviewed currency migration.')
        for field in ('name', 'code', 'currency', 'timezone', 'language'):
            if field in data:
                setattr(company, field, data[field])
        company.is_active = data['active']
        company.save()
        record(request, 'LEGAL_COMPANY_UPDATED', company, tenant, data['reason'], {'active': company.is_active})
        return Response(company_data(company))


class BranchCompanySerializer(serializers.Serializer):
    branch_id = serializers.UUIDField()
    company_id = serializers.UUIDField(allow_null=True)
    reason = serializers.CharField(min_length=8, max_length=500)


class OrganizationStructure(PlatformView):
    capabilities = {'GET': 'organizations.read', 'PATCH': 'organizations.manage', 'POST': 'organizations.manage', 'PUT': 'organizations.manage'}

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id)
        response = page_response(request, Branch.objects.filter(tenant=tenant).order_by('name', 'pk'), branch_data)
        response.data['organization_archived'] = tenant.is_deleted
        return response

    @extend_schema(request=BranchCompanySerializer)
    @transaction.atomic
    def patch(self, request, tenant_id):
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id, is_deleted=False)
        form = BranchCompanySerializer(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        branch = get_object_or_404(Branch.objects.select_for_update(), pk=data['branch_id'], tenant=tenant)
        company = get_object_or_404(LegalCompany, pk=data['company_id'], tenant=tenant, is_active=True) if data['company_id'] else None
        before = str(branch.legal_company_id) if branch.legal_company_id else None
        branch.legal_company = company
        try:
            branch.save(update_fields=['legal_company'])
        except ModelValidationError as error:
            raise serializers.ValidationError(error.messages) from None
        record(request, 'BRANCH_LEGAL_COMPANY_ASSIGNED', branch, tenant, data['reason'], {'before': before, 'after': str(company.pk) if company else None})
        return Response({'id': str(branch.pk), 'company_id': str(company.pk) if company else None})

    @transaction.atomic
    def post(self, request, tenant_id):
        return self.write_branch(request, tenant_id)

    @transaction.atomic
    def put(self, request, tenant_id):
        return self.write_branch(request, tenant_id, editing=True)

    def write_branch(self, request, tenant_id, editing=False):
        class Input(serializers.Serializer):
            branch_id = serializers.UUIDField(required=False)
            etag = serializers.CharField(min_length=64, max_length=64, required=False)
            name = serializers.CharField(max_length=120)
            code = serializers.SlugField(max_length=80)
            company_id = serializers.UUIDField(allow_null=True)
            active = serializers.BooleanField()
            is_default = serializers.BooleanField()
            reason = serializers.CharField(min_length=8, max_length=500)
        form = Input(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        tenant = get_object_or_404(Tenant.objects.select_for_update(), pk=tenant_id, is_deleted=False)
        if editing:
            if 'branch_id' not in data or 'etag' not in data:
                raise serializers.ValidationError('The current branch identity and revision are required.')
            branch = get_object_or_404(Branch.objects.select_for_update(), tenant=tenant, pk=data['branch_id'])
            if branch_data(branch)['etag'] != data['etag']:
                return Response({'detail': 'Branch changed. Reload before saving.'}, status=409)
            if branch.is_default and not data['is_default']:
                raise serializers.ValidationError('Make another active branch the default before removing this default.')
        else:
            branch = Branch(tenant=tenant)
        if Branch.objects.filter(tenant=tenant, code=data['code']).exclude(pk=branch.pk).exists():
            raise serializers.ValidationError('Branch code is already in use.')
        company = get_object_or_404(LegalCompany, tenant=tenant, pk=data['company_id'], is_active=True) if data['company_id'] else None
        default = data['is_default'] or not Branch.objects.filter(tenant=tenant, is_default=True).exists()
        if default and not data['active']:
            raise serializers.ValidationError('The default branch must remain active.')
        if default:
            Branch.objects.filter(tenant=tenant, is_default=True).exclude(pk=branch.pk).update(is_default=False)
        branch.name, branch.code, branch.active, branch.is_default, branch.legal_company = data['name'], data['code'], data['active'], default, company
        try:
            branch.save()
        except ModelValidationError as error:
            raise serializers.ValidationError(error.messages) from None
        record(request, 'ORGANIZATION_BRANCH_UPDATED' if editing else 'ORGANIZATION_BRANCH_CREATED', branch, tenant, data['reason'], {'active': branch.active, 'is_default': branch.is_default})
        return Response(branch_data(branch), status=200 if editing else 201)
