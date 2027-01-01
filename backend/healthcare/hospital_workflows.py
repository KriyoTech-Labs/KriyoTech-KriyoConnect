"""Hospital domain rules used by the existing scoped administration API."""
from django.db.models import Q, OuterRef, Subquery
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError

from erp.security import ERPError, encrypt
from . import hospital_models as h
from . import delivery_models as m
from . import hospital_extended_workflows as extended

ADMIN = {"ADMINISTRATOR"}
CLINICAL = {"PRACTITIONER", "NURSE"}
CARE = ADMIN | CLINICAL
RADIOLOGY = {"RADIOLOGY", "PRACTITIONER"}
SERVICES = CARE | {"PATIENT_SERVICES"}

SPECS = {
    "chart-entries": (h.HospitalChartEntry, ["patient", "encounter", "practitioner", "kind", "triage_priority", "parent", "recorded_at", "reference", "content"], CLINICAL, CLINICAL),
    "radiology-rooms": (h.HospitalRadiologyRoom, ["code", "name", "modality", "active"], ADMIN | RADIOLOGY, ADMIN),
    "radiology-orders": (h.HospitalRadiologyOrder, ["patient", "encounter", "practitioner", "modality", "procedure", "reference"], RADIOLOGY, {"PRACTITIONER"}),
    "theatres": (h.HospitalTheatre, ["code", "name", "active"], CARE, ADMIN),
    "surgeries": (h.HospitalSurgery, ["patient", "encounter", "practitioner", "theatre", "procedure", "reference", "starts_at", "ends_at"], CARE, {"PRACTITIONER"}),
    "care-tasks": (h.HospitalCareTask, ["patient", "encounter", "kind", "assignee", "due_at", "reference", "content"], SERVICES, CARE),
    "referrals": (h.HospitalReferral, ["patient", "encounter", "practitioner", "destination", "reference", "content"], CLINICAL, {"PRACTITIONER"}),
    "bed-turnovers": (h.HospitalBedTurnover, ["bed", "reference"], SERVICES, SERVICES),
}
ACTIONS = {
    "radiology-rooms": {"OPEN": [], "CLOSE": ["reference"]},
    "theatres": {"OPEN": [], "CLOSE": ["reference"]},
    "chart-entries": {"EDIT_DRAFT": ["content"], "SIGN": [], "VOID": []},
    "radiology-orders": {"SCHEDULE": ["room", "starts_at", "ends_at"], "ACQUIRE": ["reference"], "REPORT": ["content"], "VERIFY": [], "CANCEL": ["reference"]},
    "surgeries": {"RESCHEDULE": ["theatre", "starts_at", "ends_at"], "CHECKLIST": ["content"], "START": [], "COMPLETE": ["reference"], "CANCEL": ["reference"]},
    "care-tasks": {"START": [], "COMPLETE": ["content"], "CANCEL": ["reference"]},
    "referrals": {"ACCEPT": ["reference"], "COMPLETE": ["content"], "CANCEL": ["reference"]},
    "bed-turnovers": {"START_CLEANING": [], "MARK_CLEAN": ["reference"], "RELEASE": ["reference"]},
}
SPECS.update(extended.SPECS)
ACTIONS.update(extended.ACTIONS)


def protected(value):
    try:
        return encrypt(value)
    except ERPError as error:
        raise ValidationError(str(error)) from None


def text(request, name="content", limit=20000):
    return serializers.CharField(max_length=limit, trim_whitespace=True).run_validation(request.data.get(name))


def actor_practitioner(request, branch, department):
    from .administration_api import professional
    row = get_object_or_404(m.HealthcarePractitioner, branch=branch, department=department, employee__user=request.user)
    professional(request, row)
    if row.employee.status != "ACTIVE":
        raise PermissionDenied("The practitioner's HR employment must be active.")
    return row


