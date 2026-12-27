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
def apply_job(pk, actor=None):
    job = HealthcareSyncJob.objects.select_for_update().select_related("connection__branch__tenant", "created_by").get(pk=pk)
    if job.status == "APPLIED":
        return job
    if job.status not in {"STAGED", "RETRY"}:
        raise ValidationError("Only staged or retryable jobs can be applied.")
    tenant = job.branch.tenant
    member = Membership.objects.filter(tenant=tenant, user=actor or job.created_by, is_active=True, user__is_active=True, role__in=FINANCE).first()
    if not member:
        raise PermissionDenied("The synchronization owner no longer has access.")
    from accounts.workspace_access import workspace_is_operational
    from admin_console.services import entitlements_for
    context = SimpleNamespace(tenant=tenant, membership=member, user=member.user, query_params={"branch": str(job.branch_id)})
    require_module(context, "integrations")
    if (not workspace_is_operational(tenant) or not job.branch.active
        or not entitlements_for(tenant)["features"].get("healthcare", {}).get("enabled")
        or not scoped(HealthcareConnection, context).filter(pk=job.connection_id).exists()):
        raise PermissionDenied("Current workspace, branch or department access blocks this synchronization.")
    require_departments(context, job.branch, {job.department})
    job.attempts += 1
    try:
        with transaction.atomic():
            validator = EventRow(data=job.records, many=True)
            validator.is_valid(raise_exception=True)
            job.result = import_events(job.branch, member.user, validator.validated_data)
        job.status, job.error, job.next_attempt = "APPLIED", "", None
    except ValidationError:
        job.status = "DEAD_LETTER" if job.attempts >= 5 else "RETRY"
        job.error = "Source validation or replay conflict requires review. Correct the source and stage a new synchronization key."
        job.next_attempt = timezone.now() + timedelta(minutes=2 ** job.attempts) if job.status == "RETRY" else None
    job.save(update_fields=["attempts", "result", "status", "error", "next_attempt"])
    return job


class ConnectionInput(serializers.ModelSerializer):
    credentials = serializers.JSONField(write_only=True, required=False)
    class Meta:
        model = HealthcareConnection
        fields = ["name", "department", "adapter", "endpoint", "mappings", "interval_minutes", "credentials"]
    def validate(self, data):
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
        return page(request, scoped(HealthcareConnection, request).order_by("name"), lambda row: {
            "id": row.pk, "name": row.name, "department": row.department, "adapter": row.adapter,
            "endpoint": row.endpoint, "mappings": row.mappings, "enabled": row.enabled, "version": row.version,
            "interval_minutes": row.interval_minutes, "status": row.status, "last_run": row.last_run,
            "remote_pull_available": row.adapter in {"REST", "FHIR"}, "has_credentials": bool(row.encrypted_credentials)})

    @transaction.atomic
    def post(self, request):
        self.require(FINANCE)
        lock_department_scope(request)
        branch = self.branch(request)
        data = inputs(ConnectionInput, request.data)
        require_departments(request, branch, {data["department"]})
        secret = data.pop("credentials", {})
        if not isinstance(secret, dict) or set(secret) - {"bearer_token"}:
            raise ValidationError("Only a bearer_token credential is supported by the read-only transport.")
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
        action = serializers.ChoiceField(choices=["ENABLE", "DISABLE", "PULL", "STAGE"]).run_validation(request.data.get("action"))
        if action in {"ENABLE", "DISABLE"}:
            if row.version != serializers.IntegerField().run_validation(request.data.get("version")):
                raise ValidationError("Refresh the integration before changing its schedule.")
            if action == "ENABLE" and (row.adapter not in {"REST", "FHIR"} or not row.endpoint):
                raise ValidationError("Only configured read-only REST/FHIR pulls support automatic schedules. Other adapters use staged financial records.")
            row.enabled, row.version = action == "ENABLE", row.version+1
            row.next_run = timezone.now() if row.enabled else None
            row.save(update_fields=["enabled", "version", "next_run"])
            audit(request, row, "integration.toggled")
            return Response({"enabled": row.enabled})
        key = serializers.UUIDField().run_validation(request.data.get("idempotency_key"))
        records = request.data.get("records")
        if action == "STAGE" and request.FILES.get("file"):
            from .revenue import parsed_file
            records = parsed_file(request.FILES["file"])
        if action == "PULL":
            records = pull_records(row)
        job = stage(row, request.user, key, records)
        audit(request, row, "integration.staged")
        return Response({"id": job.pk, "status": job.status}, status=201)


def pull_records(connection):
    if connection.adapter not in {"REST", "FHIR"} or not connection.endpoint:
        raise ValidationError("This adapter requires an approved source-side export staged as financial records.")
    try:
        secret = credentials(connection)
        headers = {"Accept": "application/fhir+json" if connection.adapter == "FHIR" else "application/json"}
        if secret.get("bearer_token"):
            headers["Authorization"] = "Bearer " + secret["bearer_token"]
        payload = remote_request(connection.endpoint, headers=headers)
    except ERPError as error:
        raise ValidationError(str(error)) from None
    if connection.adapter == "FHIR":
        if payload.get("resourceType") != "Bundle":
            raise ValidationError("The configured FHIR endpoint must return a JSON Bundle.")
        return [entry.get("resource", {}) for entry in payload.get("entry", [])]
    return payload.get("records")


class SyncJobs(IntegrationAPI):
    def get(self, request):
        return page(request, scoped(HealthcareSyncJob, request).order_by("-created_at"), lambda row: {
            "id": row.pk, "connection": row.connection_id, "status": row.status, "records": len(row.records),
            "attempts": row.attempts, "error": row.error, "result": row.result, "next_attempt": row.next_attempt})

    def post(self, request, pk):
        self.require(FINANCE)
        get_object_or_404(scoped(HealthcareSyncJob, request), pk=pk)
        row = apply_job(pk, request.user)
        return Response({"status": row.status, "result": row.result, "error": row.error})
