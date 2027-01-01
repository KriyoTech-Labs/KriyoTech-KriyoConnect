"""Staff transition-of-care console and owned patient release/check-in endpoints."""
from datetime import timedelta
from copy import deepcopy
from django.db import transaction
from django.db.models import Q, Exists, OuterRef
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from .administration_api import AdministrationAPI, clinical_rows, clinical_write, decrypt, consent, validate_booking
from .delivery_models import HealthcareEncounter, HealthcarePractitioner, HealthcareAppointment, HealthcareRoleGrant
from .hospital_models import HospitalChartEntry
from .hospital_workflows import actor_practitioner, protected
from .frontdesk_api import PatientAPI
from .portal_api import own_patients
from .scope import lock_department_scope
from .views import page
from . import discharge_services as s
from .discharge_models import DischargePlan, DischargeTask, DischargeCheckin


def private(response):
    response["Cache-Control"] = "private, no-store"
    return response


def locked(request, pk):
    lock_department_scope(request)
    row = get_object_or_404(s.plans(request), pk=pk)
    from tenants.models import Branch
    Branch.objects.select_for_update().get(pk=row.branch_id)
    row = get_object_or_404(s.plans(request).select_for_update(of=("self",)), pk=pk)
    s.permission(row)
    clinical_write(request, row.branch, row.department, s.ROLES)
    return row


def task_data(row):
    return {"id": row.pk, "version": row.version, "kind": row.kind, "reference": row.reference, "status": row.status,
        "assignee": row.assignee_id, "due_at": row.due_at, "appointment": row.appointment_id,
        "content": decrypt(row.encrypted_content).get("content", ""), "outcome": decrypt(row.encrypted_outcome).get("content", "")}


def checkin_data(row, patient=False):
    return {"id": row.pk, "version": row.version, "reference": row.reference, "due_at": row.due_at, "status": row.status,
        "response": decrypt(row.encrypted_response), "reviewed_at": row.reviewed_at,
        **({} if patient else {"review_task": row.review_task_id})}


def plan_data(row, detail=False, request=None):
    data = {"id": row.pk, "version": row.version, "reference": row.reference, "patient_reference": row.patient.reference,
        "encounter_reference": row.encounter.reference, "department": row.department, "status": row.status,
        "planned_on": row.planned_on, "coordinator": row.coordinator_id, "coordinator_name": row.coordinator.user.email,
        "discharged_at": row.encounter.discharged_at, "approved_at": row.approved_at, "released_at": row.released_at,
        "open_tasks": row.tasks.filter(status="OPEN").count(), "overdue_tasks": row.tasks.filter(status="OPEN", due_at__lt=timezone.now()).count()}
    if detail:
        financial = None
        if request and request.membership.role in {"OWNER", "FINANCE", "AUDITOR"}:
            from .hospital_extended_models import HospitalPatientInvoice
            from .hospital_finance import paid
            from .cashless_services import insurer_reserved
            invoices = clinical_rows(HospitalPatientInvoice, request, {"BILLING"}).filter(encounter=row.encounter, patient=row.patient).select_related("journal")
            financial = [{"reference": item.reference, "status": item.status, "currency": item.currency,
                "patient_pending": f"{max(0, item.total-paid(item)-insurer_reserved(item)):.2f}" if item.status == "POSTED" else None,
                "insurer_pending": str(insurer_reserved(item)) if item.status == "POSTED" else None} for item in invoices.order_by("created_at", "pk")[:100]]
        frozen = row.status in {"RELEASED", "CLOSED"}
        source = deepcopy(row.source_snapshot) if frozen else s.sources(row)
        source.setdefault("prescriptions", [])
        source.setdefault("medication_plans", [])
        for item in source["medication_plans"]:
            item["content"] = decrypt(item.pop("encrypted_content")).get("content", "")
        data.update(review=decrypt(row.encrypted_review), approval_current=bool(row.approved_by_id) if frozen else s.approval_current(row), sources=source, financial=financial,
            tasks=[task_data(item) for item in row.tasks.order_by("due_at", "pk")],
            checkins=[checkin_data(item) for item in row.checkins.order_by("due_at", "pk")],
            summaries=[{"id": item.pk, "reference": item.reference} for item in HospitalChartEntry.objects.filter(
                encounter=row.encounter, patient=row.patient, status="SIGNED", kind="DISCHARGE").order_by("-signed_at")[:100]],
            events=[{"action": item.action, "reference": item.reference, "recorded_at": item.created_at} for item in row.events.order_by("-created_at", "-pk")[:200]])
    return data


