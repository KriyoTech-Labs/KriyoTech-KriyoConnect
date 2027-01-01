"""Synthetic API acceptance for hospital finance and specialist workflows."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
import json
import pytest
from cryptography.fernet import Fernet
from django.utils import timezone
from django.core.files.uploadedfile import SimpleUploadedFile
from accounts.models import Membership
from hr.models import HREmployee
from inventory.models import StockItem, StockLocation, StockBalance, WarehouseLot, WarehouseWork, WarehouseLine, StockMovement
from ledger.models import Account, JournalEntry
from .tests import workspace, client_for  # noqa: F401
from .delivery_models import HealthcareRoleGrant, HealthcarePatient, PatientConsent, HealthcareEncounter, HealthcarePractitioner, HealthcarePrescription
from .models import MedicalAsset
from .hospital_extended_models import HospitalMedicationAdministration, HospitalPatientMoney
from .hospital_workflows import protected

pytestmark = pytest.mark.django_db
ROOT = "/api/v1/healthcare/"


@pytest.fixture
def hospital(workspace, settings, tmp_path):
    settings.ERP_CREDENTIALS_KEY = Fernet.generate_key().decode()
    settings.CLINICAL_PRIVATE_ROOT = str(tmp_path / "clinical")
    tenant, branch, owner, maker = workspace
    tenant.settings = {"healthcare_modules": {"operations": True, "advanced": True, "integrations": True, "intelligence": True}}
    tenant.save(update_fields=["settings"])
    checker, reviewer = client_for(tenant, "FINANCE", branch)
    nurse, nursing = client_for(tenant, "EMPLOYEE", branch)
    store, stock_user = client_for(tenant, "STORE", branch)
    roles = [value for value, _ in HealthcareRoleGrant._meta.get_field("role").choices]
    for user in [maker, reviewer, nursing, stock_user]:
        member = Membership.objects.get(user=user, tenant=tenant)
        for role in roles:
            HealthcareRoleGrant.objects.create(membership=member, branch=branch, department="diagnostics", role=role)
    practitioners = []
    for user, verifier in [(maker, reviewer), (reviewer, maker)]:
        employee = HREmployee.objects.create(tenant=tenant, user=user, first_name="Synthetic", last_name=user.username,
            employee_code=user.username)
        practitioners.append(HealthcarePractitioner.objects.create(branch=branch, department="diagnostics", created_by=user,
            employee=employee, specialty="Synthetic acceptance", license_reference="TEST-LICENSE", license_expires=timezone.localdate()+timedelta(days=365), verified_by=verifier))
    patient = HealthcarePatient.objects.create(branch=branch, department="diagnostics", created_by=maker,
        reference="SYNTHETIC-PATIENT", encrypted_details=protected({"display_name": "Synthetic patient"}))
    for purpose, _ in PatientConsent._meta.get_field("purpose").choices:
        PatientConsent.objects.create(branch=branch, department="diagnostics", created_by=maker, patient=patient,
            purpose=purpose, reference="SYNTHETIC-CONSENT", granted=True, expires_on=timezone.localdate()+timedelta(days=30))
    encounter = HealthcareEncounter.objects.create(branch=branch, department="diagnostics", created_by=maker,
        patient=patient, kind="OPD", admitted_at=timezone.now()-timedelta(days=1), reference="TEST-ENCOUNTER")
    data = SimpleNamespace(tenant=tenant, branch=branch, owner=owner, maker=maker, checker=checker, reviewer=reviewer,
        nurse=nurse, store=store, stock_user=stock_user, nursing=nursing, practitioner=practitioners[0], patient=patient, encounter=encounter)
    data.base = {"patient": str(patient.pk), "encounter": str(encounter.pk)}
    data.scope = {"branch": branch, "department": "diagnostics", "created_by": maker}
    return data


def create(h, resource, body, client=None):
    response = (client or h.owner).post(ROOT+"administration/"+resource, {"department": "diagnostics", **body}, format="json")
    assert response.status_code == 201, response.data
    return response.data


def action(h, resource, row, operation, client=None, expected=200, **body):
    client = client or h.owner
    path = ROOT+f"administration/{resource}/{row['id']}"
    current = client.get(path)
    assert current.status_code == 200, current.data
    response = client.patch(path, {"version": current.data["version"], "action": operation, **body}, format="json")
    assert response.status_code == expected, response.data
    return response.data


def configure_finance(h):
    fields = {}
    for key, kind in {"receivable": "ASSET", "cash": "ASSET", "bank": "ASSET", "revenue": "REVENUE", "deposits": "LIABILITY", "tax": "LIABILITY"}.items():
        fields[key] = str(Account.objects.create(tenant=h.tenant, branch=h.branch, code=key, name=key, account_type=kind).pk)
    create(h, "finance-profiles", {"reference": "FINANCE-CONFIG", **fields})


def invoice(h):
    return create(h, "patient-invoices", {**h.base, "reference": "INV-TEST", "issued_on": str(timezone.localdate()), "due_on": str(timezone.localdate()),
        "lines": [{"code": "PACKAGE", "description": "Synthetic package", "kind": "PACKAGE", "quantity": "2.000", "unit_price": "50.00", "discount": "10.00", "tax_amount": "5.00"}]})


def test_patient_accounting_deposit_application_refund_and_independent_posting(hospital):
    h = hospital
    configure_finance(h)
    bill = invoice(h)
    assert str(bill["total"]) == "95.00"
    action(h, "patient-invoices", bill, "APPROVE", expected=403)
    bill = action(h, "patient-invoices", bill, "APPROVE", h.checker)
    shift = create(h, "cash-shifts", {"reference": "SHIFT-1", "opening_amount": "100.00"})
    deposit = create(h, "patient-money", {"patient": h.base["patient"], "kind": "DEPOSIT", "tender": "CASH", "shift": shift["id"],
        "reference": "DEP-1", "amount": "100.00", "recorded_on": str(timezone.localdate())})
    deposit = action(h, "patient-money", deposit, "APPROVE", h.checker)
    application = create(h, "patient-money", {"patient": h.base["patient"], "invoice": bill["id"], "source": deposit["id"], "kind": "APPLY_DEPOSIT",
        "tender": "INTERNAL", "reference": "APPLY-1", "amount": "95.00", "recorded_on": str(timezone.localdate())})
    action(h, "patient-money", application, "APPROVE", h.checker)
    refund = create(h, "patient-money", {"patient": h.base["patient"], "source": deposit["id"], "kind": "REFUND", "tender": "CASH", "shift": shift["id"],
        "reference": "REFUND-1", "amount": "5.00", "recorded_on": str(timezone.localdate())})
    action(h, "patient-money", refund, "APPROVE", h.checker)
    over = h.owner.post(ROOT+"administration/patient-money", {"department": "diagnostics", "patient": h.base["patient"], "source": deposit["id"],
        "kind": "REFUND", "tender": "BANK", "reference": "OVER-REFUND", "amount": "0.01", "recorded_on": str(timezone.localdate())}, format="json")
    assert over.status_code == 400
    closed = action(h, "cash-shifts", shift, "CLOSE", counted_amount="195.00", reference="CASH-COUNT")
    assert str(closed["expected_amount"]) == "195.00"
    action(h, "cash-shifts", closed, "RECONCILE", h.checker, reference="INDEPENDENT-COUNT")
    assert h.owner.get(ROOT+f"hospital/patient-invoices/{bill['id']}/document").status_code == 200
    assert JournalEntry.objects.filter(source_object_type="hospitalpatientmoney", status="POSTED").count() == 3
    assert all(row.total_debit == row.total_credit for row in JournalEntry.objects.filter(source_object_type__startswith="hospital"))


def test_invoice_credit_and_financial_scope(hospital):
    h = hospital
    configure_finance(h)
    bill = action(h, "patient-invoices", invoice(h), "APPROVE", h.checker)
    credited = action(h, "patient-invoices", bill, "CREDIT_FULL", h.checker, reference="CREDIT-REVIEW")
    assert credited["status"] == "CREDITED"
    denied = h.nurse.get(ROOT+"administration/patient-invoices")
    assert denied.status_code == 403 or denied.data.get("count") == 0, denied.data
    assert h.owner.get(ROOT+"reports?report=hospital-invoices&export=csv").status_code == 200


def medication_setup(h):
    item = StockItem.objects.create(tenant=h.tenant, branch=h.branch, code="MED-1", name="Synthetic medicine", expiry_tracking=True)
    site = StockLocation.objects.create(tenant=h.tenant, branch=h.branch, code="WARD", name="Ward", location_type="WAREHOUSE")
    work = WarehouseWork.objects.create(tenant=h.tenant, branch=h.branch, site=site, kind="OUTBOUND", status="CLOSED", reference="DISPENSED-1", created_by=h.maker)
    WarehouseLine.objects.create(work=work, item=item, quantity=5, actual=5, batch="MED-BATCH", expiry=timezone.localdate()+timedelta(days=30))
    prescription = HealthcarePrescription.objects.create(**h.scope, patient=h.patient, practitioner=h.practitioner, item=item, quantity=5,
        expires_on=timezone.localdate()+timedelta(days=3), reference="RX-1", status="DISPENSED", warehouse_work=work)
    plan = create(h, "medication-plans", {**h.base, "practitioner": str(h.practitioner.pk), "prescription": str(prescription.pk), "reference": "PLAN-1",
        "witness_required": True, "content": "Synthetic practitioner-authorized administration instruction and allergy review evidence"})
    return plan, work, item


def test_medication_witness_replay_and_dispensed_quantity_cap(hospital):
    h = hospital
    plan, work, item = medication_setup(h)
    now = timezone.now()
    payload = {**h.base, "plan": plan["id"], "reference": "MAR-1", "scheduled_at": (now-timedelta(minutes=2)).isoformat(), "recorded_at": now.isoformat(),
        "outcome": "GIVEN", "quantity": "3.000", "content": "Synthetic recorded administration"}
    recorded = create(h, "medication-administrations", payload, h.nurse)
    action(h, "medication-administrations", recorded, "WITNESS", h.nurse, expected=403, content="Self witness blocked")
    action(h, "medication-administrations", recorded, "WITNESS", h.checker, content="Independent bedside witness")
    excessive = h.nurse.post(ROOT+"administration/medication-administrations", {"department": "diagnostics", **payload,
        "reference": "MAR-2", "scheduled_at": (now-timedelta(minutes=1)).isoformat()}, format="json")
    assert excessive.status_code == 400
    duplicate = h.nurse.post(ROOT+"administration/medication-administrations", {"department": "diagnostics", **payload}, format="json")
    assert duplicate.status_code == 400
    assert HospitalMedicationAdministration.objects.count() == 1
    stopped = action(h, "medication-plans", plan, "STOP", content="Plan complete")
    assert stopped["status"] == "STOPPED"


@pytest.mark.parametrize("specialty", ["MATERNITY", "NEONATAL", "DIALYSIS", "ONCOLOGY", "EMERGENCY"])
def test_specialist_episode_requires_independent_approval_and_records_history(hospital, specialty):
    h = hospital
    now = timezone.now()
    episode = create(h, "specialist-episodes", {**h.base, "practitioner": str(h.practitioner.pk), "specialty": specialty,
        "starts_at": (now-timedelta(minutes=5)).isoformat(), "ends_at": (now+timedelta(hours=1)).isoformat(), "reference": "SPECIALIST-1", "content": "Synthetic local protocol and practitioner plan"})
    action(h, "specialist-episodes", episode, "APPROVE", expected=403, content="Self approval")
    episode = action(h, "specialist-episodes", episode, "APPROVE", h.checker, content="Independent protocol review")
    episode = action(h, "specialist-episodes", episode, "START", content="Readiness attestation")
    episode = action(h, "specialist-episodes", episode, "RECORD", h.nurse, content="Human-entered monitoring record")
    episode = action(h, "specialist-episodes", episode, "COMPLETE", content="Treating practitioner completion")
    assert episode["status"] == "COMPLETED"
    assert len(episode["event_history"]) == 4


def test_blood_screening_crossmatch_and_issue_traceability(hospital):
    h = hospital
    donor = create(h, "blood-donors", {"reference": "DONOR-1", "consent_reference": "DONOR-CONSENT", "content": "Synthetic donor identity and eligibility record"}, h.store)
    item = StockItem.objects.create(tenant=h.tenant, branch=h.branch, code="BLOOD", name="Synthetic blood unit", expiry_tracking=True)
    hold = StockLocation.objects.create(tenant=h.tenant, branch=h.branch, code="HOLD", name="Blood quarantine", location_type="QUARANTINE")
    ready = StockLocation.objects.create(tenant=h.tenant, branch=h.branch, code="RELEASED", name="Blood release", location_type="BIN")
    balance = StockBalance.objects.create(tenant=h.tenant, branch=h.branch, stock_item=item, location=hold, quantity_on_hand=1)
    expiry = timezone.localdate()+timedelta(days=2)
    lot = WarehouseLot.objects.create(balance=balance, batch="UNIT-1", expiry=expiry, quantity=1)
    unit = create(h, "blood-units", {"donor": donor["id"], "lot": lot.pk, "reference": "UNIT-1", "component": "RED_CELLS", "blood_group": "O+",
        "collected_at": (timezone.now()-timedelta(hours=1)).isoformat(), "expires_at": (timezone.now()+timedelta(days=1)).isoformat(), "content": "Collection and cold-chain reference"}, h.store)
    unit = action(h, "blood-units", unit, "SCREEN", h.store, screening_passed=True, content="Qualified staff screening evidence")
    action(h, "blood-units", unit, "RELEASE", h.store, expected=403, content="Self release")
    unit = action(h, "blood-units", unit, "RELEASE", content="Independent clinician release")
    issue = create(h, "blood-issues", {**h.base, "unit": unit["id"], "practitioner": str(h.practitioner.pk), "reference": "ISSUE-1", "content": "Patient-specific request"})
    issue = action(h, "blood-issues", issue, "CROSSMATCH", h.store, compatible=True, content="Staff-certified compatible result")
    action(h, "blood-issues", issue, "VERIFY", h.store, expected=403, content="Self verification")
    issue = action(h, "blood-issues", issue, "VERIFY", h.checker, content="Independent compatibility review")
    movement = StockMovement.objects.create(tenant=h.tenant, branch=h.branch, stock_item=item, movement_number="TEST-BLOOD-ISSUE", date=timezone.localdate(),
        movement_type="ISSUE", status="POSTED", quantity=1, unit="PCS", from_location=ready, batch_number="UNIT-1", expiry_date=expiry, reference_number="ISSUE-1")
    issue = action(h, "blood-issues", issue, "ISSUE", h.store, stock_movement=str(movement.pk), content="Released stock handover evidence")
    issue = action(h, "blood-issues", issue, "TRANSFUSE", h.nurse, content="Human-recorded bedside transfusion evidence")
    assert issue["status"] == "TRANSFUSED"


def test_shared_erp_posting_cannot_bypass_blood_screening_or_repeat_unit_issue(hospital):
    from .hospital_extended_models import HospitalBloodDonor, HospitalBloodUnit, HospitalBloodIssue
    from rest_framework.exceptions import ValidationError
    h = hospital
    item = StockItem.objects.create(tenant=h.tenant, branch=h.branch, code="CONTROLLED-BLOOD", name="Controlled synthetic blood", expiry_tracking=True)
    location = StockLocation.objects.create(tenant=h.tenant, branch=h.branch, code="BLOOD-STORE", name="Released blood store", location_type="BIN")
    balance = StockBalance.objects.create(tenant=h.tenant, branch=h.branch, stock_item=item, location=location, quantity_on_hand=1, quantity_available=1)
    lot = WarehouseLot.objects.create(balance=balance, batch="CONTROLLED-UNIT", expiry=timezone.localdate()+timedelta(days=2), quantity=1)
    donor = HospitalBloodDonor.objects.create(**h.scope, reference="CONTROLLED-DONOR", consent_reference="SYNTHETIC-CONSENT", encrypted_content=protected({"initial": "Synthetic donor"}))
    unit = HospitalBloodUnit.objects.create(**h.scope, donor=donor, lot=lot, reference=lot.batch, component="RED_CELLS", blood_group="O+",
        collected_at=timezone.now()-timedelta(hours=1), expires_at=timezone.now()+timedelta(days=1), encrypted_content=protected({"initial": "Screening evidence pending"}))
    posted = StockMovement.objects.create(tenant=h.tenant, branch=h.branch, stock_item=item, movement_number="CONTROLLED-ISSUE", date=timezone.localdate(),
        movement_type="ISSUE", quantity=1, unit="PCS", from_location=location, batch_number=unit.reference, expiry_date=lot.expiry, reference_number="CONTROLLED-REQUEST")
    with pytest.raises(ValidationError):
        posted.post(h.stock_user)
    balance.refresh_from_db()
    assert balance.quantity_on_hand == 1
    unit.status, unit.screened_by, unit.released_by = "AVAILABLE", h.stock_user, h.reviewer
    unit.save()
    HospitalBloodIssue.objects.create(**h.scope, patient=h.patient, encounter=h.encounter, practitioner=h.practitioner, unit=unit,
        reference="CONTROLLED-REQUEST", status="VERIFIED", crossmatched_by=h.stock_user, verified_by=h.reviewer, encrypted_content=protected({"initial": "Independent compatibility evidence"}))
    posted.post(h.stock_user)
    balance.refresh_from_db()
    assert balance.quantity_on_hand == 0
    duplicate = StockMovement.objects.create(tenant=h.tenant, branch=h.branch, stock_item=item, movement_number="CONTROLLED-REPEAT", date=timezone.localdate(),
        movement_type="ISSUE", quantity=1, unit="PCS", from_location=location, batch_number=unit.reference, expiry_date=lot.expiry, reference_number="CONTROLLED-REQUEST")
    with pytest.raises(ValidationError):
        duplicate.post(h.stock_user)
    balance.refresh_from_db()
    assert balance.quantity_on_hand == 0


def test_observation_encryption_consent_and_schema_integrity(hospital):
    h = hospital
    observation = create(h, "observations", {**h.base, "reference": "OBS-1", "recorded_at": timezone.now().isoformat(),
        "content": json.dumps({"source_reference": "SYNTHETIC-DEVICE", "pulse_per_min": "80.00"})}, h.nurse)
    assert observation["evidence"]["initial"]["pulse_per_min"] == "80.00"
    from .hospital_extended_models import HospitalObservation
    assert "SYNTHETIC-DEVICE" not in HospitalObservation.objects.get(pk=observation["id"]).encrypted_content
    for resource in ["practitioners", "duties", "ambulance-dispatches", "finance-profiles", "patient-invoices", "medication-administrations"]:
        assert h.owner.get(ROOT+f"administration/{resource}?schema=1").status_code == 200
    PatientConsent.objects.create(**h.scope, patient=h.patient, purpose="CLINICAL", reference="WITHDRAW", granted=False, expires_on=timezone.localdate())
    assert h.nurse.get(ROOT+f"administration/observations/{observation['id']}").status_code == 404
    assert h.nurse.get(ROOT+"hospital/overview").status_code == 200


def test_private_clinical_upload_and_revoked_consent(hospital, monkeypatch):
    from .test_tariffs_documents import pdf_bytes
    h = hospital
    monkeypatch.setattr("contracts.document_api.scan_receipt", lambda *args, **kwargs: True)
    upload = h.nurse.post(ROOT+"hospital/documents", {**h.base, "reference": "CLINICAL-EVIDENCE", "file": SimpleUploadedFile("synthetic.pdf", pdf_bytes(), "application/pdf")}, format="multipart")
    assert upload.status_code == 201, upload.data
    path = ROOT+f"hospital/documents/{upload.data['id']}/download"
    response = h.nurse.get(path)
    assert response.status_code == 200
    assert b"".join(response.streaming_content)
    PatientConsent.objects.create(**h.scope, patient=h.patient, purpose="CLINICAL", reference="WITHDRAW", granted=False, expires_on=timezone.localdate())
    assert h.nurse.get(path).status_code == 404


def test_cssd_independent_release_and_used_tray_reprocessing(hospital):
    h = hospital
    equipment = MedicalAsset.objects.create(branch=h.branch, department="diagnostics", name="Synthetic sterilizer", category="Sterilizer", serial_number="STER-1", asset_tag="STER-1")
    tray = create(h, "sterile-trays", {"reference": "TRAY-1", "content": "Instrument serial manifest"}, h.store)
    cycle = create(h, "sterilization-cycles", {"tray": tray["id"], "equipment": str(equipment.pk), "reference": "CYCLE-1", "content": "Recorded cycle manifest"}, h.store)
    cycle = action(h, "sterilization-cycles", cycle, "CLEAN", h.store, content="Cleaning evidence")
    cycle = action(h, "sterilization-cycles", cycle, "PROCESS", h.store, content="Cycle and indicator evidence")
    expiry = (timezone.now()+timedelta(days=1)).isoformat()
    action(h, "sterilization-cycles", cycle, "RELEASE", h.store, expected=403, expires_at=expiry, content="Self release")
    cycle = action(h, "sterilization-cycles", cycle, "RELEASE", h.checker, expires_at=expiry, content="Independent indicator review")
    theatre = create(h, "theatres", {"code": "OT-1", "name": "Synthetic theatre", "active": True})
    surgery = create(h, "surgeries", {**h.base, "practitioner": str(h.practitioner.pk), "theatre": theatre["id"], "procedure": "Synthetic procedure", "reference": "SURGERY-1",
        "starts_at": (timezone.now()+timedelta(hours=1)).isoformat(), "ends_at": (timezone.now()+timedelta(hours=2)).isoformat()})
    cycle = action(h, "sterilization-cycles", cycle, "ISSUE", h.store, surgery=surgery["id"], content="Instrument handover")
    assert cycle["status"] == "ISSUED"
    tray = action(h, "sterile-trays", tray, "SOIL", h.store, content="Returned soiled manifest")
    assert tray["status"] == "DIRTY"


def test_ambulance_mortuary_diet_and_waste_workflows(hospital):
    from fleet_vehicles.models import FleetVehicle
    h = hospital
    vehicle = FleetVehicle.objects.create(tenant=h.tenant, branch=h.branch, registration_number="TEST-AMB-1", normalized_registration="TESTAMB1")
    dispatch = create(h, "ambulance-dispatches", {**h.base, "vehicle": str(vehicle.pk), "employee": str(h.practitioner.employee_id), "reference": "DISPATCH-1",
        "starts_at": timezone.now().isoformat(), "ends_at": (timezone.now()+timedelta(hours=1)).isoformat(), "content": "Qualified crew and route instructions"})
    for step in ["DISPATCH", "ARRIVE", "TRANSPORT", "COMPLETE"]:
        dispatch = action(h, "ambulance-dispatches", dispatch, step, content="Human-recorded transport milestone")
    assert dispatch["status"] == "COMPLETED"
    mortuary = create(h, "mortuary-cases", {**h.base, "practitioner": str(h.practitioner.pk), "reference": "MORT-1", "custody_reference": "CUSTODY-1",
        "deceased_at": timezone.now().isoformat(), "content": "Synthetic physician-certified death and identification evidence"})
    mortuary = action(h, "mortuary-cases", mortuary, "VERIFY", h.checker, content="Independent physician review")
    mortuary = action(h, "mortuary-cases", mortuary, "ADMIT", h.store, content="Custody identification and location")
    mortuary = action(h, "mortuary-cases", mortuary, "RELEASE", h.store, content="Verified recipient, release authority and handover reference")
    assert mortuary["status"] == "RELEASED"
    diet = create(h, "diet-orders", {**h.base, "practitioner": str(h.practitioner.pk), "reference": "DIET-1", "service_at": (timezone.now()+timedelta(hours=1)).isoformat(), "content": "Practitioner-approved diet and allergy reference"})
    diet = action(h, "diet-orders", diet, "PREPARE", h.store, content="Preparation evidence")
    diet = action(h, "diet-orders", diet, "CANCEL", content="Care plan changed")
    assert diet["status"] == "CANCELLED"
    waste = create(h, "waste-batches", {"reference": "WASTE-1", "category": "Synthetic regulated stream", "quantity": "1.500", "unit": "KG", "content": "Segregation and container identifiers"}, h.store)
    waste = action(h, "waste-batches", waste, "SEAL", h.store, content="Seal identifier and weight")
    waste = action(h, "waste-batches", waste, "HANDOVER", h.store, content="Authorized carrier and disposal manifest")
    assert waste["status"] == "HANDED_OVER"


def test_reviewed_identity_consolidation_preserves_historical_records(hospital):
    h = hospital
    h.encounter.discharged_at = timezone.now()
    h.encounter.save(update_fields=["discharged_at"])
    target = HealthcarePatient.objects.create(**h.scope, reference="CANONICAL-PATIENT", encrypted_details=protected({"display_name": "Synthetic identity"}))
    PatientConsent.objects.create(**h.scope, patient=target, purpose="ADMINISTRATION", reference="IDENTITY-CONSENT", granted=True, expires_on=timezone.localdate()+timedelta(days=1))
    review = create(h, "patient-identity-links", {"source_patient": str(h.patient.pk), "target_patient": str(target.pk), "reference": "IDENTITY-REVIEW", "content": "Verified identity evidence"})
    action(h, "patient-identity-links", review, "CONFIRM", expected=403, content="Self review")
    review = action(h, "patient-identity-links", review, "CONFIRM", h.checker, content="Independent identity evidence review")
    assert review["status"] == "CONFIRMED"
    h.encounter.refresh_from_db()
    assert h.encounter.patient_id == h.patient.pk
    duplicate = h.owner.post(ROOT+"administration/encounters", {"department": "diagnostics", "patient": str(h.patient.pk), "kind": "OPD", "admitted_at": timezone.now().isoformat(), "reference": "DUPLICATE-ADMISSION"}, format="json")
    assert duplicate.status_code == 400


def test_identity_consolidation_moves_portal_and_applies_latest_consent_to_alias_history(hospital):
    from .delivery_models import HealthcareAppointment
    h = hospital
    configure_finance(h)
    deposit = create(h, "patient-money", {"patient": h.base["patient"], "kind": "DEPOSIT", "tender": "BANK", "reference": "ALIAS-DEPOSIT",
        "amount": "100.00", "recorded_on": str(timezone.localdate())})
    deposit = action(h, "patient-money", deposit, "APPROVE", h.checker)
    h.patient.portal_user = h.nursing
    h.patient.save(update_fields=["portal_user"])
    entry = create(h, "chart-entries", {**h.base, "practitioner": str(h.practitioner.pk), "kind": "NOTE", "reference": "ALIAS-NOTE",
        "recorded_at": timezone.now().isoformat(), "content": "Synthetic historical signed entry"})
    action(h, "chart-entries", entry, "SIGN")
    h.encounter.discharged_at = timezone.now()
    h.encounter.save(update_fields=["discharged_at"])
    HealthcareAppointment.objects.create(**h.scope, patient=h.patient, practitioner=h.practitioner, starts_at=timezone.now()-timedelta(hours=2),
        ends_at=timezone.now()-timedelta(hours=1), status="COMPLETED", reference="ALIAS-HISTORICAL-APPOINTMENT")
    target = HealthcarePatient.objects.create(**h.scope, reference="CANONICAL-PORTAL", encrypted_details=protected({"display_name": "Synthetic identity"}))
    for purpose in ["ADMINISTRATION", "CLINICAL"]:
        PatientConsent.objects.create(**h.scope, patient=target, purpose=purpose, reference="CANONICAL-CONSENT", granted=True, expires_on=timezone.localdate()+timedelta(days=1))
    review = create(h, "patient-identity-links", {"source_patient": str(h.patient.pk), "target_patient": str(target.pk), "reference": "ALIAS-PORTAL-REVIEW", "content": "Verified identity evidence"})
    action(h, "patient-identity-links", review, "CONFIRM", h.checker, content="Independent identity review")
    target.refresh_from_db()
    h.patient.refresh_from_db()
    assert target.portal_user_id == h.nursing.pk and h.patient.portal_user_id is None
    bill = create(h, "patient-invoices", {"patient": str(target.pk), "encounter": h.base["encounter"], "reference": "CANONICAL-INVOICE",
        "issued_on": str(timezone.localdate()), "due_on": str(timezone.localdate()), "lines": [{"code": "SERVICE", "description": "Historical encounter charge", "quantity": "1.000", "unit_price": "100.00"}]})
    bill = action(h, "patient-invoices", bill, "APPROVE", h.checker)
    allocation = create(h, "patient-money", {"patient": str(target.pk), "invoice": bill["id"], "source": deposit["id"], "kind": "APPLY_DEPOSIT",
        "tender": "INTERNAL", "reference": "CANONICAL-ALLOCATION", "amount": "100.00", "recorded_on": str(timezone.localdate())})
    action(h, "patient-money", allocation, "APPROVE", h.checker)
    portal = h.nurse.get(ROOT+"portal")
    assert portal.status_code == 200
    assert any(row["reference"] == "ALIAS-HISTORICAL-APPOINTMENT" and row["patient"] == target.pk for row in portal.data["appointments"])
    assert any(row["reference"] == "ALIAS-DEPOSIT" and row["patient"] == target.pk for row in portal.data["patient_transactions"])
    PatientConsent.objects.create(**h.scope, patient=target, purpose="CLINICAL", reference="CANONICAL-WITHDRAWAL", granted=False, expires_on=timezone.localdate())
    assert h.owner.get(ROOT+f"administration/chart-entries/{entry['id']}").status_code == 404


def test_signed_chart_addenda_and_staff_entered_emergency_queue(hospital):
    h = hospital
    entry = create(h, "chart-entries", {**h.base, "practitioner": str(h.practitioner.pk), "kind": "NOTE", "reference": "NOTE-1",
        "recorded_at": timezone.now().isoformat(), "content": "Synthetic authored note"})
    assert h.checker.get(ROOT+f"administration/chart-entries/{entry['id']}").status_code == 404
    entry = action(h, "chart-entries", entry, "SIGN")
    action(h, "chart-entries", entry, "EDIT_DRAFT", expected=403, content="Cannot overwrite signed evidence")
    addendum = create(h, "chart-entries", {**h.base, "practitioner": str(h.practitioner.pk), "kind": "NOTE", "parent": entry["id"],
        "reference": "NOTE-ADDENDUM", "recorded_at": timezone.now().isoformat(), "content": "Synthetic append-only correction"})
    action(h, "chart-entries", addendum, "SIGN")
    assert h.owner.get(ROOT+f"administration/chart-entries/{entry['id']}").data["content"] == "Synthetic authored note"
    exported = h.owner.get(ROOT+f"hospital/chart-entries/{entry['id']}/document")
    assert exported.status_code == 200 and exported["Cache-Control"] == "private, no-store"
    triage = create(h, "chart-entries", {**h.base, "kind": "TRIAGE", "triage_priority": "URGENT", "reference": "TRIAGE-1",
        "recorded_at": timezone.now().isoformat(), "content": "Qualified staff selected priority"}, h.nurse)
    action(h, "chart-entries", triage, "SIGN", h.nurse)
    queue = h.nurse.get(ROOT+"hospital/emergency")
    assert queue.status_code == 200 and queue.data["results"][0]["staff_assigned_priority"] == "URGENT"


def test_radiology_schedule_independent_verification_and_portal_release(hospital, monkeypatch):
    h = hospital
    room = create(h, "radiology-rooms", {"code": "RAD-1", "name": "Synthetic room", "modality": "XRAY", "active": True})
    order = create(h, "radiology-orders", {**h.base, "practitioner": str(h.practitioner.pk), "modality": "XRAY", "procedure": "Synthetic imaging", "reference": "RAD-ORDER-1"})
    start = timezone.now()+timedelta(minutes=1)
    order = action(h, "radiology-orders", order, "SCHEDULE", h.store, room=room["id"], starts_at=start.isoformat(), ends_at=(start+timedelta(minutes=30)).isoformat())
    action(h, "radiology-orders", order, "ACQUIRE", h.store, expected=400, reference="EARLY")
    monkeypatch.setattr("healthcare.hospital_workflows.timezone.now", lambda: start+timedelta(minutes=2))
    order = action(h, "radiology-orders", order, "ACQUIRE", h.store, reference="ACQUISITION-EVIDENCE")
    order = action(h, "radiology-orders", order, "REPORT", h.store, content="Synthetic qualified staff report")
    order = action(h, "radiology-orders", order, "VERIFY", h.checker)
    assert h.checker.get(ROOT+f"hospital/radiology-orders/{order['id']}/document").status_code == 200
    h.patient.portal_user = h.nursing
    h.patient.save(update_fields=["portal_user"])
    portal = h.nurse.get(ROOT+"portal")
    assert portal.status_code == 200
    assert portal.data["hospital_reports"][0]["content"] == "Synthetic qualified staff report"


def test_bed_turnover_blocks_readmission_until_independent_release(hospital):
    h = hospital
    bed = create(h, "beds", {"ward": "Synthetic ward", "room": "1", "code": "BED-1", "active": True})
    admission = create(h, "encounters", {"patient": h.base["patient"], "kind": "IPD", "bed": bed["id"], "admitted_at": timezone.now().isoformat(), "reference": "ADMISSION-1"})
    action(h, "encounters", admission, "DISCHARGE", discharged_at=timezone.now().isoformat())
    turn = h.store.get(ROOT+"administration/bed-turnovers").data["results"][0]
    turn = action(h, "bed-turnovers", turn, "START_CLEANING", h.store)
    turn = action(h, "bed-turnovers", turn, "MARK_CLEAN", h.store, reference="CLEAN-EVIDENCE")
    action(h, "bed-turnovers", turn, "RELEASE", h.store, expected=403, reference="SELF-RELEASE")
    rejected = h.owner.post(ROOT+"administration/encounters", {"department": "diagnostics", "patient": h.base["patient"], "kind": "IPD", "bed": bed["id"],
        "admitted_at": timezone.now().isoformat(), "reference": "ADMISSION-BLOCKED"}, format="json")
    assert rejected.status_code == 400
    action(h, "bed-turnovers", turn, "RELEASE", h.checker, reference="INDEPENDENT-RELEASE")
    create(h, "encounters", {"patient": h.base["patient"], "kind": "IPD", "bed": bed["id"], "admitted_at": timezone.now().isoformat(), "reference": "ADMISSION-2"})


def test_all_registered_hospital_schemas_reports_and_default_off_controls(hospital):
    from .administration_api import SPECS
    from .reporting import HOSPITAL_REPORTS
    h = hospital
    for resource in SPECS:
        response = h.owner.get(ROOT+f"administration/{resource}?schema=1")
        assert response.status_code == 200, (resource, response.data)
    for report in HOSPITAL_REPORTS:
        response = h.owner.get(ROOT+f"reports?report={report}&export=csv")
        assert response.status_code == 200, (report, response.data if hasattr(response, "data") else response.content[:200])
    h.tenant.settings["healthcare_modules"]["operations"] = False
    h.tenant.save(update_fields=["settings"])
    assert h.owner.get(ROOT+"hospital/overview").status_code == 403
    assert h.owner.get(ROOT+"administration/blood-units").status_code == 403


def test_reference_directory_search_reaches_records_beyond_initial_hints(hospital):
    h = hospital
    HealthcarePatient.objects.bulk_create([HealthcarePatient(**h.scope, reference=f"DIRECTORY-{index:03}", encrypted_details=h.patient.encrypted_details) for index in range(110)])
    result = h.owner.get(ROOT+"administration/reference-options?resource=observations&field=patient&search=DIRECTORY-109")
    assert result.status_code == 200, result.data
    assert result.data["count"] == 1 and result.data["results"][0]["label"] == "DIRECTORY-109"
    denied = h.owner.get(ROOT+"administration/reference-options?resource=observations&field=reference")
    assert denied.status_code == 400


def test_hospital_reminders_are_generic_idempotent_and_follow_current_access(hospital):
    from .tasks import send_hospital_work_reminders
    from .hospital_models import HospitalCareTask
    from notifications.models import Notification
    h = hospital
    HospitalCareTask.objects.create(**h.scope, patient=h.patient, encounter=h.encounter, kind="NURSING", assignee=Membership.objects.get(user=h.nursing),
        due_at=timezone.now()-timedelta(minutes=1), reference="PRIVATE-PATIENT-TASK", encrypted_instructions=protected({"content": "Private synthetic instruction"}))
    send_hospital_work_reminders()
    send_hospital_work_reminders()
    messages = Notification.objects.filter(recipient=h.nursing, payload__category="healthcare_work")
    assert messages.count() == 1
    assert "PRIVATE-PATIENT-TASK" not in str(messages.first().payload)
    assert "Private synthetic instruction" not in str(messages.first().payload)
    member = Membership.objects.get(user=h.nursing)
    member.is_active = False
    member.save(update_fields=["is_active"])
    HospitalCareTask.objects.create(**h.scope, patient=h.patient, encounter=h.encounter, kind="NURSING", assignee=member,
        due_at=timezone.now()-timedelta(minutes=1), reference="NEW-PRIVATE-TASK", encrypted_instructions=protected({"content": "Private synthetic instruction"}))
    send_hospital_work_reminders()
    assert messages.count() == 1
