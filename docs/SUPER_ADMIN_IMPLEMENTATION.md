# Super Admin control plane

## Repository audit and gap analysis (2026-12-29)

The active stack is Next.js 15 / React / TypeScript with MUI, Tailwind and existing
Mantis components; Django 5 / DRF, PostgreSQL, Redis, Celery, AWS Terraform.
`config.settings.base.ROOT_URLCONF` selects `config.urls.root`. The `apps/`
scaffolding and `kriyoconnect-microservices/` are not a reason to introduce new
services. Preserve shared-schema tenancy and existing tenant foreign keys.

| Brief area | Before this increment | Reuse and remaining gap |
| --- | --- | --- |
| Platform identity and RBAC | Partial | AdminStaff, MFA challenges, credential-bound JWT sessions, revocation; granular permissions and three specialist roles missing |
| Dashboard and analytics | Partial | AdminDashboard, views_analytics, health observations; DAU/MAU, industry revenue, adoption require reliable event instrumentation |
| Organizations/onboarding | Partial | Tenant, Membership, InvitationDelivery, CompanyListCreate, company_operations; provisioning lacks request idempotency; verification/offboarding orchestration incomplete |
| Tenant/multi-company isolation | Partial | Tenant, Branch, BranchMembership, HasTenantMembership; legal company is not distinct from tenant; RLS and comprehensive isolation review pending |
| Applications | Partial | Feature, PlanFeature, TenantFeatureOverride, product_access, entitlements_for; dependency/version/configuration schema lifecycle missing |
| Subscriptions and pricing | Partial | Plan, Subscription, TenantUsage, standalone product subscriptions, configuration service; immutable plan versions and generalized metering incomplete |
| SaaS billing | Partial | BillingInvoice, Payment, refunds, dunning, signed Razorpay webhooks and recovery; generalized provider interface and Stripe absent |
| Global users | Partial | Staff management, memberships, invitations, session revocation; global customer-user search and SSO governance incomplete |
| Support access | Requires refactoring | CompanyImpersonate issues owner access/refresh tokens; replace with consent-based narrowly scoped access |
| Database management | Missing control-plane workflows | Disaster recovery runbook exists; tenant export/restore, backup inventory, recovery rehearsal integration absent |
| Infrastructure | Partial | system_health, incidents, Celery monitor command, Prometheus/Sentry; AWS utilization and certificate inventory not unified |
| Integrations | Partial | ERPConnection/ERPSyncRun, webhook deliveries, email, GPS and healthcare adapters; unified masked platform inventory incomplete |
| AI and automation | Partial | HR AIAgent/AgentExecution, sales automation and healthcare jobs; unified metering/approval/queue controls missing |
| Security/compliance | Partial | MFA, SecurityAlert, GDPRRequest, consent/retention records; workflows do not establish legal compliance |
| Audit | Requires hardening | AdminAuditLog blocks instance mutation, but queryset updates/deletes bypass it; database enforcement and external immutable archive needed |
| Customer support | Partial | HRHelpdeskTicket is HR-scoped; platform ticket/SLA/communications center missing |
| Announcements | Partial | Announcement, NotificationTemplate, delivery infrastructure; scheduling/targeting/preferences need integration |
| White label/settings | Partial | WhiteLabelConfig, DomainVerification, ProductBrandProfile and branding APIs; global defaults/tenant overrides not fully unified |
| UI | Partial | Existing `/admin-console` contains companies, billing, plans, security, health, analytics and audits. New tools extend this workspace. |
| Backend conventions | Implemented foundation | Modular apps, DRF, service modules, OpenAPI, transactions, Celery; use those conventions |
| Data model | Partial | Reuse existing entities above; avoid duplicate Organization/Subscription/Billing models |
| Industry onboarding | Partial | solution_catalog and solution plan seeding exist; verification-driven configuration templates pending |
| Testing/readiness | Partial | Broad pytest/Vitest/Playwright suites exist; full platform acceptance, load, PostgreSQL concurrency and recovery validation pending |

Existing business domains: sales_crm (CRM/sales), hr (HRMS/payroll), ledger
(accounting), invoices/reconciliation/matching/payments (AP/reconciliation),
procurement/inventory (purchase/stock/warehouse), contracts, fleet and fleet_*
(logistics/TMS/fleet), healthcare, business_analytics, documents and ERP adapters.
Manufacturing, real estate and IoT are not verified complete modules; catalog
labels must not be interpreted as working ERP implementations.

## Current implementation

The continuation goes beyond the initial control-plane foundation. It retains
Tenant, Membership, Feature, Plan, Subscription, TenantUsage, Payment,
BillingInvoice, ERPConnection, AIAgent, AgentExecution, Announcement, canonical
notification inbox, and BulkJob as the existing sources of truth.

