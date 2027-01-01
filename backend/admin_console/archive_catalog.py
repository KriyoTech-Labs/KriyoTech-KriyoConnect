"""Tenant export boundaries for the portable ERP archive."""
import re
from functools import lru_cache

from django.apps import apps
from django.db import models

# These packages own customer business records. Credential, orchestration and
# machine-generated delivery models are excluded even when they have a tenant.
BUSINESS_APPS = frozenset("""
    approvals audit commercial communications config contracts documents erp exceptions_app exports_app
    fleet fleet_billing fleet_cold_chain fleet_compliance fleet_drivers fleet_ev fleet_fuel
    fleet_insurance fleet_market_truck fleet_marketplace fleet_predictive fleet_tracking fleet_trips
    fleet_vehicles healthcare hr inbound_email inventory invoices ledger matching notifications payments
    phase3 procurement reconciliation rule_reconciliation sales_crm settlements vendors
""".split())

PLATFORM_MODELS = frozenset("""
    accounts.Membership accounts.BranchMembership accounts.WorkspaceMFAPolicy
    tenants.LegalCompany tenants.Branch
    admin_console.CompanyNote admin_console.CompanyProductAccess admin_console.Subscription
    admin_console.TenantFeatureOverride admin_console.TenantUsage admin_console.KriyoProductSubscription
    admin_console.KriyoHRSubscription admin_console.Payment admin_console.ProductOfflineReceipt
    admin_console.BillingInvoice admin_console.CouponUsage admin_console.PaymentRefund
    admin_console.PlatformSupportTicket admin_console.PlatformSupportMessage admin_console.PlatformSupportEvent
    admin_console.PlatformSupportAttachment admin_console.OrganizationGovernance admin_console.OrganizationOffboarding
    admin_console.SubscriptionTransition admin_console.UsageEvent
""".split())

EXCLUDED_MODELS = frozenset("""
    config.DomainVerification communications.WhatsAppEndpoint
    fleet_trips.ShipmentAccessLink fleet_tracking.FleetGpsDevice fleet_compliance.AIS140Device
    healthcare.PatientAccessToken healthcare.PatientCheckInPass healthcare.HealthcareConnection
    healthcare.HealthcareSyncJob healthcare.HealthcareTelemetry healthcare.PatientPaymentAttempt
    hr.KriyoAIMemory hr.AIAgent hr.AgentExecution hr.KnowledgeBase hr.AgentTool
    hr.KriyoConnectIntegration hr.KriyoConnectEmployeeSync hr.KriyoConnectDepartmentSync
    hr.KriyoConnectDesignationSync hr.WorkflowEvent hr.WorkflowDefinition hr.WorkflowNode
    hr.WorkflowConnection hr.WorkflowInstance hr.WorkflowExecutionLog
    phase3.TenantAPIKey phase3.WebhookEndpoint phase3.WebhookDelivery phase3.GmailOAuthState
    phase3.GmailConnection phase3.GoogleSignInState phase3.VendorPortalInvite
    sales_crm.SalesAgentConfiguration sales_crm.SalesAgentExecution sales_crm.SalesAutomationExecution
    exports_app.ExportJob
""".split())

# Ownership inheritance follows domain relationships, never the author, user,
# approver, operator or other global principal attached to the record.
PARENT_RELATIONS = (
    'legal_company', 'branch', 'membership', 'tenant_config', 'contract', 'amendment', 'claim',
    'case', 'ticket', 'invoice', 'purchase_order', 'grn', 'payment', 'account', 'batch', 'group',
    'statement', 'journal_entry', 'journal', 'period', 'stock_take', 'stock_item', 'balance',
    'warehouse', 'work', 'session', 'reconciliation', 'match', 'run', 'document',
    'pipeline', 'quotation', 'lead', 'company', 'opportunity', 'campaign', 'automation',
    'patient', 'encounter', 'policy', 'asset', 'discharge_plan', 'plan', 'episode',
    'vehicle', 'trip', 'driver', 'order', 'shipment', 'incident', 'load', 'geofence', 'delivery_attempt',
    'employee', 'payroll_run', 'survey', 'response', 'question', 'workflow', 'step',
    'rule', 'parent', 'configuration', 'schedule', 'queue', 'exception', 'connection',
)

REDACTED_FIELD = re.compile(
    r'password|secret|credential|token|api_?key|(?:public|private|ssh|encryption|signing)_key|'
    r'authorization|cookie|headers|raw_payload|webhook|account_number|routing_number|'
    r'card_number|ifsc|aadhaar|pan_number|bank_details|access_url|signed_url|connection_string|'
    r'device_key|otp(?:_|$)|pin(?:_|$)|idempotency_key|^key$|nonce|signature|last_error|'
    r'^(?:error|debug|payload|response_body|request_body|raw_email|file_path|blob_key|storage_path|object_key)$',
    re.IGNORECASE,
)

# Only structured fields with a known business schema. Integration config,
# arbitrary metadata, raw extraction/provider requests and logs stay outside.
BUSINESS_JSON = frozenset("""
    procurement.PurchaseOrderRevision.snapshot
    healthcare.HospitalPatientInvoice.lines
    inventory.WarehouseLine.serials inventory.StockMovement.serial_numbers
    inventory.StockTake.categories
    hr.HRPayrollStatement.component_snapshot hr.HRPayrollStatement.statutory_deductions
    sales_crm.Opportunity.tags fleet_tracking.FleetRouteSnapshot.route_path
    vendors.Vendor.email_domains
    fleet_tracking.FleetGeofenceVersion.geometry
    fleet_billing.TransportInvoice.billing_snapshot
""".split())


@lru_cache(maxsize=1)
def archive_catalog():
    candidates = {
        model._meta.label: model for model in apps.get_models()
        if (model._meta.app_label in BUSINESS_APPS or model._meta.label in PLATFORM_MODELS)
        and model._meta.label not in EXCLUDED_MODELS and model._meta.managed and not model._meta.proxy
    }
    ownership = {}
    for label, model in candidates.items():
        if any(field.is_relation and field.related_model._meta.label == 'tenants.Tenant' and field.name == 'tenant'
               for field in model._meta.concrete_fields):
            ownership[label] = 'tenant'
    # Resolve short inheritance paths first. The order above controls ties.
    while True:
        discovered = {}
        for label, model in candidates.items():
            if label in ownership:
                continue
            fields = {field.name: field for field in model._meta.concrete_fields if field.is_relation}
            for name in PARENT_RELATIONS:
                field = fields.get(name)
                if field and field.related_model._meta.label in ownership:
                    discovered[label] = f'{name}__{ownership[field.related_model._meta.label]}'
                    break
        if not discovered:
            break
        ownership.update(discovered)

    return (
        tuple((candidates[label], ownership[label]) for label in sorted(ownership)),
        tuple(sorted(candidates.keys() - ownership.keys())),
    )


def archive_fields(model):
    included = []
    excluded = []
    for field in model._meta.concrete_fields:
        qualified = f'{model._meta.label}.{field.name}'
        if (isinstance(field, (models.FileField, models.BinaryField))
                or REDACTED_FIELD.search(field.name)
                or isinstance(field, models.JSONField) and qualified not in BUSINESS_JSON):
            excluded.append(field.name)
        else:
            included.append(field.attname)
    return included, excluded
