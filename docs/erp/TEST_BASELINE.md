# Backend test baseline comparison

Both runs use disposable local PostgreSQL databases with schema synchronization (`--nomigrations`), test queues/email, temporary ordinary media storage and external provider connections blocked. The after-run also isolates private document storage namespaces. These are complete backend behavioral runs, not migration, frontend/browser or production acceptance.

| Outcome | Before | After |
|---|---:|---:|
| passed | 688 | 709 |
| failed | 168 | 168 |
| error | 15 | 15 |
| skipped | 1 | 1 |

Collected before: 872; after: 893.
Previously passing cases now failing/error: **0**.
Previously failing/error cases now passing: **0**.
Added cases: 21; removed cases: 0.

Outcome comparison only. Existing failed tests can still hide additional defects; failure causes are not proven identical.

## Remaining failures by module

| Module | Failed | Setup/teardown errors |
|---|---:|---:|
| admin_console | 48 | 9 |
| commercial | 1 | 0 |
| communications | 4 | 0 |
| erp | 1 | 0 |
| fleet | 18 | 0 |
| healthcare | 3 | 0 |
| invoices | 16 | 6 |
| matching | 2 | 0 |
| partners | 1 | 0 |
| phase3 | 10 | 0 |
| procurement | 5 | 0 |
| reconciliation | 5 | 0 |
| tests | 54 | 0 |

## Regressions from passing cases

None.

## Resolved cases

None.

## New cases

- `ledger/test_posting.py::test_close_blocks_posting_reopen_invalidates_snapshots_and_lock_is_final`
- `ledger/test_posting.py::test_company_close_snapshots_branch_and_shared_accounts`
- `ledger/test_posting.py::test_company_period_takes_precedence_and_other_branches_do_not_block`
- `ledger/test_posting.py::test_concurrent_close_and_post_produce_a_consistent_snapshot`
- `ledger/test_posting.py::test_concurrent_line_edit_and_post_cannot_commit_an_unbalanced_posting`
- `ledger/test_posting.py::test_concurrent_numbering_and_reversal_are_unique`
- `ledger/test_posting.py::test_concurrent_post_requests_post_once`
- `ledger/test_posting.py::test_finance_role_and_branch_checks_are_enforced_in_service`
- `ledger/test_posting.py::test_invalid_journal_never_posts[empty]`
- `ledger/test_posting.py::test_invalid_journal_never_posts[foreign_account]`
- `ledger/test_posting.py::test_invalid_journal_never_posts[foreign_line]`
- `ledger/test_posting.py::test_invalid_journal_never_posts[inactive_account]`
- `ledger/test_posting.py::test_invalid_journal_never_posts[unbalanced]`
- `ledger/test_posting.py::test_post_and_close_roll_back_when_side_effects_fail`
- `ledger/test_posting.py::test_post_recomputes_stale_totals_and_audits_once`
- `ledger/test_posting.py::test_posted_headers_lines_and_closed_period_bounds_cannot_be_edited`
- `ledger/test_posting.py::test_reconstructed_instance_cannot_overwrite_or_delete_posted_records`
- `ledger/test_posting.py::test_reversal_cannot_enter_closed_period_and_requires_reason`
- `ledger/test_posting.py::test_reversal_rolls_back_original_and_new_journal_on_audit_failure`
- `ledger/test_posting.py::test_reversal_uses_current_period_and_retains_original_amounts`
- `ledger/test_posting.py::test_serializer_cannot_post_or_change_period_status_and_creates_numbered_draft`

## Removed cases

None.

Individual node outcomes are retained in TEST_BASELINE_BEFORE.json and TEST_BASELINE_AFTER.json. No existing tests were skipped or removed to obtain these results. The one opt-in browser test retains its existing skip condition.
