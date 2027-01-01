# Implementation progress

Current phase: Phase 1 ERP foundation — migration-backed baseline, setup repair and prioritized financial access/workflow defects. Historical migrations now complete successfully; the full suite still has known failures. Full ERP parity and production acceptance remain incomplete.

## Coverage and totals

| Measure | Verified result |
|---|---|
| Requested requirements indexed | 935 request bullets from sections 4–29; includes architectural requirements and repeated features |
| Fully accepted features / completed modules | 0 certified in this batch; this is not a claim that existing functionality is absent |
| Feature classifications | 598 PARTIAL, 337 NEEDS_INTEGRATION; broad mappings remain provisional. The repaired posting row is PARTIAL, not full accounting acceptance. Existing suite failures are not yet mapped to every feature. |
| Source inventory (Batch 0 snapshot) | 5,113 files; 475 direct Model declarations; 742 statically discovered test functions |
| Registered model graph | 535 loaded project models; metadata only, no business-table inspection |
| Backend collection | Initial collection errors repaired; historical baseline: 893 collected; current post-fix run: 897 collected, zero collection errors |
| New reporting regressions | Before repair: 9 failed / 4 passed. After repair: 13 passed |
| Current targeted PostgreSQL validation | 60 passed: catalogue, 4 invoice-health regressions, extraction recovery, PO/GRN flows, stale-export protection and the earlier 34 posting/reporting cases |
| Full backend before baseline | 688 passed, 168 failed, 15 setup errors, 1 skipped; PostgreSQL schema synchronization, no historical migrations |
| Full backend after baseline | 709 passed, 168 failed, 15 setup errors, 1 skipped; 21 new passing cases, no removed cases, zero previously-passing cases regressed |
| Migration-backed baseline (Batch 5) | 405 migrations applied; 725 passed, 161 failed, 6 setup errors, 1 skipped; 893 collected |
| Current behavioral baseline (Batch 6) | 750 passed, 146 failed, 0 setup errors, 1 skipped; 897 collected; schema synchronization, not a second migration replay |
| Original setup-error cases | All 15 now execute and pass in the complete post-fix run |
| Batch 6 outcome comparison | 37 previously failing/error cases now pass; 4 new passes; zero previously-passing regressions; zero removed tests |
| SQLite check | 14 passed / 1 existing exact-large-Decimal register failure; corresponding PostgreSQL test passes |
| Pending release gates | Remaining 146 failures, representative existing-data upgrade/rollback, browser acceptance, dependency scans, provider contracts and backup restoration; blank-database historical migrations and targeted posting concurrency are now verified |

Completion percentage is not established. Do not divide generated files or provisional source matches by 935 to claim parity. All requested modules remain pending full acceptance.

## Batch 0 — Audit and planning

Inspected recursive source structure, active settings/URLs, dependencies, tenant/branch/entitlement models, model/route/test inventories, finance/reporting services, frontend accounting integration, CI and deployment entry points. Existing uncommitted healthcare/admin/access changes were preserved.

Created the eight requested ERP Markdown documents plus SOURCE_INVENTORY.md/json, REGISTERED_MODELS.json and FEATURE_MATRIX.json. Added reproducible inventory generators in docs/erp/tools. Official Odoo 19 references were retained and the current Odoo 20 stable-version delta documented. Direct requested top-level Odoo documentation pages had tool access failures; full per-feature official comparison remains outstanding.

Priority findings: shared-table isolation requires comprehensive tests; ledger posting validates DRAFT before the POSTED-only checks; journal numbering is not locked; many backend/apps directories are scaffolds; several legacy sources do not compile; retired ERP routes must remain unavailable; the ledger cash-flow report is simplified and financial-year earnings are still calendar-year based. These prevent production-readiness claims.

## Batch 1 — Ledger reporting correctness

1. Inspected Account, JournalEntry, JournalEntryLine, report services, active accounting registers and scoped analytics.
2. Reused existing persisted models, report signatures and Decimal calculations. Mirrored existing analytics semantics for reversed-original journals.
3. Corrected historical reversal balances, contra revenue/expense/COGS signs, contra asset/liability/equity signs, undated opening-balance handling and foreign-tenant journal-header filtering. No journal or financial data was modified.
4. Created backend/ledger/test_reporting.py (13 parameterized regression cases) and backend/scripts/test_erp_reporting.py (isolated local PostgreSQL runner).
5. Modified backend/ledger/services.py.
6. Database migrations added: none.
7. API routes added/changed: none; legacy ledger CRUD remains unmounted.
8. Frontend pages changed: none. Full report UI integration remains pending; this is a service repair, not full financial feature completion.
9. Tests use persisted rows for reversal dates, trial balance, contra balances, draft/void exclusion, tenant/branch scoping, corrupt cross-tenant relations and opening balances.
10. All 13 new regressions and both existing register tests pass on PostgreSQL 18.
11. Security: read queries require matching line/account/header tenant; no authorization bypass, new paid dependency or live financial action.
12. Remaining blockers: full posting/period-lock/numbering tests, fiscal-year configuration and report frontend acceptance.
13. Recommended next batch: atomic posting and period locks before exposing write APIs, then tenant authorization verification and extending the existing registry.

