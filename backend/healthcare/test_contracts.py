from datetime import timedelta

import pytest
from django.utils import timezone

from accounts.models import Membership
from contracts.models import Contract, ContractStatus, ContractVersion
from contracts.services import contract_invoice_checks, contract_terms
from audit.models import AuditLog
from invoices.models import InvoiceLine
from rule_reconciliation.tests_universal import make_invoice, make_po_and_grn, make_vendor
from tenants.models import Branch, Tenant
from .automation import run_rule
from .models import HealthcareAutomation, HealthcareReviewTask, MedicalAsset
from .tests import client_for, grant, workspace

pytestmark = pytest.mark.django_db
URL = "/api/v1/healthcare/"


def prepare(workspace):
    tenant, branch, owner, user = workspace
    vendor = make_vendor(tenant)
    today = timezone.localdate()
    data = {"contract_number": "QA-CONTRACT", "title": "QA supplier agreement", "department": "diagnostics",
            "vendor": vendor.pk, "effective_date": today - timedelta(days=30),
            "expiry_date": today + timedelta(days=10),
            "rates": [{"item_code": "SKU-1", "uom": "EA", "unit_rate": "100"}]}
    result = owner.post(URL + "contracts", data, format="json")
    assert result.status_code == 201, result.data
    return result.data, vendor


def test_contract_approval_invoice_reconciliation_and_renewal(workspace):
    tenant, branch, owner, user = workspace
    finance, checker = client_for(tenant, "FINANCE", branch)
    draft, vendor = prepare(workspace)
    endpoint = URL + f"contracts/{draft['id']}"
    assert owner.post(endpoint, {"action": "SUBMIT", "version": 1}, format="json").status_code == 200
    assert owner.post(endpoint, {"action": "APPROVE", "version": 2}, format="json").status_code == 403
    approved = finance.post(endpoint, {"action": "APPROVE", "version": 2}, format="json")
    assert approved.status_code == 200, approved.data
    assert approved.data["status"] == "APPROVED"
    grant(tenant, "po_grn_matching")
    make_po_and_grn(tenant, vendor)
    invoice = make_invoice(tenant, user, vendor)
    InvoiceLine.objects.filter(invoice=invoice).update(uom="EA")
    response = owner.post(URL + f"procurement/{invoice.pk}",
                          {"department": "diagnostics", "contract": draft["id"]}, format="json")
    assert response.status_code == 201, response.data
    assert all(row["status"] == "PASS" for row in response.data["contract_checks"])
    InvoiceLine.objects.filter(invoice=invoice).update(rate="101")
    denied = owner.post(URL + f"procurement/{invoice.pk}", {"department": "diagnostics"}, format="json")
    assert denied.status_code == 400
    assert any(row["rule_code"] == "CONTRACT_RATE" and row["status"] == "FAIL"
               for row in denied.data["contract_checks"])
    rule = HealthcareAutomation.objects.create(branch=branch, department="diagnostics", name="QA renewal",
        trigger="CONTRACT_EXPIRING", assignee=Membership.objects.get(user=checker), lookahead_days=30)
    assert run_rule(rule.pk) == 1
    assert run_rule(rule.pk) == 0
    assert HealthcareReviewTask.objects.get(rule=rule).source_id == str(draft["id"])


def test_contract_tenant_department_and_dates(workspace):
    tenant, branch, owner, user = workspace
    draft, vendor = prepare(workspace)
    other = Tenant.objects.create(name="Other contracts tenant", workspace_key="other-contracts")
    stranger, _ = client_for(other, "OWNER")
    grant(other, "healthcare")
    assert stranger.get(URL + f"contracts/{draft['id']}").status_code == 404
    restricted, reviewer = client_for(tenant, "FINANCE", branch)
    membership = Membership.objects.get(user=reviewer)
    assert owner.put(URL + f"department-access/{membership.pk}", {
        "restricted": True, "grants": [],
    }, format="json").status_code == 204
    assert restricted.get(URL + f"contracts/{draft['id']}").status_code == 404
    invoice = make_invoice(tenant, user, vendor)
    contract = Contract.objects.get(pk=draft["id"])
    checks = contract_invoice_checks(contract, invoice, "diagnostics")
    assert any(row["rule_code"] == "CONTRACT_APPROVAL" and row["status"] == "FAIL" for row in checks)
    contract.status = ContractStatus.APPROVED
    contract.approved_by = user
    contract.expiry_date = timezone.localdate() - timedelta(days=1)
    contract.save()
    checks = contract_invoice_checks(contract, invoice, "diagnostics")
    assert any(row["rule_code"] == "CONTRACT_PERIOD" and row["status"] == "FAIL" for row in checks)