class DischargePlans(AdministrationAPI):
    def get(self, request, pk=None):
        if pk:
            row = get_object_or_404(s.plans(request), pk=pk)
            s.permission(row)
            from .extension_api import audit
            audit(request, row, "discharge.plan_read")
            return private(Response(plan_data(row, True, request)))
        rows = s.plans(request)
        if search := request.query_params.get("search", "").strip()[:100]:
            rows = rows.filter(Q(reference__icontains=search) | Q(patient__reference__icontains=search))
        if request.query_params.get("status"):
            rows = rows.filter(status=serializers.ChoiceField(choices=["PLANNING", "READY", "RELEASED", "CLOSED", "CANCELLED"]).run_validation(request.query_params["status"]))
        response = page(request, rows.order_by("planned_on", "pk"), plan_data)
        response.data["as_of"] = timezone.localdate()
        return private(response)

    @transaction.atomic
    def post(self, request, pk=None):
        if pk:
            return self.action(request, pk)
        lock_department_scope(request)
        encounter = get_object_or_404(clinical_rows(HealthcareEncounter, request, s.ROLES),
            pk=serializers.UUIDField().run_validation(request.data.get("encounter")), discharged_at__isnull=True)
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=encounter.branch_id)
        encounter.refresh_from_db()
        if encounter.discharged_at or DischargePlan.objects.filter(encounter=encounter).exclude(status="CANCELLED").exists():
            raise ValidationError("This encounter already has a plan or has been discharged.")
        clinical_write(request, encounter.branch, encounter.department, s.ROLES)
        reference = s.text(request.data, "reference", 100)
        if DischargePlan.objects.filter(branch=encounter.branch, reference=reference).exists():
            raise ValidationError("This plan reference already exists.")
        planned = serializers.DateField().run_validation(request.data.get("planned_on"))
        if planned < timezone.localdate() or planned > timezone.localdate()+timedelta(days=366):
            raise ValidationError("Choose a planned discharge date within the next year.")
        row = DischargePlan.objects.create(branch=encounter.branch, department=encounter.department, patient=encounter.patient,
            encounter=encounter, reference=reference, planned_on=planned, coordinator=request.membership, created_by=request.user)
        s.permission(row)
        row.coordinator = s.assigned(request, row, request.data.get("coordinator"))
        s.event(request, row, "CREATED", reference)
        return private(Response(plan_data(row, True, request), status=201))

    def action(self, request, pk):
        row = locked(request, pk)
        s.version(row, request.data.get("version"))
        action = serializers.ChoiceField(choices=["EDIT", "SAVE_REVIEW", "APPROVE", "READY", "REOPEN", "RELEASE", "CLOSE", "CANCEL"]).run_validation(request.data.get("action"))
        reference = s.text(request.data, "reference", 100)
        evidence = {}
        if action in {"SAVE_REVIEW", "APPROVE", "READY"} and row.status != "PLANNING":
            raise ValidationError("Reopen the planning record before changing or approving its content.")
        if action == "EDIT":
            if row.status not in {"PLANNING", "READY", "RELEASED"}:
                raise ValidationError("Only active plans can change coordinator.")
            row.coordinator = s.assigned(request, row, request.data.get("coordinator"))
            if row.status == "PLANNING":
                row.planned_on = serializers.DateField().run_validation(request.data.get("planned_on"))
                if row.planned_on < timezone.localdate() or row.planned_on > timezone.localdate()+timedelta(days=366):
                    raise ValidationError("Choose a planned discharge date within the next year.")
            evidence = {"coordinator": str(row.coordinator_id), "planned_on": str(row.planned_on)}
        elif action == "SAVE_REVIEW":
            evidence = s.review_input(request.data)
            row.encrypted_review = protected(evidence)
            row.approved_by, row.approved_at, row.source_snapshot = None, None, {}
        elif action == "APPROVE":
            clinical_write(request, row.branch, row.department, {"PRACTITIONER"})
            actor_practitioner(request, row.branch, row.department)
            s.review_input(decrypt(row.encrypted_review))
            row.approved_by, row.approved_at, row.source_snapshot = request.user, timezone.now(), s.sources(row)
            evidence = {"review": decrypt(row.encrypted_review), "sources": row.source_snapshot}
        elif action == "READY":
            if not s.approval_current(row) or row.tasks.filter(kind="READINESS", status="OPEN").exists():
                raise ValidationError("Current clinician approval and completed readiness tasks are required.")
            row.status = "READY"
        elif action == "REOPEN":
            if row.status != "READY":
                raise ValidationError("Only a ready plan can be reopened. Released instructions remain immutable.")
            row.status, row.approved_by, row.approved_at, row.source_snapshot = "PLANNING", None, None, {}
        elif action == "RELEASE":
            clinical_write(request, row.branch, row.department, {"PRACTITIONER"})
            actor_practitioner(request, row.branch, row.department)
            if row.status != "READY" or not row.encounter.discharged_at or not s.approval_current(row):
                raise ValidationError("Release requires a ready plan, actual encounter discharge and current clinician approval.")
            row.summary = get_object_or_404(HospitalChartEntry, pk=serializers.UUIDField().run_validation(request.data.get("summary")),
                patient=row.patient, encounter=row.encounter, branch=row.branch, department=row.department, kind="DISCHARGE", status="SIGNED", signed_at__isnull=False)
            row.status, row.released_at = "RELEASED", timezone.now()
            evidence = {"summary": str(row.summary_id), "approved_at": str(row.approved_at), "review": decrypt(row.encrypted_review)}
        elif action == "CLOSE":
            if row.status != "RELEASED" or row.tasks.filter(status="OPEN").exists() or row.checkins.filter(status__in=["SCHEDULED", "SUBMITTED"]).exists():
                raise ValidationError("Release the plan and resolve every task and check-in before closure.")
            if row.tasks.filter(appointment__status__in=["BOOKED", "WAITLIST", "ARRIVED"]).exists():
                raise ValidationError("Linked follow-up appointments still need completion or cancellation.")
            row.status = "CLOSED"
        else:
            if row.status not in {"PLANNING", "READY"} or row.tasks.filter(status="OPEN").exists() or row.checkins.filter(status__in=["SCHEDULED", "SUBMITTED"]).exists():
                raise ValidationError("Only unreleased plans with resolved work can be cancelled.")
            row.status = "CANCELLED"
        s.event(request, row, action, reference, evidence)
        return private(Response(plan_data(row, True, request)))


