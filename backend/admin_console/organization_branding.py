"""Safe presentation fields and expiring DNS ownership proof on existing models."""
from drf_spectacular.utils import extend_schema
import re
import secrets
import uuid
from datetime import timedelta
from celery import shared_task
from django.conf import settings
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from config.models import DomainVerification, WhiteLabelConfig
from tenants.models import Tenant
from .models import AdminAuditLog
from .organization_governance import RevisionInput, advance, locked_governance
from .platform_services import record
from .platform_views import PlatformView

BRAND_FIELDS = ('company_name', 'primary_color', 'secondary_color', 'email_from_name', 'email_reply_to', 'terms_url', 'privacy_url', 'support_email', 'support_phone')
ASSETS = ('logo_light', 'logo_dark', 'favicon', 'login_background')


def branding_data(tenant, request):
    brand = WhiteLabelConfig.objects.filter(tenant=tenant).first()
    values = {key: getattr(brand, key) if brand else '' for key in BRAND_FIELDS}
    values.update({key+'_url': request.build_absolute_uri(getattr(brand, key).url) if brand and getattr(brand, key) else None for key in ASSETS})
    values.update({'custom_domain': brand.custom_domain if brand else None, 'domain_verified': brand.domain_verified if brand else False,
                   'tls_provisioning': 'MANAGED_BY_INGRESS'})
    return values


class BrandingInput(RevisionInput):
    company_name = serializers.CharField(max_length=200)
    primary_color = serializers.RegexField(r'^#[0-9A-Fa-f]{6}$')
    secondary_color = serializers.RegexField(r'^#[0-9A-Fa-f]{6}$')
    email_from_name = serializers.CharField(max_length=100)
    email_reply_to = serializers.EmailField(allow_blank=True)
    terms_url = serializers.URLField(allow_blank=True, max_length=500)
    privacy_url = serializers.URLField(allow_blank=True, max_length=500)
    support_email = serializers.EmailField(allow_blank=True)
    support_phone = serializers.CharField(allow_blank=True, max_length=20)

    def validate(self, values):
        for key in ('terms_url', 'privacy_url'):
            if values[key] and not values[key].startswith('https://'):
                raise ValidationError('Legal links must use HTTPS.')
        return values


class OrganizationBranding(PlatformView):
    capabilities = {'GET': 'organizations.read', 'PUT': 'organizations.manage'}

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id)
        return Response(branding_data(tenant, request))

    @extend_schema(request=BrandingInput)
    @transaction.atomic
    def put(self, request, tenant_id):
        form = BrandingInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        tenant, governance = locked_governance(tenant_id, values['revision'])
        brand, _ = WhiteLabelConfig.objects.get_or_create(tenant=tenant)
        for key in BRAND_FIELDS:
            setattr(brand, key, values[key] or None if key in ('email_reply_to', 'terms_url', 'privacy_url', 'support_email', 'support_phone') else values[key])
        brand.save(update_fields=[*BRAND_FIELDS, 'updated_at'])
        advance(governance)
        record(request, 'ORGANIZATION_BRANDING_CHANGED', brand, tenant, values['reason'], {'fields': list(BRAND_FIELDS)})
        return Response({**branding_data(tenant, request), 'revision': governance.revision})


class OrganizationBrandAssetPostInput(RevisionInput):
    field = serializers.ChoiceField(choices=ASSETS)
    file = serializers.FileField()


