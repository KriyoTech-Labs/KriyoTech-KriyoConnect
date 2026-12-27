# KriyoHealth Phase 1 progress

KriyoHealth is an opt-in Healthcare workspace with revenue assurance, department access, supplier matching, inventory intelligence, and reporting.

| Workflow | Implementation |
| --- | --- |
| Executive overview | Branch and department filters, live revenue and supplier invoice trends, inventory alerts, review activity, and separate insurer shortfalls |
| Financial evidence | Atomic CSV and XLSX imports, legacy template compatibility, evidence validation and idempotent replay |
| Revenue assurance | Effective-dated rules for missing charges, discounts, billing and collection differences, contracted tariffs, duplicate posted charges, final insurer shortfalls, excess refunds and receipt reconciliation. Authorized review, separate correction approval and recovery evidence. |
| Procurement | ERP invoice selection, departmental tags, KriyoVerify three-way matching, and purchasing and reconciliation reports by department and supplier |
| Inventory | Existing warehouse lots and balances, expiry and reorder alerts, first-expiry-first-out picking, and a planning report with posted 30-day issues |
| Reporting | Five reports with authorized CSV/PDF exports. Personal schedules generate the latest in-app report daily, weekly, or every 30 days through Celery. |
| Department access | Organization-wide owners assign branch and department pairs to workspace members. The backend applies those grants to revenue, imports, review, tagged invoices, and report reads and exports. Scheduled snapshots are checked again against current access. |

Department grants apply to Healthcare. Shared warehouse stock and supplier matching across departments require broader access. Insurance, tariff, refund and receipt rules require evidence supplied by the source system. Scheduled snapshots are available in the workspace and use the last 30 days across accessible branches. Inventory availability is a current snapshot.

## Later phases

Clinical and workforce workflows, live source integrations, and demand forecasting remain in their planned phases. The Phase 2 claims and asset releases are tracked below. Production rollout requires separate authorization, privacy review and deployment validation.

## Phase 2 started

[Insurance Claims Intelligence](HEALTHCARE_INSURANCE_CLAIMS.md) adds payer and TPA setup, coverage verification, claim validation, external submission and rejection history, resubmission, ERP-backed settlement approval, and insurer aging. PostgreSQL applied both claims migrations. The earlier verification recorded 25 targeted backend tests, 20 navigation tests and Chromium scenarios; the current frontend healthcare-scoped type check and 14 targeted navigation/access tests pass.

## Medical Asset Intelligence MVP

The next Phase 2 slice adds tenant-and-branch-scoped medical asset registration and maintenance work orders:

- Equipment registry with department, category, manufacturer, model, serial number, asset tag, location, purchase value, warranty, AMC and schedule dates
- Version-checked, audited preventive maintenance, breakdown repair and calibration work-order lifecycle
- Scoped overdue/upcoming maintenance, calibration, warranty and AMC alerts
- Completed maintenance expenditure and open-work-order dashboard totals
- Role and department-scoped create/read behavior with audit events
- Healthcare navigation and a connected Next.js equipment register
- Focused synthetic-asset and cross-tenant tests added to the healthcare suite

This MVP is advisory and does not replace manufacturer-required maintenance or clinical safety procedures.

### Phase 2 work still open

The first Automation Center slice is implemented at `/healthcare/automation`. Finance can configure department-scoped review tasks for revenue exceptions, maintenance or calibration deadlines, and approved contract expiry. Rules support an assigned reviewer, due-day offset, look-ahead window, manual runs and enable/disable controls. The existing Celery beat schedule evaluates enabled rules every five minutes. Occurrence keys prevent duplicate tasks. Completion requires the assigned reviewer and an evidence reference.