| Dependency layer | Implemented behavior |
| --- | --- |
| Identity and access | Existing `/admin-console`, verified staff MFA, eight roles, granular allow/deny overrides, session invalidation, read-only write protection, legacy endpoint denial enforcement |
| Provisioning and support access | Transactional idempotent company onboarding with existing invitation outbox; customer-approved expiring read-only support summaries; old owner-token impersonation retired |
| Applications | Version/release/permission/schema metadata, acyclic dependencies, tenant configuration, backend entitlement enforcement, deterministic global/plan/organization percentage rollouts |
| Commercial contracts | Immutable plan versions, frozen prices/currency/features/products/limits, guarded initial subscription binding, existing verified checkout integration and explicit payment-provider boundary |
| Quotas and structure | Serialized idempotent usage reservations, opt-in API/document metering, active user/company/branch limits, legal companies and tenant-safe branch assignment |
| Organization operations | Scoped organization detail tabs, subscription dates/status, operational suspension and restoration of the recorded original state; no trial extension or commercial activation during resumption |
| Global accounts | Searchable directory, tenant-scoped drill-downs, customer account suspension/reactivation, global JWT/refresh revocation, protection of self/platform staff accounts |
| Support | Customer/staff ticket center, categories, priorities, assignment, public/private messages, response/resolution SLA snapshots, scheduled breach escalation, satisfaction ratings, analytics, published help articles |
| Notifications | Scheduled targeted in-app delivery, preference suppression, bounded batches, delivery history, idempotency, customer owner consent-request notifications |
| Governance | Typed settings, maintenance/registration switches, MFA assurance age, connection-source CIDRs, existing registered job toggles, AI activity/approval controls, token-count execution inventory |
| Reporting | Currency-separated gross receipts, dated refunds/net cash, current MRR/ARR with explicit unknown prices, plan/industry breakdowns, organization/date/industry/plan filters |
| Data and observability | Read-only database/RDS observations, migration count, recent-MFA metadata exports and payload expiry cleanup, optional Prometheus metrics, opt-in deduplicated daily activity and retention |
| UI | One Administration dashboard and sidebar, page and record search, paginated tables, scoped detail tabs, confirmation dialogs, and capability-aware actions |

The initial audit table above is a **before-change** gap analysis. The inventory
above and limitations below supersede its implementation status.

## Lifecycle and operational continuation (2026-12-30)

Organization governance is revision guarded and serialized on Tenant. Profile
edits preserve unrelated settings. Name/GSTIN/contact identity edits reset
verification even through legacy model writes. Verification requires reviewed
evidence and an active unrestricted owner. Trial extensions require the current
subscription and expected end date; they never establish paid access.

Membership controls reserve invitation seats, use the encrypted invitation
outbox, and protect the last unrestricted owner. Platform staff cannot become
customer owners through this workflow. Archive blocks ordinary workspace access,
revokes invitations/support sessions and clears domain verification. Restore
preserves subscription terms without resurrecting credentials. Offboarding needs
a separate dedicated customer owner's authorization and fresh staff MFA; legal
holds and retention deadlines are enforced without automatic business deletion.
An owner with no active workspace can sign in directly to
`/organization-approvals?organization=<uuid>`; the API checks ownership separately.

Branding edits expose only presentation fields. Raster uploads are validated.
DNS uses expiring exact TXT challenges, bounded attempts and stale-challenge
checks. TLS/routing remains ingress managed; DNS verification alone does not
certify domain deployment readiness.

Full-cycle subscription transitions freeze version, amount, currency, billing
cycle and source terms. Active contracts wait until renewal. Ambiguous gateway
orders require reconciliation. Verified paid receipts/invoices survive holds;
entitlements activate only after source/resource checks. Period-end cancellation
preserves paid time and access checks enforce its deadline without waiting for
the scheduled worker. Immediate bound-version proration remains unsupported.

Integration policies enforce global denial and tenant/minute limits in ERP
adapter requests and the NVIDIA HR AI runtime. Credential replacement encrypts
secrets and disables the connection until retested. Inbound retry keeps the
original customer actor and an idempotent request key. Uncertain outbound writes
are inventoried without automatic replay. Other provider sources remain
explicitly read only where their runtime gate is unsupported.

Resource checks cover reserved invitations, branches, legal companies, canonical
Document bytes, ERP connections and WhatsApp endpoints. These gauges do not
cover every private attachment/S3 object or provider. The HR AI engine claims one
provider execution, reserves conservative token capacity, settles reported
usage, and retains uncertain capacity for evidence reconciliation. Byte-based
capacity is not a universal tokenizer guarantee; provider overages are recorded
and consume budget. No provider costs or usage billing are fabricated.

Company/branch editing has stale-write etags and default-branch rules. App and
PostgreSQL guards prevent moving accounting history across tenants, reassigning
its company/code, or changing a company currency after journals exist. These
guards preserve history; they do not establish fully isolated company books,
historical ownership backfills or multi-currency consolidation.

The Accounting workspace can select a legal company within the operator's branch
access. Account and journal registers apply the same company scope as journal
detail. New manual postings to a company branch capture its company and currency.
Reversals inherit those fields. Historical and automated entries without verified
currency retain an empty snapshot and appear separately as exclusions in the
dated company journal activity report. The report totals posted debit and credit
activity per recorded currency.

