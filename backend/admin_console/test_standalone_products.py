from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.exceptions import PermissionDenied

from accounts.models import Membership, User
from tenants.models import Tenant

from .billing import activate_paid_subscription
from .models import (
    AdminAuditLog,
    AdminStaff,
    Feature,
    KriyoProductPrice,
    KriyoProductSubscription,
    Payment,
    Subscription,
)
from .product_access import enforce_product_access
from .services import entitlements_for
from .test_helpers import authenticate_staff


@pytest.fixture
def standalone_workspace(db):
    admin_user = User.objects.create_user(username="product-admin", email="product-admin@example.test")
    staff = AdminStaff.objects.create(user=admin_user, role=AdminStaff.Role.SUPER_ADMIN)
    admin = APIClient()
    authenticate_staff(admin, staff)

    tenant = Tenant.objects.create(name="Product tenant", workspace_key="product-tenant")
    owner = User.objects.create_user(username="product-owner", email="product-owner@example.test")
    Membership.objects.create(user=owner, tenant=tenant, role=Membership.Role.OWNER)
    workspace = APIClient()
    workspace.force_authenticate(user=owner)
    workspace.credentials(HTTP_X_WORKSPACE=tenant.workspace_key)
    return admin, workspace, tenant, staff


def feature_for(product, key, name):
    solution = "KriyoHealth" if product == "healthcare" else "KriyoCRM"
    return Feature.objects.update_or_create(
        key=key,
        defaults={"name": name, "solution_name": solution, "is_active": True},
    )[0]


def plan_payload(code, name, included_features, *, monthly=10000):
    return {
        "code": code,
        "name": name,
        "description": f"{name} product plan",
        "active": True,
        "included_features": included_features,
        "monthly_price": monthly,
        "quarterly_price": monthly * 3,
        "semi_annual_price": monthly * 6,
        "annual_price": monthly * 10,
    }


@pytest.mark.parametrize(
    ("product", "included_key", "excluded_key"),
    [
        ("healthcare", "healthcare", "healthcare_claims"),
        ("kriyocrm", "lead_management", "ai_lead_scoring"),
    ],
)
def test_product_price_catalog_and_trial_apply_only_included_features(
    standalone_workspace, product, included_key, excluded_key
):
    admin, _, tenant, staff = standalone_workspace
    feature_for(product, included_key, "Included feature")
    feature_for(product, excluded_key, "Excluded feature")

    pricing_url = f"/api/v1/admin/products/{product}/pricing"
    loaded = admin.get(pricing_url)
    assert loaded.status_code == 200
    assert loaded.data["active"] is False
    assert {item["key"] for item in loaded.data["features"]} >= {included_key, excluded_key}

    response = admin.patch(
        pricing_url,
        {"active": True, "plans": [plan_payload("starter", "Starter", [included_key])],
         "reason": "Configure standalone product plan"},
        format="json",
    )
    assert response.status_code == 200, response.data
    assert response.data["revision"] == 2
    assert AdminAuditLog.objects.filter(action="PRODUCT_PRICE_UPDATED", actor=staff.user).exists()

    granted = admin.post(
        f"/api/v1/admin/companies/{tenant.pk}/products/{product}/trial",
        {"plan_code": "starter", "trial_days": 14, "reason": "Approve standalone product pilot"},
        format="json",
    )
    assert granted.status_code == 200, granted.data
    access = entitlements_for(tenant)["features"]
    assert access[included_key]["enabled"] is True
    assert access[excluded_key]["enabled"] is False
    subscription = KriyoProductSubscription.objects.get(tenant=tenant, product=product)
    assert subscription.included_features == [included_key]
    if product == "kriyocrm":
        request = SimpleNamespace(subscription=None, tenant=tenant, method="GET")
        enforce_product_access(request, "/api/v1/sales/leads", read_only=True)
        assert request.kriyo_product_access["kriyocrm"]["enabled"] is True
        with pytest.raises(PermissionDenied):
            enforce_product_access(request, "/api/v1/sales/ai/discover", read_only=True)


