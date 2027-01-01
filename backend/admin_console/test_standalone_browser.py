"""Opt-in browser acceptance against Django's isolated PostgreSQL test database.

RUN_STANDALONE_BROWSER=1 python -m pytest admin_console/test_standalone_browser.py
Requires Frontend/node_modules and an installed Chrome (or PLAYWRIGHT_CHANNEL).
"""

import json
import os
from pathlib import Path
import socket
import subprocess
from contextlib import nullcontext
from unittest.mock import patch

import pytest
from partners.authentication import CredentialRefreshToken
from accounts.models import Membership
from tenants.models import Tenant

from .mfa import verified_tokens
from .models import AdminAuditLog, BillingInvoice, KriyoProductSubscription, Payment, ProductOfflineReceipt
from .test_standalone_products import feature_for, standalone_workspace


@pytest.mark.skipif(os.getenv("RUN_STANDALONE_BROWSER") != "1", reason="Opt-in live browser acceptance")
@pytest.mark.django_db(transaction=True)
def test_crm_and_health_live_browser(live_server, standalone_workspace, settings, tmp_path):
    _, _, tenant, staff = standalone_workspace
    settings.PRODUCT_PAYMENTS_PRIVATE_ROOT = str(tmp_path / "product-receipts")
    real_scanner = os.getenv("RUN_STANDALONE_BROWSER_REAL_SCANNER") == "1"
    if real_scanner and not settings.HR_CLAMD_HOST:
        pytest.fail("Real scanner acceptance requires HR_CLAMD_HOST to point to a running ClamAV service.")
    feature_for("kriyocrm", "lead_management", "Lead Management")
    feature_for("kriyocrm", "ai_lead_scoring", "AI Lead Scoring")
    feature_for("healthcare", "healthcare", "Healthcare")
    feature_for("healthcare", "healthcare_claims", "Insurance Claims Intelligence")
    owner = tenant.memberships.select_related("user").get(role="OWNER").user
    paid_tenant = Tenant.objects.create(name="Direct paid client", workspace_key="direct-paid-client")
    Membership.objects.create(tenant=paid_tenant, user=owner, role="OWNER")
    # Never send test credentials through stdout or command-line arguments.
    config = {
        "backend": live_server.url,
        "adminToken": verified_tokens(staff)["access"],
        "ownerToken": str(CredentialRefreshToken.for_user(owner).access_token),
        "tenantId": str(tenant.pk),
        "workspace": tenant.workspace_key,
        "companyName": tenant.name,
        "paidTenantId": str(paid_tenant.pk),
        "paidWorkspace": paid_tenant.workspace_key,
        "paidCompanyName": paid_tenant.name,
        "receiptScannerStubbed": not real_scanner,
    }
    with socket.socket() as port:
        port.bind(("127.0.0.1", 0))
        config["port"] = port.getsockname()[1]
    frontend = Path(__file__).resolve().parents[2] / "Frontend"
    # The browser, API, PostgreSQL, file storage and downloads are real.
    # Only the external malware scanner is stubbed for this isolated acceptance run.
    scanner_context = nullcontext() if real_scanner else patch("admin_console.offline_product_payments.scan_receipt", return_value=True)
    with scanner_context:
        result = subprocess.run(
            ["node", "scripts/test-standalone-live.mjs"],
            cwd=frontend,
            input=json.dumps(config), text=True, capture_output=True, timeout=600,
        )
    assert result.returncode == 0, result.stdout + result.stderr
    subscriptions = KriyoProductSubscription.objects.filter(tenant=tenant)
    assert set(subscriptions.values_list("product", flat=True)) == {"kriyocrm", "healthcare"}
    assert subscriptions.filter(status="TRIAL").count() == 2
    assert AdminAuditLog.objects.filter(tenant=tenant, action="PRODUCT_TRIAL_GRANTED").count() == 2
    paid = KriyoProductSubscription.objects.filter(tenant=paid_tenant)
    assert paid.count() == 2 and paid.filter(status="ACTIVE").count() == 2
    assert paid.get(product="kriyocrm").billing_cycle == "ANNUAL"
    assert paid.get(product="healthcare").billing_cycle == "QUARTERLY"
    assert AdminAuditLog.objects.filter(tenant=paid_tenant, action="PRODUCT_PLAN_ASSIGNED").count() == 4
    assert Payment.objects.filter(tenant=paid_tenant, status="PAID").count() == 4
    assert ProductOfflineReceipt.objects.filter(tenant=paid_tenant).count() == 4
    assert AdminAuditLog.objects.filter(tenant=paid_tenant, action="PRODUCT_OFFLINE_PAYMENT_RECORDED").count() == 4
    assert ProductOfflineReceipt.objects.filter(tenant=paid_tenant, product="kriyocrm").count() == 2
    assert ProductOfflineReceipt.objects.filter(tenant=paid_tenant, product="healthcare").count() == 2
    assert not Payment.objects.filter(tenant=tenant).exists()
    assert not BillingInvoice.objects.filter(tenant=paid_tenant).exists()