Support conversations have stable audience/user/ticket-bound signed pagination.
Resolution/reopen events are append only; internal assignment/escalation events
remain private. Older tickets have no invented history. PDF/PNG/JPEG attachments
require a clean malware scan, private storage and authenticated downloads. There
are no public file URLs. Cleanup respects legal holds and promised retention,
removes file payloads and retains metadata/audit records.

Privacy management reuses GDPRRequest with specialist capabilities, identity and
response/fulfillment evidence, reviewed deadlines, stale-write checks and terminal
states. Legal holds block deletion fulfillment. Legacy privacy mutation routes
are read only. This records approved external handling; it does not execute
subject-data erasure/export or certify GDPR/DPDP compliance.
Customers can download their own profile, workspace membership and consent
records from Account security. This narrow JSON export has no stored artifact,
and requests require an explicit active workspace membership. It is separate
from fulfillment of a reviewed privacy case.
Customers can also submit and track their own privacy requests there. The case
enters the staff review queue with the subject ID. Independent identity checks
and fulfillment evidence apply as usual. The intake deadline is an operational
review target that staff can revise.

Lifecycle templates reuse NotificationTemplate and the canonical customer inbox.
Only allowlisted plain-text substitutions are evaluated. Templates default to
disabled and need fresh-MFA review to enable. Onboarding, trial, period-end and
payment-action notices target unrestricted dedicated customer owners, respect
`subscription_lifecycle` preferences, and keep delivered/suppressed history.
Retries do not repeat an event. Bounded tenant cursors avoid starvation. This
workflow implements in-app delivery; email/SMS/WhatsApp delivery is not enabled.

## Architecture and safety boundaries

Company chart and calendar setup is available under Accounting after selecting a
legal company. An unrestricted finance member can create accounts and periods,
update account names and availability, close an open period and post a balanced
manual journal. The workspace owner activates the book on an open period's start
date and can reopen closed periods or lock them. Once activated, applicable
posting dates require both the company chart and an open company fiscal period.
Legacy workspace and branch closures continue to apply. Automated posting sources
require explicit company currency mapping before using the new company books.

Historical attribution requires a preview of a posted, unclassified journal
that predates cutover. The owner confirms a reviewed source evidence reference
and company currency. Reversed entries are attributed as a matched pair.
Existing journals remain immutable. Attribution feeds company activity totals
and does not restate opening balances or map historical accounts into the new
chart. Historical opening reconciliation derives nonzero balances from verified
same-currency journals and dated branch openings. The owner maps each account,
enters the independently reviewed net amount, and confirms an exact preview.
Income and expense balances must be closed before this migration. The service
posts one balanced opening journal on the cutover date and records the source
mapping. Unassigned legacy journals remain outside the company totals. The
company trial balance uses the opening and later company-chart postings.

The Super Admin export screen creates a bounded tenant accounting snapshot with
companies, branches, chart accounts, calendars, journal headers and lines, and
historical attributions. Downloaded snapshots carry installation-signed integrity
metadata and can be staged for ten minutes with `data.restore` and fresh MFA.
The staged upload has a 90-day signature acceptance window and must match the
target tenant. Selective restore previews chart and/or calendar setup for a
company in that tenant with matching currency, no journals and empty selected
sections. Commit inserts the selected setup in a single transaction. Imported
calendar periods begin open, the company book remains inactive, and existing
data is never overwritten. Opening balances and workflow state are excluded from
automated restore.

Chart and period restores into the original company preserve the original
record IDs so eligible journal lines can reference their original accounts.
Setup copied into another company in the same tenant receives new IDs.

The tenant business snapshot covers procurement, warehouse, supplier finance,
sales, commercial quotations, fleet operations, HR and payroll, contract
registers, patient and claim registers, settlement and reconciliation records,
and platform billing. Its manifest lists the included datasets, verified file
namespaces, and eligible restore types. The optional file bundle covers canonical
documents, HR private documents, healthcare claim and clinical documents,
private contract and support files, offline product receipts, and verified
statement and settlement source files. The combined binary budget is 8 MiB
within a 16 MiB snapshot. An invalid path, missing required file or checksum
mismatch fails the JSON export.

The **Tenant ERP archive** action on the same page queues a ZIP64 export in
Celery. It streams tenant-owned ERP records as per-model NDJSON, preserves
many-to-many links, and copies registered files as binary entries. The signed
manifest records the model counts, omitted fields, shared catalog exclusions,
and digests. The file index identifies each file by model, record ID and field.
Legacy branding, contract, incident and privacy export files are read only
when their registered keys match the legacy namespace and belong exclusively
to the selected tenant, including across reseller schemas. Missing, ambiguous
or corrupt files are listed with an omission reason.

