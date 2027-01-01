"""Optional administration workflows with explicit clinical grants and consent."""
import json
from decimal import Decimal
from types import SimpleNamespace

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from accounts.models import Membership
from erp.security import ERPError, cipher, encrypt
from . import delivery_models as m
from .extension_api import audit, scoped
from .integration_api import require_module
from .scope import lock_department_scope, require_departments
from .views import HealthcareAPI, inputs, page

ADMIN = {"ADMINISTRATOR"}
DESK = ADMIN | {"RECEPTION", "NURSE", "PRACTITIONER"}
ALL = DESK | {"LAB", "PHARMACY", "COMPLIANCE", "RADIOLOGY", "PATIENT_SERVICES", "BILLING", "BLOOD_BANK", "CSSD", "AMBULANCE", "MORTUARY"}
SPECS = {
    "patients": (m.HealthcarePatient, ["reference", "active"], DESK | {"COMPLIANCE"}, DESK),
    "consents": (m.PatientConsent, ["patient", "purpose", "reference", "granted", "expires_on"], ALL, DESK),
    "practitioners": (m.HealthcarePractitioner, ["employee", "specialty", "license_reference", "license_expires", "active"], ALL, ADMIN),
    "availability": (m.PractitionerAvailability, ["practitioner", "starts_at", "ends_at"], DESK, ADMIN | {"PRACTITIONER"}),
    "appointments": (m.HealthcareAppointment, ["patient", "practitioner", "starts_at", "ends_at", "status", "reference"], DESK, DESK),
    "beds": (m.HealthcareBed, ["ward", "room", "code", "active"], DESK, ADMIN),
    "encounters": (m.HealthcareEncounter, ["patient", "kind", "bed", "admitted_at", "reference"], DESK, DESK),
    "lab-tests": (m.HealthcareLabTest, ["code", "name", "unit", "active"], ADMIN | {"LAB", "PRACTITIONER"}, ADMIN | {"LAB"}),
    "lab-orders": (m.HealthcareLabOrder, ["patient", "test", "practitioner"], ADMIN | {"LAB", "PRACTITIONER"}, {"PRACTITIONER"}),
    "prescriptions": (m.HealthcarePrescription, ["patient", "practitioner", "item", "quantity", "reference", "expires_on"], {"PHARMACY", "PRACTITIONER"}, {"PRACTITIONER"}),
    "duties": (m.HealthcareDuty, ["employee", "starts_at", "ends_at", "on_call"], ADMIN | {"PRACTITIONER", "NURSE"}, ADMIN),
    "privacy-requests": (m.PatientPrivacyRequest, ["patient", "kind", "reference"], {"COMPLIANCE"}, {"COMPLIANCE"}),
}
ACTIONS = {
    "patients": {"LINK_PORTAL": ["account_email", "reference"]},
    "practitioners": {"VERIFY_CREDENTIAL": ["reference"], "RENEW_LICENSE": ["license_reference", "license_expires", "reference"]},
    "appointments": {"ARRIVE": [], "COMPLETE": [], "CANCEL": [], "NO_SHOW": [], "RESCHEDULE": ["starts_at", "ends_at"], "SET_FOLLOW_UP": ["follow_up_on", "reference"]},
    "beds": {"CLOSE_BED": [], "OPEN_BED": []},
    "encounters": {"TRANSFER": ["bed"], "DISCHARGE": ["discharged_at"]},
    "lab-orders": {"COLLECT": ["sample_reference"], "RESULT": ["result"], "VERIFY": [], "CANCEL": []},
    "prescriptions": {"DISPENSE": ["site", "packing", "staging"], "CANCEL": [], "RETURN": ["origin_line", "quantity", "quarantine", "reference"]},
    "duties": {"APPROVE": [], "CANCEL": []},
    "privacy-requests": {"APPROVE": [], "REJECT": [], "PROCESS": []},
}
CONTACT_FIELDS = ["display_name", "date_of_birth", "contact_phone", "contact_email", "emergency_contact", "emergency_phone"]
from . import hospital_workflows as hospital
SPECS.update(hospital.SPECS)
ACTIONS.update(hospital.ACTIONS)


def clinical_rows(model, request, roles):
    grants = m.HealthcareRoleGrant.objects.filter(membership=request.membership, role__in=roles,
                                                branch__tenant=request.tenant, branch__active=True)
    query = Q(pk__in=[])
    for branch, department in grants.values_list("branch_id", "department").distinct():
        query |= Q(branch_id=branch, department=department)
    return scoped(model, request).filter(query)


def clinical_write(request, branch, department, roles):
    require_departments(request, branch, {department})
    if not m.HealthcareRoleGrant.objects.filter(membership=request.membership, branch=branch, department=department, role__in=roles).exists():
        raise PermissionDenied("An explicit clinical role grant is required for this branch and department.")


def consent(patient, purpose):
    group = hospital.extended.patient_group(patient)
    latest = m.PatientConsent.objects.filter(patient_id__in=group, purpose=purpose).order_by("-created_at", "-pk").first()
    canonical_active = m.HealthcarePatient.objects.filter(pk=group[0], branch_id=patient.branch_id, active=True).exists()
    if not patient.active or not canonical_active or not latest or not latest.granted or latest.expires_on < timezone.localdate():
        raise ValidationError("Current consent for the requested administrative purpose is required.")


def decrypt(value):
    try:
        return json.loads(cipher().decrypt(value.encode())) if value else {}
    except Exception:
        raise ValidationError("Protected information is unavailable. Restore the configured encryption key.") from None


