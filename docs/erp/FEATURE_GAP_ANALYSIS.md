# Feature gap analysis

The requested Odoo 19 baseline is retained. On 2026-12-29 the official [supported versions](https://www.odoo.com/documentation/20.0/administration/supported_versions.html), [nightly distribution](https://download.odoo.com/) and [Odoo 20 release notes](https://www.odoo.com/odoo-20-release-notes) identify Odoo 20 as stable. Treat Odoo 20 changes as a separate review delta, not silently as version 19 parity.

Reference attempts: the exact requested all-apps, applications.html and developer.html pages returned access errors through the browsing tool. Official indexed [Odoo 19 finance](https://www.odoo.com/documentation/19.0/applications/finance.html), [accounting](https://www.odoo.com/documentation/19.0/applications/finance/accounting.html) and [manufacturing](https://www.odoo.com/documentation/19.0/applications/inventory_and_mrp/manufacturing.html) were available. [Odoo's public repository](https://github.com/odoo/odoo) describes the integrated application families. No source code was copied. Full per-feature documentation/license verification remains pending, especially Enterprise-only functionality.

| Family | Existing evidence | Principal remaining work |
|---|---|---|
| Core and Apps | Tenant/Branch/memberships; Feature/Subscription/product overrides; workspace UI | Legal company hierarchy, dependency-aware activation and version metadata, field-level policy, module marketplace integration. |
| CRM/Sales | Persistent pipelines, leads, opportunities, contacts, tasks and campaigns | Validate current CRM automation; map quotation/order/invoice handoffs and catalogue/pricing before new sales tables. |
| Finance | AP, payments, ledger, banking, settlements and analytics | Report correctness, posting immutability, period locks, numbering concurrency, AR/AP accounting integration and localized fiscal-year rules. |
| Procurement/Inventory | PO, revisions, GRN, stock and warehouse work | RFQ/requisition lifecycle, reservations/costing acceptance tests and financial posting integration. |
| HR/Fleet/Healthcare | Broad existing implementation and tests | Stabilize in-progress changes, run cross-module scenarios, validate external integrations and sensitive-data controls. |
| Manufacturing/PLM/Quality | No dedicated operational manufacturing application registered; inventory has production movement types | Discover any reusable quality records; build BOM, work centres, production orders and reservations only after stock integrity foundation. |
| Projects/Helpdesk/Field service | Existing tasks, contracts and fleet service workflows are related primitives | Do not classify those as full project/helpdesk apps. Define dedicated scoped workflows and acceptance scenarios. |
| Marketing/Commerce/POS | CRM campaigns and communication providers exist | Consent/provider acceptance; standalone commerce/POS lifecycle and offline idempotency remain unverified gaps. |
| Documents/Communication | Existing documents, contracts, notifications and WhatsApp/email intake | Shared record timeline, safe sharing/version lifecycle and provider-supported signatures. |
| BI/Flow/AI/Studio/IoT | Scoped analytics, domain automations, AI adapters, custom fields, fleet telemetry | Shared safe metadata/execution layer; durable event delivery; reject arbitrary code; authenticated device framework. |
| Industry expansion | Healthcare substantial; no equivalent dedicated real-estate/education apps registered | Extend only after shared masters and access model stabilize. Sustainability and equity need separate requirements. |

FEATURE_MATRIX.md indexes the request-level backlog and points to machine-readable rows. Candidate source matches are discovery aids, not proof that a requested feature is implemented or missing. No broad module is marked complete from UI/routes alone.
