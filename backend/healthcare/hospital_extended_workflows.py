"""Specialist operations with explicit human attestations, never treatment inference."""
import json
from decimal import Decimal
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from . import hospital_extended_models as e
from . import hospital_finance as finance
from . import delivery_models as m

CLINICAL = {"PRACTITIONER", "NURSE"}
ADMIN = {"ADMINISTRATOR"}
BLOOD = {"BLOOD_BANK"}
CSSD = {"CSSD"}
SUPPORT = {"PATIENT_SERVICES"}
BILLING = {"BILLING"}
FINANCIAL = {"finance-profiles", "cash-shifts", "patient-invoices", "patient-money"}
SPECS = {
    "finance-profiles": (e.HospitalFinanceProfile, ["reference", "receivable", "revenue", "cash", "bank", "deposits", "tax"], BILLING, BILLING),
    "cash-shifts": (e.HospitalCashShift, ["reference", "opening_amount"], BILLING, BILLING),
    "patient-invoices": (e.HospitalPatientInvoice, ["patient", "encounter", "reference", "issued_on", "due_on", "lines"], BILLING, BILLING),
    "patient-money": (e.HospitalPatientMoney, ["patient", "invoice", "source", "shift", "kind", "tender", "reference", "amount", "recorded_on"], BILLING, BILLING),
    "patient-problems": (e.HospitalPatientProblem, ["patient", "encounter", "practitioner", "kind", "reference", "content"], CLINICAL | {"PHARMACY"}, {"PRACTITIONER"}),
    "medication-plans": (e.HospitalMedicationPlan, ["patient", "encounter", "practitioner", "prescription", "reference", "witness_required", "content"], CLINICAL | {"PHARMACY"}, {"PRACTITIONER"}),
    "medication-administrations": (e.HospitalMedicationAdministration, ["patient", "encounter", "plan", "reference", "scheduled_at", "recorded_at", "outcome", "quantity", "content"], CLINICAL | {"PHARMACY"}, CLINICAL),
    "observations": (e.HospitalObservation, ["patient", "encounter", "reference", "recorded_at", "content"], CLINICAL, CLINICAL),
    "blood-donors": (e.HospitalBloodDonor, ["reference", "consent_reference", "content"], BLOOD, BLOOD),
    "blood-units": (e.HospitalBloodUnit, ["donor", "lot", "reference", "component", "blood_group", "collected_at", "expires_at", "content"], BLOOD, BLOOD),
    "blood-issues": (e.HospitalBloodIssue, ["patient", "encounter", "practitioner", "unit", "reference", "content"], BLOOD | CLINICAL, {"PRACTITIONER"}),
    "sterile-trays": (e.HospitalSterileTray, ["reference", "content"], CSSD | CLINICAL, CSSD),
    "sterilization-cycles": (e.HospitalSterilization, ["tray", "equipment", "reference", "content"], CSSD | CLINICAL, CSSD),
    "specialist-episodes": (e.HospitalSpecialistEpisode, ["patient", "encounter", "practitioner", "specialty", "related_patient", "equipment", "starts_at", "ends_at", "reference", "content"], CLINICAL, {"PRACTITIONER"}),
    "ambulance-dispatches": (e.HospitalAmbulanceDispatch, ["patient", "encounter", "vehicle", "employee", "starts_at", "ends_at", "reference", "content"], {"AMBULANCE"} | CLINICAL, {"AMBULANCE"}),
    "mortuary-cases": (e.HospitalMortuaryCase, ["patient", "encounter", "practitioner", "deceased_at", "reference", "custody_reference", "content"], {"MORTUARY", "PRACTITIONER"}, {"PRACTITIONER"}),
    "waste-batches": (e.HospitalWasteBatch, ["reference", "category", "quantity", "unit", "content"], SUPPORT | ADMIN, SUPPORT),
    "diet-orders": (e.HospitalDietOrder, ["patient", "encounter", "practitioner", "reference", "service_at", "content"], SUPPORT | CLINICAL, {"PRACTITIONER"}),
    "patient-identity-links": (e.HospitalPatientIdentityLink, ["source_patient", "target_patient", "reference", "content"], ADMIN | {"COMPLIANCE"}, ADMIN | {"COMPLIANCE"}),
}
ACTIONS = {
    "cash-shifts": {"CLOSE": ["counted_amount", "reference"], "RECONCILE": ["reference"]},
    "patient-invoices": {"APPROVE": [], "CANCEL": ["reference"], "CREDIT_FULL": ["reference"]},
    "patient-money": {"APPROVE": [], "CANCEL": ["reference"]},
    "patient-problems": {"RESOLVE": ["content"]},
    "medication-plans": {"HOLD": ["content"], "RESUME": ["content"], "STOP": ["content"]},
    "medication-administrations": {"WITNESS": ["content"], "VOID": ["content"]},
    "observations": {"VOID": ["content"]},
    "blood-donors": {"DEFER": ["content"], "REINSTATE": ["content"]},
    "blood-units": {"SCREEN": ["screening_passed", "content"], "RELEASE": ["content"], "DISCARD": ["content"]},
    "blood-issues": {"CROSSMATCH": ["compatible", "content"], "VERIFY": ["content"], "ISSUE": ["stock_movement", "content"], "TRANSFUSE": ["content"], "REACTION": ["content"], "CANCEL": ["content"]},
    "sterile-trays": {"SOIL": ["content"]},
    "sterilization-cycles": {"CLEAN": ["content"], "PROCESS": ["content"], "RELEASE": ["expires_at", "content"], "ISSUE": ["surgery", "content"], "FAIL": ["content"]},
    "specialist-episodes": {"APPROVE": ["content"], "START": ["content"], "RECORD": ["content"], "DELIVERY": ["related_patient", "content"], "COMPLETE": ["content"], "CANCEL": ["content"]},
    "ambulance-dispatches": {"DISPATCH": ["content"], "ARRIVE": ["content"], "TRANSPORT": ["content"], "COMPLETE": ["content"], "CANCEL": ["content"], "LOCATION": ["content"]},
    "mortuary-cases": {"VERIFY": ["content"], "ADMIT": ["content"], "RELEASE": ["content"]},
    "waste-batches": {"SEAL": ["content"], "HANDOVER": ["content"]},
    "diet-orders": {"PREPARE": ["content"], "SERVE": ["stock_movement", "content"], "CANCEL": ["content"]},
    "patient-identity-links": {"CONFIRM": ["content"], "REJECT": ["content"]},
}


