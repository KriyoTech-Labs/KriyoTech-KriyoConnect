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
ALL = DESK | {"LAB", "PHARMACY", "COMPLIANCE"}
SPECS = {
    "patients": (m.HealthcarePatient, ["reference", "active"], DESK, DESK),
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
}
ACTIONS = {
    "appointments": {"ARRIVE": [], "COMPLETE": [], "CANCEL": [], "NO_SHOW": [], "RESCHEDULE": ["starts_at", "ends_at"]},
    "encounters": {"TRANSFER": ["bed"], "DISCHARGE": ["discharged_at"]},
    "lab-orders": {"COLLECT": ["sample_reference"], "RESULT": ["result"], "VERIFY": [], "CANCEL": []},
    "prescriptions": {"DISPENSE": ["site", "packing", "staging"], "CANCEL": []},
    "duties": {"APPROVE": [], "CANCEL": []},
}
CONTACT_FIELDS = ["display_name", "date_of_birth", "contact_phone", "contact_email", "emergency_contact", "emergency_phone"]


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
    latest = patient.consents.filter(purpose=purpose).order_by("-created_at", "-pk").first()
    if not patient.active or not latest or not latest.granted or latest.expires_on < timezone.localdate():
        raise ValidationError("Current consent for the requested administrative purpose is required.")


def decrypt(value):
    try:
        return json.loads(cipher().decrypt(value.encode())) if value else {}
    except Exception:
        raise ValidationError("Protected information is unavailable. Restore the configured encryption key.") from None


def professional(request, practitioner):
    if (not practitioner.active or practitioner.license_expires < timezone.localdate()
        or practitioner.employee.user_id != request.user.pk):
        raise PermissionDenied("An active, licensed practitioner linked to your employee account must authorize this record.")


def validate_booking(request, data, branch, department, exclude=None):
    start, end, practitioner = data["starts_at"], data["ends_at"], data["practitioner"]
    if not start or not end or end <= start or start < timezone.now():
        raise ValidationError("Choose a future appointment with an end after its start.")
    if not practitioner.active or practitioner.license_expires < start.date():
        raise ValidationError("The practitioner must have an active license covering the appointment.")
    if not practitioner.availability.filter(starts_at__lte=start, ends_at__gte=end).exists():
        raise ValidationError("The requested interval is outside practitioner availability.")
    overlap = m.HealthcareAppointment.objects.filter(branch=branch, starts_at__lt=end, ends_at__gt=start,
        status__in=["BOOKED", "ARRIVED"]).filter(Q(practitioner=practitioner) | Q(patient=data["patient"]))
    if exclude:
        overlap = overlap.exclude(pk=exclude)
    if overlap.exists():
        raise ValidationError("The practitioner or patient already has an overlapping booking.")


def serializer_for(model, fields, patient=False):
    attrs = {"Meta": type("Meta", (), {"model": model, "fields": fields, "validators": []})}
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
        elif key == "employee":
            if value.tenant_id != request.tenant.pk or (getattr(value, "branch_id", None) and value.branch_id != branch.pk):
                raise ValidationError("Choose an employee in the selected workspace and branch.")
        elif key == "item":
            if value.tenant_id != request.tenant.pk or not value.is_active or not value.expiry_tracking or (value.branch_id and value.branch_id != branch.pk):
                raise ValidationError("Choose an active expiry-tracked ERP medicine item in this branch.")