def require_patient(request, row, purpose="CLINICAL"):
    from .administration_api import clinical_rows, consent
    get_object_or_404(clinical_rows(m.HealthcarePatient, request, SPECS_FOR_READ), pk=row.patient_id)
    consent(row.patient, purpose)


SPECS_FOR_READ = SERVICES | RADIOLOGY | {"BILLING", "BLOOD_BANK", "CSSD", "AMBULANCE", "MORTUARY", "PHARMACY"}


def interval(start, end):
    if not start or not end or end <= start or start < timezone.now():
        raise ValidationError("Choose a future start and an end after the start.")


def surgery_slot(data, exclude=None):
    start, end, theatre, practitioner = (data[key] for key in ["starts_at", "ends_at", "theatre", "practitioner"])
    interval(start, end)
    if not theatre.active or practitioner.license_expires < end.date():
        raise ValidationError("Use an active theatre and a credential valid throughout the booking.")
    overlaps = h.HospitalSurgery.objects.filter(branch=theatre.branch, starts_at__lt=end, ends_at__gt=start,
        status__in=["PLANNED", "READY", "IN_PROGRESS"]).filter(Q(theatre=theatre) | Q(practitioner=practitioner) | Q(patient=data["patient"]))
    if exclude:
        overlaps = overlaps.exclude(pk=exclude)
    if overlaps.exists():
        raise ValidationError("The theatre, practitioner or patient has an overlapping surgery booking.")
    if m.HealthcareAppointment.objects.filter(branch=theatre.branch, status__in=["BOOKED", "ARRIVED"],
        starts_at__lt=end, ends_at__gt=start).filter(Q(practitioner=practitioner) | Q(patient=data["patient"])).exists():
        raise ValidationError("The surgeon or patient has an overlapping appointment.")
    if h.HospitalRadiologyOrder.objects.filter(patient=data["patient"], starts_at__lt=end, ends_at__gt=start,
        status__in=["SCHEDULED", "ACQUIRED"]).exists():
        raise ValidationError("The patient has an overlapping radiology booking.")


def prepare_create(request, resource, data, branch, department):
    from .administration_api import clinical_write, professional, consent
    if resource in extended.SPECS:
        return extended.prepare_create(request, resource, data, branch, department)
    if resource not in SPECS:
        return data
    patient, encounter = data.get("patient"), data.get("encounter")
    if patient:
        if encounter.patient_id != patient.pk:
            raise ValidationError("The encounter must belong to the selected patient.")
        if encounter.discharged_at and not (resource == "chart-entries" and (data["kind"] == "DISCHARGE" or data.get("parent"))):
            raise ValidationError("This workflow requires an open encounter.")
        consent(patient, "CLINICAL")
        if resource == "radiology-orders":
            consent(patient, "RADIOLOGY")
        if resource == "surgeries":
            consent(patient, "SURGERY")
    if data.get("practitioner"):
        professional(request, data["practitioner"])
        if data["practitioner"].employee.status != "ACTIVE":
            raise ValidationError("Use an actively employed practitioner.")
    if resource == "chart-entries":
        kind = data["kind"]
        if (kind == "TRIAGE") != bool(data.get("triage_priority")):
            raise ValidationError("Select a staff-assigned priority only for a triage entry. No priority is computed by the system.")
        if kind in {"NOTE", "DISCHARGE"}:
            clinical_write(request, branch, department, {"PRACTITIONER"})
            if not data.get("practitioner"):
                raise ValidationError("Clinical notes and discharge summaries require the authoring practitioner.")
        if data["recorded_at"] > timezone.now() or data["recorded_at"] < encounter.admitted_at:
            raise ValidationError("Record an observation time between admission and now.")
        if kind == "DISCHARGE" and not encounter.discharged_at:
            raise ValidationError("Record discharge before preparing the final discharge summary.")
        parent = data.get("parent")
        if parent and (parent.patient_id != patient.pk or parent.encounter_id != encounter.pk or parent.status != "SIGNED" or parent.kind != kind):
            raise ValidationError("An addendum must reference a signed entry of the same kind and encounter.")
        data["encrypted_content"] = protected({"content": data.pop("content")})
    elif resource == "care-tasks":
        from .scope import require_departments
        from accounts.models import BranchMembership, Membership
        assignee = Membership.objects.filter(pk=data["assignee"].pk, tenant=request.tenant,
            is_active=True, user__is_active=True).first()
        if not assignee or (assignee.branch_scope_enabled and not BranchMembership.objects.filter(membership=assignee, branch=branch, is_active=True).exists()):
            raise ValidationError("Choose an active assignee with access to this branch.")
        from types import SimpleNamespace
        require_departments(SimpleNamespace(tenant=request.tenant, membership=assignee), branch, {department})
        roles = CLINICAL if data["kind"] == "NURSING" else SERVICES
        if not m.HealthcareRoleGrant.objects.filter(membership=assignee, branch=branch, department=department, role__in=roles).exists():
            raise ValidationError("The assignee needs a current role for this care task.")
        if data["due_at"] <= timezone.now():
            raise ValidationError("Set a future due time.")
        data["encrypted_instructions"] = protected({"content": data.pop("content")})
    elif resource == "referrals":
        data["encrypted_content"] = protected({"content": data.pop("content")})
    elif resource == "surgeries":
        surgery_slot(data)
    elif resource == "bed-turnovers":
        bed = data["bed"]
        if m.HealthcareEncounter.objects.filter(bed=bed, discharged_at__isnull=True).exists():
            raise ValidationError("An occupied bed cannot enter turnover.")
    return data