def protected(value):
    from .hospital_workflows import protected as protect
    return protect(value)


def clinical_actor(request, branch, department):
    from .hospital_workflows import actor_practitioner
    return actor_practitioner(request, branch, department)


def note(request):
    return serializers.CharField(max_length=20000).run_validation(request.data.get("content"))


def append(row, request, action, content):
    from .administration_api import decrypt
    payload = decrypt(row.encrypted_content)
    history = payload.setdefault("events", [])
    if len(history) >= 500:
        raise ValidationError("This record's evidence limit is reached. Create a linked continuation record.")
    history.append({"action": action, "actor": str(request.user.pk), "at": timezone.now().isoformat(), "content": content})
    row.encrypted_content = protected(payload)


def available_medication(plan):
    from inventory.models import WarehouseLine
    returned = WarehouseLine.objects.filter(origin_line__work_id=plan.prescription.warehouse_work_id,
        work__kind="RETURN").exclude(work__status="CANCELLED").aggregate(total=Sum("quantity"))["total"] or Decimal(0)
    consumed = e.HospitalMedicationAdministration.objects.filter(plan=plan, outcome="GIVEN").exclude(status="VOID").aggregate(total=Sum("quantity"))["total"] or Decimal(0)
    return plan.prescription.quantity - returned - consumed


def validate_lot(unit):
    lot = unit.lot
    balance = lot.balance
    if (balance.tenant_id != unit.branch.tenant_id or balance.branch_id != unit.branch_id or balance.client_id
        or not balance.stock_item.is_active or not balance.stock_item.expiry_tracking or not lot.expiry or not lot.batch
        or unit.expires_at.date() > lot.expiry or unit.expires_at <= timezone.now() or lot.quantity != 1 or lot.batch != unit.reference):
        raise ValidationError("Choose one uniquely labelled, unexpired ERP blood-unit lot in this branch with quantity one and no client allocation.")


