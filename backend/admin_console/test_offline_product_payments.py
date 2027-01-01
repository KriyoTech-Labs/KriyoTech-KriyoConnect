import base64
import uuid
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.utils import timezone

from accounts.models import Membership, User
from tenants.models import Tenant
from hr.receipt_scanning import ReceiptScannerUnavailable, InfectedReceipt
from .models import AdminAuditLog, BillingInvoice, KriyoProductPrice, KriyoProductSubscription, Payment, ProductOfflineReceipt
from .standalone_products import subscription_payload
from .test_standalone_products import feature_for, plan_payload, standalone_workspace


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aGk0AAAAASUVORK5CYII=")


@pytest.fixture(params=["kriyocrm", "healthcare"])
def offline_case(request, standalone_workspace, tmp_path, settings, monkeypatch):
    admin, workspace, tenant, staff = standalone_workspace
    product = request.param
    settings.PRODUCT_PAYMENTS_PRIVATE_ROOT = str(tmp_path / "receipts")
    monkeypatch.setattr("admin_console.offline_product_payments.scan_receipt", lambda upload: True)
    key = "healthcare" if product == "healthcare" else "lead_management"
    feature_for(product, key, "Included feature")
    KriyoProductPrice.objects.create(product=product, active=True, plan_catalog=[plan_payload("growth", "Growth", [key], monthly=49950)])
    response = admin.post(f"/api/v1/admin/companies/{tenant.pk}/products/{product}/assign", {
        "plan_code": "growth", "billing_cycle": "MONTHLY", "reason": "Agreed paid product assignment",
    }, format="json")
    assert response.status_code == 201, response.data
    sub = KriyoProductSubscription.objects.get(tenant=tenant, product=product)
    history_url = f"/api/v1/admin/analytics/products/{product}/subscriptions/{sub.pk}/payments"
    context = admin.get(history_url).data["assignment"]
    return admin, workspace, tenant, staff, product, sub, history_url, context, tmp_path


def form(context, **changes):
    return {
        "assignment_id": context["id"], "request_key": str(uuid.uuid4()), "amount_paise": 20000,
        "payment_date": str(timezone.localdate().replace(day=1)), "reference": "bank-ref-1", "payment_method": "BANK_TRANSFER",
        "reason": "Bank receipt verified by Super Admin", "receipt": SimpleUploadedFile("bank-proof.png", PNG, content_type="image/png"),
        **changes,
    }


def post(admin, product, sub, data):
    return admin.post(f"/api/v1/admin/products/{product}/subscriptions/{sub.pk}/offline-payments", data, format="multipart")


