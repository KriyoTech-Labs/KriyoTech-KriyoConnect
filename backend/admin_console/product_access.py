import re
from collections import defaultdict

from rest_framework.exceptions import PermissionDenied

from .models import CompanyProductAccess, KriyoProduct, PlanProductAccess


def resolve_product_access(plan, company=None):
    company = company or {}
    return {
        product.value: {
            "enabled": company.get(product, plan.get(product, True)),
            "source": "company" if product in company else "plan" if product in plan else "default",
        }
        for product in KriyoProduct
    }


def plan_product_settings(plan_ids):
    settings = defaultdict(dict)
    for plan_id, product, enabled in PlanProductAccess.objects.filter(plan_id__in=plan_ids).values_list("plan_id", "product", "enabled"):
        settings[plan_id][product] = enabled
    return settings


def companies_product_access(tenant_plans, *, definitions=None):
    plans = plan_product_settings({plan_id for plan_id in tenant_plans.values() if plan_id is not None})
    companies = defaultdict(dict)
    for tenant_id, product, enabled in CompanyProductAccess.objects.filter(tenant_id__in=tenant_plans).values_list("tenant_id", "product", "enabled"):
        companies[tenant_id][product] = enabled
    result = {
        tenant_id: resolve_product_access((definitions or {}).get(tenant_id, {}).get('products', plans[plan_id]), companies[tenant_id])
        for tenant_id, plan_id in tenant_plans.items()
    }
    from .models import KriyoProductSubscription
    from .standalone_products import standalone_subscription_access

    for subscription in KriyoProductSubscription.objects.filter(
        tenant_id__in=tenant_plans,
        product=KriyoProduct.CRM,
    ):
        result[subscription.tenant_id][KriyoProduct.CRM] = {
            "enabled": standalone_subscription_access(subscription),
            "source": "product_subscription",
        }
    return result


def company_product_access(tenant_id, plan_id, *, definition=None):
    return companies_product_access({tenant_id: plan_id}, definitions={tenant_id: definition} if definition else None)[tenant_id]


PRODUCT_API_RULES = (
    (r"/sales/.*", {KriyoProduct.CRM}, {KriyoProduct.CRM}),
    (r"/fleet/(?:ready-to-bill(?:/.*)?|ar/orders/[^/]+/draft)", {KriyoProduct.BILL}, {KriyoProduct.BILL}),
    (r"/fleet/(?:customer-invoices/collection-accounts|customer-invoices/[^/]+/collections|billing/collections(?:/.*)?)", {KriyoProduct.COLLECT}, {KriyoProduct.COLLECT}),
    (r"/fleet/(?:customer-invoices|billing/invoices)(?:/.*)?", {KriyoProduct.BILL, KriyoProduct.COLLECT}, {KriyoProduct.BILL}),
    (r"/fleet/billing/credit-notes(?:/.*)?", {KriyoProduct.BILL, KriyoProduct.COLLECT}, {KriyoProduct.BILL}),
    (r"/fleet/(?:ar/contracts|billing/billing-contracts|billing/service-rates)(?:/.*)?", {KriyoProduct.VERIFY, KriyoProduct.COLLECT}, {KriyoProduct.VERIFY}),
    (r"/fleet/ar/(?:billing-readiness|trips/[^/]+/services)", {KriyoProduct.BILL, KriyoProduct.COLLECT}, {KriyoProduct.BILL, KriyoProduct.COLLECT}),
    (r"/(?:invoices|purchase-orders|grns|matching/run|reconciliation)(?:/.*)?", {KriyoProduct.VERIFY}, {KriyoProduct.VERIFY}),
    (r"/fleet/trips/report", {KriyoProduct.ROUTE, KriyoProduct.BUDGET}, {KriyoProduct.ROUTE, KriyoProduct.BUDGET}),
    (r"/fleet/(?:profitability(?:/(?:aggregate|concentration|toll-analysis|driver-lane))?|(?:billing/)?cost-centers|(?:billing/)?trips/[^/]+/profitability(?:/[^/]+)?)",
     {KriyoProduct.ROUTE}, {KriyoProduct.ROUTE}),
    (r"/fleet/fuel/budgets(?:/.*)?", {KriyoProduct.BUDGET}, {KriyoProduct.BUDGET}),
    (r"/fleet/fuel", set(), {KriyoProduct.BUDGET}),
)
PRODUCT_API_RULES = tuple((re.compile(pattern), reads, writes) for pattern, reads, writes in PRODUCT_API_RULES)