def professional(request, practitioner):
    if (not practitioner.active or not practitioner.verified_by_id or practitioner.license_expires < timezone.localdate()
        or practitioner.employee.user_id != request.user.pk or practitioner.employee.status != "ACTIVE"):
        raise PermissionDenied("An active, licensed practitioner linked to your employee account must authorize this record.")


def validate_booking(request, data, branch, department, exclude=None):
    start, end, practitioner = data.get("starts_at"), data.get("ends_at"), data["practitioner"]
    if not start or not end or end <= start or start < timezone.now():
        raise ValidationError("Choose a future appointment with an end after its start.")
    if not practitioner.active or not practitioner.verified_by_id or practitioner.license_expires < start.date():
        raise ValidationError("The practitioner must have an active license covering the appointment.")
    if not practitioner.availability.filter(starts_at__lte=start, ends_at__gte=end).exists():
        raise ValidationError("The requested interval is outside practitioner availability.")
    overlap = m.HealthcareAppointment.objects.filter(branch=branch, starts_at__lt=end, ends_at__gt=start,
        status__in=["BOOKED", "ARRIVED"]).filter(Q(practitioner=practitioner) | Q(patient=data["patient"]))
    if exclude:
        overlap = overlap.exclude(pk=exclude)
    if overlap.exists():
        raise ValidationError("The practitioner or patient already has an overlapping booking.")
    from .hospital_models import HospitalSurgery, HospitalRadiologyOrder
    if HospitalSurgery.objects.filter(branch=branch, starts_at__lt=end, ends_at__gt=start,
        status__in=["PLANNED", "READY", "IN_PROGRESS"]).filter(Q(practitioner=practitioner) | Q(patient=data["patient"])).exists():
        raise ValidationError("The practitioner or patient has an overlapping theatre booking.")
    if HospitalRadiologyOrder.objects.filter(patient=data["patient"], starts_at__lt=end, ends_at__gt=start,
        status__in=["SCHEDULED", "ACQUIRED"]).exists():
        raise ValidationError("The patient has an overlapping radiology booking.")


def serializer_for(model, fields, patient=False):
    attrs = {"Meta": type("Meta", (), {"model": model, "fields": fields, "validators": []})}
    if "content" in fields:
        attrs["content"] = serializers.CharField(max_length=20000, write_only=True)
    if patient:
        for key in CONTACT_FIELDS:
            attrs[key] = serializers.CharField(max_length=150, required=key == "display_name", allow_blank=key != "display_name", write_only=True)
        attrs["Meta"].fields = [*fields, *CONTACT_FIELDS]
    return type("HealthcareRecordInput", (serializers.ModelSerializer,), attrs)


def validate_links(request, data, branch, department):
    for key, value in data.items():
        if isinstance(value, m.ScopedRecord):
            if value.branch_id != branch.pk or value.department != department or not clinical_rows(type(value), request, ALL).filter(pk=value.pk).exists():
                raise ValidationError(f"The selected {key} must be accessible in this branch and department.")
        elif key == "equipment":
            if value.branch_id != branch.pk or value.department != department:
                raise ValidationError("Equipment must belong to the selected branch and department.")
        elif key == "employee":
            if value.tenant_id != request.tenant.pk or (getattr(value, "branch_id", None) and value.branch_id != branch.pk):
                raise ValidationError("Choose an employee in the selected workspace and branch.")
        elif key == "item":
            if value.tenant_id != request.tenant.pk or not value.is_active or not value.expiry_tracking or (value.branch_id and value.branch_id != branch.pk):
                raise ValidationError("Choose an active expiry-tracked ERP medicine item in this branch.")


def record_row(row, request, resource, include_sensitive=True):
    fields = SPECS[resource][1]
    data = serializer_for(type(row), fields)(row).data
    data.update(id=row.pk, version=row.version, department=row.department)
    for key in ["status", "discharged_at", "sample_reference", "warehouse_work_id", "approved_by_id", "arrived_at", "follow_up_on"]:
        if hasattr(row, key):
            data[key] = getattr(row, key)
    if resource == "patients" and include_sensitive:
        try:
            consent(row, "ADMINISTRATION")
            data["details"] = decrypt(row.encrypted_details)
        except ValidationError:
            data["details"] = {"notice": "Patient details require current administrative consent and an available encryption key."}
    if resource == "lab-orders" and include_sensitive:
        try:
            consent(row.patient, "LABORATORY")
            data["result"] = decrypt(row.encrypted_result).get("result", "") if row.status == "VERIFIED" or row.result_entered_by_id == request.user.pk else "Awaiting professional verification"
        except ValidationError:
            data["result"] = "Current laboratory consent is required."
    roles = set(m.HealthcareRoleGrant.objects.filter(membership=request.membership, branch=row.branch, department=row.department).values_list("role", flat=True))
    actions = []
    if resource == "patients" and "ADMINISTRATOR" in roles and not row.portal_user_id:
        actions = ["LINK_PORTAL"]
    if resource == "practitioners":
        data["credential_verified"] = bool(row.verified_by_id)
        if "ADMINISTRATOR" in roles:
            actions = ["RENEW_LICENSE"]
            if not row.verified_by_id and (row.credential_updated_by_id or row.created_by_id) != request.user.pk and row.employee.user_id != request.user.pk:
                actions.append("VERIFY_CREDENTIAL")
    if resource == "appointments":
        actions = {"WAITLIST": ["RESCHEDULE", "CANCEL"], "BOOKED": ["ARRIVE", "RESCHEDULE", "CANCEL"], "ARRIVED": ["COMPLETE", "CANCEL"]}.get(row.status, [])
        if row.status == "BOOKED" and row.ends_at <= timezone.now():
            actions = [*actions, "NO_SHOW"]
        if row.status == "COMPLETED" and "PRACTITIONER" in roles:
            actions = ["SET_FOLLOW_UP"]
    elif resource == "beds" and "ADMINISTRATOR" in roles:
        actions = ["CLOSE_BED"] if row.active else ["OPEN_BED"]
    elif resource == "encounters" and not row.discharged_at:
        actions = ["TRANSFER", "DISCHARGE"] if row.kind == "IPD" else ["DISCHARGE"]
    elif resource == "lab-orders":
        if "LAB" in roles:
            actions = {"ORDERED": ["COLLECT", "CANCEL"], "COLLECTED": ["RESULT", "CANCEL"]}.get(row.status, [])
        if "PRACTITIONER" in roles and row.status == "RESULT_ENTERED" and row.result_entered_by_id != request.user.pk:
            actions = [*actions, "VERIFY"]
    elif resource == "duties" and "ADMINISTRATOR" in roles:
        actions = ["CANCEL"] if row.status in {"PROPOSED", "APPROVED"} else []
        if row.status == "PROPOSED" and row.created_by_id != request.user.pk:
            actions = [*actions, "APPROVE"]
    elif resource == "prescriptions" and row.status == "AUTHORIZED":
        if "PRACTITIONER" in roles:
            actions.append("CANCEL")
        if "PHARMACY" in roles and request.membership.role in {"OWNER", "FINANCE", "STORE"}:
            actions.append("DISPENSE")
    elif resource == "prescriptions" and row.status == "DISPENSED":
        if "PHARMACY" in roles and request.membership.role in {"OWNER", "FINANCE", "STORE"}:
            actions = ["RETURN"]
        from inventory.models import WarehouseWork
        data["returns"] = list(WarehouseWork.objects.filter(lines__origin_line__work_id=row.warehouse_work_id).distinct().values("id", "reference", "status")[:20])
    elif resource == "privacy-requests":
        if row.status == "REQUESTED" and row.created_by_id != request.user.pk:
            actions = ["APPROVE", "REJECT"]
        elif row.status == "APPROVED":
            actions = ["PROCESS"]
    data["actions"] = actions
    return hospital.row_data(row, request, resource, include_sensitive, data, roles)