The contracts app is registered with repaired models, startup and admin configuration, migrations, and scoped API entry points. Healthcare adds supplier and insurer drafts, independent approval, invoice-rate checks, insurer service mappings and expiry review tasks. Approved amendments preserve earlier terms, retain ERP ContractVersion snapshots, and update linked medical asset AMC coverage, alerts and contract renewal automation. Recorded supplier invoices can be rechecked. Claims can validate mapped rates and retain submitted tariff evidence. Private commercial contract documents support scanner-gated upload versions and authenticated downloads. See the [workflow and API guide](HEALTHCARE_CONTRACTS_AUTOMATION.md). Optional AI extraction, OCR and clinical attachments remain follow-on work.

- Insurance follow-through includes private claim document uploads and authorized payer connections. The current workspace records external submissions and uses opaque evidence references.
- Medical asset follow-through includes notifications, downtime and utilization reporting, spare-parts tracking, QR labels, and telemetry adapters. The current MVP provides scoped alerts in the workspace.
- Insurer tariff mappings and private commercial contract uploads are implemented. Tariffs use approved service-date rates and retain submission evidence; uploads use private storage and the existing ClamAV scanning service. Maintenance expenditure approval, payment execution, private claim/clinical attachments and authorized payer transport remain follow-on work.
- Extend the Automation Center with more event types and escalation, and extend financial reporting beyond the existing Phase 1 reports, claims aging, and basic asset maintenance totals.

## Verification

- The latest live-Django Chromium run passed Automation Center and the extended supplier contract workflow, including independent contract and amendment approvals, self-approval rejection, invoice matching and rate mismatch on recheck, asset registration, AMC linking, automatic coverage updates, unlinking, reload persistence and mobile overflow checks. Authentication shell responses use fixtures; Healthcare operations use the disposable Django API.
- The insurer/document Chromium workflow passed: private upload, byte-exact attachment download, scanner rejection, insurer service mapping, independent approval, mapped claim submission and retained tariff evidence after an amendment. Mobile overflow checks passed. The browser uses a synthetic scanner protocol fixture, not a real ClamAV installation. Real uploads require configured ClamAV. Browser testing also exposed and fixed unreadable validation lists; private media guessing exposed a missing error template, now handled safely as 404.
- All 26 targeted SQLite backend tests passed across contracts, amendments, AMC links, insurer tariffs, private documents, automation, Healthcare, claims and warehouse work. They cover dated rates, stale proposals, overlap and currency rejection, retained submission snapshots, version conflicts, access boundaries, revoked downloads, document versions, scanner failures, upload limits and rollback cleanup. Django system and migration-consistency checks and scoped Healthcare/browser-test TypeScript checks passed. Optional AI remains unvalidated and outside active API routes.
- The actual migrations applied successfully on a fresh in-memory SQLite database, including contracts 0001–0003 and Healthcare 0006–0010. The latest PostgreSQL rerun remains unverified: the older disposable cluster rejected the available test roles, and Windows Application Control blocked initializing a replacement. Production migrations remain pending.
- The Phase 1 migrations and the follow-up schema migration applied on isolated PostgreSQL. Django's system and migration consistency checks passed.
- All 9 Healthcare backend regression tests passed on PostgreSQL, including asset lifecycle/version conflicts, audit events, alerts and cross-tenant isolation.
- The 11 combined Healthcare backend tests passed on SQLite after the asset fixes. Chromium passed the live Django asset workflow, including duplicate rejection, decimal work-order expenditure, schedule changes, persistence after reload and a mobile layout check. Healthcare type checking also passed.
- All 23 targeted PostgreSQL tests passed. They cover advanced evidence, branch and department isolation, atomic import rejection, report exports, current-access checks for scheduled snapshots, and the prior review, procurement and inventory workflows.
- Frontend type checking, 19 navigation tests and both Chromium Healthcare scenarios passed. Chromium uses fixture responses for browser interactions. Database-backed API tests verify the backend independently.
- A representative multi-page supplier PDF was rendered and checked for readable columns, wrapping and repeated headers.
- The broader SQLite regression run had 23 passes and the same six freight, fuel and maintenance failures recorded before this follow-up.

See the [test plan](HEALTHCARE_TEST_PLAN.md) and [integration guide](HEALTHCARE_INTEGRATION_GUIDE.md) for test commands and synthetic evidence.