def test_partial_and_full_recording_receipts_and_retry_do_not_extend_access(offline_case):
    admin, workspace, tenant, staff, product, sub, history_url, context, _ = offline_case
    before = subscription_payload(sub)
    request_key = str(uuid.uuid4())
    first = post(admin, product, sub, form(context, request_key=request_key))
    assert first.status_code == 201, first.data
    assert first.data["assignment"]["remaining_paise"] == 29950
    payment = Payment.objects.get(pk=first.data["payment"]["id"])
    receipt = ProductOfflineReceipt.objects.get(payment=payment)
    assert payment.status == "PAID" and payment.amount == 20000
    assert payment.product_subscription_id == sub.pk and payment.subscription_id is None
    assert payment.offline_reference == "BANK-REF-1"
    assert str(timezone.localdate(payment.paid_at)) == str(timezone.localdate().replace(day=1))
    assert receipt.recorded_by == staff.user and receipt.filename == "bank-proof.png"
    assert receipt.receipt_number.startswith("KCRM-" if product == "kriyocrm" else "KHLT-")
    assert receipt.file.read() == PNG
    receipt.file.close()
    with pytest.raises(ValueError):
        receipt.file.storage.url(receipt.file.name)
    retry = post(admin, product, sub, form(context, request_key=request_key))
    assert retry.status_code == 200 and retry.data["payment"]["id"] == str(payment.pk)
    assert post(admin, product, sub, form(context, request_key=request_key, amount_paise=20001)).status_code == 409
    assert post(admin, product, sub, form(context, reference="BANK-ref-1")).status_code == 409
    assert Payment.objects.filter(tenant=tenant).count() == 1
    second = post(admin, product, sub, form(context, amount_paise=29950, reference="bank-ref-2"))
    assert second.status_code == 201, second.data
    assert second.data["assignment"]["remaining_paise"] == 0
    assert post(admin, product, sub, form(context, amount_paise=1, reference="extra")).status_code == 400
    assert post(admin, product, sub, form(context, request_key=request_key)).status_code == 200
    sub.refresh_from_db()
    assert subscription_payload(sub) == before
    assert not BillingInvoice.objects.filter(tenant=tenant).exists()
    assert AdminAuditLog.objects.filter(action="PRODUCT_OFFLINE_PAYMENT_RECORDED", tenant=tenant).count() == 2
    history = admin.get(history_url)
    assert len(history.data["results"]) == 2
    assert history.data["assignment"]["recorded_paise"] == 49950
    client = workspace.get(f"/api/v1/standalone-products/{product}/billing")
    assert len(client.data["payments"]) == 2
    client_receipt = next(item["receipt"] for item in client.data["payments"] if item["id"] == str(payment.pk))
    assert "request_key" not in client_receipt
    for client_api, path in [(admin, first.data["payment"]["receipt"]["download_url"]), (workspace, client_receipt["download_url"])]:
        downloaded = client_api.get(f"/api/v1{path}")
        assert downloaded.status_code == 200
        assert b"".join(downloaded.streaming_content) == PNG
        assert downloaded["Cache-Control"] == "private, no-store"
        assert downloaded["X-Content-Type-Options"] == "nosniff"
        assert "attachment" in downloaded["Content-Disposition"]
    dashboard = admin.get(f"/api/v1/admin/analytics/products/{product}/dashboard")
    assert dashboard.data["summary"]["this_month_collected_paise"] == 49950
    assert dashboard.data["summary"]["total_mrr_paise"] == 49950
    assert dashboard.data["results"][0]["financial"]["total_collected_paise"] == 49950


@pytest.mark.parametrize("invalid", ["future", "overpayment", "missing_receipt", "empty_receipt", "fake_type", "oversized", "negative", "unknown_field", "bad_method", "short_reason", "normalized_long_reference", "bad_assignment"])
def test_invalid_receipts_and_payments_do_not_record_money(offline_case, invalid):
    admin, _, tenant, _, product, sub, _, context, tmp_path = offline_case
    data = form(context)
    if invalid == "future": data["payment_date"] = str(timezone.localdate() + timedelta(days=1))
    elif invalid == "overpayment": data["amount_paise"] = 49951
    elif invalid == "missing_receipt": data.pop("receipt")
    elif invalid == "empty_receipt": data["receipt"] = SimpleUploadedFile("empty.png", b"", content_type="image/png")
    elif invalid == "fake_type": data["receipt"] = SimpleUploadedFile("evil.png", b"<script>bad()</script>", content_type="image/png")
    elif invalid == "oversized": data["receipt"] = SimpleUploadedFile("large.png", PNG + b"x" * (10 * 1024 * 1024), content_type="image/png")
    elif invalid == "negative": data["amount_paise"] = -1
    elif invalid == "unknown_field": data["tenant_id"] = str(uuid.uuid4())
    elif invalid == "bad_method": data["payment_method"] = "RAZORPAY"
    elif invalid == "short_reason": data["reason"] = "x"
    elif invalid == "normalized_long_reference": data["reference"] = "ß" * 120
    else: data["assignment_id"] = str(uuid.uuid4())
    response = post(admin, product, sub, data)
    assert response.status_code == (409 if invalid == "bad_assignment" else 400), response.data
    assert not Payment.objects.filter(tenant=tenant).exists()
    assert not ProductOfflineReceipt.objects.filter(tenant=tenant).exists()
    assert not list(tmp_path.rglob("*.png"))


@pytest.mark.parametrize("role", ["ADMIN", "SUPPORT", "BILLING_ADMIN", "READ_ONLY"])
def test_offline_recording_requires_super_admin(offline_case, role):
    admin, owner, tenant, staff, product, sub, _, context, _ = offline_case
    staff.role = role
    staff.save(update_fields=["role"])
    assert post(admin, product, sub, form(context)).status_code == 403
    assert post(owner, product, sub, form(context)).status_code == 403
    assert not Payment.objects.filter(tenant=tenant).exists()


