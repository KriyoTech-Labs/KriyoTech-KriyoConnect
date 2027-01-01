# HR and legacy contract repair batch

The completed full schema-synced PostgreSQL run passes 887 cases and fails 55, with no setup errors and one skip (943 collected). Compared with PRIORITY_BASELINE_AFTER.json, 91 original failures are resolved, no passing cases regress, and none are removed. See [comparison](HR_CONTRACTS_TEST_BASELINE.md).

All 97 HR/contract cases pass, as do all 34 ledger cases and 34 invoice financial-control cases. Catalogue fixtures match migration prerequisites and current Starter/Growth/Pro pricing. Self-service fixtures provision explicit permissions. Four new cases verify missing/revoked assignments deny access and workspace selection remains enforced. HR updates lock the mutated row without attempting to lock nullable joined rows.

Legacy contract coverage now targets the mounted API, including validated supplier creation, scoped reads, independent approval, stale versions, audit events and amendment approval. Retired placeholder routes are tested for rejection and unchanged state. This does not implement the old search filters, AI analysis, fabricated financial estimates or arbitrary updates/deletes.

The full snapshot predates the follow-on fleet and valid-invoice fixture edits. Fleet focused verification passed 40/44; the four remaining failures shared a missing frontend_link import, since repaired but not rerun. Final compilation and Django system checks pass. Test execution for those final edits remains blocked: automatic elevated approval timed out twice; sandbox execution cannot connect to local PostgreSQL. REMAINING_REPAIR_FOCUSED.json contains infrastructure setup errors and is not a functional baseline.

Historical migration verification is preserved separately in MIGRATION_BASELINE_BEFORE.json. No schema change was introduced by this batch; no production migration or deployment was performed. Full migration replay was not repeated.
