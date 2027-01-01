"""Read-only, staged financial synchronization using the existing ERP transport."""
import hashlib
import json
from datetime import timedelta
from types import SimpleNamespace

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from accounts.models import Membership
from erp.security import ERPError, credentials, encrypt, request as remote_request
from .delivery_models import HealthcareConnection, HealthcareSyncJob
from .extension_api import audit, scoped
from .revenue import EventRow, import_events
from .scope import lock_department_scope, require_departments
from .views import FINANCE, HealthcareAPI, inputs, page


def require_module(request, module):
    if not request.tenant.settings.get("healthcare_modules", {}).get(module, False):
        raise PermissionDenied(f"Enable the Healthcare {module} module in settings before using this workflow.")


def path_value(value, path):
    for key in path.split("."):
        value = value[int(key)] if isinstance(value, list) and key.isdigit() else value.get(key) if isinstance(value, dict) else None
    return value


def normalized(connection, records):
    if not isinstance(records, list) or not 1 <= len(records) <= 500:
        raise ValidationError("Stage between 1 and 500 source records.")
    rows = []
    for record in records:
        if not isinstance(record, dict):
            raise ValidationError("Each record must be a mapped object.")
        row = {key: path_value(record, source) for key, source in connection.mappings.items()}
        row.update(source=connection.pk.hex, department=connection.department)
        rows.append(row)
    validator = EventRow(data=rows, many=True)
    validator.is_valid(raise_exception=True)
    return json.loads(json.dumps(validator.validated_data, cls=DjangoJSONEncoder))


@transaction.atomic
def stage(connection, actor, key, records):
    connection = HealthcareConnection.objects.select_for_update().get(pk=connection.pk)
    rows = normalized(connection, records)
    digest = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    existing = connection.jobs.filter(idempotency_key=key).first()
    if existing:
        if existing.checksum != digest:
            raise ValidationError("This synchronization key already refers to different records.")
        return existing
    return HealthcareSyncJob.objects.create(branch=connection.branch, department=connection.department,
        created_by=actor, connection=connection, idempotency_key=key, checksum=digest, records=rows)


@transaction.atomic
def apply_job(pk, actor=None, skip_existing=False, resolution_reference=""):
    job = HealthcareSyncJob.objects.select_related("connection__branch__tenant", "created_by").get(pk=pk)
    if job.status == "APPLIED":
        return job
    if job.status not in {"STAGED", "RETRY"} and not (skip_existing and job.status == "DEAD_LETTER"):
        raise ValidationError("Only staged or retryable jobs can be applied.")
    tenant = job.branch.tenant
    member = Membership.objects.filter(tenant=tenant, user=actor or job.created_by, is_active=True, user__is_active=True, role__in=FINANCE).first()
    if not member:
        raise PermissionDenied("The synchronization owner no longer has access.")
    member = Membership.objects.select_for_update().select_related("user").get(pk=member.pk)
    if not member.is_active or not member.user.is_active or member.role not in FINANCE:
        raise PermissionDenied("The synchronization owner's current membership no longer permits imports.")
    job = HealthcareSyncJob.objects.select_for_update().select_related("connection__branch__tenant").get(pk=pk)
    if job.status == "APPLIED":
        return job
    if job.status not in {"STAGED", "RETRY"} and not (skip_existing and job.status == "DEAD_LETTER"):
        raise ValidationError("Only staged or retryable jobs can be applied.")
    from accounts.workspace_access import workspace_is_operational
    from admin_console.services import entitlements_for
    context = SimpleNamespace(tenant=tenant, membership=member, user=member.user, query_params={"branch": str(job.branch_id)}, headers={}, META={})
    require_module(context, "integrations")
    if (not workspace_is_operational(tenant) or not job.branch.active
        or not entitlements_for(tenant)["features"].get("healthcare", {}).get("enabled")
        or not scoped(HealthcareConnection, context).filter(pk=job.connection_id).exists()):
        raise PermissionDenied("Current workspace, branch or department access blocks this synchronization.")
    require_departments(context, job.branch, {job.department})
    records = job.records
    skipped = []
    if skip_existing:
        if member.user_id == job.created_by_id or len(resolution_reference.strip()) < 8:
            raise PermissionDenied("A different finance reviewer must provide a source-conflict resolution reference.")
        from .models import ServiceEvent
        existing = set(ServiceEvent.objects.filter(branch=job.branch, source=job.connection.pk.hex,
            source_id__in=[row["source_id"] for row in records]).values_list("source_id", flat=True))
        skipped = [row["source_id"] for row in records if row["source_id"] in existing]
        records = [row for row in records if row["source_id"] not in existing]
    job.attempts += 1
    try:
        with transaction.atomic():
            validator = EventRow(data=records, many=True)
            validator.is_valid(raise_exception=True)
            job.result = import_events(job.branch, member.user, validator.validated_data)
            if skip_existing:
                job.result.update(skipped_source_references=skipped, resolution_reference=resolution_reference)
        job.status, job.error, job.next_attempt = "APPLIED", "", None
    except ValidationError:
        job.status = "DEAD_LETTER" if job.attempts >= 5 else "RETRY"
        job.error = "Source validation or replay conflict requires review. Correct the source and stage a new synchronization key."
        job.next_attempt = timezone.now() + timedelta(minutes=2 ** job.attempts) if job.status == "RETRY" else None
    job.save(update_fields=["attempts", "result", "status", "error", "next_attempt"])
    from audit.models import AuditLog
    AuditLog.objects.create(tenant=tenant, branch=job.branch, actor=member.user, action="healthcare.integration.applied" if job.status == "APPLIED" else "healthcare.integration.retry_recorded",
        object_type="healthcare_sync_job", object_id=str(job.pk), metadata={"status": job.status, "attempt": job.attempts, "skipped": len(skipped), "resolution_reference": resolution_reference})
    return job