def test_receipts_are_isolated_by_product_tenant_and_billing_role(offline_case):
    admin, owner, tenant, _, product, sub, _, context, _ = offline_case
    created = post(admin, product, sub, form(context))
    assert created.status_code == 201, created.data
    payment_id = created.data["payment"]["id"]
    other = "healthcare" if product == "kriyocrm" else "kriyocrm"
    assert admin.get(f"/api/v1/admin/products/{other}/payments/{payment_id}/receipt").status_code == 404
    assert owner.get(f"/api/v1/standalone-products/{other}/payments/{payment_id}/receipt").status_code == 404
    assert post(admin, other, sub, form(context, reference="other")).status_code == 404
    stranger = Tenant.objects.create(name="Another client", workspace_key="other-receipt-client")
    member = tenant.memberships.get(role="OWNER").user
    Membership.objects.create(tenant=stranger, user=member, role="OWNER")
    owner.credentials(HTTP_X_WORKSPACE=stranger.workspace_key)
    path = f"/api/v1/standalone-products/{product}/payments/{payment_id}/receipt"
    assert owner.get(path).status_code == 404
    owner.credentials(HTTP_X_WORKSPACE=tenant.workspace_key)
    Membership.objects.filter(tenant=tenant, user=member).update(role="PURCHASE")
    assert owner.get(path).status_code == 403


@pytest.mark.parametrize("failure,status", [(ReceiptScannerUnavailable(), 503), (InfectedReceipt(), 400)])
def test_scan_failure_fails_closed(offline_case, failure, status):
    admin, _, tenant, _, product, sub, _, context, _ = offline_case
    with patch("admin_console.offline_product_payments.scan_receipt", side_effect=failure):
        response = post(admin, product, sub, form(context))
    assert response.status_code == status
    assert not Payment.objects.filter(tenant=tenant).exists()


def test_rollback_removes_uploaded_file_and_payment(offline_case):
    admin, _, tenant, _, product, sub, _, context, tmp_path = offline_case
    with patch.object(ProductOfflineReceipt, "save", side_effect=IntegrityError("race")):
        response = post(admin, product, sub, form(context))
    assert response.status_code == 409
    assert not Payment.objects.filter(tenant=tenant).exists()
    assert not list(tmp_path.rglob("*.png"))


def test_reassignment_requires_fresh_payment_context(offline_case):
    admin, _, tenant, _, product, sub, history_url, context, _ = offline_case
    assigned = admin.post(f"/api/v1/admin/companies/{tenant.pk}/products/{product}/assign", {
        "plan_code": "growth", "billing_cycle": "ANNUAL", "replace_existing": True,
        "reason": "Change the client to an annual plan",
    }, format="json")
    assert assigned.status_code == 200
    assert post(admin, product, sub, form(context)).status_code == 409
    fresh = admin.get(history_url).data["assignment"]
    assert fresh["id"] != context["id"] and fresh["remaining_paise"] == 499500
    assert post(admin, product, sub, form(fresh)).status_code == 201
    assert Payment.objects.filter(tenant=tenant).count() == 1


def test_same_reference_is_separate_for_crm_and_health(offline_case):
    admin, _, tenant, _, product, sub, history_url, context, _ = offline_case
    assert post(admin, product, sub, form(context)).status_code == 201
    other = "healthcare" if product == "kriyocrm" else "kriyocrm"
    key = "healthcare" if other == "healthcare" else "lead_management"
    feature_for(other, key, "Other product feature")
    KriyoProductPrice.objects.create(product=other, active=True, plan_catalog=[plan_payload("other", "Other plan", [key], monthly=30000)])
    assert admin.post(f"/api/v1/admin/companies/{tenant.pk}/products/{other}/assign", {
        "plan_code": "other", "billing_cycle": "MONTHLY", "reason": "Separate product payment assignment",
    }, format="json").status_code == 201
    other_sub = KriyoProductSubscription.objects.get(tenant=tenant, product=other)
    other_history = f"/api/v1/admin/analytics/products/{other}/subscriptions/{other_sub.pk}/payments"
    other_context = admin.get(other_history).data["assignment"]
    assert post(admin, other, other_sub, form(other_context)).status_code == 201
    assert len(admin.get(history_url).data["results"]) == 1
    assert len(admin.get(other_history).data["results"]) == 1
    assert ProductOfflineReceipt.objects.filter(tenant=tenant, reference="BANK-REF-1").count() == 2