def approved_contract(workspace):
    tenant, branch, owner, user = workspace
    finance, checker = client_for(tenant, "FINANCE", branch)
    draft, vendor = prepare(workspace)
    endpoint = URL + f"contracts/{draft['id']}"
    assert owner.post(endpoint, {"action": "SUBMIT", "version": 1}, format="json").status_code == 200
    assert finance.post(endpoint, {"action": "APPROVE", "version": 2}, format="json").status_code == 200
    return Contract.objects.get(pk=draft["id"]), vendor, finance


def amendment_payload(contract, day):
    return {"base_version": contract.version, "effective_date": day,
        "expiry_date": day + timedelta(days=120), "reason": "Renew AMC and revise rates",
        "evidence_reference": "QA-SIGNED-AMENDMENT", "rates": [{"item_code": "SKU-1", "uom": "EA", "unit_rate": "110"}]}


def approve_amendment(owner, finance, contract, day):
    endpoint = URL + f"contracts/{contract.pk}/amendments"
    response = owner.post(endpoint, amendment_payload(contract, day), format="json")
    assert response.status_code == 201, response.data
    detail = endpoint + f"/{response.data['id']}"
    assert owner.post(detail, {"action": "SUBMIT", "version": 1}, format="json").status_code == 200
    assert owner.post(detail, {"action": "APPROVE", "version": 2}, format="json").status_code == 403
    result = finance.post(detail, {"action": "APPROVE", "version": 2}, format="json")
    assert result.status_code == 200, result.data
    assert finance.post(detail, {"action": "APPROVE", "version": 2}, format="json").status_code == 400
    return response.data


def test_amendment_preserves_dated_rates_and_rejects_stale_proposals(workspace):
    tenant, branch, owner, user = workspace
    contract, vendor, finance = approved_contract(workspace)
    today = timezone.localdate()
    endpoint = URL + f"contracts/{contract.pk}/amendments"
    stale = owner.post(endpoint, amendment_payload(contract, today + timedelta(days=2)), format="json")
    assert stale.status_code == 201
    approve_amendment(owner, finance, contract, today + timedelta(days=1))
    assert owner.post(endpoint + f"/{stale.data['id']}", {"action": "SUBMIT", "version": 1}, format="json").status_code == 400
    contract.refresh_from_db()
    assert str(contract_terms(contract, today)["rates"][0]["unit_rate"]) == "100.000000"
    assert contract_terms(contract, today + timedelta(days=1))["rates"][0]["unit_rate"] == "110.000000"
    assert contract.version == 4 and ContractVersion.objects.filter(contract=contract, version=3).exists()
    invoice = make_invoice(tenant, user, vendor)
    InvoiceLine.objects.filter(invoice=invoice).update(uom="EA")
    assert all(row["status"] == "PASS" for row in contract_invoice_checks(contract, invoice, "diagnostics"))
    invoice.invoice_date = today + timedelta(days=1)
    assert any(row["rule_code"] == "CONTRACT_RATE" and row["status"] == "FAIL"
               for row in contract_invoice_checks(contract, invoice, "diagnostics"))
    InvoiceLine.objects.filter(invoice=invoice).update(rate="110")
    assert all(row["status"] == "PASS" for row in contract_invoice_checks(contract, invoice, "diagnostics"))
    assert owner.post(endpoint, amendment_payload(contract, today - timedelta(days=1)), format="json").status_code == 400