An opening balance without an effective date is excluded from historical calculations instead of crashing or being assigned to an arbitrary date. Data owners must supply the effective date. No data correction is performed automatically.

## Batch 2 — Restore baseline test discovery

Fixed the missing Records import in backend/erp/urls.py (without mounting retired endpoints); the invalid invoice test function name; malformed and repeated keyword arguments in legacy contract model tests; and missing detail=False on the legacy contract assistant action. These enable collection, not certification of those legacy APIs. Modified backend/business_analytics/tests.py to supply taxable_total matching its existing invoice-total fixture; financial validation was preserved.

Full collection now reaches 824 cases. The remaining collection error is backend/vendors/tests.py importing removed invoices.tasks._calculated_extracted_line_total. Its stale extraction expectations need review against the current deterministic extraction service; no fake helper or skipped test was added. Legacy contract tests also contain outdated fixture assumptions and have not been certified by collection alone.

Final selected PostgreSQL run: ledger/test_reporting.py, config/test_workspace_registers.py, business_analytics/tests.py and selected erp/tests.py cases covering retired-route resolution, encrypted credential API output, cross-tenant/role denial and branch-restricted access. Result: **29 passed in 22.14 seconds**. An earlier expanded run had seven analytics setup errors; after correcting the inconsistent invoice fixture all seven analytics tests pass.

## Reproduction and limits

From backend, run `.venv/Scripts/python.exe scripts/test_erp_reporting.py` for the 15 ledger/register cases. Additional test paths/node IDs can be passed to the runner. It refuses non-local database configuration, selects a randomly named disposable PostgreSQL test database, disables pytest plugin autoload and uses `--nomigrations`. The Django runner creates/drops only that test database. Existing production schema and data are not changed.

To reproduce the final expanded run, pass `ledger/test_reporting.py config/test_workspace_registers.py business_analytics/tests.py erp/tests.py::test_retired_accounting_routes_are_unavailable erp/tests.py::test_saved_secrets_encrypted_and_absent_from_api erp/tests.py::test_cross_tenant_and_purchase_role_cannot_manage_connections erp/tests.py::test_branch_scoped_members_cannot_read_company_wide_erp_records`.

Batch 0–4 migration attempts were stopped after prolonged setup and their completed runs synchronized model schemas. Batch 5 subsequently completed all 405 historical migrations on a fresh disposable PostgreSQL database. Historical setup is therefore verified; representative existing-data upgrade/rollback is not. PostgreSQL local network access required approved sandbox escalation. No approval was rejected. No production deployment, external connector invocation, paid provisioning or real payment occurred.

Scoped git diff whitespace checks pass. Ruff is not installed in the local virtual environment, and installed pytest 8.4.2 differs from the repository's declared >=9 requirement. Dependency/environment alignment and full lint checks remain pending. No frontend source was changed, so no new browser workflow is claimed as tested.

## Batch 3 — Vendor regression repair and full baseline

Replaced the stale removed-helper import in vendors/tests.py with the current deterministic finalize_extraction service. Updated numeric-cleaning assertions to Decimal values. All eight vendor tests pass without database or provider access.

The full backend before-run completed: **688 passed, 168 failed, 15 setup errors and 1 skipped, 872 collected in 371.07 seconds**, with no collection errors. Individual sanitized node outcomes are in TEST_BASELINE_BEFORE.json. No failing test was removed or newly skipped. The existing opt-in browser test remains skipped.

The runner uses disposable local PostgreSQL databases, test mail/storage/queues and external-provider connection blocking. The migration-backed setup attempt was stopped after prolonged setup; the completed baseline uses model schema synchronization (`--nomigrations`). Some setup errors rely on migration-seeded features; others reference absent tenant/vendor fixtures. Legacy contract fixtures, invoice validation expectations and pre-existing domain failures remain release blockers. This establishes the baseline; it does not clear those failures or validate historical migrations.

## Batch 4 — Atomic ledger posting and period locks