Archive generation reads a consistent PostgreSQL snapshot and keeps ZIP data
out of the database. Set `PLATFORM_TENANT_ARCHIVE_MAX_BYTES` to size the worker's
uncompressed export limit, which defaults to 20 GiB. Use configured private S3
storage or share `TENANT_ARCHIVES_PRIVATE_ROOT` between the web and worker
processes. Provision worker temporary disk for the archive and the largest
source file. Archives expire after 24 hours and the Celery retention task
removes them. Requesting an archive and minting its single-use download ticket
require fresh MFA.

Selective restore can start from a completed ZIP archive or a saved ZIP in
**Data export and recovery**. Saved ZIPs upload in 8 MiB parts. A worker verifies
the installation signature, tenant, reseller and 90-day acceptance window,
then streams the selected datasets and files and checks them against the
signed manifest. The console previews the same supported record types as the
JSON workflow, including chart and calendar setup, missing companies and
branches, vendors, draft orders, canonical documents, paid invoices, receipts,
and eligible journal drafts. The review binds the requested IDs and operation
to the verified selection. Confirmation reruns the corresponding restore
checks. The selected record metadata stays bounded and private document bytes
are staged separately, so the archive and individual documents can exceed
the 16 MiB JSON limit.
For local storage, share `TENANT_ARCHIVE_RESTORE_PRIVATE_ROOT` between the web
and worker processes. ZIP restore sources expire within two hours and a ready
selection expires within ten minutes. Cleanup removes their staged files.

Data export and recovery in the existing Admin Console stages both signed
snapshot formats. A tenant business restore can include missing legal companies,
branches, vendors, draft purchase orders and their lines, and included canonical
documents. The preview resolves dependencies in that order. An original default
branch becomes default only when the live tenant has no default branch. Existing records,
revised, invoice-linked or received orders, unknown branches, and changed previews block
commit. Vendors return unapproved and draft orders resume from draft. Documents
are written to new tenant-scoped storage keys with verified bytes. The restore
preserves record identifiers without replaying approvals, payments or stock
movements.

Staff can recover a financially locked paid invoice when its original allocations
fully reconcile. Existing payments must match the signed snapshot. A missing
payment can be inserted as a historical record when it has an external reference,
a currency, and is fully allocated to that invoice. An accepted receipt requires
its original approved purchase order and available order quantity. A physical
receipt also requires its original posted stock movements. These operations
insert original records and audit the commit. They do not initiate payouts,
repeat stock postings, or rerun approvals.

Staff can recover a standalone manual journal or a supported invoice, payment,
or receipt accrual journal as a draft in its original company book. The restore
preserves journal and line IDs, amounts, and source links. The workspace owner
reviews and posts through Accounting. A linked draft requires its source record
to match the signed snapshot and remain unchanged at posting. Posting also
revalidates the company, currency, accounts, and original open fiscal year.

For a missing company, first recover its company and branches from the business
snapshot. Restore chart and calendar setup into the original company ID, then
have the workspace owner activate the book on the exported start date. Review
the original opening balances and the open fiscal period before recovering any
eligible standalone manual journals.

`platform_access.py` owns capabilities, `platform_views.py` the common guarded
view and pagination helpers, and `platform_services.py` audited transactions.
The feature-specific service/API modules remain in `admin_console`; no new
microservice or duplicate billing/tenant engine was introduced. Both active and
legacy Django URL configurations include `/api/v1/platform/`.

The customer shell leaves administration to `/admin-console`. Platform tools
render under `/admin-console/tools/` in the existing Administration layout. The
original dashboard includes customer activity, and company detail links lead to
the scoped lifecycle tools. Old `/super-admin` bookmarks redirect into the same
console. Staff capabilities come from the verified `/api/v1/admin/auth/me`
response. Each platform API still enforces its own capability. Existing
sign-in and MFA lead to the same Administration console for every staff role.
Specialist roles use the capability-scoped overview inside that layout.
The frontend never substitutes mock responses in production.

Tenant OWNER and Django `is_staff` alone confer no platform authority. Support
requests never mint customer tokens. Consent requires an active, unrestricted
owner of the explicit `X-Workspace`; staff cannot approve their own request.
Each session is bound to its requester, expires, can be revoked, and exposes
operational counts only. Customer business documents remain outside this scope.

Application configuration uses a bounded, non-executable JSON-schema subset.
Credential-named configuration fields are rejected. Graph edits serialize on the
catalog, reject cycles, and revalidate saved configurations. Dependent apps must
be disabled first. An out-of-plan application grant also requires
`billing.manage`. Rollout gates only restrict licensed access and are evaluated
on cached entitlement reads as well. Disabling an app preserves its records.
Catalog metadata does not install executable packages or complete absent ERP
modules such as manufacturing or IoT.

Plan publication snapshots existing catalog terms. A version can initially be
bound only to an ONBOARDING/TRIAL subscription on the same plan, without existing
payment quotes; existing resource counts must fit. Legacy subscriptions stay
unbound. Verified checkout uses the frozen currency and price. Product-specific
subscriptions retain their independent billing state. `payment_providers.py`
defines the explicit provider contract and Razorpay adapter used by staff
checkout. Unsupported providers fail without falling back to another gateway;
Stripe has no verified settlement adapter yet. Mismatched plan/version
pairs fail closed.

