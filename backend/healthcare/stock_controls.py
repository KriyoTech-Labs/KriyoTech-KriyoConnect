"""Apply blood-bank authorization at the shared ERP posting boundary."""
from django.utils import timezone
from rest_framework.exceptions import ValidationError


def validate_blood_posting(movement, actor):
    from .hospital_extended_models import HospitalBloodUnit, HospitalBloodIssue
    from .delivery_models import HealthcareRoleGrant
    from accounts.models import Membership, BranchMembership
    from tenants.models import Branch
    from .models import DepartmentScope
    inbound = {"GRN_RECEIPT", "PURCHASE_RECEIPT", "TRANSFER_IN", "RETURN_IN", "PRODUCTION_IN", "ADJUSTMENT_IN", "OPENING_STOCK", "TRANSFER_OUT", "TRANSFER"}
    if movement.movement_type in inbound:
        return
    units = HospitalBloodUnit.objects.filter(branch__tenant_id=movement.tenant_id, lot__balance__stock_item_id=movement.stock_item_id)
    if not units.exists():
        return
    branch_id = movement.branch_id or (movement.from_location.branch_id if movement.from_location_id else None)
    unit = units.filter(branch_id=branch_id, reference=movement.batch_number).first()
    if not unit or movement.branch_id != unit.branch_id or movement.client_id:
        raise ValidationError("Tracked blood stock requires a registered, branch-matched unit and explicit batch.")
    Branch.objects.select_for_update().get(pk=unit.branch_id)
    unit = HospitalBloodUnit.objects.select_for_update().select_related("donor", "lot").get(pk=unit.pk)
    if (movement.quantity != 1 or movement.expiry_date != unit.lot.expiry or not movement.from_location_id
        or movement.from_location.tenant_id != movement.tenant_id or movement.from_location.branch_id != unit.branch_id):
        raise ValidationError("Post exactly one labelled blood unit with its recorded expiry and an authorized source location.")
    from inventory.models import StockBalance
    if not StockBalance.objects.filter(tenant_id=movement.tenant_id, branch_id=unit.branch_id, stock_item_id=movement.stock_item_id,
        client__isnull=True, location_id=movement.from_location_id, quantity_available__gte=1).exists():
        raise ValidationError("The source has no available blood-unit stock to post.")
    member = Membership.objects.filter(tenant_id=movement.tenant_id, user=actor, is_active=True, user__is_active=True,
        role__in=["OWNER", "FINANCE", "STORE"]).first()
    if not member or not HealthcareRoleGrant.objects.filter(membership=member, branch_id=unit.branch_id, department=unit.department, role="BLOOD_BANK").exists():
        raise ValidationError("Blood-stock posting requires current ERP warehouse and blood-bank authorization.")
    if member.branch_scope_enabled and not BranchMembership.objects.filter(membership=member, branch_id=unit.branch_id, is_active=True).exists():
        raise ValidationError("Blood-stock posting is outside the member's branch scope.")
    scope = DepartmentScope.objects.filter(membership=member).first()
    if scope and not scope.grants.filter(branch_id=unit.branch_id, department=unit.department).exists():
        raise ValidationError("Blood-stock posting is outside the member's department scope.")
    if movement.movement_type in {"WRITE_OFF", "EXPIRY"}:
        if unit.status != "DISCARDED":
            raise ValidationError("Record and review blood-unit discard before its ERP write-off.")
        return
    if movement.movement_type != "ISSUE":
        raise ValidationError("Tracked blood stock must use controlled clinical issue or discard workflows.")
    if unit.status != "AVAILABLE" or unit.donor.status != "REGISTERED" or unit.expires_at <= timezone.now():
        raise ValidationError("The blood unit is not independently released and current.")
    issue = HospitalBloodIssue.objects.filter(unit=unit, status="VERIFIED", verified_by__isnull=False, crossmatched_by__isnull=False,
        reference=movement.reference_number, branch_id=unit.branch_id).select_related("patient").first()
    if not issue or issue.verified_by_id == issue.crossmatched_by_id or movement.quantity != 1 or movement.expiry_date != unit.lot.expiry:
        raise ValidationError("The exact unit needs independently verified patient-specific compatibility before ERP issue.")
    from .administration_api import consent
    consent(issue.patient, "CLINICAL")
    if not movement.from_location_id or movement.from_location.location_type == "QUARANTINE":
        raise ValidationError("A clinical blood issue cannot originate from quarantine.")
    if HospitalBloodIssue.objects.filter(unit=unit, stock_movement__isnull=False).exists():
        raise ValidationError("This blood unit already has an attributed stock issue.")
    from inventory.models import StockMovement
    if StockMovement.objects.filter(tenant_id=movement.tenant_id, branch_id=unit.branch_id, stock_item_id=movement.stock_item_id,
        batch_number=unit.reference, movement_type="ISSUE").exclude(pk=movement.pk).exclude(status__in=["DRAFT", "CANCELLED"]).exists():
        raise ValidationError("This blood unit already has an ERP issue; review it before any further stock posting.")