1. Inspected existing ledger models/services/serializers/admin and healthcare accounting callers.
2. Reused Tenant, Membership, BranchMembership, Account, JournalEntry/Line, FiscalPeriod, AccountBalance and AuditLog; added no dependency or schema table.
3. Added canonical posting, reversal and close/lock/reopen services. Persisted lines, account/tenant/branch scope, active/manual-entry policy and Decimal balance are checked transactionally. Header totals are recomputed. Authorized membership and operational workspace checks apply inside the services.
4. Added a tenant-row mutex shared by posting, draft-line edits, numbering and period changes; it protects first-row/absent-period races as well as existing rows. All applicable company/branch restrictions win over overlapping OPEN periods. No matching configured calendar retains existing posting behavior.
5. Protected posted headers/lines and closed-period definitions against ordinary model/manager edits, deletion, direct status changes and unchecked bulk writes. Raw SQL, base-manager writes and privileged fixture loading remain maintenance bypasses, not database-enforced immutability.
6. Reversals require a reason, retain original financial values, use their own posting date/period, and prevent duplicate reversals. Closed periods can be corrected only through an eligible destination period. Audit/snapshot failure rolls back the financial transition.
7. Company and branch close snapshots include shared accounts correctly; reopening invalidates eligible snapshots while preserving another closed period's protection.
8. Created backend/ledger/guards.py, posting.py and test_posting.py; added LEDGER_POSTING.md and a baseline comparison generator.
9. Modified ledger models/services/serializers/views/admin; scoped nested account lookup now resolves root serializer context. Status fields are read-only. Insurance/hospital callers follow tenant-before-ledger-row lock order. Existing reporting fixtures explicitly seed legacy rows through the base manager; the posting tests use the guarded path.
10. Database migrations: **none required**; `makemigrations ledger --check --dry-run` reports no changes. Django system check passes; 17 changed/new Python files compile; scoped whitespace checks pass.
11. APIs/frontends: **no route mounted and no frontend page changed**. Existing model/service signatures remain, except lock/reopen callers now pass the authorized actor. Full accounting UI acceptance remains pending.
12. New regressions initially reproduced **15 failures / 1 pass**. After implementation and edge-case expansion, **21 posting/period tests pass**, including four real PostgreSQL thread races (post/post, close/post, line-edit/post, numbering/reversal), audit rollback, permissions, reconstruction bypass and shared-account snapshots. Final targeted run: **65 passed in 93.55 seconds**, with one benign pytest rewrite warning. An affected hospital run retained the same pre-existing private-upload connection error observed in the before baseline; it was not suppressed.
13. Full after-run completed: **709 passed, 168 failed, 15 setup errors and 1 skipped, 893 collected in 347.14 seconds**. The comparison confirms **zero previously-passing cases regressed**, 21 new passing cases and no removed cases. The existing failing/error node set is unchanged at outcome level; identical causes are not claimed. Results and module groupings are in TEST_BASELINE.md, TEST_BASELINE_BEFORE/AFTER.json and TEST_BASELINE_COMPARISON.json. Recommended next batch: migration-backed baseline/environment alignment, existing suite failures prioritized by domain, then mounted accounting workflow/UI acceptance. No production deployment or real financial transaction occurred.

Reproduction: from backend, `.venv/Scripts/python.exe scripts/test_erp_reporting.py --baseline` records the before baseline; `--baseline-after` records a separate after snapshot. Default behavior skips historical migrations; `--with-migrations` requests them explicitly. Pass test node paths for focused suites. Run `python docs/erp/tools/compare_baselines.py` from the repository root after both snapshots exist. Baselines record outcomes only; an already failing test can conceal another defect, so unchanged failure counts do not prove identical causes.

Test workers now close their own connections. The exact isolated database left by the initial failing race run was removed after verifying no active connections; no application database was targeted.

## Batch 5 — Migration-backed baseline and setup errors

Started a fresh full backend run with historical migrations enabled, keeping prior schema-only snapshots intact under separate report names. Added safe per-migration timing and stack diagnostics (no SQL parameter values or credentials). Progress confirms Django is repeatedly rendering its large historical model graph; migration setup is advancing rather than blocked on PostgreSQL locks.

The former 15 setup errors divide into nine catalogue tests requiring migration-seeded Feature records and six invoice-domain tests missing tenant/vendor/authenticated-client fixtures. Missing seed records in a schema-only test run must not be mistaken for a broken production catalogue. The remaining fixture and stale API-contract defects will be repaired after the migration-backed before snapshot is recorded.

