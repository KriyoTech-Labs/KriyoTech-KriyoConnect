# KriyoHealth test plan

Discharge acceptance adds `healthcare/test_discharge.py`: clinical approval and source staleness, readiness task assignment, actual encounter discharge and signed-summary reuse, immutable released content, availability/conflict-safe follow-up booking and rollback, independent appointment completion, owned-patient PDFs/questionnaires, callback escalation and mandatory staff review, consent/department revocation, generic deduplicated reminders, cancellation/history and transfer replanning. `healthcare-discharge.spec.ts` covers the real Django-backed staff-to-patient-to-staff journey and a narrow viewport. Run it with `run-browser.ps1 -DischargeOnly`, or include it in `-AllHealthcare`. The current broad backend pass contains 125 cases; frontend access/navigation checks contain 24 cases. See the progress report for final browser results.

| Area | Required verification |
| --- | --- |
| Import and revenue | CSV and XLSX, valid matched billing, missing billing, duplicate replay, conflicting replay rollback, effective rules and money precision |
| Review | Claim, confirm, reject stale writes and self-approval, approve through another account, capture evidence and recovery, verify dashboard calculations |
| Access | Disabled entitlement, tenant and branch isolation, disallowed roles, stale version, read-only workspace behavior |
| Department access | Exact branch/department grants, rejected mixed-department imports, hidden object and procurement reads, revoked snapshots, and an empty restricted policy |
| Advanced rules and reports | Tariff, duplicate charge, final insurer settlement, refund and receipt evidence, scoped CSV/PDF exports, scheduling, and personal snapshot ownership |
| Procurement | Tagged invoice subsets, existing duplicate and three-way matching rules, verification entitlement |
| Contract amendments | Independent approval, stale proposals, future effective terms, historic invoice rates, rate mismatch rejection, prior snapshots and evidence audit |
| Asset AMC | Approved matching tenant/branch/department contract, role boundaries, version conflicts, effective amendment coverage, updated alerts, unlink fallback and persistence |
| Insurer tariffs | Insurer draft mappings, independent activation, overlap rejection, immutable mappings, service-date amendments, rate × quantity net and reporting currency, retained submitted evidence |
| Private contract documents | Type/signature/size validation, scanner failure and rejection, duplicate/version behavior, authenticated byte-exact download, revoked access, tenant/department isolation, no public URLs and rollback cleanup |
| Inventory | Expiry counts, low stock, earliest valid batch first, insufficient eligible stock atomicity and held stock isolation |
| Frontend | Healthcare links, workspace route guard, branch and date filters, review action state, accessible labels and mobile layout |
| Regression | Warehouse workflows, universal reconciliation, invoice integrations, shared navigation and wider tests where available |
| Before pilot | PostgreSQL concurrent workload, upload latency and memory, restore drill and security assessment with deployment-specific requirements |

Run from `backend` with an isolated test database.

```powershell
.venv/Scripts/python.exe manage.py check
.venv/Scripts/python.exe manage.py makemigrations --check --dry-run
.venv/Scripts/python.exe -m pytest healthcare/tests.py inventory/test_warehouse_work.py rule_reconciliation/tests_universal.py -q
```

Run frontend type checks and navigation tests from `Frontend`. Use synthetic data for browser and pilot demonstrations.

The live-Django browser scenario `Frontend/src/e2e/healthcare-contracts.spec.ts` covers contract creation and approval, invoice matching, equipment registration, AMC linking, amendment submission and independent approval, invoice recheck rejection after a rate change, updated AMC coverage, mobile layout, unlinking and reload persistence. `healthcare-automation.spec.ts` covers task generation, deduplication, completion and disabled-rule persistence. These scenarios require `HEALTHCARE_INSURANCE_E2E` pointing to disposable Django fixture metadata; auth shell responses are fixtures and Healthcare requests reach Django. The tests skip without that fixture. The corresponding backend cases are in `healthcare/test_contracts.py` and `healthcare/test_automation.py`.

`healthcare-tariffs-documents.spec.ts` extends the live fixture with an existing payer/policy, a synthetic PDF and a scanner protocol fixture that accepts only those PDF bytes. It verifies private upload/download, rejection, mapping activation, claim validation/submission, amendment history and retained submitted tariff evidence. Backend cases in `healthcare/test_tariffs_documents.py` also verify overlap/currency rejection, scanner unavailability, cross-tenant and revoked access, legacy-file exclusion, upload limits and file cleanup after audit failure. Configure a writable, isolated pytest basetemp when the host's system temporary directory is restricted. Real ClamAV and remote S3 must be validated separately in the deployment environment.


## Patient Digital Front Desk acceptance

Implement all five features before acceptance. `healthcare/test_frontdesk.py` exercises invitation delivery rollback, activation/recovery/login/logout, independent patient credentials with no ERP membership, session expiry and module disable, booking conflicts, department-scoped QR redemption/replay/staleness, current consent, owned released PDF exports, payment reservation/idempotency/capture and independent ERP receipt posting, provider-order recovery, owner merchant approval/key rotation, encrypted conversations, reminder opt-in/deduplication and delivery retries.