def prepare_create(request, resource, data, branch, department):
    from .administration_api import consent, professional
    patient, encounter = data.get("patient"), data.get("encounter")
    if patient:
        consent(patient, "ADMINISTRATION" if resource in FINANCIAL else "CLINICAL")
        if encounter and encounter.patient_id != patient.pk and (resource not in FINANCIAL or encounter.patient_id not in patient_group(patient)):
            raise ValidationError("The encounter must belong to the selected patient.")
        if encounter and encounter.discharged_at and resource not in {"patient-invoices", "mortuary-cases"}:
            raise ValidationError("This clinical workflow needs an open encounter.")
    if resource in FINANCIAL:
        return finance.prepare(request, resource, data, branch, department)
    if data.get("practitioner"):
        professional(request, data["practitioner"])
    content = data.pop("content", None)
    if resource == "patient-identity-links":
        validate_identity(data["source_patient"], data["target_patient"])
        consent(data["source_patient"], "ADMINISTRATION")
        consent(data["target_patient"], "ADMINISTRATION")
    elif resource == "medication-plans":
        prescription = data["prescription"]
        if prescription.patient_id != patient.pk or prescription.practitioner_id != data["practitioner"].pk or prescription.status != "DISPENSED" or prescription.expires_on < timezone.localdate():
            raise ValidationError("Use this practitioner's current, dispensed patient prescription.")
    elif resource == "medication-administrations":
        plan = data["plan"]
        if plan.patient_id != patient.pk or plan.encounter_id != encounter.pk or plan.status != "ACTIVE" or plan.prescription.expires_on < timezone.localdate():
            raise ValidationError("Choose an active, current medication plan for this patient and encounter.")
        if not encounter.admitted_at <= data["recorded_at"] <= timezone.now():
            raise ValidationError("The administration timestamp must be between admission and now.")
        if data["scheduled_at"] > data["recorded_at"]:
            raise ValidationError("Record a scheduled dose only when its scheduled time has arrived.")
        if data["quantity"] < 0 or (data["outcome"] == "GIVEN") != (data["quantity"] > 0):
            raise ValidationError("Given doses require a positive quantity in the ERP item's base unit; omitted/refused doses require zero.")
        if data["quantity"] > available_medication(plan):
            raise ValidationError("This dose exceeds dispensed quantity after recorded administrations and returns.")
        data["status"] = "PENDING" if plan.witness_required and data["outcome"] == "GIVEN" else "RECORDED"
    elif resource == "observations":
        if not encounter.admitted_at <= data["recorded_at"] <= timezone.now():
            raise ValidationError("The observation timestamp must be between admission and now.")
        try:
            values = json.loads(content)
        except (TypeError, ValueError):
            raise ValidationError("Record observations as a JSON object with explicit supported units.") from None
        allowed = {"temperature_c", "pulse_per_min", "respirations_per_min", "oxygen_percent", "systolic_mmhg", "diastolic_mmhg", "weight_kg", "source_reference"}
        if not isinstance(values, dict) or len(values) < 2 or set(values) - allowed or not values.get("source_reference") or len(str(values["source_reference"])) > 100:
            raise ValidationError("Use supported vital fields and a bounded source_reference; units appear in each field name.")
        for key, value in values.items():
            if key != "source_reference":
                field = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=None if key == "temperature_c" else 0,
                    max_value=100 if key == "oxygen_percent" else None)
                values[key] = str(field.run_validation(value))
        content = values
    elif resource == "blood-units":
        if data["donor"].status != "REGISTERED" or not data["collected_at"] <= timezone.now() < data["expires_at"]:
            raise ValidationError("Use a nondeferred donor and a valid collection/expiry interval.")
        if not data["lot"].balance.location_id or data["lot"].balance.location.location_type != "QUARANTINE":
            raise ValidationError("New blood units must be received into ERP quarantine before screening.")
        validate_lot(e.HospitalBloodUnit(branch=branch, **data))
    elif resource == "blood-issues":
        if data["unit"].status != "AVAILABLE":
            raise ValidationError("Choose an independently released blood unit.")
        validate_lot(data["unit"])
    elif resource == "sterilization-cycles":
        if data["tray"].status != "DIRTY" or data["equipment"].status != "ACTIVE":
            raise ValidationError("Use a dirty tray and active registered sterilization equipment.")
    elif resource in {"specialist-episodes", "ambulance-dispatches"}:
        if data["ends_at"] <= data["starts_at"]:
            raise ValidationError("The planned interval must end after it starts.")
        overlapping = SPECS[resource][0].objects.filter(branch=branch, starts_at__lt=data["ends_at"], ends_at__gt=data["starts_at"]).exclude(status__in=["COMPLETED", "CANCELLED"])
        if resource == "ambulance-dispatches":
            vehicle, employee = data["vehicle"], data["employee"]
            if vehicle.tenant_id != request.tenant.pk or vehicle.branch_id != branch.pk or vehicle.status != "ACTIVE" or employee.status != "ACTIVE":
                raise ValidationError("Choose an active ERP vehicle and HR crew member in this workspace/branch.")
            if overlapping.filter(Q(vehicle=vehicle) | Q(employee=employee)).exists():
                raise ValidationError("The ambulance or crew member already has an overlapping dispatch.")
        elif data.get("equipment") and (data["equipment"].status != "ACTIVE" or overlapping.filter(equipment=data["equipment"]).exists()):
            raise ValidationError("Specialist equipment is inactive or already booked.")
    elif resource == "mortuary-cases":
        if not encounter.admitted_at <= data["deceased_at"] <= timezone.now():
            raise ValidationError("Record the clinician-certified time between admission and now.")
    elif resource == "waste-batches" and data["quantity"] <= 0:
        raise ValidationError("A waste manifest needs a positive quantity and explicit unit.")
    elif resource == "diet-orders" and data["service_at"] < timezone.now():
        raise ValidationError("Schedule a future meal service.")
    if content is not None:
        data["encrypted_content"] = protected({"initial": content, "events": []})
    return data