class OrganizationBrandAsset(PlatformView):
    capabilities = {'POST': 'organizations.manage'}

    @extend_schema(request=OrganizationBrandAssetPostInput)
    def post(self, request, tenant_id):
        form = OrganizationBrandAssetPostInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        asset = values['file']
        if asset.size > 2*1024*1024:
            raise ValidationError('Brand images must be at most 2 MiB.')
        from PIL import Image, UnidentifiedImageError
        try:
            image = Image.open(asset)
            if image.format not in {'PNG', 'JPEG', 'WEBP'} or image.width > 4096 or image.height > 4096 or getattr(image, 'n_frames', 1) != 1:
                raise ValidationError('Use a static PNG, JPEG or WebP image up to 4096 pixels per dimension.')
            extension = {'PNG': 'png', 'JPEG': 'jpg', 'WEBP': 'webp'}[image.format]
            image.verify()
            asset.seek(0)
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
            raise ValidationError('This file is not a supported, valid brand image.') from None
        saved = None
        try:
            with transaction.atomic():
                tenant, governance = locked_governance(tenant_id, values['revision'])
                brand, _ = WhiteLabelConfig.objects.get_or_create(tenant=tenant)
                field = getattr(brand, values['field'])
                storage = field.storage
                field.save(f'{uuid.uuid4().hex}.{extension}', asset, save=False)
                saved = (storage, field.name)
                brand.save(update_fields=[values['field'], 'updated_at'])
                advance(governance)
                record(request, 'ORGANIZATION_BRAND_ASSET_UPLOADED', brand, tenant, values['reason'], {'field': values['field'], 'bytes': asset.size})
                # Old files are retained here; replacing a public asset must not
                # remove an object still referenced by a cached page.
                return Response({**branding_data(tenant, request), 'revision': governance.revision})
        except Exception:
            if saved:
                saved[0].delete(saved[1])
            raise


def validate_domain(value):
    try:
        value = value.strip().rstrip('.').encode('idna').decode('ascii').lower()
    except UnicodeError:
        raise ValidationError('Enter a valid DNS domain.') from None
    labels = value.split('.')
    if len(value) > 253 or len(labels) < 2 or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in labels) or labels[-1].isdigit():
        raise ValidationError('Enter a DNS hostname without scheme, port, wildcard or path.')
    reserved = [str(host).lower().rstrip('.') for host in getattr(settings, 'KRIYOPAY_CORE_DOMAINS', [])]
    if any(value == host or value.endswith('.'+host) for host in reserved):
        raise ValidationError('Platform-managed domains cannot be assigned as custom domains.')
    return value


class OrganizationDomainPostInput(RevisionInput):
    action = serializers.ChoiceField(choices=['request', 'check', 'remove'])
    domain = serializers.CharField(max_length=253, required=False)


