"""Scoped staff queue console, owned patient progress and read-only kiosk API."""
import secrets
from collections import defaultdict
from datetime import timedelta
from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.throttling import UserRateThrottle, AnonRateThrottle
from .administration_api import AdministrationAPI, clinical_rows, clinical_write, consent, professional
from .delivery_models import HealthcareAppointment, HealthcarePractitioner, HealthcareRoleGrant
from .flow_models import PatientFlowQueue, PatientFlowTicket, ACTIVE_FLOW_STATES
from .flow_services import event, issue_for_arrival, new_segment, valid_practitioner, validate_ticket_patient
from .frontdesk_api import PatientAPI, digest
from .hospital_extended_workflows import patient_group, with_current_consent
from .scope import lock_department_scope

READ = {"ADMINISTRATOR", "RECEPTION", "PRACTITIONER", "NURSE", "PATIENT_SERVICES"}
DESK = {"ADMINISTRATOR", "RECEPTION"}


class PatientFlowRate(UserRateThrottle):
    scope = "patient_flow"
    rate = "1200/hour"


class QueueDisplayRate(AnonRateThrottle):
    scope = "queue_display"
    rate = "10000/hour"


def queue_rows(request):
    return clinical_rows(PatientFlowQueue, request, READ).select_related("practitioner__employee__user", "branch")


def roles_for(request, queue):
    if not hasattr(request, "flow_roles"):
        request.flow_roles = {}
    key = (queue.branch_id, queue.department)
    if key not in request.flow_roles:
        request.flow_roles[key] = set(HealthcareRoleGrant.objects.filter(membership=request.membership, branch=queue.branch,
            department=queue.department).values_list("role", flat=True))
    return request.flow_roles[key]


def doctor(request, queue):
    clinical_write(request, queue.branch, queue.department, {"PRACTITIONER"})
    professional(request, queue.practitioner)


def own_doctor(request, queue):
    practitioner = queue.practitioner
    return "PRACTITIONER" in roles_for(request, queue) and practitioner.employee.user_id == request.user.pk and practitioner.active and bool(
        practitioner.verified_by_id) and practitioner.license_expires >= timezone.localdate() and practitioner.employee.status == "ACTIVE"


def version(row, value):
    if row.version != serializers.IntegerField(min_value=1).run_validation(value):
        raise ValidationError("This queue or token changed. Refresh before continuing.")


def queue_data(row, request):
    roles = roles_for(request, row)
    mine = own_doctor(request, row)
    actions = []
    if row.active and (mine or roles & {"ADMINISTRATOR"}):
        actions.append("RESUME" if row.paused else "PAUSE")
    if row.active and not row.paused and mine:
        actions.append("CALL_NEXT")
    if roles & {"ADMINISTRATOR"}:
        actions += ["ROTATE_DISPLAY", "REVOKE_DISPLAY", "CLOSE"] if row.active else ["OPEN"]
    return {"id": row.pk, "code": row.code, "branch": row.branch_id, "department": row.department, "room": row.room,
        "practitioner": row.practitioner_id, "practitioner_name": row.practitioner.employee.get_full_name(),
        "active": row.active, "paused": row.paused, "version": row.version, "actions": actions,
        "can_issue": bool(roles & DESK), "can_consult": mine, "display_expires_at": row.display_expires_at}


def restricted(ticket):
    try:
        validate_ticket_patient(ticket, require_arrived=ticket.status in ACTIVE_FLOW_STATES)
        return False
    except ValidationError:
        return True