Historical baseline completed after applying **405 migrations** to a fresh disposable PostgreSQL database: **725 passed, 161 failed, 6 setup errors, 1 skipped, 893 collected in 2,012.53 seconds**. Setup completed after about 1,678 seconds of historical model rendering. Snapshot: MIGRATION_BASELINE_BEFORE.json. This supersedes the earlier assumption that migration setup had stalled; no application database was changed.

The six invoice fixture errors are repaired using real membership/workspace authentication. Catalogue behavior fixtures are now self-contained without overwriting migration-seeded data. Targeted outcome verification confirms that **all 15 original setup-error node IDs execute and pass**. Test assumptions were aligned to exact Decimal responses, nested summary contracts, explicit legacy-source corruption fixtures and the retirement of ERP unlock routes; financial validation and locks were preserved.

New read-only invoice-health regressions reproduce an unauthorized cross-branch detail read and missing summary routing. The same review found inconsistent tolerance classification and float conversion of large monetary evidence. These financial access/data-integrity issues are the first product failures prioritized after setup repairs; retired ERP routes and financial locks remain closed.

## Batch 6 — Prioritized financial access and workflow failures

- Created invoices/health.py and test_reconciliation_scope.py. Existing detail/dashboard classes now share scoped Decimal calculations, consistent SQL counts, vendor ownership redaction, no-store responses and bounded payloads. Added the previously unmounted summary route with trailing-slash compatibility; no frontend page was added.
- Applied the existing branch-scope helper before detail/summary/dashboard reads and added only exact read routes to the branch-aware permission allowlist. No general authentication, role, subscription or branch restriction was bypassed.
- Restored existing PO/GRN models and services imports instead of duplicating business logic. Cross-branch PO mutation still returns 404 and leaves the record unchanged.
- Repaired stale deterministic extraction retry tests and the valid-source-change export fence test. The legacy unlock command now fails closed; it cannot choose an arbitrary actor, clear a financial lock or falsely report success.
- Kept full-suite failures visible. Three legacy unified-reconciliation cases still expose unfinished marker/status contracts and are not marked complete. No feature was fabricated to turn those tests green.
- Django system check passes and no invoice migration change is detected. All changes are Python/query/fixture repairs; historical schema was already validated by Batch 5. Final behavioral verification uses faster schema synchronization and is not labeled migration-backed.
- Focused regression result: **60 passed in 62.21 seconds**, including the earlier ledger controls and four new invoice-health cases. Full post-fix result: **750 passed, 146 failed, 0 setup errors, 1 skipped, 897 collected in 383.57 seconds**. All 15 original setup-error node IDs pass in the complete run, not just in isolation.
- Same-mode comparison against Batch 4's schema-only snapshot: **37 failing/error cases resolved, 4 new passing cases, zero previously-passing regressions and zero removed cases**. Snapshots and case/module breakdowns: PRIORITY_BASELINE_AFTER.json, PRIORITY_TEST_BASELINE.md and PRIORITY_TEST_BASELINE_COMPARISON.json. The separate historical snapshot remains MIGRATION_BASELINE_BEFORE.json; different migration modes are not conflated.
- No schema migration was added or required. Four exact read paths became branch-aware only after applying the existing scope helper. Monetary response values remain exact strings. No production deployment or real financial transaction occurred.
- Next priority: remaining HR entitlement/catalogue failures, legacy contract fixtures/API contracts, matching/banking cases and unfinished unified-reconciliation status persistence. Keep financial authorization and state guards intact while aligning stale fixtures/contracts. See INVOICE_HEALTH_AND_BASELINE.md for the completed batch's contracts and reproduction.

## Batch 7 — Remaining failures: HR and legacy contracts (in progress)

Starting point: PRIORITY_BASELINE_AFTER.json, 750 passed / 146 failed / zero setup errors / one skipped. Preserved the migration-backed historical baseline separately. HR_CONTRACTS_BEFORE.json records 93 focused cases before this batch. Initial repairs align the HR catalogue assertions with the current Starter/Growth/Pro plans and provision the migration-seeded HR catalogue explicitly for schema-only runs. Employee self-service fixtures now explicitly receive persisted feature assignments; production permission checks remain unchanged. Legacy model fixtures use tenant-owned vendors, required contract tenants, and real clause-category relationships. Creator and owner are tested as distinct fields.

Initial rerun: HR_CONTRACTS_INTERIM.json, 27 passed / 66 failed. Further focused verification includes the ledger posting and reporting guard suites. A real PostgreSQL onboarding update defect was found: FOR UPDATE included a nullable owner join. The query now locks the onboarding row explicitly. No production migration, provider request, ledger guard relaxation, or deployment has occurred. Remaining legacy API tests still target retired routes and placeholder AI/financial responses; those must be mapped to supported workflows rather than re-enabling the obsolete viewset. Final baseline and regression comparison pending.


