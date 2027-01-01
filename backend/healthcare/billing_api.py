"""Link patient administration to already-posted financial evidence, never auto-charge."""
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .administration_api import AdministrationAPI, clinical_rows, clinical_write, consent, DESK
from .delivery_models import HealthcarePatient, PatientBillingEvidence
from .extension_api import audit
from .models import ServiceEvent
from .revenue import EventRow, import_events
from .scope import lock_department_scope
from .views import FINANCE, inputs, money, page


class BillingInput(EventRow):
    patient = serializers.UUIDField()
    reference = serializers.CharField(max_length=100)
    class Meta(EventRow.Meta):
        fields = (*EventRow.Meta.fields, "patient", "reference")


def billing_row(row):
    event = row.service_event
    return {"id": row.pk, "patient": row.patient_id, "department": row.department, "reference": row.reference,
        "source_reference": event.source_id, "service_date": event.service_date, "kind": event.kind,
        "invoice_reference": event.invoice_reference, "expected": money(event.expected), "billed": money(event.billed),
        "collected": money(event.collected), "receivable": money(max(0, event.billed-event.collected)), "actions": []}


class PatientBilling(AdministrationAPI):
    def get(self, request, pk=None):
        self.require(FINANCE | {"AUDITOR"})
        if request.query_params.get("schema") == "1":
            def field(name, label, kind="text", required=True):
                return {"name": name, "label": label, "type": kind, "required": required, "choices": []}
            patients = clinical_rows(HealthcarePatient, request, DESK)
            choices = [{"id": str(row.pk), "label": row.reference} for row in patients.order_by("reference")[:100]]
            patient_field = field("patient", "Patient", "reference")
            patient_field["choices"] = choices
            return Response({"fields": [patient_field, field("source_id", "Posted billing source reference"), field("service_date", "Service date", "date"),
                {"name": "kind", "label": "Service category", "type": "select", "choices": [{"id": value, "label": label} for value, label in ServiceEvent.Kind.choices]},
                field("invoice_reference", "Existing posted invoice reference"), field("expected", "Agreed amount", "number"),
                field("billed", "Already billed amount", "number"), field("collected", "Already collected amount", "number"),
                field("discount", "Recorded discount", "number"), {"name": "discount_authorized", "type": "select", "label": "Source discount authorized",
                    "choices": [{"id": "false", "label": "No"}, {"id": "true", "label": "Yes"}]}, field("reference", "Financial evidence reference")],
                "can_create": self.role in FINANCE and bool(choices), "actions": {}})
        rows = clinical_rows(PatientBillingEvidence, request, DESK).select_related("service_event").order_by("-created_at")
        if pk:
            row = get_object_or_404(rows, pk=pk)
            audit(request, row, "patient_financial_evidence.read")
            return Response(billing_row(row), headers={"Cache-Control": "private, no-store"})
        response = page(request, rows, billing_row)
        response["Cache-Control"] = "private, no-store"
        return response

    @transaction.atomic
    def post(self, request):
        self.require(FINANCE)
        lock_department_scope(request)
        patient = get_object_or_404(clinical_rows(HealthcarePatient, request, DESK),
            pk=serializers.UUIDField().run_validation(request.data.get("patient")))
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=patient.branch_id)
        patient = get_object_or_404(clinical_rows(HealthcarePatient, request, DESK).select_for_update(of=("self",)), pk=patient.pk)
        clinical_write(request, patient.branch, patient.department, DESK)
        consent(patient, "ADMINISTRATION")
        data = inputs(BillingInput, {**request.data, "source": "healthcare-admin-evidence", "department": patient.department})
        data.pop("patient")
        reference = data.pop("reference")
        import_events(patient.branch, request.user, [data])
        event = ServiceEvent.objects.get(branch=patient.branch, source=data["source"], source_id=data["source_id"])
        existing = PatientBillingEvidence.objects.filter(service_event=event).first()
        if existing:
            if existing.patient_id != patient.pk or existing.reference != reference:
                raise ValidationError("This billing source is already linked to another patient or evidence reference.")
            return Response(billing_row(existing))
        row = PatientBillingEvidence.objects.create(branch=patient.branch, department=patient.department,
            created_by=request.user, patient=patient, service_event=event, reference=reference)
        audit(request, row, "patient_financial_evidence.recorded")
        return Response(billing_row(row), status=201)
