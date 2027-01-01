# KriyoHealth progress

## Discharge planning and post-discharge care coordination

All five approved capabilities are implemented at `/healthcare/discharge`: department readiness boards and assigned coordinators, admission/discharge medication comparisons with clinician approval, private released care instructions and existing signed summaries, follow-up bookings through the existing scheduling validator plus pending-result ownership, and owned-patient questionnaires with assigned callback/escalation review. Patients use the existing portal's Care plans tab. Actual clinical discharge and financial clearance remain independent. Released clinical instructions are immutable; care coordinators and open tasks can be reassigned under current access checks.

The final broad backend regression passes **125 tests**, including **9 discharge acceptance cases**. **24 frontend access/navigation tests pass**, and the Healthcare TypeScript check passes. Actual migration `0024` applied successfully on the disposable SQLite migration database with no pending model changes. The dedicated discharge Chromium journey passes (47.7 seconds), including readiness, medication approval, actual discharge/signed-summary reuse, follow-up booking, private patient download, callback escalation, staff review, closure and a narrow viewport. **All 14 Healthcare Chromium scenarios pass** in the final combined run; the saved Playwright result reports passed with no failed tests. Focused acceptance also covers coordinator reassignment and retained private handoffs after later department changes. Browser acceptance corrected timezone conversion for local appointment inputs and the isolated SQLite audit transaction mode; production database settings are unchanged. The [implementation and rollout guide](DISCHARGE_CARE_COORDINATION.md) records boundaries and operational requirements.

## Cashless insurance and preauthorization

All five approved capabilities are implemented at `/healthcare/cashless`: source-verified patient/encounter coverage, private documented authorization and payer-query rounds, cumulative enhancements, independent final invoice allocation, and assigned denial/appeal/resubmission work. Existing policies, tariffs/claim validation, private scanner/storage, notifications, patient billing and independent ERP settlement journals are reused. Supporting insurer evidence requires current ADMINISTRATION and new explicit INSURANCE consent plus finance membership and a department BILLING grant. Insurance approval does not substitute for clinical discharge or a bank receipt.

The regression pass has **116 backend cases passing**, including 12 dedicated cashless cases, plus **24 frontend access/navigation tests passing** and a clean Healthcare type check. Migration `0023` applied successfully to the disposable actual-migration SQLite database; no Healthcare model changes remain. **All 13 Healthcare Chromium scenarios pass** (8.7 minutes). The complete cashless browser scenario covers coverage review, private uploads, query/answer, cumulative enhancement, final allocation, linked existing claim validation/submission, denial/appeal/resubmission, existing settlement reconciliation, patient share, closure, private downloads, hospital-date CSV/PDF reports and a narrow viewport.

Only confirmed posted insurer settlements count toward the hospital invoice, without another journal or patient receipt. The unpaid insurer allocation is reserved from ordinary/online patient collections; a patient receipt journal cannot also be insurer evidence. Existing claims endpoints recheck cashless consent/allocation and require cashless denial/appeal review rather than bypassing it. Original request and submission snapshots remain intact. Shortfalls stay with the insurer until explicitly reviewed; expired benefit-review reminders do not suppress actual receipt reconciliation. Details and rollout limits are in [the cashless guide](CASHLESS_INSURANCE_PREAUTHORIZATION.md).

## Patient Flow and Queue Management

All five approved capabilities are implemented at `/healthcare/flow`, with owned queue status in `/portal/healthcare` and a privacy-safe read-only screen at `/portal/healthcare/queue-display`. Existing manual/QR appointment arrival issues daily tokens when a queue is configured. The live department board and assigned-doctor console support FIFO calls, recall, skip/restore, pause/resume, current-consent consultation start, OPD encounter reuse/creation, appointment completion, same-department practitioner transfers, cancellation and append-only history. Completion preserves independent discharge and billing workflows. CSV/PDF reports measure recorded waiting and consultation times and retain transfer segments.

