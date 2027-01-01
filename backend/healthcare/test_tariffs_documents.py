from datetime import timedelta
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from reportlab.pdfgen import canvas

from audit.models import AuditLog
from contracts.models import Contract, ContractDocument
from hr.receipt_scanning import InfectedReceipt, ReceiptScannerUnavailable
from .claim_models import InsuranceClaim, InsurancePolicy, InsuranceProvider
from .test_contracts import approve_amendment, approved_contract
from .tests import client_for, grant, workspace  # noqa: F401

pytestmark = pytest.mark.django_db
URL = "/api/v1/healthcare/"


def pdf_bytes(text="Synthetic commercial agreement"):
    stream = BytesIO()
    pdf = canvas.Canvas(stream)
    pdf.drawString(30, 750, text)
    pdf.save()
    return stream.getvalue()


def insurer_setup(workspace):
    tenant, branch, owner, user = workspace
    grant(tenant, "healthcare_claims")
    provider = InsuranceProvider.objects.create(tenant=tenant, code="tariff-payer", name="Tariff payer", kind="INSURER")
    today = timezone.localdate()
    policy = InsurancePolicy.objects.create(branch=branch, department="diagnostics", insurer=provider,
        member_reference="QA-MEMBER", policy_reference="QA-POLICY", valid_from=today-timedelta(days=30),
        valid_until=today+timedelta(days=365), verification_reference="QA-VERIFIED")
    finance, _ = client_for(tenant, "FINANCE", branch)
    data = {"contract_number": "QA-INSURER", "title": "Insurer tariff terms", "department": "diagnostics",
        "insurer": str(provider.pk), "effective_date": today-timedelta(days=1), "expiry_date": today+timedelta(days=120),
        "rates": [{"item_code": "SKU-1", "uom": "EA", "unit_rate": "100"}]}
    response = owner.post(URL + "contracts", data, format="json")
    assert response.status_code == 201, response.data
    contract = Contract.objects.get(pk=response.data["id"])
    endpoint = URL + f"contracts/{contract.pk}"
    assert owner.post(endpoint, {"action": "SUBMIT", "version": 1}, format="json").status_code == 400
    mapping = {"version": 1, "service_code": "LAB_SCAN", "service_unit": "EA", "item_code": "SKU-1", "uom": "EA"}
    response = owner.post(endpoint + "/tariff-mappings", mapping, format="json")
    assert response.status_code == 201, response.data
    assert owner.post(endpoint, {"action": "SUBMIT", "version": 2}, format="json").status_code == 200
    assert finance.post(endpoint, {"action": "APPROVE", "version": 3}, format="json").status_code == 200
    contract.refresh_from_db()
    return contract, policy, finance, data


def create_claim(owner, policy, reference, **extra):
    body = {"policy": str(policy.pk), "source_reference": reference, "service_date": timezone.localdate(),
        "billed_amount": "125", "contractual_deduction": "25", "claimed_amount": "100",
        "evidence": {"invoice": "QA-INV", "service": "QA-SVC"},
        "tariff_service_code": "LAB_SCAN", "tariff_unit": "EA", "tariff_quantity": "1"}
    result = owner.post(URL + "insurance/claims", {**body, **extra}, format="json")
    assert result.status_code == 201, result.data
    return result.data["id"]


