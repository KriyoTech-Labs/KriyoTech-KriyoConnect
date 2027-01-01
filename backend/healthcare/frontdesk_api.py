"""Separate patient access boundary, reusing scheduling and hospital accounting."""
import hashlib
import secrets
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from accounts.workspace_access import workspace_access_denial
from admin_console.services import entitlements_for
from .administration_api import AdministrationAPI, clinical_rows, consent, decrypt
from .delivery_models import HealthcarePatient, HealthcareAppointment, HealthcareLabOrder
from .extension_api import audit
from .frontdesk_models import PatientAccount, PatientAccessToken, PatientCheckInPass, PatientMessage
from .hospital_extended_workflows import patient_group
from .hospital_workflows import protected
from .portal_api import PatientPortal, PortalAvailability
from .scope import lock_department_scope


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def enabled(patient, method="GET"):
    tenant = patient.branch.tenant
    denial = workspace_access_denial(tenant, method=method)
    if denial or not patient.active or not patient.branch.active:
        raise PermissionDenied("Patient access is unavailable. Contact registration.")
    if not tenant.settings.get("healthcare_modules", {}).get("operations", False) or not entitlements_for(tenant)["features"].get("healthcare", {}).get("enabled"):
        raise PermissionDenied("Patient access is unavailable. Contact registration.")
    # A confirmed alias must never retain independently usable credentials.
    if patient_group(patient)[0] != patient.pk:
        raise PermissionDenied("Registration changed. Contact registration to verify your current profile.")


class PublicRate(AnonRateThrottle):
    rate = "15/hour"


class PatientRate(UserRateThrottle):
    rate = "180/hour"


def token(account, kind):
    raw = secrets.token_urlsafe(32)
    PatientAccessToken.objects.create(account=account, digest=digest(raw), kind=kind,
        expires_at=timezone.now()+timedelta(hours=24 if kind == "INVITE" else 2))
    return raw


class PatientAuthentication(BaseAuthentication):
    def authenticate(self, request):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Patient "):
            raise AuthenticationFailed("Sign in to the patient front desk.")
        row = PatientAccessToken.objects.select_related("account__patient__branch__tenant", "account__user").filter(
            digest=digest(header[8:]), kind="SESSION", used_at__isnull=True, expires_at__gt=timezone.now(),
            account__active=True, account__user__is_active=True).first()
        if not row:
            raise AuthenticationFailed("Your patient session expired. Sign in again.")
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            from tenants.models import Branch
            Branch.objects.select_for_update().get(pk=row.account.patient.branch_id)
            row = PatientAccessToken.objects.select_for_update().select_related("account__patient__branch__tenant", "account__user").filter(
                pk=row.pk, used_at__isnull=True, expires_at__gt=timezone.now(), account__active=True, account__user__is_active=True).first()
            if not row:
                raise AuthenticationFailed("Patient access changed. Sign in again.")
        enabled(row.account.patient, request.method)
        request.patient_account = row.account
        request.tenant = row.account.patient.branch.tenant
        return row.account.user, row

    def authenticate_header(self, request):
        return "Patient"


class PatientAPI(APIView):
    authentication_classes = [PatientAuthentication]
    permission_classes = []
    throttle_classes = [PatientRate]

    @transaction.atomic
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        response["Referrer-Policy"] = "no-referrer"
        response["X-Content-Type-Options"] = "nosniff"
        return response