def test_amc_links_follow_approved_amendments_alerts_and_unlink(workspace):
    tenant, branch, owner, user = workspace
    contract, vendor, finance = approved_contract(workspace)
    today = timezone.localdate()
    asset = MedicalAsset.objects.create(branch=branch, department="diagnostics", name="QA AMC scanner", category="Imaging",
        serial_number="AMC-1", asset_tag="AMC-1", amc_end=today - timedelta(days=1))
    endpoint = URL + f"assets/{asset.pk}/amc"
    payload = {"version": 1, "contract": str(contract.pk), "evidence_reference": "QA-AMC-LINK"}
    linked = owner.patch(endpoint, payload, format="json")
    assert linked.status_code == 200 and linked.data["amc"]["coverage"] == "ACTIVE"
    assert owner.patch(endpoint, payload, format="json").status_code == 400
    alerts = owner.get(URL + "assets/alerts?days=30").data["results"]
    assert next(row for row in alerts if row["asset"] == str(asset.pk) and row["kind"] == "AMC")["status"] == "UPCOMING"
    approve_amendment(owner, finance, contract, today)
    row = owner.get(URL + "assets").data["results"][0]
    assert str(row["amc_end"]) == str(today + timedelta(days=120))
    assert not [row for row in owner.get(URL + "assets/alerts?days=30").data["results"] if row["kind"] == "AMC"]
    rule = HealthcareAutomation.objects.create(branch=branch, department="diagnostics", name="Renewal", trigger="CONTRACT_EXPIRING",
        assignee=Membership.objects.get(user=user), lookahead_days=30)
    assert run_rule(rule.pk) == 0
    unlinked = owner.patch(endpoint, {**payload, "version": 2, "contract": None}, format="json")
    assert unlinked.status_code == 200 and unlinked.data["amc"] is None
    assert str(unlinked.data["amc_end"]) == str(today - timedelta(days=1))
    assert AuditLog.objects.filter(action="healthcare.asset.amc_changed", object_id=str(asset.pk)).count() == 2


def test_amc_and_amendment_scope_and_roles(workspace):
    tenant, branch, owner, user = workspace
    contract, vendor, finance = approved_contract(workspace)
    asset = MedicalAsset.objects.create(branch=branch, department="other", name="Other department", category="Imaging",
        serial_number="AMC-2", asset_tag="AMC-2")
    endpoint = URL + f"assets/{asset.pk}/amc"
    payload = {"version": 1, "contract": str(contract.pk), "evidence_reference": "QA"}
    assert owner.patch(endpoint, payload, format="json").status_code == 404
    asset.department = "diagnostics"
    asset.save()
    store, _ = client_for(tenant, "STORE", branch)
    assert store.patch(endpoint, payload, format="json").status_code == 403
    assert store.post(URL + f"contracts/{contract.pk}/amendments",
        amendment_payload(contract, timezone.localdate()), format="json").status_code == 403
    hidden_branch = Branch.objects.create(tenant=tenant, name="AMC hidden branch", code="amc-hidden")
    contract.branch = hidden_branch
    contract.save()
    assert owner.patch(endpoint, payload, format="json").status_code == 404
    contract.branch = branch
    contract.save()
    membership = Membership.objects.get(tenant=tenant, role="FINANCE")
    assert owner.put(URL + f"department-access/{membership.pk}", {"restricted": True, "grants": []}, format="json").status_code == 204
    assert finance.patch(endpoint, payload, format="json").status_code == 404
    assert finance.post(URL + f"contracts/{contract.pk}/amendments",
        amendment_payload(contract, timezone.localdate()), format="json").status_code == 404
    contract.status = ContractStatus.DRAFT
    contract.save()
    assert owner.patch(endpoint, payload, format="json").status_code == 400
    other = Tenant.objects.create(name="Other AMC tenant", workspace_key="amc-other")
    stranger, _ = client_for(other, "OWNER")
    grant(other, "healthcare")
    assert stranger.patch(endpoint, payload, format="json").status_code == 404
    assert stranger.post(URL + f"contracts/{contract.pk}/amendments",
        amendment_payload(contract, timezone.localdate()), format="json").status_code == 404