def allowed_actions(row, request, resource, roles):
    independent = row.created_by_id != request.user.pk
    if resource in FINANCIAL:
        return finance.actions(row, request, resource)
    if resource == "patient-identity-links":
        return ["CONFIRM", "REJECT"] if independent and row.status == "REQUESTED" and roles & (ADMIN | {"COMPLIANCE"}) else []
    if resource == "patient-problems":
        return ["RESOLVE"] if row.status == "ACTIVE" and "PRACTITIONER" in roles else []
    if resource == "medication-plans" and "PRACTITIONER" in roles:
        return {"ACTIVE": ["HOLD", "STOP"], "HELD": ["RESUME", "STOP"]}.get(row.status, [])
    if resource == "medication-administrations" and roles & CLINICAL:
        return (["WITNESS"] if row.status == "PENDING" and independent else []) + (["VOID"] if row.status in {"PENDING", "RECORDED"} and independent else [])
    if resource == "observations" and row.status == "RECORDED" and independent and roles & CLINICAL:
        return ["VOID"]
    if resource == "blood-donors" and roles & BLOOD:
        return ["DEFER"] if row.status == "REGISTERED" else ["REINSTATE"]
    if resource == "blood-units" and roles & BLOOD:
        return {"QUARANTINE": ["SCREEN", "DISCARD"], "SCREENED": (["RELEASE"] if row.screened_by_id != request.user.pk else []) + ["DISCARD"], "AVAILABLE": ["DISCARD"]}.get(row.status, [])
    if resource == "blood-issues":
        result = {"REQUESTED": ["CROSSMATCH"], "CROSSMATCHED": ["VERIFY"] if row.crossmatched_by_id != request.user.pk else [], "VERIFIED": ["ISSUE"]}.get(row.status, []) if roles & BLOOD else []
        if roles & CLINICAL and row.status in {"ISSUED", "TRANSFUSED"}:
            result += (["TRANSFUSE"] if row.status == "ISSUED" else []) + ["REACTION"]
        if row.status in {"REQUESTED", "CROSSMATCHED", "VERIFIED"} and roles & (BLOOD | {"PRACTITIONER"}):
            result.append("CANCEL")
        return result
    if resource == "sterile-trays" and roles & CSSD and row.status == "IN_USE":
        return ["SOIL"]
    if resource == "sterilization-cycles" and roles & CSSD:
        return {"RECEIVED": ["CLEAN", "FAIL"], "CLEANED": ["PROCESS", "FAIL"], "PROCESSED": (["RELEASE"] if row.processed_by_id != request.user.pk else []) + ["FAIL"], "RELEASED": ["ISSUE", "FAIL"]}.get(row.status, [])
    if resource == "specialist-episodes":
        result = []
        if row.status == "ACTIVE" and roles & CLINICAL:
            result = ["RECORD"]
        if "PRACTITIONER" in roles:
            result += {"PLANNED": ["CANCEL"] + (["APPROVE"] if independent else []), "APPROVED": ["START", "CANCEL"], "ACTIVE": ["COMPLETE"] + (["DELIVERY"] if row.specialty == "MATERNITY" and not row.related_patient_id else [])}.get(row.status, [])
        return result
    if resource == "ambulance-dispatches" and "AMBULANCE" in roles:
        return {"ASSIGNED": ["DISPATCH", "CANCEL"], "DISPATCHED": ["ARRIVE", "LOCATION"], "ARRIVED": ["TRANSPORT", "LOCATION"], "TRANSPORTING": ["COMPLETE", "LOCATION"]}.get(row.status, [])
    if resource == "mortuary-cases":
        return {"PENDING": ["VERIFY"] if "PRACTITIONER" in roles and independent else [], "VERIFIED": ["ADMIT"] if "MORTUARY" in roles else [], "IN_CUSTODY": ["RELEASE"] if "MORTUARY" in roles and independent and row.verified_by_id != request.user.pk else []}.get(row.status, [])
    if resource == "waste-batches" and roles & SUPPORT:
        return {"SEGREGATED": ["SEAL"], "SEALED": ["HANDOVER"]}.get(row.status, [])
    if resource == "diet-orders":
        return ({"ORDERED": ["PREPARE"], "PREPARED": ["SERVE"]}.get(row.status, []) if roles & SUPPORT else []) + (["CANCEL"] if "PRACTITIONER" in roles and row.status in {"ORDERED", "PREPARED"} else [])
    return []