class DischargeWork(AdministrationAPI):
    @transaction.atomic
    def post(self, request, pk, kind, item_id=None):
        kind = serializers.ChoiceField(choices=["tasks", "checkins"]).run_validation(kind)
        row = locked(request, pk)
        s.version(row, request.data.get("version"))
        if row.status in {"CLOSED", "CANCELLED"}:
            raise ValidationError("This plan is closed to new work.")
        reference = s.text(request.data, "reference", 100)
        evidence = {}
        if item_id:
            if kind == "tasks":
                item = get_object_or_404(row.tasks.select_for_update(), pk=item_id, status="OPEN")
                action = serializers.ChoiceField(choices=["COMPLETE", "CANCEL", "REASSIGN"]).run_validation(request.data.get("action"))
                content = s.text(request.data)
                if action == "REASSIGN":
                    item.assignee = s.assigned(request, row, request.data.get("assignee"))
                else:
                    if action == "COMPLETE" and item.assignee_id != request.membership.pk:
                        raise PermissionDenied("Only the current assignee may complete this task.")
                    if item.appointment_id and item.appointment.status not in {"COMPLETED", "CANCELLED", "NO_SHOW"}:
                        raise ValidationError("Resolve the linked appointment through scheduling first.")
                    if action == "CANCEL" and row.status == "READY" and item.kind == "READINESS":
                        raise ValidationError("Reopen the plan before cancelling a readiness task.")
                    if item.kind == "ESCALATION" and action == "CANCEL":
                        raise ValidationError("Record an assigned outcome to resolve an escalation.")
                    item.status, item.completed_at = "COMPLETED" if action == "COMPLETE" else "CANCELLED", timezone.now()
                item.encrypted_outcome = protected({"content": content})
                evidence = {"task": str(item.pk), "action": action, "content": content}
            else:
                item = get_object_or_404(row.checkins.select_for_update(), pk=item_id)
                action = serializers.ChoiceField(choices=["REVIEW", "CANCEL"]).run_validation(request.data.get("action"))
                if action == "REVIEW":
                    if item.status != "SUBMITTED" or item.review_task.status != "COMPLETED":
                        raise ValidationError("Complete the assigned check-in review task before acknowledging this response.")
                    item.status, item.reviewed_at, item.reviewed_by = "REVIEWED", timezone.now(), request.user
                else:
                    if item.status != "SCHEDULED":
                        raise ValidationError("Only unanswered check-ins may be cancelled.")
                    item.status = "CANCELLED"
                evidence = {"checkin": str(item.pk), "action": action, "content": s.text(request.data)}
            item.version += 1
            item.save()
        else:
            if row.tasks.count()+row.checkins.filter(status="SCHEDULED").count() >= 200 or (kind == "checkins" and row.checkins.count() >= 50):
                raise ValidationError("This plan reached its work limit; use the existing encounter workspace for additional care.")
            due = serializers.DateTimeField().run_validation(request.data.get("due_at"))
            if due <= timezone.now() or due > timezone.now()+timedelta(days=366):
                raise ValidationError("Choose a due time within the next year.")
            if kind == "checkins":
                if row.status != "RELEASED":
                    raise ValidationError("Release the plan before scheduling patient check-ins.")
                DischargeCheckin.objects.create(**s.base(request, row), due_at=due, reference=reference)
            else:
                task_kind = serializers.ChoiceField(choices=DischargeTask._meta.get_field("kind").choices).run_validation(request.data.get("kind"))
                if task_kind == "READINESS" and row.status != "PLANNING":
                    raise ValidationError("Add readiness tasks during planning.")
                assignee = s.assigned(request, row, request.data.get("assignee"))
                item = s.task(request, row, task_kind, assignee, due, reference, s.text(request.data))
                if request.data.get("starts_at") or request.data.get("ends_at"):
                    if task_kind != "FOLLOW_UP":
                        raise ValidationError("Appointment booking belongs to a follow-up task.")
                    consent(row.patient, "ADMINISTRATION")
                    practitioner = get_object_or_404(clinical_rows(HealthcarePractitioner, request, s.ROLES),
                        pk=serializers.UUIDField().run_validation(request.data.get("practitioner")), branch=row.branch, department=row.department)
                    booking = {"patient": row.patient, "practitioner": practitioner,
                        "starts_at": serializers.DateTimeField().run_validation(request.data.get("starts_at")),
                        "ends_at": serializers.DateTimeField().run_validation(request.data.get("ends_at"))}
                    validate_booking(request, booking, row.branch, row.department)
                    item.appointment = HealthcareAppointment.objects.create(branch=row.branch, department=row.department, created_by=request.user,
                        reference="DISCHARGE-"+item.pk.hex[:20], status="BOOKED", **booking)
                    item.save(update_fields=["appointment"])
                    from .extension_api import audit
                    audit(request, item.appointment, "discharge.followup_booked")
        s.event(request, row, "WORK_UPDATED", reference, evidence)
        return private(Response(plan_data(row, True, request), status=200 if item_id else 201))


