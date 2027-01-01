"""Patient self-service is bound to an administrator-verified user/patient link."""
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from .administration_api import AdministrationAPI, consent, decrypt, validate_booking
from .delivery_models import (HealthcarePatient, PatientConsent, HealthcareAppointment,
                             HealthcarePractitioner, PractitionerAvailability, HealthcareLabOrder, PatientBillingEvidence)
from .extension_api import audit
from .scope import scope_to_selected_branch
from .views import page, money


def own_patients(request):
    if getattr(request, "patient_account", None):
        return HealthcarePatient.objects.filter(pk=request.patient_account.patient_id, active=True, branch__active=True)
    return scope_to_selected_branch(HealthcarePatient.objects.filter(branch__tenant=request.tenant, branch__active=True,
        portal_user=request.user, active=True), request)


class PatientPortal(AdministrationAPI):
    def get(self, request):
        patients = list(own_patients(request).order_by("reference")[:100])
        from .hospital_extended_workflows import patient_group
        identity_map = {identity: patient.pk for patient in patients for identity in patient_group(patient)}
        identity_ids = list(identity_map)
        appointments = HealthcareAppointment.objects.filter(patient_id__in=identity_ids).order_by("-starts_at")[:100]
        result = []
        for patient in patients:
            audit(request, patient, "portal.profile_read")
            purposes = []
            for purpose, _ in PatientConsent._meta.get_field("purpose").choices:
                latest = PatientConsent.objects.filter(patient_id__in=patient_group(patient), purpose=purpose).order_by("-created_at", "-pk").first()
                purposes.append({"purpose": purpose, "granted": bool(latest and latest.granted and latest.expires_on >= timezone.localdate()),
                                 "expires_on": latest.expires_on if latest else None})
            result.append({"id": patient.pk, "reference": patient.reference, "department": patient.department, "consents": purposes})
        reports = []
        for row in HealthcareLabOrder.objects.filter(patient_id__in=identity_ids, status="VERIFIED").select_related("patient", "test").order_by("-created_at")[:100]:
            try:
                consent(row.patient, "LABORATORY")
                reports.append({"reference": row.pk, "patient": identity_map.get(row.patient_id, row.patient_id), "test": row.test.name, "unit": row.test.unit, "result": decrypt(row.encrypted_result).get("result", "")})
            except ValidationError:
                pass
        from .hospital_models import HospitalChartEntry, HospitalRadiologyOrder
        hospital_reports = []
        for model, status, kind in [(HospitalChartEntry, "SIGNED", "DISCHARGE"), (HospitalRadiologyOrder, "VERIFIED", "RADIOLOGY")]:
            rows = model.objects.filter(patient_id__in=identity_ids, status=status).select_related("patient")
            if kind == "DISCHARGE":
                rows = rows.filter(kind="DISCHARGE")
            for row in rows.order_by("-created_at")[:100]:
                try:
                    consent(row.patient, "CLINICAL")
                    if kind == "RADIOLOGY":
                        consent(row.patient, "RADIOLOGY")
                    content = decrypt(row.encrypted_report if kind == "RADIOLOGY" else row.encrypted_content).get("content", "")
                    hospital_reports.append({"id": row.pk, "patient": identity_map.get(row.patient_id, row.patient_id), "kind": kind,
                        "reference": row.reference, "content": content, "recorded_at": row.created_at})
                    audit(request, row, "portal.hospital_report_read")
                except ValidationError:
                    pass
        from .hospital_extended_models import HospitalPatientInvoice, HospitalPatientMoney
        from .hospital_finance import paid
        from .cashless_services import insurer_reserved
        invoices, transactions = [], []
        for row in HospitalPatientInvoice.objects.filter(patient_id__in=identity_ids, status__in=["POSTED", "CREDITED"], journal__status="POSTED").select_related("patient").order_by("-created_at")[:100]:
            try:
                consent(row.patient, "ADMINISTRATION")
                invoices.append({"id": row.pk, "patient": identity_map.get(row.patient_id, row.patient_id), "reference": row.reference, "status": row.status,
                    "currency": row.currency, "total": str(row.total), "outstanding": f"{max(0, row.total-paid(row)-insurer_reserved(row)):.2f}" if row.status == "POSTED" else "0.00",
                    "insurer_outstanding": str(insurer_reserved(row)) if row.status == "POSTED" else "0.00"})
            except ValidationError:
                pass
        for row in HospitalPatientMoney.objects.filter(patient_id__in=identity_ids, status="POSTED", journal__status="POSTED").select_related("patient").order_by("-created_at")[:100]:
            try:
                consent(row.patient, "ADMINISTRATION")
                transactions.append({"id": row.pk, "patient": identity_map.get(row.patient_id, row.patient_id), "reference": row.reference, "kind": row.kind,
                    "amount": str(row.amount), "currency": row.currency, "recorded_on": row.recorded_on})
            except ValidationError:
                pass
        administrative_ids = set(identity_ids)
        if getattr(request, "patient_account", None):
            try:
                consent(request.patient_account.patient, "ADMINISTRATION")
            except ValidationError:
                administrative_ids = set()
        return Response({"patients": result, "patient_invoices": invoices, "patient_transactions": transactions, "appointments": [{"id": row.pk, "patient": identity_map.get(row.patient_id, row.patient_id), "reference": row.reference,
            "starts_at": row.starts_at, "ends_at": row.ends_at, "status": row.status, "version": row.version, "follow_up_on": row.follow_up_on} for row in appointments if row.patient_id in administrative_ids],
            "verified_reports": reports, "hospital_reports": hospital_reports, "billing": [{"id": row.pk, "patient": identity_map.get(row.patient_id, row.patient_id), "invoice_reference": row.service_event.invoice_reference,
                "billed": money(row.service_event.billed), "collected": money(row.service_event.collected),
                "outstanding": money(max(0, row.service_event.billed-row.service_event.collected))} for row in
                PatientBillingEvidence.objects.filter(
                    patient_id__in=administrative_ids).select_related("service_event").order_by("-created_at")[:100]],
            "notice": "Only verified patient profiles are available. This portal does not provide medical advice or emergency care."},
            headers={"Cache-Control": "private, no-store"})

    @transaction.atomic
    def post(self, request):
        from .scope import lock_department_scope
        if not getattr(request, "patient_account", None):
            lock_department_scope(request)
        patient = get_object_or_404(own_patients(request),
            pk=serializers.UUIDField().run_validation(request.data.get("patient")))
        action = serializers.ChoiceField(choices=["CONSENT", "BOOK", "WAITLIST", "CANCEL"]).run_validation(request.data.get("action"))
        if action in {"BOOK", "WAITLIST"}:
            from .hospital_extended_workflows import assert_registration_identity
            assert_registration_identity(patient)
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=patient.branch_id)
        patient = get_object_or_404(own_patients(request).select_for_update(of=("self",)), pk=patient.pk)
        if action == "CONSENT":
            purpose = serializers.ChoiceField(choices=PatientConsent._meta.get_field("purpose").choices).run_validation(request.data.get("purpose"))
            granted = serializers.BooleanField().run_validation(request.data.get("granted"))
            expires = serializers.DateField().run_validation(request.data.get("expires_on"))
            reference = serializers.CharField(max_length=100).run_validation(request.data.get("reference"))
            if expires < timezone.localdate():
                raise ValidationError("A current expiry date is required for a consent decision.")
            row = PatientConsent.objects.create(branch=patient.branch, department=patient.department, created_by=request.user,
                patient=patient, purpose=purpose, granted=granted, expires_on=expires, reference=reference)
            audit(request, row, "portal.consent_recorded")
            return Response({"id": row.pk}, status=201)
        consent(patient, "ADMINISTRATION")
        if action == "CANCEL":
            row = get_object_or_404(HealthcareAppointment.objects.select_for_update(), patient=patient,
                pk=serializers.UUIDField().run_validation(request.data.get("appointment")))
            version = serializers.IntegerField(min_value=1).run_validation(request.data.get("version"))
            if row.status not in {"BOOKED", "WAITLIST"} or row.version != version:
                raise ValidationError("Refresh an appointment that is still eligible for cancellation.")
            row.status, row.version = "CANCELLED", row.version+1
            row.save(update_fields=["status", "version"])
            audit(request, row, "portal.appointment_cancelled")
            return Response({"version": row.version})
        practitioner = get_object_or_404(HealthcarePractitioner, branch=patient.branch, department=patient.department,
            pk=serializers.UUIDField().run_validation(request.data.get("practitioner")), active=True, verified_by__isnull=False, license_expires__gte=timezone.localdate())
        data = {"patient": patient, "practitioner": practitioner, "starts_at": None, "ends_at": None}
        if action == "BOOK":
            data["starts_at"] = serializers.DateTimeField().run_validation(request.data.get("starts_at"))
            data["ends_at"] = serializers.DateTimeField().run_validation(request.data.get("ends_at"))
            validate_booking(request, data, patient.branch, patient.department)
        elif HealthcareAppointment.objects.filter(patient=patient, practitioner=practitioner, status="WAITLIST").exists():
            raise ValidationError("You are already on this practitioner's waiting list.")
        from uuid import uuid4
        row = HealthcareAppointment.objects.create(branch=patient.branch, department=patient.department, created_by=request.user,
            reference=f"APPT-{uuid4().hex[:12]}", status="BOOKED" if action == "BOOK" else "WAITLIST", **data)
        audit(request, row, "portal.appointment_created")
        return Response({"id": row.pk, "reference": row.reference}, status=201)


class PortalAvailability(AdministrationAPI):
    def get(self, request):
        patient = get_object_or_404(own_patients(request), pk=serializers.UUIDField().run_validation(request.query_params.get("patient")))
        consent(patient, "ADMINISTRATION")
        rows = PractitionerAvailability.objects.filter(branch=patient.branch, department=patient.department, ends_at__gt=timezone.now(),
            practitioner__active=True, practitioner__verified_by__isnull=False, practitioner__license_expires__gte=timezone.localdate()).select_related("practitioner__employee").order_by("starts_at")
        return page(request, rows, lambda row: {"practitioner": row.practitioner_id,
            "name": row.practitioner.employee.get_full_name(), "specialty": row.practitioner.specialty,
            "starts_at": row.starts_at, "ends_at": row.ends_at})