class OrganizationDomain(PlatformView):
    capabilities = {'GET': 'organizations.read', 'POST': 'organizations.manage'}

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id)
        brand = WhiteLabelConfig.objects.filter(tenant=tenant).first()
        latest = DomainVerification.objects.filter(whitelabel=brand, domain=brand.custom_domain).order_by('-created_at', '-pk').first() if brand else None
        return Response({'domain': brand.custom_domain if brand else None, 'verified': brand.domain_verified if brand else False,
            'verification_id': latest.pk if latest else None, 'record_name': f'_kriyopay-verify.{latest.domain}' if latest else None,
            'record_value': latest.expected_value if latest and not latest.verified else None,
            'expires_at': latest.created_at+timedelta(hours=24) if latest else None, 'attempts': latest.attempts if latest else 0,
            'routing_target': getattr(settings, 'CUSTOM_DOMAIN_TARGET', ''), 'tls_provisioning': 'MANAGED_BY_INGRESS'})

    @extend_schema(request=OrganizationDomainPostInput)
    @transaction.atomic
    def post(self, request, tenant_id):
        form = OrganizationDomainPostInput(data=request.data)
        form.is_valid(raise_exception=True)
        values = form.validated_data
        tenant, governance = locked_governance(tenant_id, values['revision'])
        brand, _ = WhiteLabelConfig.objects.get_or_create(tenant=tenant)
        if values['action'] == 'request':
            domain = validate_domain(values.get('domain', ''))
            if WhiteLabelConfig.objects.filter(custom_domain=domain).exclude(tenant=tenant).exists():
                raise ValidationError('This domain is already reserved by another organization.')
            if DomainVerification.objects.filter(whitelabel=brand, created_at__gte=timezone.now()-timedelta(minutes=1)).exists():
                raise ValidationError('Wait a minute before requesting another DNS ownership challenge.')
            brand.custom_domain, brand.domain_verified, brand.domain_verified_at = domain, False, None
            try:
                with transaction.atomic():
                    brand.save(update_fields=['custom_domain', 'domain_verified', 'domain_verified_at', 'updated_at'])
            except IntegrityError:
                raise ValidationError('This domain is already reserved.') from None
            DomainVerification.objects.create(whitelabel=brand, domain=domain, verification_type='TXT', expected_value='kriyo-domain-'+secrets.token_urlsafe(24))
        elif values['action'] == 'remove':
            brand.custom_domain, brand.domain_verified, brand.domain_verified_at = None, False, None
            brand.save(update_fields=['custom_domain', 'domain_verified', 'domain_verified_at', 'updated_at'])
        else:
            challenge = DomainVerification.objects.filter(whitelabel=brand, domain=brand.custom_domain, verification_type='TXT', created_at__gt=timezone.now()-timedelta(hours=24)).order_by('-created_at', '-pk').first()
            if not challenge:
                raise ValidationError('Request a current ownership challenge before checking DNS.')
            if challenge.attempts >= 24 or challenge.last_checked and challenge.last_checked > timezone.now()-timedelta(minutes=1):
                raise ValidationError('Wait a minute between DNS checks; challenges allow at most 24 checks.')
            # Claim the check before enqueueing to prevent duplicate bursts.
            challenge.last_checked = timezone.now()
            challenge.attempts += 1
            challenge.save(update_fields=['last_checked', 'attempts'])
            def enqueue():
                from kombu.exceptions import KombuError
                from redis.exceptions import RedisError
                try:
                    verify_organization_domain.apply_async(args=[challenge.pk], ignore_result=True, retry=False)
                except (KombuError, RedisError, OSError):
                    import logging
                    logging.getLogger(__name__).warning('Organization DNS check could not be queued.')
            transaction.on_commit(enqueue)
        advance(governance)
        record(request, 'ORGANIZATION_DOMAIN_'+values['action'].upper(), brand, tenant, values['reason'])
        response = self.get(request, tenant_id)
        response.data['revision'] = governance.revision
        return response


@shared_task
def verify_organization_domain(challenge_id):
    import dns.exception
    import dns.resolver
    challenge = DomainVerification.objects.select_related('whitelabel__tenant').filter(pk=challenge_id, verification_type='TXT').first()
    if not challenge or challenge.created_at <= timezone.now()-timedelta(hours=24) or challenge.whitelabel.tenant.is_deleted or challenge.whitelabel.custom_domain != challenge.domain:
        return False
    try:
        answers = dns.resolver.resolve(f'_kriyopay-verify.{challenge.domain}', 'TXT', lifetime=4)
        verified = any(b''.join(row.strings).decode('utf-8') == challenge.expected_value for row in answers)
    except (dns.exception.DNSException, UnicodeError):
        verified = False
    with transaction.atomic():
        tenant, governance = locked_governance(challenge.whitelabel.tenant_id, allow_archived=True)
        brand = WhiteLabelConfig.objects.select_for_update().get(pk=challenge.whitelabel_id)
        current = DomainVerification.objects.filter(whitelabel=brand, domain=brand.custom_domain).order_by('-created_at', '-pk').first()
        if tenant.is_deleted or not current or current.pk != challenge.pk or brand.custom_domain != challenge.domain:
            return False
        challenge.verified, challenge.verified_at = verified, timezone.now() if verified else None
        challenge.save(update_fields=['verified', 'verified_at'])
        brand.domain_verified, brand.domain_verified_at = verified, challenge.verified_at
        brand.save(update_fields=['domain_verified', 'domain_verified_at'])
        advance(governance)
        AdminAuditLog.objects.create(action='ORGANIZATION_DOMAIN_CHECKED', tenant=tenant, object_type='DomainVerification', object_id=str(challenge.pk), metadata={'verified': verified})
    return verified
