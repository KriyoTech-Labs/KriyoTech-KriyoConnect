"""Scoped hospital overview, chronological records and signed document delivery."""
from io import BytesIO
from xml.sax.saxutils import escape

from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from contracts.document_api import private_headers
from .administration_api import AdministrationAPI, clinical_rows, consent, decrypt
from .delivery_models import HealthcarePatient
from .extension_api import audit
from . import hospital_workflows as workflows


class HospitalOverview(AdministrationAPI):
    def get(self, request):
        patient_id = request.query_params.get("patient")
        if patient_id:
            patient = get_object_or_404(clinical_rows(HealthcarePatient, request, workflows.SPECS_FOR_READ),
                pk=serializers.UUIDField().run_validation(patient_id))
            audit(request, patient, "hospital.timeline_read")
        metrics, timeline = [], []
        for resource, (model, _, readers, _) in workflows.SPECS.items():
            rows = workflows.restrict_rows(clinical_rows(model, request, readers), request, resource)
            patient_scoped = any(field.name == "patient" for field in model._meta.fields)
            if patient_id:
                if not patient_scoped:
                    continue
                rows = rows.filter(patient_id__in=workflows.extended.patient_group(patient))
            if any(field.name == "status" for field in model._meta.fields):
                metrics.extend({"resource": resource, "status": row["status"], "count": row["count"]}
                    for row in rows.values("status").annotate(count=Count("pk")).order_by("status"))
            if patient_id:
                for row in rows.order_by("-created_at")[:20]:
                    timeline.append({"id": row.pk, "resource": resource, "reference": row.reference,
                        "status": row.status, "recorded_at": getattr(row, "recorded_at", row.created_at)})
        timeline.sort(key=lambda row: row["recorded_at"], reverse=True)
        return Response({"metrics": metrics, "timeline": timeline[:100], "timeline_limit": 100,
            "notice": "Current authorized records only. Counts exclude withdrawn consent. Timeline is bounded to 20 entries per workflow."},
            headers={"Cache-Control": "private, no-store"})


class HospitalDocument(AdministrationAPI):
    def get(self, request, resource, pk):
        if resource in {"patient-invoices", "patient-money"}:
            return financial_document(request, resource, pk)
        if resource not in {"chart-entries", "radiology-orders"}:
            raise ValidationError("Only signed chart entries and verified radiology reports are available as documents.")
        model, _, readers, _ = workflows.SPECS[resource]
        rows = workflows.restrict_rows(clinical_rows(model, request, readers), request, resource)
        row = get_object_or_404(rows, pk=pk)
        workflows.require_patient(request, row)
        if resource == "chart-entries":
            if row.status != "SIGNED":
                raise ValidationError("Sign the clinical entry before exporting it.")
            title = "Signed " + row.kind.lower().replace("_", " ")
            content = decrypt(row.encrypted_content).get("content", "")
            signer, signed_at = row.signed_by_id, row.signed_at
        else:
            workflows.require_patient(request, row, "RADIOLOGY")
            if row.status != "VERIFIED":
                raise ValidationError("Independent verification is required before report delivery.")
            title, content = "Verified radiology report", decrypt(row.encrypted_report).get("content", "")
            signer, signed_at = row.verified_by_id, row.verified_at
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        stream, styles = BytesIO(), getSampleStyleSheet()
        document = SimpleDocTemplate(stream, title=title)
        story = [Paragraph(escape(title), styles["Title"])]
        for line in [f"Patient reference: {row.patient.reference}", f"Encounter: {row.encounter.reference}",
            f"Record: {row.pk}", f"Evidence: {row.reference}", f"Signer account: {signer}", f"Recorded signature: {signed_at}"]:
            story.append(Paragraph(escape(line), styles["Normal"]))
        if resource == "chart-entries" and row.parent_id:
            story.append(Paragraph(escape(f"Addendum to: {row.parent_id}"), styles["Normal"]))
        story.extend([Spacer(1, 16), Paragraph(escape(content).replace("\n", "<br/>"), styles["Normal"]), Spacer(1, 16),
            Paragraph("Recorded staff attestation. This export is not a cryptographic digital signature.", styles["Normal"])])
        document.build(story)
        audit(request, row, "hospital.document_exported")
        return private_headers(HttpResponse(stream.getvalue(), content_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="hospital-record.pdf"'}))


def financial_document(request, resource, pk):
    from .hospital_finance import access
    access(request)
    model, _, readers, _ = workflows.SPECS[resource]
    row = get_object_or_404(workflows.restrict_rows(clinical_rows(model, request, readers), request, resource), pk=pk)
    if row.status not in {"POSTED", "CREDITED"} or row.journal.status != "POSTED":
        raise ValidationError("Only posted accounting evidence can be delivered.")
    return render_financial_document(request, resource, row)


def render_financial_document(request, resource, row):
    """Render after callers apply their own staff or patient ownership boundary."""
    from .hospital_finance import paid
    from .cashless_services import insurer_reserved
    from .reporting import export_report
    if resource == "patient-invoices":
        columns = ["Service/package", "Description", "Quantity", "Rate", "Discount", "Net", "Tax"]
        rows = [[line["code"], line["description"], line["quantity"], line["unit_price"], line["discount"], line["net"], line["tax_amount"]] for line in row.lines]
        title = f"Patient invoice {row.reference} / {row.status} / {row.patient.reference} / Currency {row.currency} / Total {row.total} / Outstanding {row.total-paid(row) if row.status == 'POSTED' else 0}"
        if row.status == "POSTED" and insurer_reserved(row):
            title += f" / Patient payable {max(0, row.total-paid(row)-insurer_reserved(row))} / Insurer pending {insurer_reserved(row)}"
    else:
        columns = ["Reference", "Patient", "Kind", "Tender", "Date", "Currency", "Amount", "ERP journal"]
        rows = [[row.reference, row.patient.reference, row.kind, row.tender, str(row.recorded_on), row.currency, str(row.amount), row.journal.entry_number]]
        title = "Recorded patient transaction — no bank transfer executed"
    audit(request, row, "hospital.accounting_document_exported")
    return private_headers(export_report({"title": title, "columns": columns, "rows": rows, "truncated": False}, "patient-accounting", "pdf"))


class HospitalEmergencyQueue(AdministrationAPI):
    def get(self, request):
        from django.db.models import OuterRef, Subquery, Case, When, Value, IntegerField
        from .delivery_models import HealthcareEncounter
        from .hospital_models import HospitalChartEntry
        from .views import page
        triage = HospitalChartEntry.objects.filter(encounter_id=OuterRef("pk"), kind="TRIAGE", status="SIGNED").order_by("-recorded_at", "-created_at")
        rows = clinical_rows(HealthcareEncounter, request, {"PRACTITIONER", "NURSE"}).filter(discharged_at__isnull=True, patient__active=True).annotate(
            staff_priority=Subquery(triage.values("triage_priority")[:1]), triaged_at=Subquery(triage.values("recorded_at")[:1]))
        rows = workflows.extended.with_current_consent(rows, "CLINICAL").filter(staff_priority__isnull=False).annotate(
            display_order=Case(When(staff_priority="IMMEDIATE", then=Value(0)), When(staff_priority="URGENT", then=Value(1)),
                default=Value(2), output_field=IntegerField())).order_by("display_order", "triaged_at", "pk")
        response = page(request, rows, lambda row: {"id": row.pk, "encounter": row.reference, "patient": row.patient_id,
            "department": row.department, "staff_assigned_priority": row.staff_priority, "triaged_at": row.triaged_at})
        response["Cache-Control"] = "private, no-store"
        return response