Usage reservations serialize on the tenant and deduplicate by metric/event UUID,
including across months. They never charge money. Supported consumable metrics
are `api_requests`, `documents`, `ai_tokens`, and `automation_executions`.
Resource gauges are `users`, `companies`, and `branches`. Storage and integration
quotas are rejected until reliable corresponding write-path meters exist.
API quotas apply to versioned contracts through HasTenantMembership; identity,
billing recovery and consent remain reachable. Independent HR permissions and
all other module-specific entry points are **not yet comprehensively metered**.
Canonical Document creation meters opted-in contracts; bulk ORM writes bypass
model save hooks. AI/automation reservations are reusable APIs, not proof that
every provider/worker is integrated. No usage-based cash billing is implied.

Organization operational holds preserve subscription identity, plan and dates.
Resumption only restores the preceding state recorded by this workflow; legacy
billing suspensions need their existing recovery flow. Expired trials remain
expired. Legal companies are organization structure, **not** a migration of
historical accounting ledgers into company-specific books.

Global account actions affect every membership, as the confirmation explains.
They cannot target the current user or any platform staff account. Revocation
increments User.session_version, checked for both access and refresh tokens.
Password reset also revokes prior sessions. Existing tokens with no version
remain valid only while the account's version is zero.

Support articles are operator-authored plain text, published explicitly to all
customer workspaces. Private HR AI KnowledgeBase content is never republished.
Ticket internal notes are excluded from customer responses. Credential-pattern
masking is an additional safeguard, not comprehensive DLP. Ticket bodies can
contain customer-authored information; avoid inserting sensitive records.
Messages are bounded to the latest 100; attachments are not enabled.

Announcement delivery uses the existing notifications.Notification inbox, not a
second delivery channel. Preference opt-outs create SUPPRESSED receipts so
batches make progress; inbox queries exclude those records. Targeting uses the
latest subscription, industry, organization and enabled application set.
Publication/expiry dates are respected. Batches are bounded to 200 recipients,
with at most five announcements selected per minute. No new email delivery or
email-template provider was introduced. Historical announcements are marked
completed by migration 0046 to prevent surprise retroactive sends.

Metadata exports require `data.export`, confirmation, an audited reason, and MFA
within ten minutes. Downloads are requester-bound and expire in ten minutes.
Scope is organization identity, membership emails/roles, companies and branches;
configuration secrets and business/healthcare documents are excluded. Limits are
10,000 memberships and 1,000 branches/companies. A scheduled task clears expired
generated payloads in batches of 100 while preserving operation/idempotency and
audit history. These exports contain personal information and require access
controls for the database and backups too.

Prometheus queries are fixed, bounded and read-only; no user-supplied PromQL,
host, SQL or command is accepted. Redirects are rejected. Missing sources return
NOT_CONFIGURED; source failures return UNAVAILABLE. Daily activity is opt-in and
records one successful authenticated observation per user/tenant/day through
instrumented permission paths. Monthly activity is a distinct-user rolling
30-day count. Module counters cover instrumented successful APIs, not complete
adoption of every ERP module. Collection has no historical backfill. Retention
only removes these derived activity records, not business or audit history.

## API inventory

All staff APIs below are under `/api/v1/platform/`, require an active verified
platform identity, and use method-specific capabilities. Pagination accepts
`page` and `page_size` (maximum 100). Search is bounded. Unsupported methods fail
closed. DRF serializers validate mutations; relevant request contracts have
OpenAPI annotations. The entire legacy OpenAPI schema is not newly rewritten.