class AdministrationAPI(HealthcareAPI):
    readers = {"OWNER", "FINANCE", "APPROVER", "AUDITOR", "HR", "STORE", "EMPLOYEE"}
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        require_module(request, "operations")


class ClinicalGrants(AdministrationAPI):
    def get(self, request):
        self.department_admin()
        return page(request, m.HealthcareRoleGrant.objects.filter(membership__tenant=request.tenant, branch__tenant=request.tenant).select_related("membership__user"),
            lambda row: {"id": row.pk, "membership": row.membership_id, "user": row.membership.user.email, "branch": row.branch_id, "department": row.department, "role": row.role})
    @transaction.atomic
    def post(self, request):
        self.department_admin()
        branch = self.branch(request)
        member = get_object_or_404(Membership.objects.select_for_update(), tenant=request.tenant, is_active=True,
            pk=serializers.UUIDField().run_validation(request.data.get("membership")))
        department = serializers.SlugField(max_length=64).run_validation(request.data.get("department"))
        role = serializers.ChoiceField(choices=[x[0] for x in m.HealthcareRoleGrant._meta.get_field("role").choices]).run_validation(request.data.get("role"))
        row, _ = m.HealthcareRoleGrant.objects.get_or_create(membership=member, branch=branch, department=department, role=role)
        from audit.models import AuditLog
        AuditLog.objects.create(tenant=request.tenant, branch=branch, actor=request.user, action="healthcare.clinical_access.granted",
            object_type="membership", object_id=str(member.pk), metadata={"department": department, "role": role})
        return Response({"id": row.pk}, status=201)
    @transaction.atomic
    def delete(self, request, pk):
        self.department_admin()
        row = get_object_or_404(m.HealthcareRoleGrant, pk=pk, membership__tenant=request.tenant)
        Membership.objects.select_for_update().get(pk=row.membership_id)
        from audit.models import AuditLog
        AuditLog.objects.create(tenant=request.tenant, branch=row.branch, actor=request.user, action="healthcare.clinical_access.revoked",
            object_type="membership", object_id=str(row.membership_id), metadata={"department": row.department, "role": row.role})
        row.delete()
        return Response(status=204)


