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

Full insurance claim administration, medical assets, clinical and workforce workflows, live source integrations, and demand forecasting remain in their planned phases. Production rollout requires separate authorization, privacy review and deployment validation.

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

## Verification

- The Phase 1 migrations and the follow-up schema migration applied on isolated PostgreSQL. Django's system and migration consistency checks passed.
- All 9 Healthcare backend regression tests passed on PostgreSQL, including asset lifecycle/version conflicts, audit events, alerts and cross-tenant isolation.
- All 23 targeted PostgreSQL tests passed. They cover advanced evidence, branch and department isolation, atomic import rejection, report exports, current-access checks for scheduled snapshots, and the prior review, procurement and inventory workflows.
- Frontend type checking, 19 navigation tests and both Chromium Healthcare scenarios passed. Chromium uses fixture responses for browser interactions. Database-backed API tests verify the backend independently.
- A representative multi-page supplier PDF was rendered and checked for readable columns, wrapping and repeated headers.
- The broader SQLite regression run had 23 passes and the same six freight, fuel and maintenance failures recorded before this follow-up.

See the [test plan](HEALTHCARE_TEST_PLAN.md) and [integration guide](HEALTHCARE_INTEGRATION_GUIDE.md) for test commands and synthetic evidence.