def test_insurer_tariffs_validate_snapshot_and_amendments(workspace):
    tenant, branch, owner, user = workspace
    contract, policy, finance, _ = insurer_setup(workspace)
    claim = create_claim(owner, policy, "TARIFF-1")
    endpoint = URL + f"insurance/claims/{claim}"
    result = owner.post(endpoint, {"action": "VALIDATE", "version": 1}, format="json")
    assert result.status_code == 200 and result.data["status"] == "READY"
    assert {row["rule_code"] for row in result.data["checks"]} >= {"TARIFF_MAPPING", "TARIFF_NET", "TARIFF_CURRENCY"}
    assert owner.post(endpoint, {"action": "SUBMIT", "version": 2, "reference": "QA-PAYER-SUBMISSION"}, format="json").status_code == 200
    approve_amendment(owner, finance, contract, timezone.localdate())
    detail = owner.get(endpoint).data
    assert detail["tariff"]["expected"] == "100.00"
    assert detail["tariff"]["contract_version"] == 4
    assert all(row["status"] == "PASS" for row in detail["checks"])
    assert InsuranceClaim.objects.get(pk=claim).activity.get(action="SUBMIT").detail["submitted_evidence"]["tariff"]["mapping"]
    new_claim = create_claim(owner, policy, "TARIFF-2")
    checked = owner.post(URL + f"insurance/claims/{new_claim}", {"action": "VALIDATE", "version": 1}, format="json")
    assert checked.data["status"] == "DRAFT"
    assert any(row["rule_code"] == "TARIFF_NET" and row["status"] == "FAIL" for row in checked.data["checks"])
    corrected = create_claim(owner, policy, "TARIFF-3", contractual_deduction="15", claimed_amount="110")
    assert owner.post(URL + f"insurance/claims/{corrected}", {"action": "VALIDATE", "version": 1}, format="json").data["status"] == "READY"
    historical = create_claim(owner, policy, "TARIFF-HISTORY", service_date=timezone.localdate()-timedelta(days=1))
    assert owner.post(URL + f"insurance/claims/{historical}", {"action": "VALIDATE", "version": 1}, format="json").data["status"] == "READY"


def test_tariff_overlap_immutability_missing_mapping_and_scope(workspace):
    tenant, branch, owner, user = workspace
    contract, policy, finance, data = insurer_setup(workspace)
    mapping = {"version": contract.version, "service_code": "LAB_SCAN", "service_unit": "EA", "item_code": "SKU-1", "uom": "EA"}
    assert owner.post(URL + f"contracts/{contract.pk}/tariff-mappings", mapping, format="json").status_code == 400
    second = owner.post(URL + "contracts", {**data, "contract_number": "OVERLAP"}, format="json").data
    assert owner.post(URL + f"contracts/{second['id']}/tariff-mappings", {**mapping, "version": 1}, format="json").status_code == 201
    assert owner.post(URL + f"contracts/{second['id']}", {"action": "SUBMIT", "version": 2}, format="json").status_code == 400
    missing = create_claim(owner, policy, "MISSING-MAPPING", tariff_service_code="UNKNOWN")
    checked = owner.post(URL + f"insurance/claims/{missing}", {"action": "VALIDATE", "version": 1}, format="json")
    assert checked.data["status"] == "DRAFT" and any(row["rule_code"] == "TARIFF_MAPPING" and row["status"] == "FAIL" for row in checked.data["checks"])
    raw = {"policy": str(policy.pk), "source_reference": "INCOMPLETE", "service_date": timezone.localdate(),
           "billed_amount": "125", "contractual_deduction": "25", "claimed_amount": "100", "tariff_service_code": "LAB_SCAN"}
    assert owner.post(URL + "insurance/claims", raw, format="json").status_code == 400
    from tenants.models import Tenant
    other = Tenant.objects.create(name="Other tariff tenant", workspace_key="other-tariffs")
    stranger, _ = client_for(other, "OWNER", other.branches.get(is_default=True))
    grant(other, "healthcare")
    grant(other, "healthcare_claims")
    assert stranger.post(URL + "contracts", data, format="json").status_code == 404
    auditor, _ = client_for(tenant, "AUDITOR", branch)
    assert auditor.post(URL + f"contracts/{second['id']}/tariff-mappings", {**mapping, "version": 2}, format="json").status_code == 403
    contract.currency = "USD"
    contract.save(update_fields=["currency"])
    foreign_currency = create_claim(owner, policy, "FOREIGN-CURRENCY")
    checked = owner.post(URL + f"insurance/claims/{foreign_currency}", {"action": "VALIDATE", "version": 1}, format="json")
    assert checked.data["status"] == "DRAFT" and any(row["rule_code"] == "TARIFF_CURRENCY" and row["status"] == "FAIL" for row in checked.data["checks"])


def upload(owner, endpoint, content, name="signed.pdf", **extra):
    return owner.post(endpoint, {"file": SimpleUploadedFile(name, content, content_type="application/pdf"),
                                "evidence_reference": "QA-SIGNED", **extra}, format="multipart")