class AdministrativeRecords(AdministrationAPI):
    def spec(self, resource):
        if resource not in SPECS:
            raise ValidationError("Unknown administration resource.")
        return SPECS[resource]

    def get(self, request, resource, pk=None):
        model, fields, readers, writers = self.spec(resource)
        if request.query_params.get("schema") == "1":
            schema = []
            for name, field in serializer_for(model, fields, resource == "patients")().fields.items():
                item = {"name": name, "label": name.replace("_", " ").title(), "required": field.required,
                        "type": "text", "choices": []}
                if isinstance(field, serializers.ChoiceField):
                    item.update(type="select", choices=[{"id": key, "label": str(value)} for key, value in field.choices.items()])
                elif isinstance(field, serializers.BooleanField):
                    item.update(type="select", choices=[{"id": "true", "label": "Yes"}, {"id": "false", "label": "No"}])
                elif isinstance(field, serializers.DateTimeField):
                    item["type"] = "datetime-local"
                elif isinstance(field, serializers.DateField):
                    item["type"] = "date"
                elif isinstance(field, serializers.DecimalField):
                    item["type"] = "number"
                elif name in {"content", "lines"}:
                    item["type"] = "textarea"
                if resource == "patient-invoices" and name == "lines":
                    item["type"] = "invoice-lines"
                elif resource == "observations" and name == "content":
                    item.update(type="observations", label="Observed vital signs")
                if isinstance(field, serializers.PrimaryKeyRelatedField):
                    item["type"] = "reference"
                    from urllib.parse import urlencode
                    item["lookup"] = "administration/reference-options?" + urlencode({"resource": resource, "field": name, "branch": request.query_params.get("branch", "all")})
                    related = field.queryset.model
                    allowed_grants = m.HealthcareRoleGrant.objects.filter(membership=request.membership, branch__tenant=request.tenant, role__in=writers)
                    from .scope import visible_branches
                    allowed_grants = allowed_grants.filter(branch__in=visible_branches(request))
                    options = related.objects.none()
                    if issubclass(related, m.ScopedRecord):
                        options = clinical_rows(related, request, ALL)
                        for linked_resource, spec in hospital.SPECS.items():
                            if spec[0] == related:
                                options = hospital.restrict_rows(options, request, linked_resource)
                                break
                    elif allowed_grants.exists() and related.__name__ == "Account" and self.role in {"OWNER", "FINANCE", "AUDITOR"}:
                        options = related.objects.filter(tenant=request.tenant, is_active=True, allow_manual_entry=True).filter(Q(branch_id__in=allowed_grants.values("branch_id")) | Q(branch__isnull=True))
                    elif allowed_grants.exists() and related.__name__ in {"MedicalAsset", "FleetVehicle"}:
                        options = related.objects.filter(branch_id__in=allowed_grants.values("branch_id"), status="ACTIVE")
                    elif allowed_grants.exists() and related.__name__ == "Membership":
                        options = related.objects.filter(tenant=request.tenant, is_active=True, user__is_active=True,
                            healthcarerolegrant__branch_id__in=allowed_grants.values("branch_id"),
                            healthcarerolegrant__role__in=hospital.SERVICES).distinct()
                    elif allowed_grants.exists() and related.__name__ in {"HREmployee", "StockItem"}:
                        options = related.objects.filter(tenant=request.tenant)
                        if related.__name__ == "HREmployee":
                            options = options.filter(status="ACTIVE")
                        else:
                            options = options.filter(is_active=True, expiry_tracking=True)
                        if any(value.name == "branch" and value.is_relation for value in related._meta.fields):
                            options = options.filter(Q(branch_id__in=allowed_grants.values("branch_id")) | Q(branch__isnull=True))
                    for option in options.order_by("pk")[:100]:
                        label = getattr(option, "reference", None) or getattr(option, "code", None) or getattr(option, "name", None) or getattr(option, "specialty", None) or str(option.pk)
                        if related.__name__ == "HREmployee":
                            label = option.get_full_name()
                        elif related.__name__ == "HealthcarePractitioner":
                            label = f"{option.employee.get_full_name()} · {option.specialty}"
                        elif related.__name__ == "Membership":
                            label = option.user.email
                        item["choices"].append({"id": str(option.pk), "label": str(label)})
                schema.append(item)
            grants = m.HealthcareRoleGrant.objects.filter(membership=request.membership, role__in=writers).exists()
            if resource in hospital.extended.FINANCIAL:
                grants = grants and self.role in {"OWNER", "FINANCE"}
            return Response({"fields": schema, "can_create": grants, "actions": ACTIONS.get(resource, {})})
        rows = clinical_rows(model, request, readers).order_by("-created_at")
        rows = hospital.restrict_rows(rows, request, resource)
        if request.query_params.get("patient") and any(field.name == "patient" for field in model._meta.fields):
            patient = get_object_or_404(clinical_rows(m.HealthcarePatient, request, ALL), pk=serializers.UUIDField().run_validation(request.query_params.get("patient")))
            rows = rows.filter(patient_id__in=hospital.extended.patient_group(patient))
        if resource == "appointments" and request.query_params.get("queue") == "1":
            rows = rows.filter(status="ARRIVED").order_by("arrived_at", "pk")
        if resource == "appointments" and request.query_params.get("date"):
            rows = rows.filter(starts_at__date=serializers.DateField().run_validation(request.query_params["date"]))
        if search := request.query_params.get("search", "").strip()[:100]:
            query = Q(pk__in=[])
            for name in ["reference", "code", "name", "specialty", "sample_reference"]:
                if any(field.name == name for field in model._meta.fields):
                    query |= Q(**{name + "__icontains": search})
            rows = rows.filter(query)
        if pk:
            row = get_object_or_404(rows, pk=pk)
            audit(request, row, "administration.read")
            return Response(record_row(row, request, resource), headers={"Cache-Control": "private, no-store"})
        result = page(request, rows, lambda row: record_row(row, request, resource, include_sensitive=False))
        result["Cache-Control"] = "private, no-store"
        return result

    @transaction.atomic
    def post(self, request, resource):
        model, fields, readers, writers = self.spec(resource)
        lock_department_scope(request)
        branch = self.branch(request)
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=branch.pk)
        department = serializers.SlugField(max_length=64).run_validation(request.data.get("department"))
        clinical_write(request, branch, department, writers)
        data = inputs(serializer_for(model, fields, resource == "patients"), request.data)
        validate_links(request, data, branch, department)
        if data.get("patient") and resource not in hospital.extended.FINANCIAL and resource != "privacy-requests" and not (resource == "chart-entries" and data.get("parent")):
            hospital.extended.assert_registration_identity(data["patient"])
        data = hospital.prepare_create(request, resource, data, branch, department)
        if resource == "patients":
            if model.objects.filter(branch=branch, reference=data["reference"]).exists():
                raise ValidationError("A patient with this administrative identifier already exists. Review the existing record.")
            details = {key: data.pop(key, "") for key in CONTACT_FIELDS}
            try:
                data["encrypted_details"] = encrypt(details)
            except ERPError as error:
                raise ValidationError(str(error)) from None
        if "patient" in data and data["patient"]:
            purpose = "LABORATORY" if resource == "lab-orders" else "DISPENSING" if resource == "prescriptions" else "ADMINISTRATION"
            if resource not in {"consents", "privacy-requests"} and resource not in hospital.SPECS:
                consent(data["patient"], purpose)
        if resource == "consents" and data["expires_on"] < timezone.localdate():
            raise ValidationError("A consent decision must have a current expiry date.")
        if resource in {"lab-orders", "prescriptions"}:
            professional(request, data["practitioner"])
        if resource in {"availability", "duties"}:
            if data["ends_at"] <= data["starts_at"]:
                raise ValidationError("The interval must end after it starts.")
        if resource == "practitioners" and (data["employee"].status != "ACTIVE" or (data.get("active", True) and data["license_expires"] < timezone.localdate())):
            raise ValidationError("An active practitioner needs an active ERP employee and a current professional license.")
        if resource == "availability":
            if data["practitioner"].employee.user_id != request.user.pk:
                clinical_write(request, branch, department, ADMIN)
            if model.objects.filter(practitioner=data["practitioner"], starts_at__lt=data["ends_at"], ends_at__gt=data["starts_at"]).exists():
                raise ValidationError("Availability intervals cannot overlap.")
        if resource == "appointments":
            data.setdefault("status", "WAITLIST")
            if not data.get("patient"):
                raise ValidationError("Select a patient for a booking or waitlist entry.")
            if data["status"] not in {"WAITLIST", "BOOKED"}:
                raise ValidationError("New appointments start on the waitlist or as booked.")
            if data["status"] == "WAITLIST":
                data["starts_at"] = data["ends_at"] = None
            else:
                validate_booking(request, data, branch, department)
        if resource == "encounters":
            from .encounter_services import validate_admission
            validate_admission(data)
        if resource == "prescriptions" and (data["quantity"] <= 0 or data["expires_on"] < timezone.localdate()):
            raise ValidationError("Use a positive authorized quantity and a current prescription reference.")
        if resource == "duties":
            from hr.models import HREmployee, HRLeaveRequest
            HREmployee.objects.select_for_update().get(pk=data["employee"].pk)
            if model.objects.filter(employee=data["employee"], starts_at__lt=data["ends_at"], ends_at__gt=data["starts_at"]).exclude(status="CANCELLED").exists():
                raise ValidationError("The duty overlaps another proposed or approved duty.")
            if HRLeaveRequest.objects.filter(employee=data["employee"], status="APPROVED", start_date__lte=data["ends_at"].date(), end_date__gte=data["starts_at"].date()).exists():
                raise ValidationError("The employee has approved leave during this duty.")
        try:
            with transaction.atomic():
                row = model.objects.create(branch=branch, department=department, created_by=request.user, **data)
        except IntegrityError:
            raise ValidationError("This identifier or resource is already allocated. Refresh before continuing.") from None
        audit(request, row, "administration.created")
        return Response(record_row(row, request, resource), status=201)

    @transaction.atomic
    def patch(self, request, resource, pk):
        model, fields, readers, writers = self.spec(resource)
        lock_department_scope(request)
        visible = hospital.restrict_rows(clinical_rows(model, request, readers), request, resource)
        row = get_object_or_404(visible, pk=pk)
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=row.branch_id)
        row = get_object_or_404(visible.select_for_update(of=("self",)), pk=pk)
        before = {"status": getattr(row, "status", None), "bed": str(getattr(row, "bed_id", "") or ""),
                  "department": row.department, "version": row.version}
        if row.version != serializers.IntegerField(min_value=1).run_validation(request.data.get("version")):
            raise ValidationError("This record changed. Refresh before continuing.")
        action = serializers.ChoiceField(choices=list(ACTIONS.get(resource, {}))).run_validation(request.data.get("action"))
        clinical_write(request, row.branch, row.department, readers)
        if hospital.apply_action(request, resource, row, action):
            pass
        elif resource == "patients" and action == "LINK_PORTAL":
            clinical_write(request, row.branch, row.department, ADMIN)
            email = serializers.EmailField().run_validation(request.data.get("account_email"))
            accounts = list(Membership.objects.filter(tenant=request.tenant, user__email__iexact=email, is_active=True, user__is_active=True)[:2])
            if len(accounts) != 1:
                raise ValidationError("Choose an unambiguous active workspace account after verifying the patient's identity.")
            member = accounts[0]
            reference = serializers.CharField(max_length=100).run_validation(request.data.get("reference"))
            if row.portal_user_id or m.HealthcarePatient.objects.filter(branch=row.branch, portal_user=member.user).exists():
                raise ValidationError("This patient or portal account is already linked in the branch.")
            row.portal_user = member.user
            from audit.models import AuditLog
            AuditLog.objects.create(tenant=request.tenant, branch=row.branch, actor=request.user,
                action="healthcare.patient.portal_linked", object_type="healthcare_patient", object_id=str(row.pk),
                metadata={"identity_verification_reference": reference})
        elif resource == "practitioners":
            clinical_write(request, row.branch, row.department, ADMIN)
            reference = serializers.CharField(max_length=100).run_validation(request.data.get("reference"))
            if action == "VERIFY_CREDENTIAL" and not row.verified_by_id:
                if (row.credential_updated_by_id or row.created_by_id) == request.user.pk or row.employee.user_id == request.user.pk or row.license_expires < timezone.localdate():
                    raise PermissionDenied("A different administrator must verify a current professional credential.")
                row.verified_by = request.user
            elif action == "RENEW_LICENSE":
                row.license_reference = serializers.CharField(max_length=100).run_validation(request.data.get("license_reference"))
                expiry = serializers.DateField().run_validation(request.data.get("license_expires"))
                if expiry < timezone.localdate():
                    raise ValidationError("A renewed license must be current.")
                row.license_expires, row.verified_by, row.credential_updated_by = expiry, None, request.user
            else:
                raise ValidationError("This credential action is unavailable.")
            from audit.models import AuditLog
            AuditLog.objects.create(tenant=request.tenant, branch=row.branch, actor=request.user,
                action="healthcare.credential.reviewed", object_type="healthcare_practitioner", object_id=str(row.pk), metadata={"reference": reference, "action": action})
        elif resource == "appointments":
            from .flow_services import appointment_transition
            if action in {"CANCEL", "COMPLETE", "RESCHEDULE"}:
                appointment_transition(request, row, action)
            transitions = {"ARRIVE": ("BOOKED", "ARRIVED"), "COMPLETE": ("ARRIVED", "COMPLETED"), "NO_SHOW": ("BOOKED", "NO_SHOW")}
            if action == "SET_FOLLOW_UP" and row.status == "COMPLETED":
                clinical_write(request, row.branch, row.department, {"PRACTITIONER"})
                professional(request, row.practitioner)
                date = serializers.DateField().run_validation(request.data.get("follow_up_on"))
                reference = serializers.CharField(max_length=100).run_validation(request.data.get("reference"))
                if date < timezone.localdate():
                    raise ValidationError("Follow-up reminders must use a date supplied by the practitioner, today or later.")
                row.follow_up_on, row.follow_up_sent_at = date, None
                audit(request, row, "appointment.follow_up_recorded", {"reference": reference, "follow_up_on": str(date)})
            elif action == "RESCHEDULE" and row.status in {"WAITLIST", "BOOKED"}:
                start = serializers.DateTimeField().run_validation(request.data.get("starts_at"))
                end = serializers.DateTimeField().run_validation(request.data.get("ends_at"))
                validate_booking(request, {"starts_at": start, "ends_at": end, "practitioner": row.practitioner, "patient": row.patient}, row.branch, row.department, row.pk)
                row.starts_at, row.ends_at, row.status = start, end, "BOOKED"
            elif action == "CANCEL" and row.status in {"WAITLIST", "BOOKED", "ARRIVED"}:
                row.status = "CANCELLED"
            elif action in transitions and row.status == transitions[action][0]:
                if action == "NO_SHOW" and row.ends_at > timezone.now():
                    raise ValidationError("Mark no-show only after the appointment has ended.")
                row.status = transitions[action][1]
                if action == "ARRIVE":
                    row.arrived_at = timezone.now()
            else:
                raise ValidationError("This appointment transition is unavailable.")
        elif resource == "beds":
            clinical_write(request, row.branch, row.department, ADMIN)
            if action == "CLOSE_BED" and m.HealthcareEncounter.objects.filter(bed=row, discharged_at__isnull=True).exists():
                raise ValidationError("An occupied bed cannot be closed.")
            row.active = action == "OPEN_BED"
        elif resource == "encounters":
            if row.discharged_at:
                raise ValidationError("A discharged encounter cannot be changed.")
            if action == "TRANSFER" and row.kind == "IPD":
                bed = get_object_or_404(clinical_rows(m.HealthcareBed, request, DESK).select_for_update(),
                    pk=serializers.UUIDField().run_validation(request.data.get("bed")), branch=row.branch, active=True)
                clinical_write(request, bed.branch, bed.department, DESK)
                if model.objects.filter(bed=bed, discharged_at__isnull=True).exists():
                    raise ValidationError("This bed is occupied.")
                hospital.assert_bed_ready(bed)
                if row.department != bed.department:
                    hospital.assert_transfer_ready(row)
                hospital.vacate_bed(request, row, row.bed)
                row.bed = bed
                if row.department != bed.department:
                    patient = m.HealthcarePatient.objects.select_for_update().get(pk=row.patient_id)
                    patient.department, patient.version = bed.department, patient.version+1
                    patient.save(update_fields=["department", "version"])
                    row.department = bed.department
            elif action == "DISCHARGE":
                hospital.assert_discharge_ready(row)
                end = serializers.DateTimeField().run_validation(request.data.get("discharged_at"))
                if not row.admitted_at <= end <= timezone.now():
                    raise ValidationError("Choose a discharge time between admission and now.")
                row.discharged_at = end
                hospital.vacate_bed(request, row, row.bed)
            else:
                raise ValidationError("This encounter transition is unavailable.")
        elif resource == "lab-orders":
            if action == "COLLECT" and row.status == "ORDERED":
                clinical_write(request, row.branch, row.department, {"LAB"})
                row.sample_reference = serializers.CharField(max_length=100).run_validation(request.data.get("sample_reference"))
                row.status = "COLLECTED"
            elif action == "RESULT" and row.status == "COLLECTED":
                clinical_write(request, row.branch, row.department, {"LAB"})
                result = serializers.CharField(max_length=5000).run_validation(request.data.get("result"))
                try:
                    row.encrypted_result = encrypt({"result": result})
                except ERPError as error:
                    raise ValidationError(str(error)) from None
                row.result_entered_by, row.status = request.user, "RESULT_ENTERED"
            elif action == "VERIFY" and row.status == "RESULT_ENTERED":
                clinical_write(request, row.branch, row.department, {"PRACTITIONER"})
                practitioner = get_object_or_404(m.HealthcarePractitioner, employee__user=request.user, branch=row.branch, department=row.department)
                professional(request, practitioner)
                consent(row.patient, "LABORATORY")
                if row.result_entered_by_id == request.user.pk:
                    raise PermissionDenied("A different licensed professional must verify the result.")
                row.verified_by, row.status = request.user, "VERIFIED"
            elif action == "CANCEL" and row.status in {"ORDERED", "COLLECTED"}:
                row.status = "CANCELLED"
            else:
                raise ValidationError("This laboratory transition is unavailable.")
        elif resource == "duties":
            clinical_write(request, row.branch, row.department, ADMIN)
            if action == "APPROVE" and row.status == "PROPOSED" and row.created_by_id != request.user.pk:
                from hr.models import HRLeaveRequest
                if row.employee.status != "ACTIVE" or HRLeaveRequest.objects.filter(employee=row.employee, status="APPROVED",
                    start_date__lte=row.ends_at.date(), end_date__gte=row.starts_at.date()).exists():
                    raise ValidationError("Recheck employee activity and approved leave before approving the duty.")
                row.approved_by, row.status = request.user, "APPROVED"
            elif action == "CANCEL" and row.status in {"PROPOSED", "APPROVED"}:
                row.status = "CANCELLED"
            else:
                raise ValidationError("A different administrator must approve a proposed duty.")
        elif resource == "prescriptions":
            if action == "RETURN" and row.status == "DISPENSED":
                record_pharmacy_return(request, row)
                row.version += 1
                row.save(update_fields=["version"])
                audit(request, row, "administration.pharmacy_returned_to_quarantine")
                return Response(record_row(row, request, resource))
            if row.status != "AUTHORIZED":
                raise ValidationError("Only an authorized, unfilled prescription can change.")
            if action == "CANCEL":
                clinical_write(request, row.branch, row.department, {"PRACTITIONER"})
                row.status = "CANCELLED"
            elif action == "DISPENSE":
                clinical_write(request, row.branch, row.department, {"PHARMACY"})
                from .scope import require_shared_access
                require_shared_access(request)
                if request.membership.role not in {"OWNER", "FINANCE", "STORE"}:
                    raise PermissionDenied("Dispensing also requires existing ERP warehouse write access.")
                consent(row.patient, "DISPENSING")
                if row.expires_on < timezone.localdate():
                    raise ValidationError("The prescription has expired.")
                from .inventory import pick_fefo
                from inventory.warehouse import advance
                data = {key: serializers.UUIDField().run_validation(request.data.get(key)) for key in ["site", "packing", "staging"]}
                if str(request.query_params.get("branch")) != str(row.branch_id):
                    raise ValidationError("Select the prescription's branch before dispensing.")
                work = pick_fefo(request, {**data, "item": row.item_id, "quantity": row.quantity, "reference": str(row.pk)})
                for step, payload in [("pack", {"package_count": 1}), ("stage", {}), ("dispatch", {"dispatch_reference": row.reference})]:
                    work = advance(work, step, payload, request.user)
                row.warehouse_work, row.status = work, "DISPENSED"
        elif resource == "privacy-requests":
            clinical_write(request, row.branch, row.department, {"COMPLIANCE"})
            if action in {"APPROVE", "REJECT"} and row.status == "REQUESTED":
                if row.created_by_id == request.user.pk:
                    raise PermissionDenied("A different compliance officer must review the request.")
                row.reviewed_by = request.user
                row.status = "APPROVED" if action == "APPROVE" else "REJECTED"
            elif action == "PROCESS" and row.status == "APPROVED":
                if row.kind == "DEIDENTIFY":
                    patient = get_object_or_404(clinical_rows(m.HealthcarePatient, request, {"COMPLIANCE"}).select_for_update(of=("self",)), pk=row.patient_id)
                    if m.HealthcareEncounter.objects.filter(patient=patient, discharged_at__isnull=True).exists() or m.HealthcareAppointment.objects.filter(patient=patient, status__in=["BOOKED", "ARRIVED", "WAITLIST"]).exists():
                        raise ValidationError("Resolve open encounters and appointments before de-identifying patient contact information.")
                    retention = max(1, int(request.tenant.settings.get("healthcare_contact_retention_days", 365)))
                    if (timezone.now()-patient.created_at).days < retention:
                        raise ValidationError("The organization's configured contact retention hold has not elapsed.")
                    try:
                        patient.encrypted_details = encrypt({"contact_details_removed": True})
                    except ERPError as error:
                        raise ValidationError(str(error)) from None
                    patient.active, patient.version = False, patient.version+1
                    patient.save(update_fields=["encrypted_details", "active", "version"])
                    for purpose, _ in m.PatientConsent._meta.get_field("purpose").choices:
                        m.PatientConsent.objects.create(branch=row.branch, department=row.department, created_by=request.user,
                            patient=patient, purpose=purpose, reference=row.reference, granted=False, expires_on=timezone.localdate())
                row.status, row.completed_at = "COMPLETED", timezone.now()
            else:
                raise ValidationError("This privacy request transition is unavailable.")
        else:
            raise ValidationError("This resource has no mutable workflow.")
        row.version += 1
        row.save()
        if resource == "appointments" and action == "ARRIVE":
            from .flow_services import issue_for_arrival
            issue_for_arrival(request, row)
        audit(request, row, "administration." + action.lower(), {"previous": before,
            "current": {"status": getattr(row, "status", None), "bed": str(getattr(row, "bed_id", "") or ""), "department": row.department, "version": row.version}})
        return Response(record_row(row, request, resource))