def row_data(row, request, resource, include_sensitive, data, roles):
    from .administration_api import decrypt
    for key in ["subtotal", "tax_amount", "total", "currency", "journal_id", "reversal_id", "expected_amount", "counted_amount", "closed_at", "approved_by_id", "witnessed_by_id", "expires_at", "stock_movement_id"]:
        if hasattr(row, key):
            data[key] = getattr(row, key)
    if resource == "patient-invoices":
        data["paid"], data["outstanding"] = str(finance.paid(row)), str(row.total - finance.paid(row)) if row.status == "POSTED" else "0.00"
        if not include_sensitive:
            data.pop("lines", None)
    if resource == "patient-money" and row.status == "POSTED" and row.kind in {"DEPOSIT", "RECEIPT"}:
        data["remaining_source_amount"] = str(finance.remaining(row))
    if resource == "medication-plans":
        data["remaining_base_units"] = str(available_medication(row))
        data["base_unit"] = row.prescription.item.base_unit
        if include_sensitive:
            data["recorded_allergies"] = [{"reference": problem.reference, "evidence": decrypt(problem.encrypted_content)}
                for problem in e.HospitalPatientProblem.objects.filter(patient=row.patient, kind="ALLERGY", status="ACTIVE", branch=row.branch, department=row.department)[:100]]
    if include_sensitive and hasattr(row, "encrypted_content"):
        data["evidence"] = decrypt(row.encrypted_content)
    if include_sensitive and resource == "specialist-episodes":
        data["event_history"] = [{"kind": event.kind, "recorded_at": event.recorded_at, "evidence": decrypt(event.encrypted_content)} for event in row.events.order_by("-recorded_at")[:100]]
    data["actions"] = allowed_actions(row, request, resource, roles)
    return data


def movement(request, row, unit=None):
    from inventory.models import StockMovement
    from .scope import require_shared_access
    require_shared_access(request)
    if request.membership.role not in {"OWNER", "FINANCE", "STORE"}:
        raise PermissionDenied("ERP stock evidence requires existing warehouse permissions.")
    result = get_object_or_404(StockMovement.objects.select_for_update(), pk=serializers.UUIDField().run_validation(request.data.get("stock_movement")),
        tenant=request.tenant, branch=row.branch, status="POSTED", movement_type="ISSUE", client__isnull=True)
    if unit and (result.quantity != 1 or result.stock_item_id != unit.lot.balance.stock_item_id or result.batch_number != unit.lot.batch or result.expiry_date != unit.lot.expiry):
        raise ValidationError("The posted issue must identify exactly this blood unit's item, batch and expiry.")
    if result.reference_number != row.reference and result.reference_id != row.pk:
        raise ValidationError("The stock issue must explicitly reference this hospital workflow.")
    if unit and (not result.from_location_id or result.from_location.location_type == "QUARANTINE"):
        raise ValidationError("Blood issues must originate from a released stock location, not quarantine.")
    from .delivery_models import AssetPartUsage
    if AssetPartUsage.objects.filter(stock_movement=result).exists():
        raise ValidationError("This stock issue is already attributed to equipment maintenance.")
    if e.HospitalBloodIssue.objects.filter(stock_movement=result).exists() or e.HospitalDietOrder.objects.filter(stock_movement=result).exists():
        raise ValidationError("This stock issue is already attributed to another hospital workflow.")
    return result


