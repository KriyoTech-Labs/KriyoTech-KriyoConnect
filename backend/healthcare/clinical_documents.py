from django.core.files.base import ContentFile
from django.db import transaction, IntegrityError
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response
from contracts.document_api import checked_upload, private_headers
from .administration_api import AdministrationAPI, clinical_rows, clinical_write, consent
from .delivery_models import HealthcarePatient, HealthcareEncounter
from .hospital_extended_models import HospitalClinicalDocument
from .extension_api import audit
from .scope import lock_department_scope
from .views import page

ROLES = {"PRACTITIONER", "NURSE"}


def documents(request):
    from .hospital_extended_workflows import with_current_consent
    rows = clinical_rows(HospitalClinicalDocument, request, ROLES).filter(patient__in=clinical_rows(HealthcarePatient, request, ROLES))
    return with_current_consent(rows, "CLINICAL")


def metadata(row):
    return {"id": row.pk, "version": row.version, "patient": row.patient_id, "encounter": row.encounter_id,
        "department": row.department, "reference": row.reference, "filename": row.filename,
        "size_bytes": row.size_bytes, "checksum": row.checksum_sha256, "actions": []}


class ClinicalDocuments(AdministrationAPI):
    parser_classes = [MultiPartParser, FormParser]
    def get(self, request, pk=None):
        if request.query_params.get("schema") == "1":
            patients = clinical_rows(HealthcarePatient, request, ROLES)
            encounters = clinical_rows(HealthcareEncounter, request, ROLES)
            fields = [{"name": name, "label": name.title(), "type": "reference", "required": True,
                "choices": [{"id": str(row.pk), "label": row.reference} for row in rows.order_by("created_at")[:100]]}
                for name, rows in [("patient", patients), ("encounter", encounters)]]
            fields += [{"name": "reference", "type": "text", "required": True}, {"name": "file", "type": "file", "required": True}]
            return private_headers(Response({"fields": fields, "actions": {}, "can_create": patients.exists()}))
        rows = documents(request).order_by("-created_at")
        if request.query_params.get("patient"):
            from .hospital_extended_workflows import patient_group
            patient = get_object_or_404(clinical_rows(HealthcarePatient, request, ROLES), pk=serializers.UUIDField().run_validation(request.query_params.get("patient")))
            rows = rows.filter(patient_id__in=patient_group(patient))
        if pk:
            row = get_object_or_404(rows, pk=pk)
            audit(request, row, "clinical.document_metadata_read")
            return private_headers(Response(metadata(row)))
        return private_headers(page(request, rows, metadata))

    def post(self, request):
        content, filename, media, digest = checked_upload(request.FILES.get("file"))
        stored = None
        try:
            with transaction.atomic():
                lock_department_scope(request)
                branch = self.branch(request)
                from tenants.models import Branch
                Branch.objects.select_for_update().get(pk=branch.pk)
                patient = get_object_or_404(clinical_rows(HealthcarePatient, request, ROLES),
                    pk=serializers.UUIDField().run_validation(request.data.get("patient")), branch=branch)
                encounter = get_object_or_404(clinical_rows(HealthcareEncounter, request, ROLES),
                    pk=serializers.UUIDField().run_validation(request.data.get("encounter")), patient=patient, branch=branch, department=patient.department)
                clinical_write(request, branch, patient.department, ROLES)
                consent(patient, "CLINICAL")
                stored = HospitalClinicalDocument(branch=branch, department=patient.department, created_by=request.user,
                    patient=patient, encounter=encounter, reference=serializers.CharField(max_length=100).run_validation(request.data.get("reference")),
                    filename=filename, media_type=media, checksum_sha256=digest, size_bytes=len(content))
                stored.file.save(filename, ContentFile(content), save=False)
                stored.save()
                audit(request, stored, "clinical.document_uploaded", {"checksum": digest})
        except Exception as error:
            if stored and stored.file.name:
                stored.file.delete(save=False)
            if isinstance(error, IntegrityError):
                raise ValidationError("This file is already linked to the patient.") from error
            raise
        return private_headers(Response(metadata(stored), status=201))


class ClinicalDocumentDownload(AdministrationAPI):
    def get(self, request, pk):
        row = get_object_or_404(documents(request), pk=pk)
        consent(row.patient, "CLINICAL")
        try:
            source = row.file.open("rb")
        except OSError:
            raise NotFound("The private clinical document is unavailable.") from None
        audit(request, row, "clinical.document_downloaded")
        response = private_headers(FileResponse(source, as_attachment=True, filename=row.filename, content_type="application/octet-stream"))
        response["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return response