| Route | Methods and purpose |
| --- | --- |
| `me`, `overview`, `search`, `monitoring` | GET identity, lifecycle/activity, capability-scoped search, metrics |
| `organizations` | GET directory; POST idempotent existing onboarding (`Idempotency-Key` UUID) |
| `organizations/{id}` | GET safe operational summary and subscription dates |
| `organizations/{id}/lifecycle` | POST expected subscription/status plus confirmed suspend/resume |
| `organizations/{id}/legal-companies`, `.../structure` | Company list/create; branch assignment |
| `organizations/{id}/profile`, `.../verification`, `.../trial`, `.../administrators`, `.../invitations/{id}` | Revision-checked identity, trial and membership governance |
| `organizations/{id}/branding`, `.../brand-assets`, `.../domain`, `.../archive`, `.../retention`, `.../offboarding` | Branding, proof of domain ownership, archival and offboarding |
| `organizations/{id}/subscription-transitions`, `.../subscription-cancellation` | Frozen renewal quote, checkout, verification and reconciliation, period-end cancellation |
| `organizations/{id}/resource-budgets`, `usage-reservations` | Resource gauges, reserved capacity, evidence reconciliation |
| `integration-providers`, `integration-sync-runs`, `integration-uncertain-writes`, `integration-webhook-deliveries` | Runtime policies and operator diagnostics |
| `tickets/{id}/attachments`, `.../{attachment_id}` | Private scanned upload/list/download |
| `privacy-requests`, `privacy-requests/{id}` | Evidence-based privacy review |
| `notification-templates`, `notification-deliveries` | Scheduled lifecycle templates and in-app delivery history |
| `applications`, `applications/{key}` | Registry list/detail, PUT metadata/dependencies/schema |
| `applications/{key}/rollout` | GET/PUT existing feature-flag gates |
| `organizations/{id}/applications`, `.../{key}` | Scoped entitlement/configuration list and PUT |
| `plans`, `provisioning-plans`, `plans/{id}/versions` | Catalog, provisioning choices, immutable publication |
| `organizations/{id}/subscription-version` | POST initial contract binding |
| `usage` | GET counters; POST justified idempotent usage reservation |
| `billing`, `reports/revenue` | Invoice inventory and real currency-separated analytics |
| `users` | GET directory; PATCH activate/suspend/revoke customer sessions |
| `integrations` | Masked ERP connection health inventory |
| `automation` | Existing PeriodicTask inventory; PATCH registered-task enablement |
| `ai-agents`, `ai-executions` | Policy toggles and redacted execution/token metadata |
| `tickets`, `tickets/{id}`, `support-assignees`, `support-slas` | Ticket operations and SLA policy |
| `support-articles`, `support-articles/{id}`, `support-analytics` | Reviewed help content and real support aggregates |
| `announcements`, `announcements/{id}/deliveries` | Compose/schedule and delivery history/processing |
| `settings` | Typed allowlisted global defaults and security/maintenance policy |
| `database`, `database/backups` | Read-only database and configured RDS snapshot observations |
| `exports`, `exports/{id}/download` | Scoped generated metadata exports |
| `accounting-exports`, `accounting-exports/{id}/download`, `accounting-exports/stage`, `accounting-setup-restore` | Tenant accounting snapshots and previewed same-tenant chart/calendar recovery |
| `tenant-business-exports`, `tenant-business-restore` | Business snapshots, verified document export and selective company, branch, vendor, draft order and document recovery |
| `tenant-archives`, `tenant-archives/{id}`, `tenant-archives/{id}/ticket`, `tenant-archives/{id}/download` | Background ZIP64 export with a signed coverage manifest and one-time native downloads |
| `archive-restore-sources`, `archive-restore-sources/{id}/part`, `archive-restore-sources/{id}/selection` | Stage and verify ZIP archives and prepare a scoped restore preview |
| `workflow-record-recovery` | Preview and restore reconciled paid invoices and accepted receipts |
| `journal-recovery` | Preview and recover eligible manual and workflow-linked journals as drafts for workspace owner approval |
| `access`, `support-sessions`, `support-sessions/{id}` | Capability overrides and consent-bound support access |
| `audit`, `security`, `infrastructure` | Redacted audit and existing incident inventories |

User directory, billing, usage, ERP integration and ticket inventories accept an
exact validated `tenant_id` filter for organization detail tabs. Audit accepts
`tenant_id`, `actor_id`, inclusive `start`/`end` dates, and action text search.
Audit deliberately excludes legacy free-form reasons/metadata because they may
contain secrets or personal data.

Customer APIs are `/api/v1/support/tickets`, `/support/tickets/{id}`,
`/support/articles`, and `/support-access/consent`; all require authentication and
explicit `X-Workspace` membership checks. Customers cannot select an arbitrary
organization by payload. Owners see their organization's tickets; other eligible
members see their own tickets. Branch-scoped identities are refused. Customer
pages are `/support-center` and `/support-access`.

## Database changes

Include all prerequisite migrations already present in this working tree.

| Migration | Change |
| --- | --- |
| admin_console 0040 | Roles, granular overrides, support access, provisioning idempotency |
| 0041 | PostgreSQL append-only audit trigger |
| 0042 | Application metadata, dependencies and tenant configuration |
| 0043 | Immutable plan versions, subscription binding, usage events |
| 0044 | PostgreSQL update/delete guards for plan versions and usage events |
| 0045 | Platform support tickets/messages/SLA policies |
| 0046 | Targeted announcements, completion backfill and typed settings |
| 0047 | Opt-in daily user activity with uniqueness constraints |
| 0048 | Operator-authored published support articles |
| 0049 | Organization verification, retention/legal holds and offboarding |
| 0050 | Frozen renewal transitions and period-end cancellation |
| 0051 | Integration runtime policies and minute counters |
| 0052 | AI capacity reservations and reserved usage counters |
| 0053 | Dependency bridge for organization accounting guards |
| 0054 | Support lifecycle events with PostgreSQL append-only guard |
| 0055 | Privacy case revision, identity/completion evidence and request key |
| 0056 | Private support attachments and retention metadata |
| 0057 | Customer privacy intake provenance |
| accounts 0008 | Global customer session version |
| tenants 0007 / 0008 | Legal companies and PostgreSQL composite tenant/company branch FK |
| tenants 0009 | Accounting ownership/code/currency database guards |
| ledger 0003 | Additive journal company/currency snapshots and PostgreSQL mutation guard |
| ledger 0004 | Company chart scope, fiscal periods and activation date |
| ledger 0005 | Reviewed historical journal attribution records |
| ledger 0006 | PostgreSQL tenant/company constraints, period overlap and immutable evidence guards |