def apply_action(request, resource, row, action):
    from .administration_api import clinical_rows, consent
    roles = set(m.HealthcareRoleGrant.objects.filter(membership=request.membership, branch=row.branch, department=row.department).values_list("role", flat=True))
    if action not in allowed_actions(row, request, resource, roles):
        raise PermissionDenied("This action requires the current assignment, clinical role and independent reviewer where applicable.")
    if hasattr(row, "patient_id"):
        get_object_or_404(clinical_rows(m.HealthcarePatient, request, set().union(*(spec[2] for spec in SPECS.values()))), pk=row.patient_id)
        consent(row.patient, "ADMINISTRATION" if resource in FINANCIAL else "CLINICAL")
    if resource in FINANCIAL:
        if "reference" in ACTIONS[resource][action]:
            from .extension_api import audit
            reference = serializers.CharField(max_length=100).run_validation(request.data.get("reference"))
            audit(request, row, "hospital.accounting_evidence", {"reference": reference, "action": action})
        return finance.apply(request, resource, row, action)
    content = note(request)
    if resource in {"patient-problems", "medication-plans", "mortuary-cases"} and action in {"RESOLVE", "HOLD", "RESUME", "STOP", "VERIFY"}:
        clinical_actor(request, row.branch, row.department)
    if resource == "patient-identity-links":
        if action == "CONFIRM":
            validate_identity(row.source_patient, row.target_patient, exclude=row.pk)
            consent(row.source_patient, "ADMINISTRATION")
            consent(row.target_patient, "ADMINISTRATION")
            if row.source_patient.portal_user_id:
                source, target = row.source_patient, row.target_patient
                target.portal_user, target.version = source.portal_user, target.version + 1
                source.portal_user, source.version = None, source.version + 1
                target.save(update_fields=["portal_user", "version"])
                source.save(update_fields=["portal_user", "version"])
        row.reviewed_by, row.status = request.user, "CONFIRMED" if action == "CONFIRM" else "REJECTED"
    elif resource == "patient-problems":
        row.status = "RESOLVED"
    elif resource == "medication-plans":
        row.status = {"HOLD": "HELD", "RESUME": "ACTIVE", "STOP": "STOPPED"}[action]
    elif resource == "medication-administrations":
        row.status = "RECORDED" if action == "WITNESS" else "VOID"
        row.witnessed_by = request.user
    elif resource == "observations":
        row.status = "VOID"
    elif resource == "blood-donors":
        row.status = "DEFERRED" if action == "DEFER" else "REGISTERED"
    elif resource == "blood-units":
        if action != "DISCARD":
            validate_lot(row)
        if action == "SCREEN":
            passed = serializers.BooleanField().run_validation(request.data.get("screening_passed"))
            row.screened_by, row.status = request.user, "SCREENED" if passed else "DISCARDED"
            content = {"screening_passed": passed, "evidence": content}
        elif action == "RELEASE":
            clinical_actor(request, row.branch, row.department)
            if row.donor.status != "REGISTERED":
                raise ValidationError("The donor is currently deferred; review and disposition the unit.")
            row.released_by, row.status = request.user, "AVAILABLE"
        else:
            if e.HospitalBloodIssue.objects.filter(unit=row).exclude(status="CANCELLED").exists():
                raise ValidationError("Resolve the unit's reservation before recording discard.")
            row.status = "DISCARDED"
    elif resource == "blood-issues":
        if action in {"CROSSMATCH", "VERIFY", "ISSUE"}:
            if row.unit.status != "AVAILABLE" or row.unit.expires_at <= timezone.now() or row.unit.donor.status != "REGISTERED":
                raise ValidationError("The unit must remain independently released and unexpired.")
        if action == "CROSSMATCH":
            compatible = serializers.BooleanField().run_validation(request.data.get("compatible"))
            row.crossmatched_by, row.status = request.user, "CROSSMATCHED" if compatible else "CANCELLED"
            content = {"compatible": compatible, "evidence": content}
        elif action == "VERIFY":
            clinical_actor(request, row.branch, row.department)
            row.verified_by, row.status = request.user, "VERIFIED"
        elif action == "ISSUE":
            row.stock_movement, row.status = movement(request, row, row.unit), "ISSUED"
            row.unit.status, row.unit.version = "ISSUED", row.unit.version + 1
            row.unit.save(update_fields=["status", "version"])
        elif action in {"TRANSFUSE", "REACTION"}:
            if not row.stock_movement_id or row.stock_movement.status != "POSTED":
                raise ValidationError("The linked ERP blood issue is no longer posted; reconcile inventory evidence first.")
            if row.unit.expires_at <= timezone.now() and action == "TRANSFUSE":
                raise ValidationError("An expired unit cannot be recorded as newly transfused.")
            row.status = "TRANSFUSED" if action == "TRANSFUSE" else "REACTION_RECORDED"
        else:
            row.status = "CANCELLED"
    elif resource == "sterile-trays":
        row.status = "DIRTY"
    elif resource == "sterilization-cycles":
        if action == "RELEASE":
            expiry = serializers.DateTimeField().run_validation(request.data.get("expires_at"))
            if expiry <= timezone.now():
                raise ValidationError("Use a staff-certified future sterile expiry.")
            row.expires_at, row.released_by, row.status = expiry, request.user, "RELEASED"
            row.tray.status = "READY"
        elif action == "ISSUE":
            from .hospital_models import HospitalSurgery
            if row.expires_at <= timezone.now():
                raise ValidationError("The sterile tray has expired.")
            row.surgery = get_object_or_404(clinical_rows(HospitalSurgery, request, CLINICAL | ADMIN),
                pk=serializers.UUIDField().run_validation(request.data.get("surgery")), branch=row.branch, department=row.department,
                status__in=["PLANNED", "READY", "IN_PROGRESS"])
            row.status, row.tray.status = "ISSUED", "IN_USE"
        elif action == "PROCESS":
            if row.equipment.status != "ACTIVE":
                raise ValidationError("The sterilizer is no longer active.")
            row.processed_by, row.status = request.user, "PROCESSED"
        else:
            row.status = "CLEANED" if action == "CLEAN" else "FAILED"
            if action == "FAIL":
                row.tray.status = "DIRTY"
        row.tray.version += 1
        row.tray.save(update_fields=["status", "version"])
    elif resource == "specialist-episodes":
        if action != "RECORD":
            clinical_actor(request, row.branch, row.department)
        if action == "APPROVE":
            row.status, row.approved_by = "APPROVED", request.user
        elif action == "START":
            if not row.starts_at <= timezone.now() < row.ends_at or (row.equipment_id and row.equipment.status != "ACTIVE"):
                raise ValidationError("Start during the approved booking with active equipment.")
            row.status = "ACTIVE"
        elif action == "DELIVERY":
            baby = get_object_or_404(clinical_rows(m.HealthcarePatient, request, CLINICAL),
                pk=serializers.UUIDField().run_validation(request.data.get("related_patient")), branch=row.branch, department=row.department, active=True)
            if baby.pk == row.patient_id:
                raise ValidationError("The newborn and maternal patient must be distinct registered identities.")
            consent(baby, "CLINICAL")
            row.related_patient = baby
        elif action in {"COMPLETE", "CANCEL"}:
            row.status = "COMPLETED" if action == "COMPLETE" else "CANCELLED"
        e.HospitalSpecialistEvent.objects.create(branch=row.branch, department=row.department, created_by=request.user,
            episode=row, kind=action, recorded_at=timezone.now(), encrypted_content=protected({"content": content}))
    elif resource == "ambulance-dispatches":
        if action == "DISPATCH":
            if row.vehicle.status != "ACTIVE" or row.employee.status != "ACTIVE":
                raise ValidationError("Vehicle and crew must remain active before dispatch.")
            if e.HospitalAmbulanceDispatch.objects.filter(vehicle=row.vehicle, status__in=["DISPATCHED", "ARRIVED", "TRANSPORTING"]).exclude(pk=row.pk).exists():
                raise ValidationError("The vehicle is already dispatched.")
        row.status = {"DISPATCH": "DISPATCHED", "ARRIVE": "ARRIVED", "TRANSPORT": "TRANSPORTING", "COMPLETE": "COMPLETED", "CANCEL": "CANCELLED"}.get(action, row.status)
    elif resource == "mortuary-cases":
        if action == "VERIFY":
            row.verified_by, row.status = request.user, "VERIFIED"
        elif action == "ADMIT":
            row.status = "IN_CUSTODY"
        else:
            row.released_by, row.status = request.user, "RELEASED"
    elif resource == "waste-batches":
        row.status = "SEALED" if action == "SEAL" else "HANDED_OVER"
    elif resource == "diet-orders":
        if action == "SERVE":
            if row.service_at > timezone.now():
                raise ValidationError("Record serving only when the planned service time has arrived.")
            row.stock_movement, row.status = movement(request, row), "SERVED"
        else:
            row.status = "PREPARED" if action == "PREPARE" else "CANCELLED"
    append(row, request, action, content)
    return True


