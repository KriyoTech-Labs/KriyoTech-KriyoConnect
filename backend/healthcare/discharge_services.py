from types import SimpleNamespace
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from accounts.models import Membership
from .administration_api import clinical_rows, clinical_write, consent, decrypt
from .delivery_models import HealthcarePatient, HealthcarePrescription
from .hospital_extended_models import HospitalMedicationPlan
from .hospital_extended_workflows import with_current_consent
from .hospital_workflows import protected
from .discharge_models import DischargePlan, DischargeTask, DischargeEvent

ROLES = {"PRACTITIONER", "NURSE"}


def permission(plan):
    if plan.patient.branch_id != plan.branch_id or (plan.status in {"PLANNING", "READY"} and (plan.patient.department != plan.department or plan.encounter.department != plan.department)):
        raise ValidationError("The encounter and current patient registration must remain in the plan's department. Review a transfer before continuing.")
    consent(plan.patient, "ADMINISTRATION")
    consent(plan.patient, "CLINICAL")


def plans(request):
    rows = clinical_rows(DischargePlan, request, ROLES).filter(patient__in=clinical_rows(HealthcarePatient, request, ROLES))
    return with_current_consent(with_current_consent(rows, "ADMINISTRATION"), "CLINICAL").select_related("patient", "encounter", "branch", "summary", "coordinator__user")


def assigned(request, plan, value):
    member = get_object_or_404(Membership.objects.select_related("user", "tenant"),
        pk=serializers.UUIDField().run_validation(value), tenant=plan.branch.tenant, is_active=True, user__is_active=True)
    target = SimpleNamespace(user=member.user, membership=member, tenant=member.tenant, query_params={"branch": "all"})
    if not plans(target).filter(pk=plan.pk).exists():
        raise ValidationError("Choose an active clinician or nurse with current branch and department access.")
    clinical_write(target, plan.branch, plan.department, ROLES)
    return member


def version(row, value):
    if row.version != serializers.IntegerField(min_value=1).run_validation(value):
        raise ValidationError("This record changed. Refresh before continuing.")


def text(data, key="content", limit=12000):
    return serializers.CharField(max_length=limit).run_validation(data.get(key))


def base(request, plan):
    return {"branch": plan.branch, "department": plan.department, "created_by": request.user, "plan": plan}


def event(request, plan, action, reference, content=None):
    DischargeEvent.objects.create(**base(request, plan), action=action, reference=reference,
        encrypted_content=protected(content or {}))
    plan.version += 1
    plan.save()
    from .extension_api import audit
    audit(request, plan, "discharge."+action.lower(), {"reference": reference})


def sources(plan):
    prescriptions = list(HealthcarePrescription.objects.filter(patient=plan.patient, branch=plan.branch, department=plan.department,
        expires_on__gte=timezone.localdate()).order_by("pk").values("id", "reference", "item_id", "quantity", "expires_on", "status"))
    medication_plans = list(HospitalMedicationPlan.objects.filter(encounter=plan.encounter).order_by("pk").values(
        "id", "prescription_id", "reference", "version", "status", "encrypted_content"))
    # JSON-safe stable evidence, retained privately inside the encrypted review/event.
    for row in prescriptions + medication_plans:
        for key, value in row.items():
            row[key] = str(value) if value is not None else None
    return {"prescriptions": prescriptions, "medication_plans": medication_plans}


class Medicine(serializers.Serializer):
    admission = serializers.CharField(max_length=500, allow_blank=True)
    discharge = serializers.CharField(max_length=500, allow_blank=True)
    decision = serializers.ChoiceField(choices=["CONTINUE", "CHANGE", "STOP", "START"])
    rationale = serializers.CharField(max_length=1000)

    def validate(self, value):
        if value["decision"] in {"CONTINUE", "CHANGE", "STOP"} and not value["admission"]:
            raise serializers.ValidationError("Record the admission medicine for this decision.")
        if value["decision"] != "STOP" and not value["discharge"]:
            raise serializers.ValidationError("Record the clinician's discharge medicine instructions.")
        if value["decision"] == "STOP" and value["discharge"] or value["decision"] == "START" and value["admission"]:
            raise serializers.ValidationError("Stopped medicines have no discharge regimen; new medicines have no admission regimen.")
        return value


def review_input(data):
    medicine = Medicine(data=data.get("medicines"), many=True, allow_empty=True)
    if not isinstance(data.get("medicines"), list) or len(data["medicines"]) > 100:
        raise ValidationError("Record at most 100 medicine comparisons, or explicitly confirm none.")
    medicine.is_valid(raise_exception=True)
    return {"medicines": medicine.validated_data, "instructions": text(data, "instructions"),
        "reconciliation_note": text(data, "reconciliation_note", 2000)}


def approval_current(plan):
    return bool(plan.approved_by_id and plan.source_snapshot == sources(plan))


def task(request, plan, kind, assignee, due_at, reference, content):
    return DischargeTask.objects.create(**base(request, plan), kind=kind, assignee=assignee, due_at=due_at,
        reference=reference, encrypted_content=protected({"content": content}))


def document(plan):
    from .reporting import export_report
    review = decrypt(plan.encrypted_review)
    rows = [["Care instructions", review.get("instructions", "")], ["Medication review", review.get("reconciliation_note", "")]]
    rows += [[line["decision"], f"Admission: {line['admission']}\nDischarge: {line['discharge']}\nReason: {line['rationale']}"] for line in review.get("medicines", [])]
    rows += [["Signed discharge summary", decrypt(plan.summary.encrypted_content).get("content", "")],
        ["Recorded approval", str(plan.approved_at)], ["Important", "Follow the hospital's instructions. This check-in service is not monitored emergency care."]]
    return export_report({"title": "Discharge care plan / "+plan.reference, "columns": ["Section", "Clinician-approved content"], "rows": rows, "truncated": False}, "discharge-care", "pdf")
