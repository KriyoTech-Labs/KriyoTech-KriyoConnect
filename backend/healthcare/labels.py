from io import BytesIO

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from contracts.document_api import private_headers
from .administration_api import AdministrationAPI, clinical_rows, consent
from .asset_views import AssetAPI, assets_for
from .delivery_models import HealthcareLabOrder
from .extension_api import audit


def label_pdf(reference, title):
    stream = BytesIO()
    output = canvas.Canvas(stream, pagesize=A4)
    output.setTitle(title)
    output.drawString(40, 800, title)
    output.drawString(40, 780, reference)
    qr = QrCodeWidget(reference)
    drawing = Drawing(140, 140)
    drawing.add(qr)
    renderPDF.draw(drawing, output, 40, 610)
    output.save()
    return private_headers(HttpResponse(stream.getvalue(), content_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="healthcare-label.pdf"'}))


class AssetLabel(AssetAPI):
    def get(self, request, pk):
        asset = get_object_or_404(assets_for(request), pk=pk)
        return label_pdf(str(asset.pk), f"Asset {asset.asset_tag}")


class LabDocument(AdministrationAPI):
    def get(self, request, pk):
        from .administration_api import decrypt
        row = get_object_or_404(clinical_rows(HealthcareLabOrder, request, {"LAB", "PRACTITIONER"}), pk=pk)
        if request.query_params.get("label") == "1":
            audit(request, row, "lab.label_exported")
            return label_pdf(row.sample_reference or str(row.pk), "Laboratory sample")
        from rest_framework.exceptions import ValidationError
        if row.status != "VERIFIED":
            raise ValidationError("Only independently verified laboratory results can be delivered.")
        consent(row.patient, "LABORATORY")
        from .reporting import export_report
        result = export_report({"title": "Verified laboratory result", "columns": ["Order", "Patient reference", "Test", "Result", "Unit"],
            "rows": [[str(row.pk), row.patient.reference, row.test.name, decrypt(row.encrypted_result).get("result", ""), row.test.unit]], "truncated": False}, "laboratory-result", "pdf")
        audit(request, row, "lab.report_delivered")
        return private_headers(result)


class PrivacyExport(AdministrationAPI):
    def get(self, request, pk):
        import json
        from .delivery_models import PatientPrivacyRequest
        from .administration_api import decrypt
        from rest_framework.exceptions import ValidationError
        row = get_object_or_404(clinical_rows(PatientPrivacyRequest, request, {"COMPLIANCE"}), pk=pk, kind="EXPORT", status="COMPLETED")
        from .delivery_models import HealthcarePatient
        get_object_or_404(clinical_rows(HealthcarePatient, request, {"COMPLIANCE"}), pk=row.patient_id)
        if not row.reviewed_by_id:
            raise ValidationError("Independent compliance review is required.")
        audit(request, row, "privacy.contact_exported")
        payload = {"patient_reference": row.patient.reference, "contact_information": decrypt(row.patient.encrypted_details),
            "scope": "Administrative contact information only; clinical and financial records require separate review.",
            "request_reference": row.reference}
        return private_headers(HttpResponse(json.dumps(payload), content_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="patient-contact-export.json"'}))
