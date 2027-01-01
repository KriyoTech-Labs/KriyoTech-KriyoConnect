"""Explicit, fail-closed capabilities for the platform API."""
from .models import AdminStaff
from .permissions import IsAdminStaff

CAPABILITIES = frozenset({
    'overview.read', 'organizations.read', 'organizations.provision',
    'applications.read', 'billing.read', 'security.read', 'infrastructure.read',
    'audit.read', 'access.manage', 'support.request', 'applications.manage', 'billing.manage', 'usage.read', 'usage.manage', 'organizations.manage', 'support.read', 'support.manage',
    'integrations.read', 'automation.read', 'automation.manage', 'notifications.read', 'notifications.manage', 'settings.read', 'settings.manage',
    'database.read', 'data.export', 'data.restore',
    'users.read', 'users.manage',
    'organizations.verify', 'organizations.offboard',
    'integrations.manage',
    'privacy.read', 'privacy.manage',
})
ROLE_CAPABILITIES = {
    'SUPER_ADMIN': CAPABILITIES,
    'ADMIN': frozenset({'overview.read', 'organizations.read', 'organizations.provision', 'organizations.manage', 'applications.read', 'applications.manage', 'support.request', 'users.read', 'users.manage'}),
    'BILLING_ADMIN': frozenset({'overview.read', 'organizations.read', 'billing.read', 'billing.manage', 'usage.read'}),
    'SUPPORT': frozenset({'overview.read', 'organizations.read', 'applications.read', 'support.request', 'support.read', 'support.manage'}),
    'SECURITY_ADMIN': frozenset({'overview.read', 'security.read', 'audit.read', 'users.read', 'users.manage', 'privacy.read', 'privacy.manage'}),
    'INFRA_ADMIN': frozenset({'overview.read', 'infrastructure.read', 'database.read', 'integrations.read', 'automation.read', 'automation.manage'}),
    'AUDITOR': frozenset({'overview.read', 'organizations.read', 'applications.read', 'audit.read', 'privacy.read'}),
    'READ_ONLY': frozenset({'overview.read', 'organizations.read', 'applications.read'}),
}


def capabilities_for(staff):
    if not staff.is_active or not staff.user.is_active:
        return frozenset()
    values = set(ROLE_CAPABILITIES.get(staff.role, ()))
    for capability, allowed in staff.platform_overrides.values_list('capability', 'allowed'):
        if capability not in CAPABILITIES or capability == 'access.manage':
            continue  # Privilege delegation is reserved for Super Admin.
        if allowed:
            values.add(capability)
        else:
            values.discard(capability)
    if staff.role in {AdminStaff.Role.READ_ONLY, AdminStaff.Role.AUDITOR}:
        values = {value for value in values if value.endswith('.read')}
    return frozenset(values)


class HasPlatformCapability(IsAdminStaff):
    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        required = getattr(view, 'capabilities', {}).get(request.method)
        if request.method == 'OPTIONS':
            return True
        if request.method == 'HEAD':
            required = getattr(view, 'capabilities', {}).get('GET')
        allowed = required and required in capabilities_for(request.admin_staff)
        if not allowed:
            from .models import AdminAuditLog
            AdminAuditLog.objects.create(
                actor=request.user, actor_role=request.admin_staff.role,
                action='PLATFORM_PERMISSION_DENIED', object_type=view.__class__.__name__,
                metadata={'method': request.method, 'capability': required},
            )
            self.message = 'The required platform capability is not assigned.'
        return bool(allowed)
