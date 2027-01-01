from rest_framework.permissions import SAFE_METHODS, BasePermission

from .mfa import requires_mfa, verified_session
from .models import AdminStaff


class IsAdminStaff(BasePermission):
    message = 'product administration staff access is required.'

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        staff = AdminStaff.objects.select_related('user').filter(user=request.user, is_active=True).first()
        if not staff:
            self.message = 'This account is not assigned an active product administration staff role.'
            from .models import AdminAuditLog

            AdminAuditLog.objects.create(
                actor=request.user,
                action='ADMIN_ACCESS_DENIED',
                object_type=view.__class__.__name__,
                metadata={'path': request.path, 'method': request.method},
            )
            return False
        request.admin_staff = staff

        if request.path.startswith('/api/v1/admin/'):
            # Explicit capability revocations must not be bypassed through old
            # URLs. Grants never widen a legacy view's role-based authorization.
            domain = request.path.removeprefix('/api/v1/admin/').split('/', 1)[0]
            capability = {
                'companies': 'organizations.read', 'features': 'applications.read',
                'feature-flags': 'applications.read', 'configuration': 'applications.read',
                'plans': 'billing.read', 'subscriptions': 'billing.read',
                'payments': 'billing.read', 'billing': 'billing.read',
                'billing-invoices': 'billing.read', 'refunds': 'billing.read',
                'analytics': 'billing.read', 'security': 'security.read',
                'operations': 'infrastructure.read', 'audit-logs': 'audit.read',
                'announcements': 'notifications.read',
                'webhooks': 'integrations.read',
            }.get(domain)
            denied_capabilities = [capability] if capability else []
            if request.path.startswith('/api/v1/admin/security/gdpr-requests'):
                from .platform_access import capabilities_for
                if 'privacy.read' not in capabilities_for(staff):
                    self.message = 'Privacy request access requires privacy read capability.'
                    return False
            if request.method not in SAFE_METHODS and capability:
                denied_capabilities.append({'organizations.read': 'organizations.manage', 'applications.read': 'applications.manage',
                                            'billing.read': 'billing.manage', 'notifications.read': 'notifications.manage', 'integrations.read': 'integrations.manage'}.get(capability, capability))
            if denied_capabilities and staff.platform_overrides.filter(capability__in=denied_capabilities, allowed=False).exists():
                self.message = 'This platform capability has been revoked.'
                return False

        # New specialist roles are confined to capability-scoped platform APIs.
        # Legacy views without role declarations must not grant them broad access.
        if (staff.role in {'SECURITY_ADMIN', 'INFRA_ADMIN', 'AUDITOR'}
                and not request.path.startswith('/api/v1/platform/')
                and request.path not in {'/api/v1/admin/auth/me', '/api/v1/admin/auth/change-password'}):
            self.message = 'Use the permission-scoped platform control plane for this staff role.'
            return False

        # Assurance belongs to this session, including optional staff MFA.
        if requires_mfa(staff) and not verified_session(staff, request.auth):
            self.message = (
                'Staff access requires MFA for this session. Sign in again and complete two-factor authentication.'
            )
            from .models import AdminAuditLog

            AdminAuditLog.objects.create(
                actor=request.user,
                actor_role=staff.role,
                action='ADMIN_MFA_REQUIRED_BUT_NOT_COMPLETED',
                object_type=view.__class__.__name__,
                metadata={'path': request.path, 'method': request.method},
            )
            return False

        from .platform_settings import platform_source_allowed
        if not platform_source_allowed(request):
            self.message = 'This connection address is not permitted for platform administration.'
            from .models import AdminAuditLog
            AdminAuditLog.objects.create(actor=request.user, actor_role=staff.role, action='PLATFORM_IP_ACCESS_DENIED',
                                         metadata={'path': request.path, 'source': str(request.META.get('REMOTE_ADDR', ''))[:45]})
            return False

        allowed = getattr(view, 'allowed_roles', None)
        if allowed is None:
            allowed = getattr(self, 'allowed_roles', None)
        if allowed and staff.role not in allowed:
            from .models import AdminAuditLog

            AdminAuditLog.objects.create(
                actor=request.user,
                actor_role=staff.role,
                action='ADMIN_PERMISSION_DENIED',
                object_type=view.__class__.__name__,
                metadata={'path': request.path, 'method': request.method},
            )
            return False
        if request.method not in SAFE_METHODS and staff.role == AdminStaff.Role.READ_ONLY:
            from .models import AdminAuditLog

            AdminAuditLog.objects.create(
                actor=request.user,
                actor_role=staff.role,
                action='ADMIN_PERMISSION_DENIED',
                object_type=view.__class__.__name__,
                metadata={'path': request.path, 'method': request.method},
            )
            return False
        return True


class IsSuperAdmin(IsAdminStaff):
    allowed_roles = [AdminStaff.Role.SUPER_ADMIN]


class IsBillingAdmin(IsAdminStaff):
    allowed_roles = [AdminStaff.Role.SUPER_ADMIN, AdminStaff.Role.BILLING_ADMIN]