The current regression pass has **104 backend tests passing**, including 11 queue acceptance cases; **24 frontend access/navigation cases pass**, and the Healthcare TypeScript configuration passes. Migration `0022` applied successfully to the disposable real-migration SQLite database, with no pending Healthcare model changes. **All 12 Chromium Healthcare scenarios pass** against the existing disposable Django/Next harness, including all five queue features and the prior Healthcare scenarios. Browser acceptance fixed stale follow-up action versions and completed-visit history access. See [the feature and acceptance plan](PATIENT_FLOW_QUEUE_MANAGEMENT.md).

Queue tokens and active practitioner/patient allocations have database constraints; branch-locked, versioned transitions reuse scheduling and encounter validation. Display credentials are hashed, expire after 24 hours, and support rotation/revocation. Only token/room/state and waiting counts reach public displays. Patient status polling uses a separate read budget. Staff polling preserves form edits, refreshes versions before re-enabling actions and clears inaccessible data on fetch errors. Routine queues do not infer emergency priority, clinical readiness or discharge clearance. Production PostgreSQL concurrency, actual kiosk/network load and deployment sign-off remain rollout tasks.

## Patient Digital Front Desk

All five approved capabilities are implemented. Patients use `/portal/healthcare` with independent invitation-verified credentials and expiring patient-only sessions; staff use `/healthcare/frontdesk`. Existing scheduling, consent, released clinical records, accounting evidence, provider transport and independently approved ERP receipt posting are reused. The feature includes one-time reception QR arrival, owned private PDF downloads, INR online invoice checkout, captured-payment reconciliation, explicit hospital merchant approval, opt-in generic email reminders and encrypted department-scoped conversations. See [implementation and deployment details](PATIENT_DIGITAL_FRONT_DESK.md).

The current backend pass has **93 passing tests**, including 12 Patient Digital Front Desk acceptance cases. **24 frontend access/navigation tests pass**, and the checked-in Healthcare TypeScript configuration passes. Migration `0021` was generated without remaining model changes and applied successfully on the disposable SQLite migration database after the previous clean 401-migration replay. API coverage includes expiry/recovery, ERP access isolation, role/scope revocation, booking conflicts, QR replay/staleness, current consent, owned downloads, capture verification/idempotency, existing independent ledger approval, merchant approval/key rotation, failed email delivery, reminder deduplication and encrypted messages. **All 11 Chromium Healthcare scenarios pass**, including the complete patient/staff front desk workflow. The browser pass found and fixed invitation effect replay and reminder-toggle state; a cold development-login timeout in the existing contracts scenario was resolved with the bounded development-server wait and a clean complete rerun.

Checkout is default-off even with platform gateway credentials; an organization-wide owner must approve the configured merchant for this hospital's patient collections. Browser/payment/email validation uses synthetic fixtures and moves no real money. Production PostgreSQL migration/concurrency validation, configured delivery and payment callbacks, and deployment sign-off remain external rollout tasks.

## Hospital Management System extension

The remaining-plan pass now adds patient accounting and ERP journal posting, cashier shifts, deposits/refunds/package lines, medication administration and returned-quantity checks, allergy/problem records, structured observations, blood-bank screening/crossmatch/issue, CSSD, maternity/neonatal/dialysis/oncology/emergency episodes, ambulance/crew coordination, mortuary custody, diet/inventory evidence, waste handover, reviewed identity aliases, private clinical files, emergency queues, searchable reference directories, generic work reminders and expanded reporting/portal history. See [the updated feature ledger](HOSPITAL_MANAGEMENT_PLAN.md) for exact scope and live-interface limits. Migrations now extend through `0020`.

The final workflow pass records **81 backend tests passing**, including 22 Hospital Management API cases and Healthcare/warehouse/HR/account regressions; **23 frontend navigation/access tests passing**; and **10 Chromium Healthcare scenarios passing**, including both new Hospital Management browser scenarios. The browser pass covers every hospital screen, live API-backed accounting/clinical/specialist flows, private-file upload/download, narrow layouts and existing revenue/reporting/assets/automation/contracts/claims/tariff workflows. Functional backend tests use isolated SQLite with migrations disabled. A separate clean-database replay successfully applied **401 real migrations**, including all **20 Healthcare migrations**. PostgreSQL concurrency, real external systems and clinical/security/recovery/load sign-off remain pending.

