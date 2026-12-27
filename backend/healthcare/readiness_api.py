from pathlib import Path

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response

from audit.models import AuditLog
from .views import HealthcareAPI

MODULES = {"advanced": "Advanced operations and payables", "integrations": "Read-only integration hub",
           "operations": "Patient administration and clinical access grants", "intelligence": "Advisory operational intelligence"}


class ModuleSettings(HealthcareAPI):
    readers = {"OWNER", "FINANCE", "APPROVER", "AUDITOR", "STORE", "HR", "EMPLOYEE"}
    def get(self, request):
        return Response({"modules": [{"key": key, "name": title,
            "enabled": bool(request.tenant.settings.get("healthcare_modules", {}).get(key, False)),
            "acceptance": "PENDING_CONSOLIDATED_VALIDATION"} for key, title in MODULES.items()],
            "clinical_access": "Explicit clinical role grants are required separately from financial membership.",
            "can_configure": self.role == "OWNER" and not request.membership.branch_scope_enabled,
            "external_requirements": ["Approved source interfaces and credentials", "Configured private storage and malware scanning",
                "Security and clinical assessment", "Backup restoration and performance validation", "Authorized pilot and production rollout"]})

    @transaction.atomic
    def patch(self, request):
        self.department_admin()
        from tenants.models import Tenant
        tenant = Tenant.objects.select_for_update().get(pk=request.tenant.pk)
        key = serializers.ChoiceField(choices=list(MODULES)).run_validation(request.data.get("module"))
        enabled = serializers.BooleanField().run_validation(request.data.get("enabled"))
        config = dict(tenant.settings or {})
        modules = dict(config.get("healthcare_modules", {}))
        modules[key] = enabled
        config["healthcare_modules"] = modules
        tenant.settings = config
        tenant.save(update_fields=["settings"])
        AuditLog.objects.create(tenant=tenant, actor=request.user, action="healthcare.module.configured",
            object_type="healthcare_module", object_id=key, metadata={"enabled": enabled, "validation": "pending"})
        return Response({"module": key, "enabled": enabled})


class Readiness(HealthcareAPI):
    def get(self, request):
        self.department_admin()
        root = Path(settings.CONTRACTS_PRIVATE_ROOT).resolve()
        media = Path(settings.MEDIA_ROOT).resolve()
        checks = [
            {"area": "Database", "configured": connection.vendor == "postgresql", "detail": "Production acceptance requires PostgreSQL migration and concurrency validation."},
            {"area": "Protected data encryption", "configured": bool(getattr(settings, "ERP_CREDENTIALS_KEY", "") or getattr(settings, "WEBHOOK_FERNET_KEY", "")), "detail": "Restore and rotation exercises remain deployment acceptance tasks."},
            {"area": "Malware scanning", "configured": bool(getattr(settings, "HR_CLAMD_HOST", "")), "detail": "Configuration is not proof of scanner availability or effectiveness."},
            {"area": "Private contract files", "configured": root != media and media not in root.parents, "detail": "Validate object permissions and authenticated downloads on the deployed storage backend."},
            {"area": "Full workflow acceptance", "configured": False, "detail": "Deferred until feature implementation is complete, as requested."},
            {"area": "External connectivity", "configured": False, "detail": "Provider specifications, credentials, authorization and environment validation required."},
            {"area": "Production approval", "configured": False, "detail": "Security, privacy, clinical, performance, recovery and pilot sign-off required. No compliance certification asserted."},
        ]
        return Response({"as_of": timezone.now(), "checks": checks, "production_ready": False,
            "validation_order": ["Schema and database migrations", "Backend financial and clinical rules", "Tenant, branch, department and consent access",
                "Browser workflows", "ERP regressions", "Concurrent booking, stock and settlement workloads",
                "Private file and integration security", "Backup/restore and performance", "Clinical and compliance assessment", "Pilot authorization"]})