def row_data(row, request, resource, include_sensitive, data, roles):
    from .administration_api import decrypt
    if resource in extended.SPECS:
        return extended.row_data(row, request, resource, include_sensitive, data, roles)
    if resource not in SPECS:
        return data
    for key in ["signed_at", "signed_by_id", "room_id", "starts_at", "ends_at", "verified_at", "verified_by_id", "started_at", "completed_at", "released_at"]:
        if hasattr(row, key):
            data[key] = getattr(row, key)
    actions = []
    if resource in {"radiology-rooms", "theatres"} and roles & ADMIN:
        actions = ["CLOSE"] if row.active else ["OPEN"]
    elif resource == "chart-entries" and row.created_by_id == request.user.pk and row.status == "DRAFT":
        actions = ["EDIT_DRAFT", "SIGN", "VOID"]
    elif resource == "radiology-orders":
        if "RADIOLOGY" in roles:
            actions = {"ORDERED": ["SCHEDULE", "CANCEL"], "SCHEDULED": ["SCHEDULE", "ACQUIRE", "CANCEL"], "ACQUIRED": ["REPORT", "CANCEL"]}.get(row.status, [])
        if "PRACTITIONER" in roles and row.status == "REPORT_ENTERED" and row.report_entered_by_id != request.user.pk:
            actions.append("VERIFY")
    elif resource == "surgeries":
        if "PRACTITIONER" in roles and row.practitioner.employee.user_id == request.user.pk:
            actions = {"PLANNED": ["RESCHEDULE", "CHECKLIST", "CANCEL"], "READY": ["RESCHEDULE", "CHECKLIST", "START", "CANCEL"], "IN_PROGRESS": ["COMPLETE"]}.get(row.status, [])
    elif resource == "care-tasks":
        if row.assignee_id == request.membership.pk:
            actions = {"OPEN": ["START"], "IN_PROGRESS": ["COMPLETE"]}.get(row.status, [])
        if roles & CARE and row.status in {"OPEN", "IN_PROGRESS"}:
            actions.append("CANCEL")
    elif resource == "referrals" and "PRACTITIONER" in roles:
        actions = {"REQUESTED": ["ACCEPT", "CANCEL"], "ACCEPTED": ["COMPLETE", "CANCEL"]}.get(row.status, [])
    elif resource == "bed-turnovers":
        actions = {"DIRTY": ["START_CLEANING"], "CLEANING": ["MARK_CLEAN"]}.get(row.status, []) if roles & SERVICES else []
        if row.status == "CLEAN" and roles & CARE and row.cleaned_by_id != request.user.pk:
            actions = ["RELEASE"]
    data["actions"] = actions
    if include_sensitive and hasattr(row, "patient_id"):
        require_patient(request, row)
        if resource == "chart-entries":
            data["content"] = decrypt(row.encrypted_content).get("content", "")
        elif resource == "radiology-orders":
            require_patient(request, row, "RADIOLOGY")
            if row.status == "VERIFIED" or row.report_entered_by_id == request.user.pk:
                data["report"] = decrypt(row.encrypted_report).get("content", "")
        elif resource == "surgeries":
            data["recorded_checklist"] = decrypt(row.encrypted_checklist).get("content", "")
        elif resource == "care-tasks":
            data["instructions"] = decrypt(row.encrypted_instructions).get("content", "")
            data["completion"] = decrypt(row.encrypted_completion).get("content", "")
        elif resource == "referrals":
            data["content"] = decrypt(row.encrypted_content).get("content", "")
            data["outcome"] = decrypt(row.encrypted_outcome).get("content", "")
    return data