class DischargeOptions(AdministrationAPI):
    def get(self, request):
        kind = serializers.ChoiceField(choices=["encounters", "assignees", "practitioners"]).run_validation(request.query_params.get("kind"))
        plan = get_object_or_404(s.plans(request), pk=serializers.UUIDField().run_validation(request.query_params["plan"])) if request.query_params.get("plan") else None
        if kind == "encounters":
            rows = clinical_rows(HealthcareEncounter, request, s.ROLES).filter(discharged_at__isnull=True).exclude(dischargeplan__status__in=["PLANNING", "READY", "RELEASED", "CLOSED"])
            from .hospital_extended_workflows import with_current_consent
            rows = with_current_consent(with_current_consent(rows, "ADMINISTRATION"), "CLINICAL")
            rows = rows.filter(patient__in=clinical_rows(s.HealthcarePatient, request, s.ROLES))
            if search := request.query_params.get("search", "").strip()[:100]:
                rows = rows.filter(Q(reference__icontains=search) | Q(patient__reference__icontains=search))
            return private(page(request, rows.order_by("reference"), lambda item: {"id": item.pk, "label": item.reference+" / "+item.patient.reference}))
        if kind == "practitioners":
            rows = clinical_rows(HealthcarePractitioner, request, s.ROLES).filter(active=True, verified_by__isnull=False,
                license_expires__gte=timezone.localdate(), employee__status="ACTIVE")
            if plan:
                rows = rows.filter(branch=plan.branch, department=plan.department)
            if search := request.query_params.get("search", "").strip()[:100]:
                rows = rows.filter(Q(employee__first_name__icontains=search) | Q(employee__last_name__icontains=search))
            return private(page(request, rows.order_by("pk"), lambda item: {"id": item.pk, "label": item.employee.get_full_name()}))
        from accounts.models import Membership, BranchMembership
        from .models import DepartmentScope, DepartmentGrant
        rows = Membership.objects.filter(tenant=request.tenant, is_active=True, user__is_active=True,
            pk__in=HealthcareRoleGrant.objects.filter(role__in=s.ROLES, branch__tenant=request.tenant).values("membership_id")).select_related("user").order_by("user__email", "pk")
        if plan:
            rows = rows.filter(pk__in=HealthcareRoleGrant.objects.filter(branch=plan.branch, department=plan.department, role__in=s.ROLES).values("membership_id")).annotate(
                has_policy=Exists(DepartmentScope.objects.filter(membership_id=OuterRef("pk"))),
                permitted_department=Exists(DepartmentGrant.objects.filter(scope__membership_id=OuterRef("pk"), branch=plan.branch, department=plan.department)),
                permitted_branch=Exists(BranchMembership.objects.filter(membership_id=OuterRef("pk"), branch=plan.branch, is_active=True))).filter(
                    Q(has_policy=False) | Q(permitted_department=True)).filter(Q(branch_scope_enabled=False) | Q(permitted_branch=True))
            if plan.patient.department != plan.department:
                rows = rows.filter(pk__in=HealthcareRoleGrant.objects.filter(branch=plan.branch, department=plan.patient.department, role__in=s.ROLES).values("membership_id")).annotate(
                    permitted_current_department=Exists(DepartmentGrant.objects.filter(scope__membership_id=OuterRef("pk"), branch=plan.branch, department=plan.patient.department))).filter(
                        Q(has_policy=False) | Q(permitted_current_department=True))
        else:
            rows = rows.filter(pk=request.membership.pk)
        if search := request.query_params.get("search", "").strip()[:100]:
            rows = rows.filter(user__email__icontains=search)
        return private(page(request, rows, lambda item: {"id": item.pk, "label": item.user.email}))