From `backend`, set `DJANGO_TEST_SQLITE=1`, `POSTGRES_PASSWORD=local-healthcare-test-only` and run `.venv/Scripts/python.exe -m pytest healthcare inventory/test_warehouse_work.py hr/test_routes.py accounts/tests.py --nomigrations --basetemp <new-workspace-temp-directory> -q`. Use a new basetemp beneath `.dev-runtime`, never real data. From `Frontend`, run `node_modules/.bin/tsc.cmd -p tsconfig.healthcare.json` and the existing Healthcare/navigation/workspace Vitest suites.

From the repository root, `backend/healthcare/test_support/run-browser.ps1 -FrontDeskOnly` runs the five-feature browser scenario; `-AllHealthcare` runs the whole Healthcare browser suite. The runner creates and removes only its unique disposable SQLite/seed/private-storage files, retains logs, preserves compiler settings and stops its own server. `healthcare-frontdesk.spec.ts` uses real Django scheduling, ownership, clinical release, notification and ERP finance services. Only the ERP authentication shell and outbound provider surface are simulated. A fixture-only authenticated control exposes synthetic email and invokes the reminder worker; it is never included by the normal application URL configuration. No real patient is contacted and no real payment is executed.

The separate migration replay uses actual migrations, not syncdb. `healthcare.test_support.migration_settings` only accepts a database beneath `.dev-runtime/hospital-migrations-<unique>/schema.sqlite3`. SQLite acceptance does not establish PostgreSQL row-lock behavior or production provider delivery. Validate those in the deployment environment.

## Patient Flow and Queue Management acceptance

The implementation precedes acceptance. `healthcare/test_flow.py` covers manual/QR arrival token issuance, retry-safe daily counters, day reset, FIFO call/recall/skip/restore/pause, independent doctor identity, OPD encounter reuse and creation, protected appointment completion/discharge, retained transfer segments, token-only public payloads, credential rotation/expiry/module checks, patient ownership/current consent, measured duration exports, stale versions, ordinary cancellation synchronization, active allocation constraints, department-policy overrides, foreign-department rejection and a separate patient polling budget.

Run the full backend Healthcare/warehouse/HR/accounts regression with `--nomigrations` and a new workspace-local `--basetemp`, as documented for the front desk. Actual migration `0022` is also applied separately on the disposable real-migration SQLite database. Run `tsc.cmd -p tsconfig.healthcare.json` and the existing three Healthcare/navigation/workspace Vitest files from `Frontend`.

`backend/healthcare/test_support/run-browser.ps1 -FlowOnly` runs the complete synthetic queue browser journey: configure two practitioner queues, patient booking, reception QR check-in and automatic token, owned patient progress, FIFO call/recall, pause/resume, privacy-safe kiosk polling, existing-encounter consultation, transfer, second assigned doctor start/finish, event history, CSV/PDF downloads, narrow layout and display revocation. Scheduling/encounter/queue APIs are real Django services. ERP auth-shell responses are fixtures; no real patient or external system is contacted. `-AllHealthcare` includes this scenario and all existing Healthcare browser scenarios. PostgreSQL locking, live display hardware, clinical workflow sign-off and production load/recovery remain deployment checks.

## Cashless insurance acceptance

`healthcare/test_cashless.py` provides 12 synthetic acceptance cases for coverage fingerprints, scoped insurance consent, encrypted query/decision/appeal evidence, cumulative enhancements, independent final acknowledgement, posted invoice allocation, existing claim submission/resubmission history, canonical settlement accounts, one journal counted once, patient-share reservation/portal balances, cancellation before submission, supporting document scanner failure, archived policy-review versus service-date validity, actual late remittances, insurer shortfalls, department-policy overrides, assignee eligibility, private exports and reminder deduplication. Run these with the documented isolated SQLite pytest basetemp; the full regression also includes Healthcare, warehouse, HR and account cases.

`run-browser.ps1 -CashlessOnly` runs coverage verification, private scanned evidence upload/download, a payer query and answer, partial initial approval, cumulative enhancement, final approval and independent acknowledgement, a deep link into existing claims validation/submission, denial/appeal/resubmission, existing independently reconciled ERP settlement, patient-share receipt, financial closure, exports and narrow layout. `-AllHealthcare` includes all prior scenarios. The shared browser fixture now contains additional posted invoices, so assertions must identify their own reference rather than assume one global POSTED row. Only shell auth and outbound service surfaces are synthetic; domain APIs, private storage/scanner protocol and journal posting are real local services. No insurer or real patient is contacted.

Healthcare migration `0023` is separately replayed through actual migrations on the existing disposable migration database. SQLite functional checks do not establish PostgreSQL concurrency, insurer connectivity, production private-storage/scanner delivery, operational sign-off or jurisdiction-specific insurance requirements.