def test_private_documents_versions_download_and_current_access(workspace, settings, tmp_path, monkeypatch):
    tenant, branch, owner, user = workspace
    settings.CONTRACTS_PRIVATE_ROOT = tmp_path
    contract, _, finance = approved_contract(workspace)
    monkeypatch.setattr("contracts.document_api.scan_receipt", lambda file: True)
    endpoint = URL + f"contracts/{contract.pk}/documents"
    original = pdf_bytes("Original synthetic terms")
    first = upload(owner, endpoint, original)
    assert first.status_code == 201, first.data
    assert "url" not in first.data and "private_file" not in first.data
    assert first.data["version"] == 1 and first["Cache-Control"] == "private, no-store"
    row = ContractDocument.objects.get(pk=first.data["id"])
    assert row.document.name == "" and row.private_file.path.startswith(str(tmp_path))
    with pytest.raises(ValueError):
        _ = row.private_file.url
    assert upload(owner, endpoint, original).status_code == 400
    amendment = approve_amendment(owner, finance, contract, timezone.localdate())
    second = upload(owner, endpoint, pdf_bytes("Updated signed commercial evidence"), amendment=amendment["id"])
    assert second.status_code == 201 and second.data["version"] == 2
    row.refresh_from_db()
    assert not row.is_current
    legacy = ContractDocument.objects.create(contract=contract, document="legacy/source.pdf", version=99)
    assert len(owner.get(endpoint).data["results"]) == 2
    assert owner.get(endpoint + f"/{legacy.pk}/download").status_code == 404
    download = endpoint + f"/{row.pk}/download"
    response = owner.get(download)
    assert response.status_code == 200 and b"".join(response.streaming_content) == original
    assert response["Content-Disposition"].startswith("attachment;") and response["X-Content-Type-Options"] == "nosniff"
    auditor, _ = client_for(tenant, "AUDITOR", branch)
    response = auditor.get(download)
    assert response.status_code == 200
    assert b"".join(response.streaming_content)
    assert upload(auditor, endpoint, pdf_bytes()).status_code == 403
    from accounts.models import Membership
    membership = Membership.objects.get(tenant=tenant, role="AUDITOR")
    assert owner.put(URL + f"department-access/{membership.pk}", {"restricted": True, "grants": []}, format="json").status_code == 204
    assert auditor.get(download).status_code == 404
    from tenants.models import Tenant
    other = Tenant.objects.create(name="Other document tenant", workspace_key="other-docs")
    stranger, _ = client_for(other, "OWNER")
    grant(other, "healthcare")
    assert stranger.get(download).status_code == 404 and stranger.get(endpoint).status_code == 404
    assert owner.get("/media/" + row.private_file.name).status_code == 404
    from rest_framework.test import APIClient
    assert APIClient().get(download).status_code in {401, 403}
    assert AuditLog.objects.filter(action="contract.document_downloaded", object_id=str(row.pk)).count() == 2


def test_private_uploads_fail_closed_and_cleanup(workspace, settings, tmp_path, monkeypatch):
    settings.CONTRACTS_PRIVATE_ROOT = tmp_path
    _, _, owner, _ = workspace
    contract, _, _ = approved_contract(workspace)
    endpoint = URL + f"contracts/{contract.pk}/documents"
    assert upload(owner, endpoint, b"not a pdf").status_code == 400
    assert upload(owner, endpoint, b"%PDF-" + b"0" * (10 * 1024 * 1024)).status_code == 400
    def unavailable(file):
        raise ReceiptScannerUnavailable()
    monkeypatch.setattr("contracts.document_api.scan_receipt", unavailable)
    assert upload(owner, endpoint, pdf_bytes()).status_code == 503
    def infected(file):
        raise InfectedReceipt()
    monkeypatch.setattr("contracts.document_api.scan_receipt", infected)
    assert upload(owner, endpoint, pdf_bytes()).status_code == 400
    assert not ContractDocument.objects.filter(contract=contract).exists()
    monkeypatch.setattr("contracts.document_api.scan_receipt", lambda file: True)
    def fail_audit(*args, **kwargs):
        raise RuntimeError("Synthetic audit failure")
    monkeypatch.setattr("contracts.document_api.AuditLog.objects.create", fail_audit)
    with pytest.raises(RuntimeError, match="Synthetic audit failure"):
        upload(owner, endpoint, pdf_bytes())
    assert not ContractDocument.objects.filter(contract=contract).exists()
    assert not [path for path in tmp_path.rglob("*") if path.is_file()]