class PatientCredentials(APIView):
    authentication_classes = []
    permission_classes = []
    throttle_classes = [PublicRate]

    @transaction.atomic
    def post(self, request):
        action = serializers.ChoiceField(choices=["ACTIVATE", "LOGIN"]).run_validation(request.data.get("action"))
        password = serializers.CharField(max_length=128, trim_whitespace=False).run_validation(request.data.get("password"))
        if action == "ACTIVATE":
            invitation = get_object_or_404(PatientAccessToken.objects.select_related("account__patient__branch__tenant"),
                digest=digest(serializers.CharField(max_length=200).run_validation(request.data.get("invitation"))),
                kind="INVITE", used_at__isnull=True, expires_at__gt=timezone.now())
            from tenants.models import Branch
            Branch.objects.select_for_update().get(pk=invitation.account.patient.branch_id)
            invitation = get_object_or_404(PatientAccessToken.objects.select_for_update(), pk=invitation.pk,
                used_at__isnull=True, expires_at__gt=timezone.now())
            account = PatientAccount.objects.select_for_update().get(pk=invitation.account_id)
            if not serializers.BooleanField().run_validation(request.data.get("accept_terms")):
                raise ValidationError("Accept patient access and privacy terms before activation.")
            try:
                validate_password(password, account.user)
            except DjangoValidationError as error:
                raise ValidationError(error.messages) from error
            enabled(account.patient, "POST")
            account.password, account.active, account.verified_at = make_password(password), True, timezone.now()
            account.save(update_fields=["password", "active", "verified_at"])
            PatientAccessToken.objects.filter(account=account, used_at__isnull=True).update(used_at=timezone.now())
        else:
            email = serializers.EmailField().run_validation(request.data.get("email")).lower()
            branch = serializers.UUIDField().run_validation(request.data.get("branch"))
            account = PatientAccount.objects.select_related("patient__branch__tenant", "user").filter(
                email=email, patient__branch_id=branch, active=True, user__is_active=True).first()
            # Always run a password hasher, including unknown accounts.
            valid = check_password(password, account.password if account else make_password(None))
            if not account or not valid:
                raise AuthenticationFailed("Unable to sign in with these details.")
            from tenants.models import Branch
            Branch.objects.select_for_update().get(pk=account.patient.branch_id)
            current = PatientAccount.objects.select_for_update().filter(pk=account.pk, active=True, user__is_active=True).first()
            if not current or current.password != account.password:
                raise AuthenticationFailed("Patient access changed. Sign in again.")
            account = current
            enabled(account.patient, "POST")
        from types import SimpleNamespace
        audit(SimpleNamespace(tenant=account.patient.branch.tenant, user=account.user), account.patient,
            "frontdesk.activated" if action == "ACTIVATE" else "frontdesk.signed_in")
        return Response({"token": token(account, "SESSION"), "expires_in": 7200}, headers={"Cache-Control": "no-store"})


class PatientSession(PatientAPI):
    def delete(self, request):
        request.auth.used_at = timezone.now()
        request.auth.save(update_fields=["used_at"])
        return Response(status=204)


class FrontDeskPortal(PatientAPI):
    get = PatientPortal.get
    post = PatientPortal.post


class FrontDeskAvailability(PatientAPI):
    get = PortalAvailability.get


class StaffPatientAccess(AdministrationAPI):
    def get(self, request):
        from .views import page
        rows = clinical_rows(HealthcarePatient, request, {"ADMINISTRATOR", "RECEPTION", "PATIENT_SERVICES"}).filter(active=True)
        if search := request.query_params.get("search", "").strip()[:100]:
            rows = rows.filter(reference__icontains=search)
        response = page(request, rows.order_by("reference", "pk"), lambda row: {
            "id": row.pk, "reference": row.reference, "department": row.department})
        response["Cache-Control"] = "private, no-store"
        return response

    @transaction.atomic
    def post(self, request):
        lock_department_scope(request)
        patient = get_object_or_404(clinical_rows(HealthcarePatient, request, {"ADMINISTRATOR", "RECEPTION"}),
            pk=serializers.UUIDField().run_validation(request.data.get("patient")))
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=patient.branch_id)
        enabled(patient, "POST")
        if request.data.get("action") == "REVOKE":
            account = get_object_or_404(PatientAccount.objects.select_for_update(), patient=patient)
            account.active, account.reminders = False, False
            account.save(update_fields=["active", "reminders"])
            PatientAccessToken.objects.filter(account=account, used_at__isnull=True).update(used_at=timezone.now())
            audit(request, patient, "frontdesk.revoked")
            return Response({"status": "REVOKED"})
        reference = serializers.CharField(max_length=100).run_validation(request.data.get("verification_reference"))
        if not serializers.BooleanField().run_validation(request.data.get("identity_verified")):
            raise ValidationError("Verify identity and the patient's email before issuing an invitation.")
        email = serializers.EmailField().run_validation(request.data.get("email")).lower()
        if PatientAccount.objects.filter(patient__branch=patient.branch, email=email).exclude(patient=patient).exists():
            raise ValidationError("This email already has a registration at this branch. Use registration identity review.")
        user = get_user_model().objects.filter(email__iexact=email).first()
        if user is None:
            user = get_user_model().objects.create_user(username="patient-"+uuid4().hex, email=email, password=None)
        account, _ = PatientAccount.objects.get_or_create(patient=patient,
            defaults={"user": user, "email": email, "verified_by": request.user, "verification_reference": reference})
        account.user, account.email, account.verified_by = user, email, request.user
        account.verification_reference, account.active, account.reminders = reference, False, False
        account.save()
        PatientAccessToken.objects.filter(account=account, used_at__isnull=True).update(used_at=timezone.now())
        raw = token(account, "INVITE")
        link = settings.FRONTEND_BASE_URL.rstrip("/")+"/portal/healthcare#invite="+raw+"&branch="+str(patient.branch_id)
        try:
            sent = send_mail("Your patient front desk invitation", "Registration verified your patient access. This link expires in 24 hours:\n"+link+"\nHospital branch code: "+str(patient.branch_id),
                settings.DEFAULT_FROM_EMAIL, [email], fail_silently=False)
            if sent != 1:
                raise RuntimeError("Email not accepted")
        except Exception:
            raise ValidationError("Invitation email could not be sent. Retry with your configured email service.") from None
        audit(request, patient, "frontdesk.invitation_issued", {"verification_reference": reference})
        return Response({"status": "INVITED"}, status=201)