def record_pharmacy_return(request, prescription):
    clinical_write(request, prescription.branch, prescription.department, {"PHARMACY"})
    from .scope import require_shared_access
    require_shared_access(request)
    if request.membership.role not in {"OWNER", "FINANCE", "STORE"}:
        raise PermissionDenied("Medicine returns also require ERP warehouse access.")
    from inventory.models import WarehouseLine
    from inventory.warehouse_api import create_work
    from inventory.warehouse import advance
    original = get_object_or_404(WarehouseLine.objects.select_related("work"),
        pk=serializers.UUIDField().run_validation(request.data.get("origin_line")), work_id=prescription.warehouse_work_id,
        item_id=prescription.item_id, work__status="CLOSED")
    quantity = serializers.DecimalField(max_digits=16, decimal_places=3, min_value=Decimal("0.001")).run_validation(request.data.get("quantity"))
    from .hospital_extended_models import HospitalMedicationPlan
    from .hospital_extended_workflows import available_medication
    plan = HospitalMedicationPlan.objects.filter(prescription=prescription).first()
    if plan and quantity > available_medication(plan):
        raise ValidationError("The return exceeds dispensed quantity after recorded administrations and earlier returns.")
    if original.serials and quantity != len(original.serials):
        raise ValidationError("Serialized medicine returns must identify the complete original line through this workflow.")
    reference = serializers.RegexField(r"\A[A-Za-z0-9][A-Za-z0-9._:/-]*\Z", max_length=80).run_validation(request.data.get("reference"))
    quarantine = serializers.UUIDField().run_validation(request.data.get("quarantine"))
    work = create_work(request, {"site": original.work.site_id, "receiving": quarantine, "kind": "RETURN", "reference": reference,
        "notes": "Prescription return: hold for authorized pharmacy disposition.", "lines": [{"origin_line": original.pk, "item": original.item_id,
            "quantity": quantity, "unit_cost": original.unit_cost, "batch": original.batch, "expiry": original.expiry,
            "serials": original.serials}]})
    line = work.lines.get()
    work = advance(work, "receive", {"lines": [{"id": line.pk, "quantity": quantity}]}, request.user)
    advance(work, "inspect", {"lines": [{"id": line.pk, "disposition": "QUARANTINE", "note": reference}]}, request.user)