@pytest.mark.parametrize("product", ["healthcare", "kriyocrm"])
def test_standalone_checkout_snapshots_price_and_activates_only_product_subscription(
    standalone_workspace, product
):
    admin, workspace, tenant, _ = standalone_workspace
    feature = feature_for(product, f"{product}_checkout_feature", "Checkout feature")
    price = KriyoProductPrice.objects.create(
        product=product,
        active=True,
        plan_catalog=[plan_payload("growth", "Growth", [feature.key], monthly=25000)],
    )
    order = {"id": f"order_{product}", "amount": 25000, "currency": "INR"}
    with override_settings(RAZORPAY_KEY_ID="rzp_test", RAZORPAY_KEY_SECRET="secret"):
        with patch(
            "admin_console.standalone_products.razorpay_request",
            return_value=order,
        ):
            created = workspace.post(
                f"/api/v1/standalone-products/{product}/billing/create-order",
                {"plan_code": "growth", "billing_cycle": "MONTHLY"},
                format="json",
            )
    assert created.status_code == 201, created.data
    payment = Payment.objects.get(tenant=tenant, razorpay_order_id=order["id"])
    assert payment.product_subscription.product == product
    assert payment.product_plan_code == "growth"
    assert payment.product_included_features == [feature.key]
    assert payment.product_price_revision == price.revision

    activate_paid_subscription(payment, {"source": "standalone-product-test"})
    subscription = KriyoProductSubscription.objects.get(tenant=tenant, product=product)
    assert subscription.status == KriyoProductSubscription.Status.ACTIVE
    assert subscription.plan_code == "growth"
    assert subscription.included_features == [feature.key]
    assert subscription.current_period_end > timezone.now()
    assert Payment.objects.filter(pk=payment.pk, status=Payment.Status.PAID).exists()
    assert Subscription.objects.filter(tenant=tenant).count() == 0
    billing = workspace.get(f"/api/v1/standalone-products/{product}/billing")
    assert billing.status_code == 200, billing.data
    assert billing.data["enabled"] is True
    history = admin.get(
        f"/api/v1/admin/analytics/products/{product}/subscriptions/{subscription.pk}/payments"
    )
    assert history.status_code == 200, history.data
    assert history.data["results"][0]["plan_code"] == "growth"


def test_product_trial_cannot_replace_paid_access_and_dashboard_is_scoped(standalone_workspace):
    admin, _, tenant, _ = standalone_workspace
    price = KriyoProductPrice.objects.create(
        product="healthcare",
        active=True,
        plan_catalog=[plan_payload("starter", "Starter", ["healthcare"])],
    )
    subscription = KriyoProductSubscription.objects.create(
        tenant=tenant,
        product="healthcare",
        status=KriyoProductSubscription.Status.ACTIVE,
        plan_code="starter",
        plan_name="Starter",
        price_amount=10000,
        current_period_end=timezone.now() + timedelta(days=30),
    )
    denied = admin.post(
        f"/api/v1/admin/companies/{tenant.pk}/products/healthcare/trial",
        {"plan_code": "starter", "trial_days": 14, "reason": "Do not replace paid plan"},
        format="json",
    )
    assert denied.status_code == 409

    dashboard = admin.get("/api/v1/admin/analytics/products/healthcare/dashboard")
    assert dashboard.status_code == 200, dashboard.data
    assert dashboard.data["summary"]["active"] == 1
    assert dashboard.data["summary"]["total_mrr_paise"] == 10000
    assert dashboard.data["results"][0]["product_subscription"]["id"] == str(subscription.pk)
    assert KriyoProductPrice.objects.filter(pk=price.pk).exists()
    assert not AdminAuditLog.objects.filter(action="PRODUCT_TRIAL_GRANTED", tenant=tenant).exists()