class ConnectionInput(serializers.ModelSerializer):
    credentials = serializers.JSONField(write_only=True, required=False)
    endpoint = serializers.CharField(max_length=1000, required=False, allow_blank=True)
    class Meta:
        model = HealthcareConnection
        fields = ["name", "department", "adapter", "endpoint", "records_path", "mappings", "interval_minutes", "credentials"]
    def validate(self, data):
        data.setdefault("interval_minutes", 60)
        data.setdefault("mappings", {key: key for key in EventRow.Meta.fields if key not in {"source", "department"}})
        if not 5 <= data["interval_minutes"] <= 10080:
            raise ValidationError("Schedule intervals must be between 5 minutes and 7 days.")
        if not isinstance(data["mappings"], dict) or any(key not in EventRow.Meta.fields or not isinstance(value, str)
            or len(value) > 100 for key, value in data["mappings"].items()):
            raise ValidationError("Map known financial import fields to bounded source field paths.")
        return data


class IntegrationAPI(HealthcareAPI):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        require_module(request, "integrations")


class Connections(IntegrationAPI):
    def get(self, request):
        from .adapters import capabilities
        return page(request, scoped(HealthcareConnection, request).order_by("name"), lambda row: {
            "id": row.pk, "name": row.name, "department": row.department, "adapter": row.adapter,
            "endpoint": row.endpoint, "mappings": row.mappings, "enabled": row.enabled, "version": row.version,
            "records_path": row.records_path,
            "interval_minutes": row.interval_minutes, "status": row.status, "last_run": row.last_run,
            "last_error": row.last_error, "consecutive_failures": row.consecutive_failures,
            "remote_pull_available": capabilities(row), "has_credentials": bool(row.encrypted_credentials)})

    @transaction.atomic
    def post(self, request):
        self.require(FINANCE)
        lock_department_scope(request)
        branch = self.branch(request)
        data = inputs(ConnectionInput, request.data)
        require_departments(request, branch, {data["department"]})
        secret = data.pop("credentials", {})
        if (not isinstance(secret, dict) or set(secret) - {"bearer_token", "username", "password"}
            or any(not isinstance(value, str) or len(value) > 8192 for value in secret.values())):
            raise ValidationError("Use bounded bearer-token or SFTP username/password credentials.")
        try:
            encrypted = encrypt(secret) if secret else ""
        except ERPError as error:
            raise ValidationError(str(error)) from None
        row = HealthcareConnection.objects.create(branch=branch, created_by=request.user, encrypted_credentials=encrypted, **data)
        audit(request, row, "integration.created")
        return Response({"id": row.pk}, status=201)