class ReferenceOptions(AdministrationAPI):
    """Searchable, paginated minimal directories; write validation remains authoritative."""
    def get(self, request):
        resource = serializers.ChoiceField(choices=list(SPECS)).run_validation(request.query_params.get("resource"))
        model, fields, _, writers = SPECS[resource]
        name = serializers.ChoiceField(choices=fields).run_validation(request.query_params.get("field"))
        field = serializer_for(model, fields, resource == "patients")().fields[name]
        if not isinstance(field, serializers.PrimaryKeyRelatedField):
            raise ValidationError("Choose a linked-record field.")
        related = field.queryset.model
        from .scope import visible_branches, scope_to_departments
        grants = scope_to_departments(m.HealthcareRoleGrant.objects.filter(membership=request.membership,
            branch__in=visible_branches(request), role__in=writers), request)
        rows = related.objects.none()
        if grants.exists():
            if issubclass(related, m.ScopedRecord):
                rows = clinical_rows(related, request, ALL)
                for linked_resource, spec in hospital.SPECS.items():
                    if spec[0] == related:
                        rows = hospital.restrict_rows(rows, request, linked_resource)
                        break
            elif related.__name__ == "HREmployee":
                rows = related.objects.filter(tenant=request.tenant, status="ACTIVE")
            elif related.__name__ == "StockItem":
                rows = related.objects.filter(tenant=request.tenant, is_active=True, expiry_tracking=True).filter(Q(branch_id__in=grants.values("branch_id")) | Q(branch__isnull=True))
            elif related.__name__ in {"MedicalAsset", "FleetVehicle"}:
                rows = related.objects.filter(branch_id__in=grants.values("branch_id"), status="ACTIVE")
                if related.__name__ == "MedicalAsset":
                    rows = scope_to_departments(rows, request)
            elif related.__name__ == "Account" and self.role in {"OWNER", "FINANCE", "AUDITOR"}:
                rows = related.objects.filter(tenant=request.tenant, is_active=True, allow_manual_entry=True).filter(Q(branch_id__in=grants.values("branch_id")) | Q(branch__isnull=True))
            elif related.__name__ == "Membership":
                rows = related.objects.filter(tenant=request.tenant, is_active=True, user__is_active=True,
                    healthcarerolegrant__branch_id__in=grants.values("branch_id"), healthcarerolegrant__role__in=hospital.SERVICES).distinct()
            elif related.__name__ == "WarehouseLot":
                rows = related.objects.filter(balance__tenant=request.tenant, balance__branch_id__in=grants.values("branch_id"), balance__client__isnull=True, quantity__gt=0)
        if search := request.query_params.get("search", "").strip()[:100]:
            from django.db.models.functions import Cast
            from django.db.models import CharField
            rows = rows.annotate(directory_id=Cast("pk", output_field=CharField()))
            query = Q(directory_id__icontains=search)
            for key in ["reference", "code", "name", "first_name", "last_name", "asset_tag", "registration_number", "batch"]:
                if any(value.name == key for value in related._meta.fields):
                    query |= Q(**{key+"__icontains": search})
            rows = rows.filter(query)
        def serialize(row):
            label = getattr(row, "reference", None) or getattr(row, "code", None) or getattr(row, "name", None) or getattr(row, "batch", None) or str(row.pk)
            if related.__name__ == "HREmployee":
                label = row.get_full_name()
            elif related.__name__ == "HealthcarePractitioner":
                label = f"{row.employee.get_full_name()} · {row.specialty}"
            elif related.__name__ == "Membership":
                label = row.user.email
            return {"id": str(row.pk), "label": str(label)}
        response = page(request, rows.order_by("pk"), serialize)
        response["Cache-Control"] = "private, no-store"
        return response