def restrict_rows(rows, request, resource):
    if resource in FINANCIAL and request.membership.role not in finance.FINANCE | {"AUDITOR"}:
        return rows.none()
    if resource == "cash-shifts" and request.membership.role not in {"OWNER", "FINANCE", "AUDITOR"}:
        return rows.none()
    return rows


def assert_discharge_ready(encounter):
    if (e.HospitalMedicationPlan.objects.filter(encounter=encounter).exclude(status="STOPPED").exists()
        or e.HospitalMedicationAdministration.objects.filter(encounter=encounter, status="PENDING").exists()
        or e.HospitalSpecialistEpisode.objects.filter(encounter=encounter).exclude(status__in=["COMPLETED", "CANCELLED"]).exists()
        or e.HospitalBloodIssue.objects.filter(encounter=encounter, status__in=["REQUESTED", "CROSSMATCHED", "VERIFIED", "ISSUED"]).exists()
        or e.HospitalDietOrder.objects.filter(encounter=encounter, status__in=["ORDERED", "PREPARED"]).exists()
        or e.HospitalAmbulanceDispatch.objects.filter(encounter=encounter).exclude(status__in=["COMPLETED", "CANCELLED"]).exists()):
        raise ValidationError("Resolve medication, specialist, transfusion, diet and transport workflows before discharge or cross-department transfer.")


