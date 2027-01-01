from datetime import datetime, timedelta, timezone as datetime_timezone
from unittest.mock import patch

import pytest
from django.utils import timezone

from .models import AdminAuditLog, BillingInvoice, KriyoProductPrice, KriyoProductSubscription, Payment, Subscription
from .services import entitlements_for
from .test_standalone_products import feature_for, plan_payload, standalone_workspace


@pytest.fixture
def assignment_catalog(standalone_workspace, request):
    product = request.param
    key, excluded = ("healthcare", "healthcare_claims") if product == "healthcare" else ("lead_management", "ai_lead_scoring")
    feature_for(product, key, "Included feature")
    feature_for(product, excluded, "Excluded feature")
    price = KriyoProductPrice.objects.create(
        product=product, active=True, revision=3,
        plan_catalog=[plan_payload("growth", "Growth", [key], monthly=49950)],
    )
    return product, key, excluded, price


@pytest.mark.parametrize("assignment_catalog", ["healthcare", "kriyocrm"], indirect=True)
@pytest.mark.parametrize("cycle,amount,end", [
    ("MONTHLY", 49950, "2027-02-28"),
    ("QUARTERLY", 149850, "2027-04-30"),
    ("SEMI_ANNUAL", 299700, "2027-07-31"),
    ("ANNUAL", 499500, "2028-01-31"),
])
def test_paid_assignment_activates_snapshot_without_fabricating_payment(standalone_workspace, assignment_catalog, cycle, amount, end):
    admin, workspace, tenant, staff = standalone_workspace
    product, key, excluded, price = assignment_catalog
    now = datetime(2027, 1, 31, 6, tzinfo=datetime_timezone.utc)
    with patch("admin_console.standalone_products.timezone", wraps=timezone) as clock:
        clock.now.return_value = now
        response = admin.post(f"/api/v1/admin/companies/{tenant.pk}/products/{product}/assign", {
            "plan_code": "growth", "billing_cycle": cycle, "reason": "Agreed client paid plan assignment",
        }, format="json")
    assert response.status_code == 201, response.data
    assert response.data["payment_recorded"] is False
    sub = KriyoProductSubscription.objects.get(tenant=tenant, product=product)
    assert sub.status == "ACTIVE"
    assert sub.billing_cycle == cycle
    assert sub.price_amount == amount
    assert sub.price_revision == 3
    assert sub.plan_code == "growth" and sub.plan_name == "Growth"
    assert sub.included_features == [key]
    assert str(timezone.localdate(sub.current_period_end)) == end
    assert sub.starts_at == now
    assert sub.next_billing_at == sub.current_period_end
    assert sub.trial_ends_at is None and sub.grace_ends_at is None
    assert sub.granted_by == staff.user
    assert not Payment.objects.filter(tenant=tenant).exists()
    assert not BillingInvoice.objects.filter(tenant=tenant).exists()
    assert not Subscription.objects.filter(tenant=tenant).exists()
    audit = AdminAuditLog.objects.get(tenant=tenant, action="PRODUCT_PLAN_ASSIGNED")
    assert audit.actor == staff.user
    assert audit.reason == "Agreed client paid plan assignment"
    assert audit.metadata["previous"] == {}
    assert audit.metadata["assignment"]["price_amount_paise"] == amount
    assert audit.metadata["payment_recorded"] is False

    # Later catalog edits must not silently change an assigned plan's entitlement.
    price.plan_catalog[0]["included_features"] = []
    price.plan_catalog[0]["monthly_price"] = 99999
    price.save()
    access = entitlements_for(tenant, include_products=True)
    assert access["features"][key]["enabled"] is True
    assert access["features"][excluded]["enabled"] is False
    billing = workspace.get(f"/api/v1/standalone-products/{product}/billing")
    assert billing.status_code == 200, billing.data
    assert billing.data["enabled"] is True
    assert billing.data["subscription"]["price_amount_paise"] == amount
    dashboard = admin.get(f"/api/v1/admin/analytics/products/{product}/dashboard")
    assert dashboard.data["summary"]["total_mrr_paise"] == amount // {"MONTHLY": 1, "QUARTERLY": 3, "SEMI_ANNUAL": 6, "ANNUAL": 12}[cycle]
    assert dashboard.data["summary"]["this_month_collected_paise"] == 0