@pytest.mark.parametrize(
    ("path", "feature_key"),
    [
        ("/api/v1/sales/dashboard", "sales_analytics"),
        ("/api/v1/sales/ai/research/123", "ai_company_research"),
        ("/api/v1/sales/settings/integrations", "crm_integrations"),
        ("/api/v1/sales/communications/123/track/open", "email_tracking"),
    ],
)
def test_crm_endpoint_requires_its_included_product_feature(
    standalone_workspace, path, feature_key
):
    _, _, tenant, _ = standalone_workspace
    feature_for("kriyocrm", feature_key, "CRM feature")
    subscription = KriyoProductSubscription.objects.create(
        tenant=tenant,
        product="kriyocrm",
        status=KriyoProductSubscription.Status.TRIAL,
        plan_code="starter",
        plan_name="Starter",
        included_features=["lead_management"],
        trial_ends_at=timezone.now() + timedelta(days=14),
    )
    request = SimpleNamespace(subscription=None, tenant=tenant, method="GET")
    with pytest.raises(PermissionDenied, match="not included"):
        enforce_product_access(request, path, read_only=True)

    subscription.included_features = ["lead_management", feature_key]
    subscription.save(update_fields=["included_features"])
    request = SimpleNamespace(subscription=None, tenant=tenant, method="GET")
    enforce_product_access(request, path, read_only=True)
    assert request.kriyo_product_access["kriyocrm"]["enabled"] is True


@pytest.mark.parametrize("product", ["healthcare", "kriyocrm"])
def test_product_trial_preserves_paid_grace_and_resets_expired_billing_cycle(standalone_workspace, product):
    admin, _, tenant, _ = standalone_workspace
    key = "healthcare" if product == "healthcare" else "lead_management"
    feature_for(product, key, "Included feature")
    KriyoProductPrice.objects.create(
        product=product, active=True,
        plan_catalog=[plan_payload("starter", "Starter", [key])],
    )
    subscription = KriyoProductSubscription.objects.create(
        tenant=tenant, product=product, status="GRACE_PERIOD", billing_cycle="ANNUAL",
        grace_ends_at=timezone.now() + timedelta(days=3),
    )
    url = f"/api/v1/admin/companies/{tenant.pk}/products/{product}/trial"
    payload = {"plan_code": "starter", "trial_days": 14, "reason": "Approved new product pilot"}
    assert admin.post(url, payload, format="json").status_code == 409
    subscription.refresh_from_db()
    assert subscription.status == "GRACE_PERIOD"
    subscription.grace_ends_at = timezone.now() - timedelta(days=1)
    subscription.save(update_fields=["grace_ends_at"])
    granted = admin.post(url, payload, format="json")
    assert granted.status_code == 200, granted.data
    subscription.refresh_from_db()
    assert subscription.billing_cycle == "MONTHLY"
    assert subscription.price_amount == 10000
    assert subscription.grace_ends_at is None


@pytest.mark.parametrize("product,other", [("healthcare", "kriyocrm"), ("kriyocrm", "healthcare")])
def test_product_catalog_rejects_other_product_features_and_inactive_assignment(standalone_workspace, product, other):
    admin, _, tenant, _ = standalone_workspace
    other_key = "lead_management" if other == "kriyocrm" else "healthcare"
    feature_for(other, other_key, "Other product feature")
    url = f"/api/v1/admin/products/{product}/pricing"
    rejected = admin.patch(url, {
        "active": True, "plans": [plan_payload("starter", "Starter", [other_key])],
        "reason": "Reject cross product feature assignment",
    }, format="json")
    assert rejected.status_code == 400, rejected.data
    assert not KriyoProductPrice.objects.filter(product=product).exists()
    KriyoProductPrice.objects.create(
        product=product, active=False, plan_catalog=[plan_payload("starter", "Starter", [])],
    )
    rejected = admin.post(f"/api/v1/admin/companies/{tenant.pk}/products/{product}/trial", {
        "plan_code": "starter", "trial_days": 14, "reason": "Reject inactive product assignment",
    }, format="json")
    assert rejected.status_code == 400, rejected.data
    assert not KriyoProductSubscription.objects.filter(tenant=tenant, product=product).exists()