class CheckInPass(PatientAPI):
    @transaction.atomic
    def post(self, request):
        patient = request.patient_account.patient
        consent(patient, "ADMINISTRATION")
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=patient.branch_id)
        appointment = get_object_or_404(HealthcareAppointment.objects.select_for_update(),
            patient_id__in=patient_group(patient), pk=serializers.UUIDField().run_validation(request.data.get("appointment")), status="BOOKED")
        if not appointment.starts_at or not appointment.starts_at-timedelta(hours=2) <= timezone.now() <= appointment.ends_at+timedelta(hours=2):
            raise ValidationError("Check-in opens two hours before your appointment and closes two hours after it ends.")
        PatientCheckInPass.objects.filter(appointment=appointment, used_at__isnull=True).update(used_at=timezone.now())
        raw = secrets.token_urlsafe(32)
        expires = min(timezone.now()+timedelta(minutes=15), appointment.ends_at+timedelta(hours=2))
        PatientCheckInPass.objects.create(appointment=appointment, digest=digest(raw), expires_at=expires, version=appointment.version)
        audit(request, appointment, "frontdesk.checkin_pass_issued")
        return Response({"pass": raw, "expires_at": expires})


class StaffCheckIn(AdministrationAPI):
    @transaction.atomic
    def post(self, request):
        lock_department_scope(request)
        raw = serializers.CharField(max_length=200).run_validation(request.data.get("pass"))
        candidate = get_object_or_404(PatientCheckInPass.objects.select_related("appointment"), digest=digest(raw))
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=candidate.appointment.branch_id)
        row = get_object_or_404(PatientCheckInPass.objects.select_for_update(), pk=candidate.pk, used_at__isnull=True, expires_at__gt=timezone.now())
        appointment = get_object_or_404(clinical_rows(HealthcareAppointment, request, {"RECEPTION", "ADMINISTRATOR"}).select_for_update(), pk=row.appointment_id)
        consent(appointment.patient, "ADMINISTRATION")
        if appointment.status != "BOOKED" or appointment.version != row.version or not appointment.starts_at-timedelta(hours=2) <= timezone.now() <= appointment.ends_at+timedelta(hours=2):
            raise ValidationError("This pass is stale. Refresh the appointment.")
        appointment.status, appointment.arrived_at, appointment.version = "ARRIVED", timezone.now(), appointment.version+1
        appointment.save(update_fields=["status", "arrived_at", "version"])
        from .flow_services import issue_for_arrival
        ticket = issue_for_arrival(request, appointment)
        row.used_at = timezone.now()
        row.save(update_fields=["used_at"])
        audit(request, appointment, "frontdesk.qr_arrived")
        return Response({"status": "ARRIVED", "reference": appointment.reference, "queue_token": ticket.token if ticket else None})


