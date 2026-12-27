from decimal import Decimal, ROUND_HALF_UP

from rest_framework.exceptions import ValidationError

from .models import Contract, ContractStatus, InsurerTariffMapping
from .services import contract_terms


def validate_insurer_terms(contract, rates=None, expiry=None):
    if not contract.insurer_id:
        return
    from healthcare.claim_models import InsuranceProvider
    insurer = InsuranceProvider.objects.select_for_update().get(pk=contract.insurer_id)
    if insurer.tenant_id != contract.tenant_id or not insurer.active or insurer.kind != "INSURER":
        raise ValidationError("The contract requires an active insurer in this workspace.")
    mappings = list(contract.tariff_mappings.all())
    if not mappings:
        raise ValidationError("Map at least one service before submitting an insurer contract.")
    keys = {(row["item_code"], row["uom"]) for row in rates} if rates is not None else set(
        contract.rates.values_list("item_code", "uom"))
    if any((row.item_code, row.uom) not in keys for row in mappings):
        raise ValidationError("The replacement schedule must retain every mapped item and unit.")
    end = max([expiry or contract.expiry_date] + list(contract.amendments.filter(
        status=ContractStatus.APPROVED).values_list("expiry_date", flat=True)))
    services = {(row.service_code, row.service_unit) for row in mappings}
    others = Contract.objects.filter(insurer_id=contract.insurer_id, branch_id=contract.branch_id,
        department=contract.department, status=ContractStatus.APPROVED, approved_by__isnull=False).exclude(pk=contract.pk)
    for other in others.prefetch_related("tariff_mappings", "amendments"):
        other_end = max([other.expiry_date] + [row.expiry_date for row in other.amendments.all() if row.status == ContractStatus.APPROVED])
        if (other.effective_date <= end and contract.effective_date <= other_end
            and services.intersection((row.service_code, row.service_unit) for row in other.tariff_mappings.all())):
            raise ValidationError("An approved tariff already covers this insurer, branch, department, service and period.")


def resolve_tariff(claim, frozen=True):
    if not claim.tariff_service_code or not claim.tariff_quantity or claim.tariff_quantity <= 0:
        return None
    if frozen and claim.status == "SUBMITTED":
        submitted = claim.activity.filter(action="SUBMIT").order_by("-pk").first()
        if submitted:
            return submitted.detail.get("submitted_evidence", {}).get("tariff")
    policy = claim.policy
    rows = InsurerTariffMapping.objects.filter(service_code=claim.tariff_service_code, service_unit=claim.tariff_unit,
        contract__tenant_id=policy.branch.tenant_id, contract__branch_id=policy.branch_id,
        contract__department=policy.department, contract__insurer_id=policy.insurer_id,
        contract__status=ContractStatus.APPROVED, contract__approved_by__isnull=False).select_related("contract").prefetch_related(
            "contract__rates", "contract__amendments")
    choices = []
    for mapping in rows:
        contract = mapping.contract
        terms = contract_terms(contract, claim.service_date)
        if not (terms["effective_date"] and terms["expiry_date"] and terms["effective_date"] <= claim.service_date <= terms["expiry_date"]):
            continue
        rate = next((row for row in terms["rates"] if (row["item_code"], row["uom"]) == (mapping.item_code, mapping.uom)), None)
        if rate is None:
            continue
        total = (Decimal(rate["unit_rate"]) * claim.tariff_quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        choices.append({"mapping": mapping.pk, "contract": str(contract.pk), "contract_number": contract.contract_number,
            "contract_version": contract.version, "amendment": terms["amendment"], "currency": contract.currency,
            "service_code": claim.tariff_service_code, "unit": claim.tariff_unit, "quantity": str(claim.tariff_quantity),
            "unit_rate": rate["unit_rate"], "expected": str(total)})
    return choices[0] if len(choices) == 1 else None