def validate_identity(source, target, exclude=None):
    if source.pk == target.pk or source.branch_id != target.branch_id or source.department != target.department or not source.active or not target.active:
        raise ValidationError("Identity consolidation requires distinct active patients in the same branch and department.")
    if source.portal_user_id and target.portal_user_id and source.portal_user_id != target.portal_user_id:
        raise ValidationError("Resolve conflicting verified portal identities before consolidating patient records.")
    links = e.HospitalPatientIdentityLink.objects.exclude(pk=exclude).exclude(status="REJECTED")
    if links.filter(Q(source_patient=target) | Q(target_patient=source) | Q(source_patient=source)).exists():
        raise ValidationError("Resolve existing identity reviews; alias chains and cycles are not permitted.")
    if m.HealthcareEncounter.objects.filter(patient=source, discharged_at__isnull=True).exists() or m.HealthcareAppointment.objects.filter(patient=source, status__in=["BOOKED", "WAITLIST", "ARRIVED"]).exists():
        raise ValidationError("Resolve the duplicate identity's active encounters and bookings before consolidation.")


def patient_group(patient):
    canonical = e.HospitalPatientIdentityLink.objects.filter(source_patient=patient, status="CONFIRMED").values_list("target_patient_id", flat=True).first() or patient.pk
    return [canonical, *e.HospitalPatientIdentityLink.objects.filter(target_patient_id=canonical, status="CONFIRMED").values_list("source_patient_id", flat=True)]


def with_current_consent(rows, purpose):
    """The latest decision applies to the reviewed identity group, including old aliases."""
    from django.db.models import OuterRef, Subquery, F, UUIDField
    from django.db.models.functions import Coalesce
    canonical = e.HospitalPatientIdentityLink.objects.filter(source_patient_id=OuterRef("patient_id"), status="CONFIRMED").values("target_patient_id")[:1]
    rows = rows.annotate(hospital_canonical_patient=Coalesce(Subquery(canonical), F("patient_id"), output_field=UUIDField()))
    decisions = m.PatientConsent.objects.filter(purpose=purpose).filter(
        Q(patient_id=OuterRef("hospital_canonical_patient")) |
        Q(patient__hospital_identity_source__target_patient_id=OuterRef("hospital_canonical_patient"), patient__hospital_identity_source__status="CONFIRMED")
    ).order_by("-created_at", "-pk")
    granted, expiry = "group_consent_" + purpose.lower(), "group_expiry_" + purpose.lower()
    return rows.annotate(**{granted: Subquery(decisions.values("granted")[:1]), expiry: Subquery(decisions.values("expires_on")[:1])}).filter(**{
        granted: True, expiry+"__gte": timezone.localdate(), "patient__active": True,
        "hospital_canonical_patient__in": m.HealthcarePatient.objects.filter(active=True).values("pk")})


def assert_registration_identity(patient):
    if e.HospitalPatientIdentityLink.objects.filter(source_patient=patient, status="CONFIRMED").exists():
        raise ValidationError("This patient identifier has been consolidated. Use the reviewed canonical patient identity for new workflows.")