class PatientCommunications(PatientAPI):
    def get(self, request):
        account = request.patient_account
        consent(account.patient, "COMMUNICATION")
        audit(request, account.patient, "frontdesk.patient_messages_read")
        return Response({"reminders": account.reminders, "messages": [{"id": row.pk, "from_staff": row.from_staff,
            "content": decrypt(row.encrypted_content).get("content", ""), "created_at": row.created_at}
            for row in PatientMessage.objects.filter(account=account).order_by("-created_at")[:100]]})

    @transaction.atomic
    def post(self, request):
        account = PatientAccount.objects.select_for_update().get(pk=request.patient_account.pk)
        if "reminders" in request.data:
            enabled_reminders = serializers.BooleanField().run_validation(request.data["reminders"])
            if enabled_reminders:
                consent(account.patient, "COMMUNICATION")
            account.reminders = enabled_reminders
            account.save(update_fields=["reminders"])
            audit(request, account.patient, "frontdesk.reminder_preference", {"enabled": account.reminders})
            return Response({"reminders": account.reminders})
        consent(account.patient, "COMMUNICATION")
        content = serializers.CharField(max_length=4000).run_validation(request.data.get("content"))
        row = PatientMessage.objects.create(account=account, author=request.user, encrypted_content=protected({"content": content}))
        audit(request, account.patient, "frontdesk.message_sent", {"message": str(row.pk)})
        return Response({"id": row.pk}, status=201)


class StaffMessages(AdministrationAPI):
    def account(self, request):
        patient_id = request.query_params.get("patient") if request.method == "GET" else request.data.get("patient")
        patient = get_object_or_404(clinical_rows(HealthcarePatient, request, {"PATIENT_SERVICES", "ADMINISTRATOR", "RECEPTION"}),
            pk=serializers.UUIDField().run_validation(patient_id))
        consent(patient, "COMMUNICATION")
        return get_object_or_404(PatientAccount, patient=patient, active=True)

    def get(self, request):
        account = self.account(request)
        audit(request, account.patient, "frontdesk.staff_messages_read")
        return Response({"messages": [{"id": row.pk, "from_staff": row.from_staff, "content": decrypt(row.encrypted_content).get("content", ""),
            "created_at": row.created_at} for row in PatientMessage.objects.filter(account=account).order_by("-created_at")[:100]]},
            headers={"Cache-Control": "private, no-store"})

    @transaction.atomic
    def post(self, request):
        lock_department_scope(request)
        account = self.account(request)
        row = PatientMessage.objects.create(account=account, author=request.user, from_staff=True,
            encrypted_content=protected({"content": serializers.CharField(max_length=4000).run_validation(request.data.get("content"))}))
        audit(request, account.patient, "frontdesk.staff_message_sent", {"message": str(row.pk)})
        return Response({"id": row.pk}, status=201)


class PatientDownload(PatientAPI):
    def get(self, request, kind, pk):
        from .hospital_extended_models import HospitalPatientInvoice, HospitalPatientMoney
        from .hospital_models import HospitalChartEntry, HospitalRadiologyOrder
        from .reporting import export_report
        ids = patient_group(request.patient_account.patient)
        models = {"invoice": (HospitalPatientInvoice, "ADMINISTRATION", {"status__in": ["POSTED", "CREDITED"], "journal__status": "POSTED"}),
            "receipt": (HospitalPatientMoney, "ADMINISTRATION", {"status": "POSTED", "journal__status": "POSTED"}),
            "laboratory": (HealthcareLabOrder, "LABORATORY", {"status": "VERIFIED"}),
            "radiology": (HospitalRadiologyOrder, "RADIOLOGY", {"status": "VERIFIED"}),
            "discharge": (HospitalChartEntry, "CLINICAL", {"status": "SIGNED", "kind": "DISCHARGE"})}
        if kind not in models:
            raise ValidationError("Choose an available patient document.")
        model, purpose, filters = models[kind]
        row = get_object_or_404(model.objects.filter(patient_id__in=ids, **filters), pk=pk)
        consent(row.patient, purpose)
        if kind == "radiology":
            consent(row.patient, "CLINICAL")
        if kind in {"invoice", "receipt"}:
            from .hospital_api import render_financial_document
            return render_financial_document(request, "patient-invoices" if kind == "invoice" else "patient-money", row)
        value = row.encrypted_result if kind == "laboratory" else row.encrypted_report if kind == "radiology" else row.encrypted_content
        content = decrypt(value)
        audit(request, row, "frontdesk.document_downloaded")
        response = export_report({"title": "Verified patient "+kind, "columns": ["Record", "Recorded result"],
            "rows": [[str(getattr(row, "reference", row.pk)), str(content.get("result", content.get("content", "")))]], "truncated": False}, "patient-report", "pdf")
        response["Content-Security-Policy"] = "sandbox"
        return response