def ticket_data(row, request):
    blocked = restricted(row)
    desk, mine = bool(roles_for(request, row.queue) & DESK), own_doctor(request, row.queue)
    actions = []
    if row.status in ACTIVE_FLOW_STATES:
        if row.status != "IN_CONSULTATION" and desk or row.status == "IN_CONSULTATION" and mine:
            actions.append("CANCEL")
        if not blocked:
            if row.status in {"WAITING", "CALLED", "SKIPPED"} and (desk or mine):
                actions += ["TRANSFER", "RESTORE" if row.status == "SKIPPED" else "SKIP"]
            if row.status == "CALLED" and mine and not row.queue.paused:
                actions += ["RECALL", "START"]
            if row.status == "IN_CONSULTATION" and mine:
                actions += ["FINISH", "TRANSFER"]
    now = timezone.now()
    return {"id": row.pk, "queue": row.queue_id, "token": row.token, "status": row.status, "version": row.version,
        "patient_reference": "" if blocked else row.patient.reference, "appointment_reference": "" if blocked else row.appointment.reference,
        "encounter": row.encounter_id if not blocked else None, "restricted": blocked, "room": row.queue.room,
        "issued_at": row.issued_at, "first_called_at": row.first_called_at, "last_called_at": row.last_called_at,
        "started_at": row.started_at, "ended_at": row.ended_at, "call_count": row.call_count,
        "waiting_seconds": max(0, int(((row.started_at or row.ended_at or now)-row.issued_at).total_seconds())),
        "consultation_seconds": max(0, int(((row.ended_at or now)-row.started_at).total_seconds())) if row.started_at else None,
        "actions": actions}


class FlowQueues(AdministrationAPI):
    def get(self, request):
        from .views import page
        rows = queue_rows(request)
        if request.query_params.get("target_for"):
            source = get_object_or_404(rows, pk=serializers.UUIDField().run_validation(request.query_params["target_for"]))
            rows = rows.filter(branch=source.branch, department=source.department, active=True).exclude(pk=source.pk)
        response = page(request, rows.order_by("department", "code"), lambda row: queue_data(row, request))
        response["Cache-Control"] = "private, no-store"
        return response

    @transaction.atomic
    def post(self, request):
        lock_department_scope(request)
        practitioner = get_object_or_404(clinical_rows(HealthcarePractitioner, request, {"ADMINISTRATOR"}),
            pk=serializers.UUIDField().run_validation(request.data.get("practitioner")))
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=practitioner.branch_id)
        valid_practitioner(practitioner)
        code = serializers.RegexField(r"^[A-Za-z][A-Za-z0-9-]{0,11}$", max_length=12).run_validation(request.data.get("code")).lower()
        if PatientFlowQueue.objects.filter(branch=practitioner.branch, code=code).exists() or PatientFlowQueue.objects.filter(
            branch=practitioner.branch, department=practitioner.department, practitioner=practitioner, active=True).exists():
            raise ValidationError("The queue code or active practitioner queue already exists.")
        row = PatientFlowQueue.objects.create(branch=practitioner.branch, department=practitioner.department, created_by=request.user,
            code=code, practitioner=practitioner, room=serializers.CharField(max_length=60).run_validation(request.data.get("room")))
        from .extension_api import audit
        audit(request, row, "flow.queue_created")
        return Response(queue_data(row, request), status=201)


class FlowQueueAction(AdministrationAPI):
    @transaction.atomic
    def post(self, request, pk):
        lock_department_scope(request)
        candidate = get_object_or_404(queue_rows(request), pk=pk)
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=candidate.branch_id)
        row = get_object_or_404(queue_rows(request).select_for_update(of=("self",)), pk=pk)
        version(row, request.data.get("version"))
        action = serializers.ChoiceField(choices=["PAUSE", "RESUME", "CALL_NEXT", "ROTATE_DISPLAY", "REVOKE_DISPLAY", "CLOSE", "OPEN"]).run_validation(request.data.get("action"))
        if action not in queue_data(row, request)["actions"]:
            raise PermissionDenied("This queue action requires its current state and assigned doctor or administrator.")
        extra = {}
        if action == "CALL_NEXT":
            doctor(request, row)
            if PatientFlowTicket.objects.filter(practitioner=row.practitioner, status__in=["CALLED", "IN_CONSULTATION"]).exists():
                raise ValidationError("Resolve the practitioner's current called or consulting token first.")
            eligible = with_current_consent(row.tickets.filter(status="WAITING", appointment__status="ARRIVED",
                patient__department=F("department"), patient__branch=F("branch")), "ADMINISTRATION")
            ticket = eligible.select_for_update(of=("self",)).order_by("issued_at", "pk").first()
            if not ticket:
                raise ValidationError("There are no eligible waiting patients in this queue.")
            valid_practitioner(row.practitioner)
            ticket.status, ticket.last_called_at, ticket.call_count = "CALLED", timezone.now(), ticket.call_count+1
            ticket.first_called_at = ticket.first_called_at or ticket.last_called_at
            ticket.version += 1
            ticket.save()
            event(request, ticket, "CALLED")
            extra["ticket"] = ticket_data(ticket, request)
        elif action in {"PAUSE", "RESUME"}:
            row.paused = action == "PAUSE"
        elif action in {"CLOSE", "OPEN"}:
            if row.tickets.filter(status__in=ACTIVE_FLOW_STATES).exists():
                raise ValidationError("Resolve every active token before closing this queue.")
            if action == "OPEN":
                valid_practitioner(row.practitioner)
                if PatientFlowQueue.objects.filter(branch=row.branch, department=row.department, practitioner=row.practitioner, active=True).exclude(pk=row.pk).exists():
                    raise ValidationError("The practitioner already has an active queue.")
            row.active = action == "OPEN"
            row.display_digest, row.display_expires_at = "", None
        elif action == "ROTATE_DISPLAY":
            raw = secrets.token_urlsafe(32)
            row.display_digest, row.display_expires_at = digest(raw), timezone.now()+timedelta(hours=24)
            extra["display_token"] = raw
        else:
            row.display_digest, row.display_expires_at = "", None
        row.version += 1
        row.save()
        from .extension_api import audit
        audit(request, row, "flow.queue_"+action.lower())
        return Response({**queue_data(row, request), **extra}, headers={"Cache-Control": "private, no-store"})