def apply_action(request, resource, row, action):
    from .administration_api import clinical_write, clinical_rows
    if resource in extended.SPECS:
        return extended.apply_action(request, resource, row, action)
    if resource not in SPECS:
        return False
    roles = set(m.HealthcareRoleGrant.objects.filter(membership=request.membership, branch=row.branch,
        department=row.department).values_list("role", flat=True))
    allowed = row_data(row, request, resource, False, {}, roles)["actions"]
    if action not in allowed:
        raise PermissionDenied("This action is unavailable for your current role, assignment or record state.")
    if hasattr(row, "patient_id"):
        require_patient(request, row)
        if row.encounter.discharged_at and resource != "chart-entries" and action != "CANCEL":
            raise ValidationError("Complete or cancel outstanding care before discharging the encounter.")
    evidence = ""
    if resource in {"radiology-rooms", "theatres"}:
        if action == "CLOSE":
            occupied = (h.HospitalRadiologyOrder.objects.filter(room=row, status__in=["SCHEDULED", "ACQUIRED"]).exists()
                if resource == "radiology-rooms" else h.HospitalSurgery.objects.filter(theatre=row, status__in=["PLANNED", "READY", "IN_PROGRESS"]).exists())
            if occupied:
                raise ValidationError("Complete or cancel active bookings before closing this resource.")
            evidence = text(request, "reference", 100)
        row.active = action == "OPEN"
    elif resource == "chart-entries":
        if action == "EDIT_DRAFT":
            row.encrypted_content = protected({"content": text(request)})
        elif action == "SIGN":
            if row.kind in {"NOTE", "DISCHARGE"}:
                actor_practitioner(request, row.branch, row.department)
                if row.practitioner.employee.user_id != request.user.pk:
                    raise PermissionDenied("Only the recorded practitioner author may sign this entry.")
            row.signed_by, row.signed_at, row.status = request.user, timezone.now(), "SIGNED"
        else:
            row.status = "VOID"
    elif resource == "radiology-orders":
        require_patient(request, row, "RADIOLOGY")
        if action == "SCHEDULE":
            room = get_object_or_404(clinical_rows(h.HospitalRadiologyRoom, request, ADMIN | RADIOLOGY),
                pk=serializers.UUIDField().run_validation(request.data.get("room")), branch=row.branch, department=row.department, active=True, modality=row.modality)
            start = serializers.DateTimeField().run_validation(request.data.get("starts_at"))
            end = serializers.DateTimeField().run_validation(request.data.get("ends_at"))
            interval(start, end)
            overlap = h.HospitalRadiologyOrder.objects.filter(branch=row.branch, starts_at__lt=end, ends_at__gt=start,
                status__in=["SCHEDULED", "ACQUIRED"]).filter(Q(room=room) | Q(patient=row.patient)).exclude(pk=row.pk)
            if overlap.exists():
                raise ValidationError("The room or patient has an overlapping radiology booking.")
            if (m.HealthcareAppointment.objects.filter(patient=row.patient, starts_at__lt=end, ends_at__gt=start,
                    status__in=["BOOKED", "ARRIVED"]).exists() or
                h.HospitalSurgery.objects.filter(patient=row.patient, starts_at__lt=end, ends_at__gt=start,
                    status__in=["PLANNED", "READY", "IN_PROGRESS"]).exists()):
                raise ValidationError("The patient has an overlapping appointment or surgery booking.")
            row.room, row.starts_at, row.ends_at, row.status = room, start, end, "SCHEDULED"
        elif action == "ACQUIRE":
            if row.starts_at > timezone.now():
                raise ValidationError("Record acquisition only after the scheduled start.")
            evidence, row.status = text(request, "reference", 100), "ACQUIRED"
        elif action == "REPORT":
            row.encrypted_report = protected({"content": text(request)})
            row.report_entered_by, row.status = request.user, "REPORT_ENTERED"
        elif action == "VERIFY":
            actor_practitioner(request, row.branch, row.department)
            row.verified_by, row.verified_at, row.status = request.user, timezone.now(), "VERIFIED"
        elif action == "CANCEL":
            evidence, row.status = text(request, "reference", 100), "CANCELLED"
    elif resource == "surgeries":
        actor_practitioner(request, row.branch, row.department)
        require_patient(request, row, "SURGERY")
        if action == "RESCHEDULE":
            theatre = get_object_or_404(clinical_rows(h.HospitalTheatre, request, CARE),
                pk=serializers.UUIDField().run_validation(request.data.get("theatre")), branch=row.branch, department=row.department, active=True)
            start = serializers.DateTimeField().run_validation(request.data.get("starts_at"))
            end = serializers.DateTimeField().run_validation(request.data.get("ends_at"))
            surgery_slot({"theatre": theatre, "starts_at": start, "ends_at": end, "practitioner": row.practitioner, "patient": row.patient}, row.pk)
            row.theatre, row.starts_at, row.ends_at, row.status = theatre, start, end, "PLANNED"
            row.encrypted_checklist, row.checklist_by = "", None
        elif action == "CHECKLIST":
            row.encrypted_checklist, row.checklist_by, row.status = protected({"content": text(request)}), request.user, "READY"
        elif action == "START":
            if row.starts_at > timezone.now() or row.ends_at <= timezone.now() or not row.theatre.active:
                raise ValidationError("Start within the booked interval in an active theatre; otherwise reschedule.")
            if h.HospitalSurgery.objects.filter(theatre=row.theatre, status="IN_PROGRESS").exclude(pk=row.pk).exists():
                raise ValidationError("Another surgery is still in progress in this theatre.")
            row.started_at, row.status = timezone.now(), "IN_PROGRESS"
        elif action == "COMPLETE":
            evidence, row.completed_at, row.status = text(request, "reference", 100), timezone.now(), "COMPLETED"
        elif action == "CANCEL":
            evidence, row.status = text(request, "reference", 100), "CANCELLED"
    elif resource == "care-tasks":
        if action in {"START", "COMPLETE"}:
            clinical_write(request, row.branch, row.department, CLINICAL if row.kind == "NURSING" else SERVICES)
        if action == "START":
            row.status = "IN_PROGRESS"
        elif action == "COMPLETE":
            row.encrypted_completion = protected({"content": text(request)})
            row.completed_at, row.status = timezone.now(), "COMPLETED"
        else:
            clinical_write(request, row.branch, row.department, CARE)
            evidence, row.status = text(request, "reference", 100), "CANCELLED"
    elif resource == "referrals":
        actor_practitioner(request, row.branch, row.department)
        if action == "COMPLETE":
            row.encrypted_outcome = protected({"content": text(request)})
            row.completed_at, row.status = timezone.now(), "COMPLETED"
        else:
            evidence = text(request, "reference", 100)
            row.status = "ACCEPTED" if action == "ACCEPT" else "CANCELLED"
    elif resource == "bed-turnovers":
        if m.HealthcareEncounter.objects.filter(bed=row.bed, discharged_at__isnull=True).exists():
            raise ValidationError("An occupied bed cannot complete turnover.")
        if action == "START_CLEANING":
            row.status = "CLEANING"
        elif action == "MARK_CLEAN":
            evidence, row.cleaned_by, row.status = text(request, "reference", 100), request.user, "CLEAN"
        else:
            evidence, row.released_by, row.released_at, row.status = text(request, "reference", 100), request.user, timezone.now(), "READY"
    if evidence:
        from .extension_api import audit
        audit(request, row, "hospital.evidence_recorded", {"action": action, "reference": evidence})
    return True


