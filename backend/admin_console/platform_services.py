"""Transactions and narrow support access; never mint customer credentials."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import Membership
from .models import AdminAuditLog, AdminStaff, SupportAccessSession
from .platform_access import CAPABILITIES


def record(request, action, obj=None, tenant=None, reason='', metadata=None):
    return AdminAuditLog.objects.create(
        actor=request.user,
        actor_role=getattr(getattr(request, 'admin_staff', None), 'role', ''),
        action=action, tenant=tenant,
        object_type=type(obj).__name__ if obj else '', object_id=str(obj.pk) if obj else '',
        reason=reason,
        metadata={**(metadata or {}), 'request_id': str(getattr(request, '_request_id', ''))[:100],
                  'ip': str(request.META.get('REMOTE_ADDR', ''))[:45]},
    )


@transaction.atomic
def change_capability(request, target_id, capability, allowed, reason):
    from .models import PlatformPermissionOverride
    # Re-check under a lock to serialize with demotion/revocation operations.
    actor = AdminStaff.objects.select_for_update().get(pk=request.admin_staff.pk)
    if actor.role != AdminStaff.Role.SUPER_ADMIN or not actor.is_active:
        raise PermissionDenied('Only an active Super Admin can change capabilities.')
    target = AdminStaff.objects.select_for_update().get(pk=target_id)
    if target.pk == actor.pk or capability == 'access.manage' or capability not in CAPABILITIES:
        raise ValidationError('Self changes and delegation of access management are prohibited.')
    before = PlatformPermissionOverride.objects.filter(staff=target, capability=capability).values_list('allowed', flat=True).first()
    PlatformPermissionOverride.objects.update_or_create(staff=target, capability=capability, defaults={'allowed': allowed})
    target.session_version += 1
    target.save(update_fields=['session_version'])
    record(request, 'PLATFORM_CAPABILITY_CHANGED', target, reason=reason,
           metadata={'capability': capability, 'before': before, 'allowed': allowed, 'sessions_revoked': True})
    return target


@transaction.atomic
def request_support(request, tenant, justification, minutes):
    from tenants.models import Tenant
    Tenant.objects.select_for_update().get(pk=tenant.pk)
    if SupportAccessSession.objects.filter(staff=request.admin_staff, tenant=tenant, revoked_at__isnull=True,
                                           expires_at__gt=timezone.now()).exists():
        raise ValidationError('Revoke the existing support session before requesting another for this organization.')
    session = SupportAccessSession.objects.create(
        staff=request.admin_staff, tenant=tenant, justification=justification,
        expires_at=timezone.now() + timedelta(minutes=minutes),
    )
    record(request, 'SUPPORT_ACCESS_REQUESTED', session, tenant, justification)
    from notifications.models import Notification, NotificationPreference
    owners = Membership.objects.filter(tenant=tenant, is_active=True, user__is_active=True,
                                       role=Membership.Role.OWNER, branch_scope_enabled=False).exclude(user=request.user)
    for owner in owners:
        preferences = NotificationPreference.objects.filter(tenant=tenant, user_id=owner.user_id).values_list('preferences', flat=True).first() or {}
        if isinstance(preferences, dict) and preferences.get('support') is False:
            continue
        Notification.objects.create(tenant=tenant, recipient_id=owner.user_id, channel='IN_APP', status='DELIVERED',
            payload={'category': 'support', 'title': 'Customer approval requested',
                     'body': 'A platform support administrator requested time-limited read-only access. Review the request in support approvals.',
                     'link': '/support-access', 'support_session_id': str(session.pk)})
    return session


@transaction.atomic
def decide_support(request, session, approve):
    session = SupportAccessSession.objects.select_for_update().get(pk=session.pk)
    if session.expires_at <= timezone.now() or session.revoked_at:
        raise ValidationError('This support request is no longer available.')
    if approve:
        if session.staff.user_id == request.user.pk:
            raise PermissionDenied('Administrators cannot approve their own support access.')
        if session.approved_at:
            return session
        session.approved_at, session.approved_by = timezone.now(), request.user
    else:
        session.revoked_at = timezone.now()
    session.save(update_fields=['approved_at', 'approved_by', 'revoked_at'])
    record(request, 'SUPPORT_ACCESS_APPROVED' if approve else 'SUPPORT_ACCESS_REVOKED', session, session.tenant)
    return session


def support_snapshot(request, session):
    # Must be revalidated at every access, including customer consent revocation.
    if (session.staff_id != request.admin_staff.pk or session.revoked_at
            or not session.approved_at or session.expires_at <= timezone.now()
            or session.tenant.is_deleted
            or not Membership.objects.filter(tenant=session.tenant, user=session.approved_by,
                                             user__is_active=True, role=Membership.Role.OWNER, is_active=True,
                                             branch_scope_enabled=False).exists()):
        raise PermissionDenied('An active customer-approved support session is required.')
    record(request, 'SUPPORT_SUMMARY_VIEWED', session, session.tenant, session.justification)
    return {'id': str(session.tenant_id), 'name': session.tenant.name,
            'workspace_key': session.tenant.workspace_key,
            'users': Membership.objects.filter(tenant=session.tenant, is_active=True).count(),
            'read_only': True, 'support_session_id': str(session.pk), 'expires_at': session.expires_at}