class ConnectionAction(IntegrationAPI):
    @transaction.atomic
    def post(self, request, pk):
        self.require(FINANCE)
        lock_department_scope(request)
        row = get_object_or_404(scoped(HealthcareConnection, request).select_for_update(), pk=pk)
        action = serializers.ChoiceField(choices=["ENABLE", "DISABLE", "PULL", "STAGE", "ROTATE_CREDENTIALS"]).run_validation(request.data.get("action"))
        if action == "ROTATE_CREDENTIALS":
            if row.version != serializers.IntegerField().run_validation(request.data.get("version")):
                raise ValidationError("Refresh the integration before changing credentials.")
            secret = request.data.get("credentials")
            if (not isinstance(secret, dict) or not secret or set(secret) - {"bearer_token", "username", "password"}
                or any(not isinstance(value, str) or not value or len(value) > 8192 for value in secret.values())):
                raise ValidationError("Provide supported replacement credentials.")
            try:
                row.encrypted_credentials = encrypt(secret)
            except ERPError as error:
                raise ValidationError(str(error)) from None
            row.version += 1
            row.save(update_fields=["encrypted_credentials", "version"])
            audit(request, row, "integration.credentials_rotated")
            return Response({"version": row.version, "has_credentials": True})
        if action in {"ENABLE", "DISABLE"}:
            if row.version != serializers.IntegerField().run_validation(request.data.get("version")):
                raise ValidationError("Refresh the integration before changing its schedule.")
            from .adapters import capabilities
            if action == "ENABLE" and not capabilities(row):
                raise ValidationError("Configure an available read-only pull adapter before enabling its schedule.")
            row.enabled, row.version = action == "ENABLE", row.version+1
            row.status = "SCHEDULED" if row.enabled else "PAUSED"
            row.next_run = timezone.now() if row.enabled else None
            row.save(update_fields=["enabled", "version", "next_run", "status"])
            audit(request, row, "integration.toggled")
            return Response({"enabled": row.enabled})
        key = serializers.UUIDField().run_validation(request.data.get("idempotency_key"))
        records = request.data.get("records")
        if action == "STAGE" and row.adapter == "HL7" and "message" in request.data:
            from .adapters import hl7_financial_records
            records = hl7_financial_records(request.data["message"])
        if action == "STAGE" and request.FILES.get("file"):
            from .revenue import parsed_file
            records = parsed_file(request.FILES["file"])
        if action == "PULL":
            records = pull_records(row)
        job = stage(row, request.user, key, records)
        row.status, row.last_run = "STAGED", timezone.now()
        row.save(update_fields=["status", "last_run"])
        audit(request, row, "integration.staged")
        return Response({"id": job.pk, "status": job.status}, status=201)


def pull_records(connection):
    from .adapters import pull
    return pull(connection)


class SyncJobs(IntegrationAPI):
    def get(self, request):
        return page(request, scoped(HealthcareSyncJob, request).order_by("-created_at"), lambda row: {
            "id": row.pk, "connection": row.connection_id, "status": row.status, "records": len(row.records),
            "attempts": row.attempts, "error": row.error, "result": row.result, "next_attempt": row.next_attempt})

    @transaction.atomic
    def post(self, request, pk):
        self.require(FINANCE)
        lock_department_scope(request)
        row = get_object_or_404(scoped(HealthcareSyncJob, request).select_for_update(), pk=pk)
        action = serializers.ChoiceField(choices=["APPLY", "DISCARD", "RETAIN_EXISTING"]).run_validation(request.data.get("action", "APPLY"))
        if action == "DISCARD":
            if row.status not in {"STAGED", "RETRY", "DEAD_LETTER"}:
                raise ValidationError("Only unapplied records can be discarded.")
            row.status, row.next_attempt = "CANCELLED", None
            row.save(update_fields=["status", "next_attempt"])
            audit(request, row, "integration.discarded")
            return Response({"status": row.status})
        reference = serializers.CharField(max_length=100).run_validation(request.data.get("reference")) if action == "RETAIN_EXISTING" else ""
        row = apply_job(pk, request.user, skip_existing=action == "RETAIN_EXISTING", resolution_reference=reference)
        return Response({"status": row.status, "result": row.result, "error": row.error})