SQLite validates portable schema and model behavior, not PostgreSQL triggers,
locking or the composite FK. Isolated PostgreSQL replay/regression results are
recorded below. Reversing migrations destroys new records and removes integrity
protections; production rollback requires a reviewed retention/recovery plan.

Revenue includes captured payments that were later partially or fully refunded.
Gross receipts use payment dates; processed refunds use their processing dates.
Undated processed refunds make period net cash explicitly unavailable rather than
assuming zero. This is cash reporting, not accrual recognition or a complete
financial ledger. Current MRR remains separate from the selected cash period.

Shared-schema tenancy remains the selected architecture. Enabling RLS on only
a few tables would leave unprotected cross-table paths and can break platform
queries and pooled worker connections. A complete RLS rollout requires a
transaction-local tenant context for HTTP, workers and exports, separate
platform authority, pool-reset guarantees and a tested tenant-table inventory.
The new composite branch/company FK adds database defense now; comprehensive
RLS is not silently enabled or represented as complete.

## Default role matrix

| Role | Default authority |
| --- | --- |
| SUPER_ADMIN | All capabilities; only role able to administer capability delegation |
| ADMIN | Organization read/provision/manage, applications read/manage, global users read/manage, support requests, overview |
| BILLING_ADMIN | Organization read, billing read/manage, usage read, overview |
| SUPPORT | Organization/application read, support requests, tickets/articles read/manage, overview |
| SECURITY_ADMIN | Security/audit/global user read, account management, privacy read/manage, overview |
| INFRA_ADMIN | Infrastructure/database/integration read, automation read/manage, overview |
| AUDITOR | Overview, organization/application/audit/privacy read only |
| READ_ONLY | Overview, organization/application read only |

Super Admin can grant/revoke other catalog capabilities on other staff. Unknown
capabilities and self-changes fail closed. AUDITOR/READ_ONLY never acquire writes
through overrides. An override revokes the target's sessions. Specialist roles
are confined to capability-scoped APIs. Legacy role restrictions still apply.
Legacy permission subclasses now enforce their declared roles, explicit denials
also cover mapped legacy mutation domains, API-key rotation returns the actual
stored key, and positive unverified proration only creates a PENDING quote.
A pending charge never grants an upgrade through that legacy path. The legacy
proration calculator remains INR-only and does not support bound-version
transitions; those are rejected rather than silently repriced.

## Deployment and operational configuration

Use existing PostgreSQL, Redis/Celery, private storage, email and JWT/MFA settings.
Deploy reviewed backend schema/services before the new frontend. Rehearse all
pending migrations on disposable PostgreSQL staging with a verified backup;
review the complete dirty working tree because unrelated ERP work predates this
continuation. No production migration, live payment or destructive recovery was
executed during implementation.

Optional environment settings:

| Setting | Default and purpose |
| --- | --- |
| `PLATFORM_RDS_INSTANCE_IDENTIFIER` | Empty; enable sanitized RDS snapshot inventory with read-only AWS permissions |
| `PLATFORM_PROMETHEUS_URL` | Empty; configured existing Prometheus endpoint |
| `PLATFORM_PROMETHEUS_TOKEN` | Empty; optional server-only bearer credential, HTTPS required |
| `PLATFORM_ACTIVITY_ENABLED` | `0`; opt-in daily activity collection |
| `PLATFORM_ACTIVITY_RETENTION_DAYS` | `90`, clamped 31–3650; derived activity retention |

Typed runtime settings include registration, maintenance, company currency and
IANA timezone defaults, HTTPS terms/privacy URLs, platform MFA maximum age
(5–1440 minutes), and platform connection-source CIDRs. A CIDR update must include
the observed current connection to reduce lockout risk. This deliberately trusts
REMOTE_ADDR, not arbitrary forwarded headers. Behind a proxy, client-IP policy
must also be enforced at the trusted ingress. Never store credentials in these
settings. Company defaults do not rewrite historical business currency.

Celery beat must run for announcement delivery and SLA escalation (60 seconds),
export-payload expiry cleanup (300 seconds), and opt-in activity retention
(daily). Existing workers and Redis must be operational. SLA policies apply when
a ticket is created; configure them before creating SLA-bound tickets.
Bootstrap staff using the existing verified operator commands and complete MFA;
no hidden seed account was introduced.

