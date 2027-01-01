# Invoice-health security and migration-backed baseline

## Historical migration baseline

Batch 5 completed a fresh PostgreSQL test database with **405 historical migrations applied successfully**. Setup took approximately 1,678 seconds; the full run finished in 2,012.53 seconds with **725 passed, 161 failed, 6 setup errors and 1 skipped**, across 893 cases. The sanitized snapshot is MIGRATION_BASELINE_BEFORE.json. No application/production database was migrated.

The timing diagnostics show repeated rendering of the large historical Django model graph, rather than a blocked SQL lock. Earlier interrupted setup attempts were not proof of a migration failure. Per-migration diagnostics are local under output/erp; they do not include SQL parameter values or credentials.

Nine of the previous 15 setup errors were caused by omitting migration-seeded catalogue records in schema-only runs. The other six were missing module-local tenant/vendor/authenticated API-client fixtures. Catalogue behavior fixtures now supply their small prerequisite feature set with get_or_create; actual migration-seeded rows remain unchanged when present. Invoice fixtures use real active finance memberships and workspace headers. All 15 original setup-error node IDs now execute and pass in the targeted report SETUP_AND_FINANCE_SECOND.json.

The original migration-backed snapshot is kept separate from schema-synchronized behavioral snapshots. The latter are useful for faster Python-only regression runs but are not described as migration-backed. No model-field or migration change was required for the fixes; `makemigrations invoices --check --dry-run` reports no changes.

## Read-only invoice health

| Endpoint | Behavior |
|---|---|
| GET /api/v1/invoices/{uuid}/reconciliation-status | Existing detail API now applies tenant, assigned-branch and selected-branch scope. Invisible records return 404. |
| GET /api/v1/invoices/reconciliation-status | Connects the existing summary implementation to a reachable route; trailing-slash compatibility is retained. Returns nested summary counts, at most 200 invoice rows and 10 discrepancies. |
| GET /api/v1/invoices/dashboard/invoices | Uses the same scoped classification/counts. Keeps the nested summary, status histogram and bounded discrepancy list; supports validated invoice status and the existing day windows. |

All entry points use HasTenantMembership and the existing branch-scope helper. Only the exact scoped report routes were added to the read-only branch-safe allowlist; no generic branch restriction was disabled. Responses prohibit caching. Legacy foreign-tenant vendor links are redacted rather than exposing the foreign supplier ID.

Internal header arithmetic preserves the existing two-cent tolerance using Decimal. SQL aggregate counts and individual rows share the same classification, including the boundary. Every record belongs to one category; an approved mismatch with a missing lock timestamp is not silently omitted from totals. Monetary values remain exact strings, including amounts beyond JavaScript's safe integer precision. The reconciliation rate is a percentage of record counts, not a monetary calculation.

“Reconciled” here means the invoice header arithmetic agrees within tolerance. It does not certify PO/receipt matching, payment settlement, GST filing or regulatory compliance. The reports do not alter amounts, approval state, payments or financial locks. Tests seed corrupt historical evidence explicitly rather than weakening Invoice.save validation to permit inconsistent writes.

## Other prioritized repairs

- Restored missing PurchaseOrderLine, GRNLine, PurchaseOrderRevision and existing receipt/revision service imports. These caused real PO/GRN operations to crash. The existing scoped lookup hides another branch's PO with 404; its test now asserts that contract and verifies the PO remains unchanged.
- Extraction recovery tests now target the active deterministic rules entry point and configure rules jobs explicitly. They exercise retries, claim fencing, stale results, duplicate delivery and sanitized failures without re-enabling a retired provider path.
- The stale-export regression now changes both taxable and invoice totals so it tests a valid changed source against the existing export snapshot fence, rather than failing during model validation first.
- The legacy unlock_single_invoice command had invalid syntax and unsafe unfinished actor/unlock logic. It retains its argument contract but now raises CommandError without database changes. Retired ERP unlock routes remain unavailable. Tests verify that approved status and lock timestamps stay unchanged and no fabricated unlock audit is created.

The three known legacy unified-reconciliation failures (duplicate signal-created marker assumptions, bank-status expectations and lowercase persisted coordinator status) remain explicit backlog items; this batch does not invent missing cross-domain persistence or report those features complete.

## Reproduction

From backend, use `.venv/Scripts/python.exe scripts/test_erp_reporting.py --baseline --with-migrations --report=MIGRATION_BASELINE_BEFORE` for the historical baseline. Use a different uppercase report name to preserve snapshots. Provider connections are blocked; queues, email and media use test backends. Local database names are randomized and disposable.

Final focused result: **60 passed**. Full post-fix behavioral run: **750 passed, 146 failed, 0 setup errors, 1 skipped**, across 897 cases. All 15 original setup-error cases pass in the complete run. The same-mode comparison against the prior schema-only snapshot resolves 37 failures/errors, adds four passing tests, removes none and finds no previously-passing regressions. See PRIORITY_TEST_BASELINE.md and IMPLEMENTATION_PROGRESS.md. The final behavioral run does not replay historical migrations; the separate 405-migration baseline is retained above.

Compare only snapshots with the same migration mode; compare_baselines.py rejects mismatched modes. No failing test was removed or newly skipped to obtain these results. Full production readiness and browser acceptance remain separate gates.