class FlowTickets(AdministrationAPI):
    def get(self, request):
        from .views import page
        rows = clinical_rows(PatientFlowTicket, request, READ).select_related("queue__practitioner__employee__user", "patient", "appointment", "queue__branch")
        if request.query_params.get("queue"):
            rows = rows.filter(queue_id=serializers.UUIDField().run_validation(request.query_params["queue"]))
        if request.query_params.get("history") != "1":
            rows = rows.filter(status__in=ACTIVE_FLOW_STATES)
        elif request.query_params.get("date"):
            rows = rows.filter(day=serializers.DateField().run_validation(request.query_params["date"]))
        response = page(request, rows.order_by("issued_at", "pk"), lambda row: ticket_data(row, request))
        response["Cache-Control"] = "private, no-store"
        return response

    @transaction.atomic
    def post(self, request):
        lock_department_scope(request)
        queue = get_object_or_404(queue_rows(request), pk=serializers.UUIDField().run_validation(request.data.get("queue")))
        clinical_write(request, queue.branch, queue.department, DESK)
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=queue.branch_id)
        appointment = get_object_or_404(clinical_rows(HealthcareAppointment, request, DESK),
            pk=serializers.UUIDField().run_validation(request.data.get("appointment")), branch=queue.branch, department=queue.department, status="ARRIVED")
        row = issue_for_arrival(request, appointment, queue)
        return Response(ticket_data(row, request), status=201)


class FlowArrivals(AdministrationAPI):
    def get(self, request):
        from .views import page
        queue = get_object_or_404(queue_rows(request), pk=serializers.UUIDField().run_validation(request.query_params.get("queue")))
        clinical_write(request, queue.branch, queue.department, DESK)
        rows = with_current_consent(clinical_rows(HealthcareAppointment, request, DESK).filter(branch=queue.branch,
            department=queue.department, practitioner=queue.practitioner, status="ARRIVED").exclude(flow_tickets__status__in=ACTIVE_FLOW_STATES), "ADMINISTRATION")
        if search := request.query_params.get("search", "").strip()[:100]:
            rows = rows.filter(reference__icontains=search)
        return page(request, rows.order_by("arrived_at", "pk"), lambda row: {"id": row.pk, "reference": row.reference})