def assert_bed_ready(bed):
    if h.HospitalBedTurnover.objects.filter(bed=bed).exclude(status="READY").exists():
        raise ValidationError("This bed is awaiting cleaning and independent release.")


def vacate_bed(request, encounter, bed):
    if bed:
        h.HospitalBedTurnover.objects.get_or_create(bed=bed, status="DIRTY", defaults={"branch": bed.branch,
            "department": bed.department, "created_by": request.user, "reference": f"encounter:{encounter.pk}"})


def assert_discharge_ready(encounter):
    from .flow_services import assert_encounter_resolved
    assert_encounter_resolved(encounter)
    extended.assert_discharge_ready(encounter)
    if (h.HospitalSurgery.objects.filter(encounter=encounter, status__in=["PLANNED", "READY", "IN_PROGRESS"]).exists()
        or h.HospitalCareTask.objects.filter(encounter=encounter, status__in=["OPEN", "IN_PROGRESS"]).exists()
        or h.HospitalRadiologyOrder.objects.filter(encounter=encounter).exclude(status__in=["VERIFIED", "CANCELLED"]).exists()
        or h.HospitalReferral.objects.filter(encounter=encounter, status__in=["REQUESTED", "ACCEPTED"]).exists()):
        raise ValidationError("Review and complete or cancel outstanding hospital workflows before discharge.")


