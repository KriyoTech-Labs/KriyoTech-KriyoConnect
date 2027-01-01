# Backend test baseline comparison

Both runs use disposable local PostgreSQL databases with schema synchronization (`--nomigrations`), test queues/email, temporary media storage and external provider connections blocked. These runs do not establish frontend/browser or production acceptance.

| Outcome | Before | After |
|---|---:|---:|
| passed | 709 | 750 |
| failed | 168 | 146 |
| error | 15 | 0 |
| skipped | 1 | 1 |

Collected before: 893; after: 897.
Previously passing cases now failing/error: **0**.
Previously failing/error cases now passing: **37**.
Added cases: 4; removed cases: 0.

Outcome comparison only. Existing failed tests can still hide additional defects; failure causes are not proven identical.

## Remaining failures by module

| Module | Failed | Setup/teardown errors |
|---|---:|---:|
| admin_console | 48 | 0 |
| commercial | 1 | 0 |
| communications | 4 | 0 |
| fleet | 18 | 0 |
| healthcare | 3 | 0 |
| invoices | 3 | 0 |
| matching | 2 | 0 |
| partners | 1 | 0 |
| phase3 | 7 | 0 |
| reconciliation | 5 | 0 |
| tests | 54 | 0 |

## Regressions from passing cases

None.

## Resolved cases

- `admin_console/test_solution_catalog.py::test_control_tower_entitlement_inherits_fleet_and_respects_plan_settings`
- `admin_console/test_solution_catalog.py::test_fleet_module_override_is_enforced_at_api`
- `admin_console/test_solution_catalog.py::test_invalid_prices_cannot_change_catalog[-1]`
- `admin_console/test_solution_catalog.py::test_invalid_prices_cannot_change_catalog[1.2]`
- `admin_console/test_solution_catalog.py::test_invalid_prices_cannot_change_catalog[100.00]`
- `admin_console/test_solution_catalog.py::test_invalid_prices_cannot_change_catalog[True]`
- `admin_console/test_solution_catalog.py::test_legacy_company_master_override_keeps_access_until_module_is_configured`
- `admin_console/test_solution_catalog.py::test_pricing_is_super_admin_only_and_reason_is_required`
- `admin_console/test_solution_catalog.py::test_pricing_update_is_audited_and_does_not_change_plan_or_access`
- `erp/tests.py::test_unapproved_invoice_cannot_prepare_and_source_change_blocks_send`
- `invoices/test_domain_unification.py::test_clean_method_error_message_format`
- `invoices/test_domain_unification.py::test_dashboard_api_includes_domain_status`
- `invoices/test_domain_unification.py::test_domain_reconciliation_management_command_structure`
- `invoices/test_domain_unification.py::test_financial_unlock_api`
- `invoices/test_domain_unification.py::test_invoice_clean_invalid_totals_raise`
- `invoices/test_domain_unification.py::test_invoice_clean_over_tolerance_raise`
- `invoices/test_domain_unification.py::test_invoice_save_triggers_clean`
- `invoices/test_domain_unification.py::test_multiple_invoices_domain_status`
- `invoices/test_domain_unification.py::test_reconciliation_rate_calculation`
- `invoices/test_domain_unification.py::test_reconciliation_status_api_single`
- `invoices/test_domain_unification.py::test_reconciliation_status_api_summary`
- `invoices/test_domain_unification.py::test_unlock_single_invoice_management_command_structure`
- `invoices/test_extraction_reliability.py::test_duplicate_delivery_does_not_call_provider_twice`
- `invoices/test_extraction_reliability.py::test_old_queued_job_does_not_override_new_extraction`
- `invoices/test_extraction_reliability.py::test_permanent_error_does_not_retry_or_expose_provider_details`
- `invoices/test_extraction_reliability.py::test_processing_job_is_not_claimed_twice`
- `invoices/test_extraction_reliability.py::test_retry_budget_ends_in_actionable_failure`
- `invoices/test_extraction_reliability.py::test_stalled_job_released_and_late_worker_cannot_overwrite`
- `invoices/test_extraction_reliability.py::test_transient_failure_stays_queued_for_automatic_retry`
- `phase3/tests.py::test_purchase_order_approval_and_quality_tracked_receipt`
- `phase3/tests.py::test_purchase_order_csv_import_creates_revision_history`
- `phase3/tests.py::test_purchase_order_draft_edits_are_versioned_and_tenant_scoped`
- `procurement/tests.py::test_grn_branch_scoping_and_isolation`
- `procurement/tests.py::test_grn_detail_and_print_view`
- `procurement/tests.py::test_grn_inherits_purchase_order_branch`
- `procurement/tests.py::test_purchase_order_branch_scoping_and_isolation`
- `procurement/tests.py::test_purchase_order_detail_and_print_view`

## New cases

- `invoices/test_reconciliation_scope.py::test_health_detail_enforces_branch_tenant_and_vendor_ownership`
- `invoices/test_reconciliation_scope.py::test_health_payload_is_bounded_but_summary_counts_all_rows`
- `invoices/test_reconciliation_scope.py::test_health_summary_preserves_large_decimal_evidence`
- `invoices/test_reconciliation_scope.py::test_summary_and_dashboard_share_exact_tolerance_and_scope`

## Removed cases

None.

Individual node outcomes are retained in TEST_BASELINE_AFTER.json and PRIORITY_BASELINE_AFTER.json. Existing failure/skip outcomes are retained; see added/removed cases above. Opt-in browser acceptance is separate.