class FlowTicketAction(AdministrationAPI):
    @transaction.atomic
    def post(self, request, pk):
        lock_department_scope(request)
        rows = clinical_rows(PatientFlowTicket, request, READ)
        candidate = get_object_or_404(rows, pk=pk)
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=candidate.branch_id)
        row = get_object_or_404(rows.select_for_update(), pk=pk)
        version(row, request.data.get("version"))
        action = serializers.ChoiceField(choices=["RECALL", "START", "FINISH", "SKIP", "RESTORE", "TRANSFER", "CANCEL"]).run_validation(request.data.get("action"))
        if action not in ticket_data(row, request)["actions"]:
            raise PermissionDenied("This token action requires its current state and authorized queue staff.")
        if action in {"RECALL", "START", "FINISH"} or row.status == "IN_CONSULTATION":
            doctor(request, row.queue)
        if action != "CANCEL":
            validate_ticket_patient(row)
            valid_practitioner(row.queue.practitioner)
        now = timezone.now()
        reference = serializers.CharField(max_length=100).run_validation(request.data.get("reference")) if action in {"SKIP", "RESTORE", "TRANSFER", "CANCEL"} else ""
        destination = None
        if action == "RECALL":
            row.last_called_at, row.call_count = now, row.call_count+1
        elif action == "START":
            from .encounter_services import outpatient_for_queue
            encounter_id = serializers.UUIDField().run_validation(request.data["encounter"]) if request.data.get("encounter") else row.encounter_id
            row.encounter = outpatient_for_queue(request, row, encounter_id)
            row.status, row.started_at = "IN_CONSULTATION", now
        elif action == "FINISH":
            consent(row.patient, "CLINICAL")
            if not row.encounter_id or row.encounter.discharged_at:
                raise ValidationError("Resolve this visit against its still-open OPD encounter.")
            row.status, row.ended_at = "COMPLETED", now
            row.appointment.status, row.appointment.version = "COMPLETED", row.appointment.version+1
            row.appointment.save(update_fields=["status", "version"])
        elif action in {"SKIP", "RESTORE"}:
            row.status = "SKIPPED" if action == "SKIP" else "WAITING"
        elif action == "CANCEL":
            row.status, row.ended_at = "CANCELLED", now
            if row.appointment.status == "ARRIVED":
                row.appointment.status, row.appointment.version = "CANCELLED", row.appointment.version+1
                row.appointment.save(update_fields=["status", "version"])
        else:
            target = get_object_or_404(queue_rows(request), pk=serializers.UUIDField().run_validation(request.data.get("target")), active=True,
                branch=row.branch, department=row.department)
            clinical_write(request, target.branch, target.department, READ if own_doctor(request, row.queue) else DESK)
            if target.pk == row.queue_id:
                raise ValidationError("Choose another practitioner queue in the same department.")
            row.status, row.ended_at = "TRANSFERRED", now
            row.version += 1
            row.save()
            destination = new_segment(request, target, row.appointment, previous=row)
            if row.encounter_id:
                destination.encounter = row.encounter
                destination.save(update_fields=["encounter"])
        if not destination:
            row.version += 1
            row.save()
        event(request, row, action, reference)
        queue = PatientFlowQueue.objects.select_for_update().get(pk=row.queue_id)
        queue.version += 1
        queue.save(update_fields=["version"])
        return Response({**ticket_data(row, request), "transferred_to": destination.pk if destination else None}, headers={"Cache-Control": "private, no-store"})


class FlowHistory(AdministrationAPI):
    def get(self, request, pk):
        row = get_object_or_404(clinical_rows(PatientFlowTicket, request, READ), pk=pk)
        validate_ticket_patient(row, require_arrived=False)
        from .views import page
        return page(request, row.events.order_by("recorded_at", "pk"), lambda item: {
            "action": item.action, "reference": item.reference, "recorded_at": item.recorded_at})


class PatientFlowStatus(PatientAPI):
    throttle_classes = [PatientFlowRate]
    def get(self, request):
        patient = request.patient_account.patient
        consent(patient, "ADMINISTRATION")
        rows = PatientFlowTicket.objects.filter(patient_id__in=patient_group(patient)).select_related("queue").order_by("-issued_at")[:100]
        return Response({"tickets": [{"id": row.pk, "token": row.token, "status": row.status, "room": row.queue.room,
            "paused": row.queue.paused, "issued_at": row.issued_at, "started_at": row.started_at, "ended_at": row.ended_at,
            "ahead": with_current_consent(row.queue.tickets.filter(status="WAITING", issued_at__lt=row.issued_at,
                appointment__status="ARRIVED", patient__department=F("department"), patient__branch=F("branch")), "ADMINISTRATION").count() if row.status == "WAITING" else None} for row in rows]})