@pytest.mark.parametrize("assignment_catalog", ["healthcare", "kriyocrm"], indirect=True)
@pytest.mark.parametrize("status", ["ACTIVE", "GRACE_PERIOD", "TRIAL"])
def test_paid_assignment_replacement_and_product_isolation(standalone_workspace, assignment_catalog, status):
    admin, _, tenant, _ = standalone_workspace
    product, key, _, _ = assignment_catalog
    end = timezone.now() + timedelta(days=90)
    sub = KriyoProductSubscription.objects.create(
        tenant=tenant, product=product, status=status, plan_code="old", billing_cycle="ANNUAL",
        included_features=[], current_period_end=end, grace_ends_at=end, trial_ends_at=end,
    )
    other = KriyoProductSubscription.objects.create(
        tenant=tenant, product="kriyocrm" if product == "healthcare" else "healthcare",
        status="TRIAL", plan_code="other", trial_ends_at=end,
    )
    url = f"/api/v1/admin/companies/{tenant.pk}/products/{product}/assign"
    data = {"plan_code": "growth", "billing_cycle": "MONTHLY", "reason": "Replace agreed product plan"}
    response = admin.post(url, data, format="json")
    if status != "TRIAL":
        assert response.status_code == 409, response.data
        sub.refresh_from_db()
        assert sub.plan_code == "old" and sub.current_period_end == end
        assert not AdminAuditLog.objects.filter(action="PRODUCT_PLAN_ASSIGNED", tenant=tenant).exists()
        response = admin.post(url, {**data, "replace_existing": True}, format="json")
    assert response.status_code == 200, response.data
    sub.refresh_from_db()
    assert sub.status == "ACTIVE" and sub.included_features == [key]
    assert sub.trial_ends_at is None and sub.grace_ends_at is None
    assert sub.current_period_end < end
    other.refresh_from_db()
    assert other.status == "TRIAL" and other.plan_code == "other" and other.trial_ends_at == end
    audit = AdminAuditLog.objects.get(action="PRODUCT_PLAN_ASSIGNED", tenant=tenant)
    assert audit.metadata["previous"]["plan_code"] == "old"


@pytest.mark.parametrize("assignment_catalog", ["healthcare", "kriyocrm"], indirect=True)
@pytest.mark.parametrize("role", ["ADMIN", "SUPPORT", "BILLING_ADMIN", "READ_ONLY"])
def test_only_super_admin_can_assign_paid_product(standalone_workspace, assignment_catalog, role):
    admin, owner, tenant, staff = standalone_workspace
    product, _, _, _ = assignment_catalog
    staff.role = role
    staff.save(update_fields=["role"])
    url = f"/api/v1/admin/companies/{tenant.pk}/products/{product}/assign"
    data = {"plan_code": "growth", "billing_cycle": "MONTHLY", "reason": "Unauthorized paid plan assignment"}
    assert admin.post(url, data, format="json").status_code == 403
    assert owner.post(url, data, format="json").status_code == 403
    assert not KriyoProductSubscription.objects.filter(tenant=tenant, product=product).exists()


@pytest.mark.parametrize("assignment_catalog", ["healthcare", "kriyocrm"], indirect=True)
@pytest.mark.parametrize("invalid", ["inactive_catalog", "inactive_plan", "unknown_plan", "zero_cycle_price", "invalid_cycle", "unknown_fields", "short_reason", "deleted_client"])
def test_paid_assignment_rejects_invalid_requests_without_creating_access(standalone_workspace, assignment_catalog, invalid):
    admin, _, tenant, _ = standalone_workspace
    product, _, _, price = assignment_catalog
    data = {"plan_code": "growth", "billing_cycle": "MONTHLY", "reason": "Validate client paid assignment"}
    expected = 400
    if invalid == "inactive_catalog":
        price.active = False
    elif invalid == "inactive_plan":
        price.plan_catalog[0]["active"] = False
    elif invalid == "unknown_plan":
        data["plan_code"] = "missing"
    elif invalid == "zero_cycle_price":
        price.plan_catalog[0]["monthly_price"] = 0
    elif invalid == "invalid_cycle":
        data["billing_cycle"] = "WEEKLY"
    elif invalid == "unknown_fields":
        data["price_amount"] = 1
        data["included_features"] = ["ai_lead_scoring"]
    elif invalid == "short_reason":
        data["reason"] = "x"
    else:
        tenant.is_deleted = True
        tenant.save(update_fields=["is_deleted"])
        expected = 404
    price.save()
    response = admin.post(f"/api/v1/admin/companies/{tenant.pk}/products/{product}/assign", data, format="json")
    assert response.status_code == expected, response.data
    assert not KriyoProductSubscription.objects.filter(tenant=tenant, product=product).exists()
    assert not AdminAuditLog.objects.filter(action="PRODUCT_PLAN_ASSIGNED", tenant=tenant).exists()


@pytest.mark.parametrize("assignment_catalog", ["healthcare", "kriyocrm"], indirect=True)
def test_direct_paid_access_stops_at_assigned_period_end(standalone_workspace, assignment_catalog):
    admin, workspace, tenant, _ = standalone_workspace
    product, key, _, _ = assignment_catalog
    response = admin.post(f"/api/v1/admin/companies/{tenant.pk}/products/{product}/assign", {
        "plan_code": "growth", "billing_cycle": "MONTHLY", "reason": "Time limited paid assignment",
    }, format="json")
    assert response.status_code == 201, response.data
    KriyoProductSubscription.objects.filter(tenant=tenant, product=product).update(
        current_period_end=timezone.now() - timedelta(seconds=1),
    )
    assert entitlements_for(tenant)["features"][key]["enabled"] is False
    billing = workspace.get(f"/api/v1/standalone-products/{product}/billing")
    assert billing.data["enabled"] is False
    endpoint = "/sales/leads" if product == "kriyocrm" else "/healthcare/overview"
    assert workspace.get(f"/api/v1{endpoint}").status_code == 403
