"""Scanned private support evidence with per-request authorization and retention."""
from datetime import timedelta
from celery import shared_task
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema
from tenants.models import Tenant
from .models import PlatformSupportAttachment, PlatformSupportTicket, OrganizationGovernance, AdminAuditLog
from .platform_services import record
from .platform_views import PlatformView, page_response
from .support_center import CustomerTickets


def attachment_data(row):
    return {'id': str(row.pk), 'filename': row.filename, 'media_type': row.media_type,
            'size_bytes': row.size_bytes, 'internal': row.internal, 'created_at': row.created_at,
            'retain_until': row.retain_until, 'available': not row.purged_at}


def ticket_for(request, ticket_id, customer, lock=False):
    if customer:
        _, rows = CustomerTickets().rows(request)
    else:
        rows = PlatformSupportTicket.objects.filter(tenant__is_deleted=False)
    if lock:
        rows = rows.select_for_update()
    return get_object_or_404(rows, pk=ticket_id)


def attachment_rows(ticket, customer):
    rows = ticket.attachments.all()
    return rows.filter(internal=False) if customer else rows


class AttachmentInput(serializers.Serializer):
    file = serializers.FileField()
    internal = serializers.BooleanField(default=False)


class AttachmentActions:
    parser_classes = [MultiPartParser, FormParser]
    customer = False

    def get(self, request, ticket_id, attachment_id=None):
        ticket = ticket_for(request, ticket_id, self.customer)
        rows = attachment_rows(ticket, self.customer)
        if not attachment_id:
            return page_response(request, rows.order_by('-created_at', '-pk'), attachment_data)
        row = get_object_or_404(rows, pk=attachment_id, purged_at__isnull=True)
        try:
            source = row.private_file.open('rb')
        except (OSError, ValueError):
            raise NotFound('This private attachment is unavailable.') from None
        record(request, 'SUPPORT_ATTACHMENT_DOWNLOADED', row, ticket.tenant)
        response = FileResponse(source, as_attachment=True, filename=row.filename, content_type='application/octet-stream')
        response['Cache-Control'] = 'private, no-store'
        response['Pragma'] = 'no-cache'
        response['X-Content-Type-Options'] = 'nosniff'
        response['Content-Security-Policy'] = "default-src 'none'; sandbox"
        return response

    @extend_schema(request={'multipart/form-data': AttachmentInput})
    def post(self, request, ticket_id, attachment_id=None):
        if attachment_id:
            from rest_framework.exceptions import MethodNotAllowed
            raise MethodNotAllowed('POST')
        ticket_for(request, ticket_id, self.customer)
        form = AttachmentInput(data=request.data)
        form.is_valid(raise_exception=True)
        internal = form.validated_data['internal']
        if self.customer and internal:
            raise serializers.ValidationError('Customers cannot create internal staff attachments.')
        # Reuse the existing fail-closed signature/MIME/size/ClamAV validator.
        from contracts.document_api import checked_upload
        content, filename, media_type, checksum = checked_upload(request.FILES.get('file'))
        stored = None
        try:
            with transaction.atomic():
                candidate = ticket_for(request, ticket_id, self.customer)
                Tenant.objects.select_for_update().get(pk=candidate.tenant_id)
                ticket = ticket_for(request, ticket_id, self.customer, lock=True)
                if ticket.status == 'CLOSED':
                    raise serializers.ValidationError('This support ticket is closed.')
                prior = ticket.attachments.filter(checksum_sha256=checksum, internal=internal, purged_at__isnull=True).first()
                if prior:
                    return Response(attachment_data(prior))
                if ticket.attachments.filter(purged_at__isnull=True).count() >= 10:
                    raise serializers.ValidationError('A ticket can retain at most ten attachments.')
                governance = OrganizationGovernance.objects.filter(tenant_id=ticket.tenant_id).first()
                days = governance.retention_days if governance else 365
                stored = PlatformSupportAttachment(ticket=ticket, uploaded_by=request.user,
                    filename=filename, media_type=media_type, size_bytes=len(content), checksum_sha256=checksum,
                    internal=internal, retain_until=timezone.now()+timedelta(days=days))
                stored.private_file.save(filename, ContentFile(content), save=False)
                stored.save()
                record(request, 'SUPPORT_ATTACHMENT_UPLOADED', stored, ticket.tenant, metadata={'internal': internal, 'size_bytes': len(content)})
                return Response(attachment_data(stored), status=201)
        except Exception:
            if stored is not None and stored.private_file.name:
                stored.private_file.delete(save=False)
            raise


class SupportAttachments(AttachmentActions, PlatformView):
    capabilities = {'GET': 'support.read', 'POST': 'support.manage'}


class CustomerSupportAttachments(AttachmentActions, CustomerTickets):
    customer = True

    def patch(self, request, *args, **kwargs):
        from rest_framework.exceptions import MethodNotAllowed
        raise MethodNotAllowed('PATCH')


@shared_task
def purge_expired_support_attachments():
    now = timezone.now()
    candidates = list(PlatformSupportAttachment.objects.filter(purged_at__isnull=True, retain_until__lte=now)
                      .order_by('retain_until').values_list('pk', 'ticket__tenant_id')[:100])
    count = 0
    for pk, tenant_id in candidates:
        with transaction.atomic():
            Tenant.objects.select_for_update().get(pk=tenant_id)
            row = PlatformSupportAttachment.objects.select_for_update().get(pk=pk)
            policy = OrganizationGovernance.objects.filter(tenant_id=tenant_id).first()
            if row.purged_at or row.retain_until > now or (policy and policy.legal_hold):
                continue
            promised = max(row.retain_until, row.created_at+timedelta(days=policy.retention_days if policy else 365))
            if promised > now:
                row.retain_until = promised
                row.save(update_fields=['retain_until'])
                continue
            row.private_file.delete(save=False)
            row.purged_at = now
            row.save(update_fields=['private_file', 'purged_at'])
            AdminAuditLog.objects.create(action='SUPPORT_ATTACHMENT_PURGED', tenant_id=tenant_id,
                object_type='PlatformSupportAttachment', object_id=str(row.pk))
            count += 1
    return count