class FlowDisplay(APIView):
    authentication_classes = []
    permission_classes = []
    throttle_classes = [QueueDisplayRate]

    def get(self, request):
        from accounts.workspace_access import workspace_access_denial
        from admin_console.services import entitlements_for
        header = request.headers.get("Authorization", "")
        if not header.startswith("QueueDisplay "):
            raise PermissionDenied("A current read-only display link is required.")
        queue = get_object_or_404(PatientFlowQueue.objects.select_related("branch__tenant"), display_digest=digest(header[13:]),
            display_expires_at__gt=timezone.now(), active=True, branch__active=True)
        tenant = queue.branch.tenant
        if workspace_access_denial(tenant) or not tenant.settings.get("healthcare_modules", {}).get("operations", False) or not entitlements_for(tenant)["features"].get("healthcare", {}).get("enabled"):
            raise PermissionDenied("This display is unavailable.")
        rows = with_current_consent(queue.tickets.filter(patient__department=F("department"), patient__branch=F("branch"),
            appointment__status="ARRIVED"), "ADMINISTRATION")
        return Response({"paused": queue.paused, "waiting": rows.filter(status="WAITING").count(),
            "serving": [{"token": row.token, "room": queue.room, "status": row.status}
                for row in rows.filter(status__in=["CALLED", "IN_CONSULTATION"]).order_by("last_called_at")[:10]],
            "refreshed_at": timezone.now()}, headers={"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer"})


class FlowReports(AdministrationAPI):
    def get(self, request):
        from .reporting import export_report
        end = serializers.DateField().run_validation(request.query_params.get("end", timezone.localdate()))
        start = serializers.DateField().run_validation(request.query_params.get("start", end-timedelta(days=30)))
        if end < start or (end-start).days > 366:
            raise ValidationError("Choose a date range of at most 366 days.")
        rows = with_current_consent(clinical_rows(PatientFlowTicket, request, READ).filter(day__range=[start, end]), "ADMINISTRATION").select_related("queue", "branch")
        if request.query_params.get("queue"):
            rows = rows.filter(queue_id=serializers.UUIDField().run_validation(request.query_params["queue"]))
        if rows.count() > 10000:
            raise ValidationError("Narrow the queue report to at most 10,000 visit segments.")
        groups = defaultdict(lambda: {"total": 0, "completed": 0, "skipped": 0, "cancelled": 0, "transferred": 0, "wait": [], "consultation": []})
        for row in rows:
            key = (str(row.day), row.branch.name, row.department, row.queue.code)
            data = groups[key]
            data["total"] += 1
            if row.status.lower() in data:
                data[row.status.lower()] += 1
            if row.started_at:
                data["wait"].append(max(0, (row.started_at-row.issued_at).total_seconds()))
            if row.started_at and row.ended_at:
                data["consultation"].append(max(0, (row.ended_at-row.started_at).total_seconds()))
        result = []
        for key, data in sorted(groups.items()):
            wait, duration = data["wait"], data["consultation"]
            result.append([*key, data["total"], data["completed"], data["skipped"], data["cancelled"], data["transferred"],
                round(sum(wait)/len(wait), 1) if wait else None, round(max(wait), 1) if wait else None,
                round(sum(duration)/len(duration), 1) if duration else None, len(wait), len(duration)])
        report = {"title": "Patient flow waiting times (seconds)", "columns": ["Date", "Branch", "Department", "Queue", "Issued segments", "Completed", "Skipped", "Cancelled", "Transferred",
            "Average wait seconds", "Maximum wait seconds", "Average consultation seconds", "Wait samples", "Consultation samples"], "rows": result, "truncated": False}
        from audit.models import AuditLog
        AuditLog.objects.create(tenant=request.tenant, actor=request.user, action="healthcare.flow.report_read", object_type="patient_flow_report",
            object_id="aggregate", metadata={"start": str(start), "end": str(end)})
        output = request.query_params.get("output")
        if output:
            if output not in {"csv", "pdf"}:
                raise ValidationError("Choose CSV or PDF.")
            return export_report(report, "patient-flow", output)
        return Response(report, headers={"Cache-Control": "private, no-store"})
