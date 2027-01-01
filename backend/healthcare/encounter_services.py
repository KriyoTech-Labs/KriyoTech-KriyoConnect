"""Shared admission rules for administration and the outpatient queue console."""
from django.utils import timezone
from rest_framework.exceptions import ValidationError


def validate_admission(data):
    from .delivery_models import HealthcareEncounter
    from .hospital_workflows import assert_bed_ready
    if data["admitted_at"] > timezone.now() or (data["kind"] == "IPD") != bool(data.get("bed")):
        raise ValidationError("IPD requires a bed; OPD does not. Admission cannot be in the future.")
    bed = data.get("bed")
    if bed and (not bed.active or HealthcareEncounter.objects.filter(bed=bed, discharged_at__isnull=True).exists()):
        raise ValidationError("The bed is inactive or occupied.")
    if bed:
        assert_bed_ready(bed)


def outpatient_for_queue(request, ticket, encounter_id=None):
    from .administration_api import consent
    from .delivery_models import HealthcareEncounter
    from .hospital_extended_workflows import patient_group
    consent(ticket.patient, "CLINICAL")
    rows = HealthcareEncounter.objects.select_for_update().filter(patient_id__in=patient_group(ticket.patient),
        branch=ticket.branch, department=ticket.department, kind="OPD", discharged_at__isnull=True)
    if encounter_id:
        from django.shortcuts import get_object_or_404
        return get_object_or_404(rows, pk=encounter_id)
    matches = list(rows.order_by("pk")[:2])
    if len(matches) > 1:
        raise ValidationError("Select the intended open OPD encounter; more than one is available.")
    if matches:
        return matches[0]
    data = {"kind": "OPD", "admitted_at": timezone.now(), "bed": None}
    validate_admission(data)
    return HealthcareEncounter.objects.create(branch=ticket.branch, department=ticket.department,
        created_by=request.user, patient=ticket.patient, reference="QUEUE-"+ticket.pk.hex, **data)