class DischargeDocument(AdministrationAPI):
    def get(self, request, pk):
        row = get_object_or_404(s.plans(request), pk=pk, status__in=["RELEASED", "CLOSED"])
        s.permission(row)
        from .extension_api import audit
        audit(request, row, "discharge.document_read")
        return private(s.document(row))


class PatientDischarge(PatientAPI):
    def get(self, request, pk=None):
        patient = request.patient_account.patient
        consent(patient, "ADMINISTRATION")
        consent(patient, "CLINICAL")
        rows = DischargePlan.objects.filter(patient__in=own_patients(request), status__in=["RELEASED", "CLOSED"]).select_related("summary", "patient", "encounter", "branch")
        if pk:
            row = get_object_or_404(rows, pk=pk)
            s.permission(row)
            from .extension_api import audit
            audit(request, row, "discharge.patient_document_read")
            return private(s.document(row))
        result = []
        for row in rows.order_by("-released_at")[:100]:
            s.permission(row)
            from .extension_api import audit
            audit(request, row, "discharge.patient_plan_read")
            result.append({"id": row.pk, "reference": row.reference, "status": row.status, "released_at": row.released_at,
                "instructions": decrypt(row.encrypted_review), "checkins": [checkin_data(item, True) for item in row.checkins.order_by("due_at")]})
        return private(Response({"results": result, "notice": "Staff review is not immediate. For urgent concerns contact your hospital or local emergency services."}))

    def post(self, request, pk=None):
        row = get_object_or_404(DischargePlan.objects.select_related("patient", "encounter", "branch"), pk=pk,
            patient__in=own_patients(request), status="RELEASED")
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=row.branch_id)
        row.refresh_from_db()
        s.permission(row)
        if row.status != "RELEASED":
            raise ValidationError("The plan changed. Refresh before responding.")
        item = get_object_or_404(row.checkins.select_for_update(), pk=serializers.UUIDField().run_validation(request.data.get("checkin")), status="SCHEDULED")
        s.version(item, request.data.get("version"))
        callback = serializers.BooleanField().run_validation(request.data.get("callback"))
        response = {"wellbeing": serializers.ChoiceField(choices=["BETTER", "SAME", "WORSE", "UNSURE"]).run_validation(request.data.get("wellbeing")),
            "callback": callback, "content": s.text(request.data, limit=4000)}
        assignee = s.assigned(request, row, row.coordinator_id)
        # All answers require staff review. Escalation is requested by the patient, not inferred clinical triage.
        item.review_task = s.task(request, row, "ESCALATION" if callback else "CALLBACK", assignee,
            timezone.now(), "CHECKIN-"+item.pk.hex[:20], "Review the patient's submitted check-in in the discharge workspace.")
        item.encrypted_response, item.submitted_at, item.status = protected(response), timezone.now(), "SUBMITTED"
        item.version += 1
        item.save()
        s.event(request, row, "PATIENT_CHECKIN", item.reference, {"checkin": str(item.pk)})
        return private(Response({"status": item.status, "notice": "Submitted for staff review. Do not wait here for urgent care."}))