def assert_transfer_ready(encounter):
    from .discharge_models import DischargePlan
    if DischargePlan.objects.filter(encounter=encounter, status__in=["PLANNING", "READY"]).exists():
        raise ValidationError("Cancel the unreleased discharge plan and resolve its work before transferring departments. Start a new plan in the destination department.")
    assert_discharge_ready(encounter)


def restrict_rows(rows, request, resource):
    if resource in extended.SPECS:
        rows = extended.restrict_rows(rows, request, resource)
    if resource in SPECS and any(field.name == "patient" for field in rows.model._meta.fields):
        from .administration_api import clinical_rows
        rows = rows.filter(patient__in=clinical_rows(m.HealthcarePatient, request, SPECS_FOR_READ))
        purposes = ["ADMINISTRATION" if resource in extended.FINANCIAL else "CLINICAL"]
        if resource == "radiology-orders":
            purposes.append("RADIOLOGY")
        if resource == "surgeries":
            purposes.append("SURGERY")
        for purpose in purposes:
            rows = extended.with_current_consent(rows, purpose)
    if resource == "chart-entries":
        rows = rows.filter(Q(status="SIGNED") | Q(created_by=request.user))
    if resource == "care-tasks":
        care = m.HealthcareRoleGrant.objects.filter(membership=request.membership, role__in=CARE)
        accessible = Q(assignee=request.membership)
        for branch, department in care.values_list("branch_id", "department"):
            accessible |= Q(branch_id=branch, department=department)
        rows = rows.filter(accessible)
    return rows