Batch 7 verified outcome: **887 passed / 55 failed / zero setup errors / 1 skipped, 943 collected, 481.45 seconds** in the schema-synced PostgreSQL run. HR_CONTRACTS_TEST_BASELINE.md and its comparison JSON record **91 original failures resolved, zero previously passing regressions, zero removed cases, and 46 newly collected passing cases**. Four new cases were added here for explicit HR self-service grants, revocation and workspace isolation; the count increase also includes other workspace changes and is not attributed entirely to this batch. All **97 HR/contracts cases, 34 ledger cases and 34 invoice financial-control cases pass**. Existing migration-backed baseline remains separate; historical migrations were not replayed for these behavior repairs.

HR runtime repairs map loans to the existing leave assignment and forms/assets/onboarding to the existing self-service assignment. Active employee, tenant, subscription, module and persisted active assignment checks remain mandatory. Nullable presentation joins are excluded from row locks in HR updates; the mutated row remains locked, and explicit employee/balance/payroll locks remain. Contract tests now exercise the mounted validated API, scoped reads, independent approval, stale-version refusal, audited actions and approved amendments. Retired assistant/estimate/mutation endpoints are asserted unavailable with records unchanged; AI/financial placeholder behavior is not claimed implemented. Legacy filter tests now verify tenant isolation when old query parameters are supplied; filter support is not claimed.

Follow-on fleet repairs restore missing request parsing, fleet-access imports, QR-code import and the GPS throttle rate in the active settings package. FLEET_REPAIR_FOCUSED.json records **40 passed / 4 failed** before the final missing frontend_link import was restored. That final import still needs runtime verification. Valid invoice fixtures in communications, phase3, supplier statements and foundation tests now supply matching taxable totals; production monetary validation is untouched. These later edits are **not covered by the completed full snapshot**. Python compilation, scoped whitespace checks and Django system check pass on the final working tree.

Verification blocker: elevated disposable-PostgreSQL test execution was rejected twice because automatic approval review did not finish before its deadline; no safety finding was reported. A lower-permission attempt confirmed sandbox denial of localhost PostgreSQL connections (WinError 10013), followed by temporary-directory cleanup denial. REMAINING_REPAIR_FOCUSED.json records this infrastructure-blocked attempt, not a product regression baseline, and must not be compared as a functional after snapshot. No repeated elevated request was issued after the permitted retry. Explicit user approval is needed to resume elevated verification. The confirmed remaining count stays **55**, pending a fresh run of the follow-on repairs.

Next checks after access is restored: run the fleet and valid-invoice focused suites, then repair remaining catalogue prerequisites/current plan assumptions, reconciliation route/serialization and legacy evidence tests, and healthcare connection/field-length failures. Keep financial validation, independent review, period locks and authorization intact. No deployment, production migration, real payment or external message was sent.

## Batch 8 — Approved PostgreSQL reruns and remaining 55 failures (in progress)

User explicitly approved isolated local PostgreSQL verification. REMAINING_FIXES_VERIFIED.json: **105 passed / 2 failed**, including all fleet regressions and the prior valid invoice fixtures. The two failures were vendor upload component validation and the stale Google token-in-URL test. REMAINING_DIAGNOSTICS.json reproduced 25 failures in the other selected suites; after repairs, REMAINING_REPAIRS_INTERIM.json records **141 passed / 8 failed**. These focused suites overlap and must not be added together as a full baseline.

Current repairs retain last-owner protection, MFA replay protection, monetary model validation, module/product authorization and financial locks. Tests now use explicit complete matching data, decimal duplicate scores, canonical router slashes and current product/catalogue contracts. Policy audit metadata serializes Decimal values exactly. The health monitor preserves active transactions. Healthcare cancellation uses an action fitting the existing field. Streaming tests consume the Django test-client response rather than sending a second close signal into an atomic test transaction.

Reviewed solution prices cover four packages; unpriced catalogue packages are reported and skipped rather than inventing prices or rolling back all valid seeds. Existing plan prices/subscriptions remain untouched by the seed command. Four billing cycles are persisted for newly created packages. Vendor intake now requires explicit reconciled taxable/GST/TDS components, with matching supplier-portal form fields; invalid inputs fail before document persistence. Native Google tests cover PKCE-bound single-use handoff instead of the removed credential URL fragment flow. Bank summary uses scoped reviewed bank transactions and uncancelled invoice allocations, never vendor tax profiles. Internal summary status persists uppercase and does not pretend to store nonexistent cross-domain fields. Final focused and full verification pending.