CRM_FEATURE_API_RULES = (
    (r"/sales/campaigns/[^/]+/analytics", "sales_analytics"),
    (r"/sales/ai/research/[^/]+", "ai_company_research"),
    (r"/sales/companies/[^/]+/research", "ai_company_research"),
    (r"/sales/leads/[^/]+/(?:qualify|score|rescore)", "ai_lead_scoring"),
    (r"/sales/ai/generate-email", "ai_email_generation"),
    (r"/sales/ai/assistant/chat", "ai_sales_assistant"),
    (r"/sales/communications/(?:.*/track/(?:open|click)|track/reply)", "email_tracking"),
    (r"/sales/settings(?:/.*)?", "crm_integrations"),
    (r"/sales/agent(?:/.*)?", "ai_sales_assistant"),
    (r"/sales/dashboard(?:/.*)?", "sales_analytics"),
    (r"/sales/ai/discover(?:/.*)?", "ai_lead_discovery"),
    (r"/sales/leads(?:/.*)?", "lead_management"),
    (r"/sales/(?:contacts|companies)(?:/.*)?", "contact_management"),
    (r"/sales/opportunities(?:/.*)?", "opportunity_management"),
    (r"/sales/pipelines(?:/.*)?", "pipeline_management"),
    (r"/sales/campaigns(?:/.*)?", "campaign_management"),
    (r"/sales/automations(?:/.*)?", "campaign_automation"),
    (r"/sales/webhooks/n8n", "campaign_automation"),
    (r"/sales/(?:activities|lead-sources|tasks)(?:/.*)?", "lead_management"),
    (r"/sales/(?:email-templates|suppression-list)(?:/.*)?", "campaign_management"),
    (r"/sales/communications(?:/.*)?", "campaign_management"),
)
CRM_FEATURE_API_RULES = tuple(
    (re.compile(pattern), feature)
    for pattern, feature in CRM_FEATURE_API_RULES
)


def enforce_product_access(request, path, read_only):
    if not path.startswith("/api/v1/"):
        return
    path = path.removeprefix("/api/v1")
    for pattern, reads, writes in PRODUCT_API_RULES:
        if pattern.fullmatch(path):
            subscription = request.subscription
            from .platform_subscriptions import subscription_definition
            access = company_product_access(request.tenant.pk, subscription.plan_id if subscription else None,
                                            definition=subscription_definition(subscription) if subscription else None)
            request.kriyo_product_access = access
            # Fuel expense entry is an operational workflow. Only its settings update changes budgets.
            required = reads if read_only else writes if path != "/fleet/fuel" or request.method == "PUT" else set()
            if required and not any(access[product]["enabled"] for product in required):
                raise PermissionDenied("This Kriyo product is disabled for your company.")
            if KriyoProduct.CRM in reads and getattr(request, "tenant", None):
                from .models import KriyoProductSubscription

                product_subscription = KriyoProductSubscription.objects.filter(
                    tenant=request.tenant,
                    product=KriyoProduct.CRM,
                ).first()
                if product_subscription:
                    feature = next(
                        (feature for rule, feature in CRM_FEATURE_API_RULES if rule.fullmatch(path)),
                        None,
                    )
                    if not feature:
                        raise PermissionDenied("This CRM endpoint is not mapped to a product-plan feature.")
                    from .services import entitlements_for

                    if not entitlements_for(request.tenant)["features"].get(feature, {}).get("enabled", False):
                        raise PermissionDenied("This CRM feature is not included in your product plan.")
            return


def request_product_enabled(request, product):
    return getattr(request, "kriyo_product_access", {}).get(product, {}).get("enabled", True)