def record_row(row, request, resource):
    fields = SPECS[resource][1]
    data = serializer_for(type(row), fields)(row).data
    data.update(id=row.pk, version=row.version, department=row.department)
    for key in ["status", "discharged_at", "sample_reference", "warehouse_work_id", "approved_by_id"]:
        if hasattr(row, key):
            data[key] = getattr(row, key)
    if resource == "patients":
        try:
            consent(row, "ADMINISTRATION")
            data["details"] = decrypt(row.encrypted_details)
        except ValidationError:
            data["details"] = {"notice": "Patient details require current administrative consent and an available encryption key."}
    if resource == "lab-orders":
        try:
            consent(row.patient, "LABORATORY")
            data["result"] = decrypt(row.encrypted_result).get("result", "") if row.status == "VERIFIED" or row.result_entered_by_id == request.user.pk else "Awaiting professional verification"
        except ValidationError:
            data["result"] = "Current laboratory consent is required."
    roles = set(m.HealthcareRoleGrant.objects.filter(membership=request.membership, branch=row.branch, department=row.department).values_list("role", flat=True))
    actions = []
    if resource == "appointments":
        actions = {"WAITLIST": ["RESCHEDULE", "CANCEL"], "BOOKED": ["ARRIVE", "RESCHEDULE", "CANCEL"], "ARRIVED": ["COMPLETE", "CANCEL"]}.get(row.status, [])
        if row.status == "BOOKED" and row.ends_at <= timezone.now():
            actions = [*actions, "NO_SHOW"]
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
    data["actions"] = actions
    return data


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
                if isinstance(field, serializers.PrimaryKeyRelatedField):
                    item["label"] = name.replace("_", " ").title() + " reference"
                schema.append(item)
            grants = m.HealthcareRoleGrant.objects.filter(membership=request.membership, role__in=writers).exists()
            return Response({"fields": schema, "can_create": grants, "actions": ACTIONS.get(resource, {})})
        rows = clinical_rows(model, request, readers).order_by("-created_at")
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
        result = page(request, rows, lambda row: record_row(row, request, resource))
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
            if resource != "consents":
                consent(data["patient"], purpose)
        if resource == "consents" and data["expires_on"] < timezone.localdate():
            raise ValidationError("A consent decision must have a current expiry date.")
        if resource in {"lab-orders", "prescriptions"}:
            professional(request, data["practitioner"])
        if resource in {"availability", "duties"}:
            if data["ends_at"] <= data["starts_at"]:
                raise ValidationError("The interval must end after it starts.")
        if resource == "availability":
            if data["practitioner"].employee.user_id != request.user.pk:
                clinical_write(request, branch, department, ADMIN)
            if model.objects.filter(practitioner=data["practitioner"], starts_at__lt=data["ends_at"], ends_at__gt=data["starts_at"]).exists():
                raise ValidationError("Availability intervals cannot overlap.")
        if resource == "appointments":
            if not data.get("patient"):
                raise ValidationError("Select a patient for a booking or waitlist entry.")
            if data["status"] not in {"WAITLIST", "BOOKED"}:
                raise ValidationError("New appointments start on the waitlist or as booked.")
            if data["status"] == "WAITLIST":
                data["starts_at"] = data["ends_at"] = None
            else:
                validate_booking(request, data, branch, department)
        if resource == "encounters":
            if data["admitted_at"] > timezone.now() or (data["kind"] == "IPD") != bool(data.get("bed")):
                raise ValidationError("IPD requires a bed; OPD does not. Admission cannot be in the future.")
            if data.get("bed") and (not data["bed"].active or model.objects.filter(bed=data["bed"], discharged_at__isnull=True).exists()):
                raise ValidationError("The bed is inactive or occupied.")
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
        row = get_object_or_404(clinical_rows(model, request, readers).select_for_update(of=("self",)), pk=pk)
        from tenants.models import Branch
        Branch.objects.select_for_update().get(pk=row.branch_id)
        if row.version != serializers.IntegerField(min_value=1).run_validation(request.data.get("version")):
            raise ValidationError("This record changed. Refresh before continuing.")
        action = serializers.ChoiceField(choices=list(ACTIONS.get(resource, {}))).run_validation(request.data.get("action"))
        clinical_write(request, row.branch, row.department, readers)
        if resource == "appointments":
            transitions = {"ARRIVE": ("BOOKED", "ARRIVED"), "COMPLETE": ("ARRIVED", "COMPLETED"), "NO_SHOW": ("BOOKED", "NO_SHOW")}
            if action == "RESCHEDULE" and row.status in {"WAITLIST", "BOOKED"}:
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
            else:
                raise ValidationError("This appointment transition is unavailable.")
        elif resource == "encounters":
            if row.discharged_at:
                raise ValidationError("A discharged encounter cannot be changed.")
            if action == "TRANSFER" and row.kind == "IPD":
                bed = get_object_or_404(clinical_rows(m.HealthcareBed, request, DESK).select_for_update(),
                    pk=serializers.UUIDField().run_validation(request.data.get("bed")), branch=row.branch, department=row.department, active=True)
                if model.objects.filter(bed=bed, discharged_at__isnull=True).exists():
                    raise ValidationError("This bed is occupied.")
                row.bed = bed
            elif action == "DISCHARGE":
                end = serializers.DateTimeField().run_validation(request.data.get("discharged_at"))
                if not row.admitted_at <= end <= timezone.now():
                    raise ValidationError("Choose a discharge time between admission and now.")
                row.discharged_at = end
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
                row.approved_by, row.status = request.user, "APPROVED"
            elif action == "CANCEL" and row.status in {"PROPOSED", "APPROVED"}:
                row.status = "CANCELLED"
            else:
                raise ValidationError("A different administrator must approve a proposed duty.")
        elif resource == "prescriptions":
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
        else:
            raise ValidationError("This resource has no mutable workflow.")
        row.version += 1
        row.save()
        audit(request, row, "administration." + action.lower())
        return Response(record_row(row, request, resource))