Test-only `DJANGO_TEST_SQLITE=1` must never be enabled in production. Real replay
uses `admin_console.platform_migration_settings` and a new
`.dev-runtime/platform-migrations-<unique-id>/schema.sqlite3`; the settings reject
all other paths. Frontend browser verification uses port 3131 and its isolated
`.next-platform-verify` directory unless PLAYWRIGHT_BASE_URL is supplied.
Snapshot and restore Next-generated tsconfig/next-env edits around verification.
Support attachment uploads use the existing `HR_CLAMD_HOST`, `HR_CLAMD_PORT`
and `HR_CLAMD_TIMEOUT_SECONDS` scanner configuration. `SUPPORT_PRIVATE_ROOT`
can select the local private storage directory via Django settings. Production
S3 uses the private `support` namespace. Celery beat checks attachment retention
hourly and lifecycle notices every five minutes. Templates begin disabled.

For real PostgreSQL checks, `backend/scripts/start_platform_postgres_test.ps1`
creates a labeled, disposable loopback container and returns a manifest path.
Set `PLATFORM_PG_MANIFEST` to that path, then run `manage.py migrate` with
`--settings admin_console.platform_postgres_settings`. Clear synthetic seed data
with `manage.py flush --noinput` using those same guarded settings. Run pytest
with `--reuse-db --nomigrations --ds=admin_console.platform_postgres_settings`
against the schema already migrated by Django. Stop the isolated container with
`backend/scripts/stop_platform_postgres_test.ps1 -Manifest <manifest>`.

## Verification

Current recorded checks:

| Check | Result |
| --- | --- |
| PostgreSQL platform, accounts, ERP, communications, ledger and documents | 475 passed, 1 skipped before ledger 0003 and customer export |
| Platform components plus navigation and MFA frontend suites | 44 passed |
| Chromium Administration console, legacy redirects, relocated platform tools and accounting workflows | 18 passed |
| Backend unified identity, platform permissions, and accounting workflow regressions on SQLite | 45 passed, 1 skipped |
| PostgreSQL ledger, accounting exports and recovery, and workspace register checks | 39 passed |
| PostgreSQL ledger migrations 0004–0006 apply, reverse and reapply | Passed in the disposable ledger database |
| PostgreSQL ledger, company registers, database guards and privacy export | 43 passed |
| Final PostgreSQL privacy review, customer intake and export after 0057 | 5 passed |
| Focused platform TypeScript | Passed |
| Django system check and migration-drift check for admin_console/accounts/tenants | Passed |
| Fresh guarded SQLite migration replay to 0048; reverse to 0041; reapply 0048 | Passed |
| Git whitespace check for touched platform domains | Passed; existing CRLF warnings remain |

The broad admin_console/accounts run initially had 49 fixture errors because
the sandbox could not allocate pytest's default temporary folder. A rerun with
a fresh workspace-local `--basetemp` passed those upload cases and produced the
349-passed result above. Four skips cover PostgreSQL-specific validation and
opt-in live standalone browser cases. The separate platform Chromium suite ran
all seven checks. Next-generated config changes were restored byte-for-byte.
The final focused follow-up after the adapter and refund-reporting changes
passed 71 tests with one PostgreSQL-only skip. It overlaps the broad suite;
these counts should not be added together as distinct tests.

Reproduce from backend:

```powershell
$env:DJANGO_TEST_SQLITE = '1'
.\.venv\Scripts\python.exe -m pytest admin_console accounts -q --nomigrations --basetemp=<new-workspace-local-temp-directory>
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations admin_console accounts tenants --check --dry-run
```

From Frontend:

```powershell
npx tsc -p tsconfig.platform.json --pretty false
npx vitest run src/components/admin/platform-workspace.test.tsx src/components/admin/platform-management.test.tsx src/lib/navigation-access.test.tsx src/lib/workspace-navigation.test.tsx 'src/app/(admin)/admin-mfa/page.test.tsx'
npx playwright test --config playwright.platform.config.ts
```

Browser tests intercept API responses only in test fixtures. ORM/API integration
tests exercise real application behavior separately. The focused TypeScript
configuration avoids pre-existing conflicting generated route types from other
Next build directories; a full repository production build is not established.

## Explicit remaining enterprise work

1. Historical accounting exceptions involving unassigned journals, midyear income
   mapping, FX and consolidation, verified automatic posting sources and broader tenant/RLS review.
2. Recovery of missing receipt stock effects, shared payment allocation groups,
   reversed journals, and other workflow states. Files without a verified
   registration and raw credentials, arbitrary configuration payloads, and
   shared global records remain outside tenant archives. Broader privacy
   fulfillment, retention-aware deletion, and external audit archival also remain.
3. SSO governance, supported email channels, Stripe, active-contract proration,
   generalized pricing, and historical subscription conversion and churn events.
4. Metering across other workers, providers, storage and integrations, with
   verified usage and cost evidence for metered pricing.
5. Cross-module retry queues and operational histories, deployment and certificate
   inventory, slow-query and pool observations, and broader infrastructure metrics.
6. Global branding defaults, legal-document versions, industry onboarding templates,
   saved filters and broader legacy capability migration.
7. Full ERP regression, production load testing, deployment rehearsal and recovery drills.

Destructive restore/deletion stays unavailable until technically supported and
rehearsed. Missing integrations and unknown metrics remain explicit rather than
showing fabricated readiness, revenue, costs or availability.