Testing fixed blocked HR/employee Healthcare routing, missing HR employee name formatting, text-branch schema handling, action labels and nested-form pagination behavior. A shared ERP stock-posting guard now prevents bypassing blood-unit release/compatibility and repeated issues, with regression coverage. The broad browser run initially hit a hospital navigation timeout; after adjusting the development-route deadline the complete 10-scenario rerun passed. The checked-in disposable runner is `backend/healthcare/test_support/run-browser.ps1 -AllHealthcare`. Historical implementation-first notes below describe earlier revisions, not the current acceptance status.

Final identity coverage verifies portal ownership moves to the reviewed canonical patient, old appointments and transactions remain visible under that profile, an old-identity deposit can settle a canonical invoice, and the latest consent decision protects every reviewed alias. Original signed notes, encounters and ledger links are preserved. Invoice lines and structured vital observations now use ordinary staff entry fields; JSON remains an API transport detail.

The requested comprehensive hospital scope is tracked in [the Hospital Management plan](HOSPITAL_MANAGEMENT_PLAN.md). The first hospital increment adds `/healthcare/hospital`, eight scoped resource types, encrypted encounter-linked chart entries, staff-entered triage/observations, signed notes/addenda/discharge summaries, radiology scheduling/verification, theatre scheduling/checklists, assigned care tasks, referrals and independent bed turnover release. Admissions, transfers and discharge now apply the new coordination checks. Patient timeline, signed/verified PDF delivery, patient portal release and five operational reports connect the workflows to existing services.

Migrations `0015`/`0016` are generated. New clinical consent purposes and radiology/patient-services grants remain separate from financial permissions. Full clinical/browser/API/concurrency acceptance is deferred; [acceptance scenarios](HOSPITAL_MANAGEMENT_ACCEPTANCE.md) are documented. This increment does not complete specialist departments, medication administration, cash-desk/patient-invoice workflows or production certification; the plan lists these outstanding features explicitly.

Hospital increment consistency checks passed: Django system check, Healthcare-scoped TypeScript compilation, migration drift check (no changes detected), schema binding for all 20 administration resources, and scoped whitespace/diff checking. No new database migrations were applied and no full workflow test suite or browser acceptance was run during this increment.

## Current implementation-first pass: Phases 2–6

The remaining roadmap has received an API/UI implementation pass: advanced assets/payables/budgets/reporting; private claim evidence; automation notifications/escalation/history; staged read-only connectors and retries; explicit clinical roles and consent; patient administration/portal; practitioner credentials, booking, beds, laboratory verification and HR-backed duties; warehouse dispensing/quarantine returns; posted billing evidence; deterministic advisory analytics/telemetry; and readiness/retention controls. New modules default off and remain `PENDING_CONSOLIDATED_VALIDATION`.

Migration `0014` adds practitioner-entered follow-up dates, connector record paths, credential update attribution and patient billing links. The resumed pass completed Django system checking and Healthcare-scoped TypeScript compilation. Migration generation is not database application. Full backend/browser/regression/security/performance tests and PostgreSQL upgrade/concurrency validation are deliberately deferred under the implementation-first instruction; historical results below apply only to their earlier revisions.

The [delivery ledger](HEALTHCARE_DELIVERY_BACKLOG.md) records implementation limits and remaining external/model work. The [rollout runbook](HEALTHCARE_ROLLOUT_RUNBOOK.md) defines migration, recovery and consolidated acceptance. Provider-specific interfaces, scanner/private storage validation, clinical review, calibrated forecasting, recovery/load exercises and pilot approval remain outstanding. No production readiness or compliance certification is claimed.

## Historical Phase 1 progress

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

The historical Phase 2 claims and asset releases are tracked below. Current optional administration and connector implementations are described above; production rollout still requires separate authorization, privacy review and deployment validation.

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
