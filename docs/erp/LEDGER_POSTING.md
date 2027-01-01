# Atomic ledger posting and fiscal-period controls

This batch extends the existing Django ledger. It does not mount the legacy ledger REST router, enable new payment integrations, run production migrations or alter existing financial records.

## Supported write path

- `create_journal_entry(...)` creates a balanced draft with a tenant/branch/month journal number. Number allocation is serialized, including the first journal and journals without a branch. Existing matching numeric suffixes are considered numerically rather than lexically.
- `JournalEntry.post(actor)` reloads the persisted header and lines within a transaction. Cached header totals are recomputed from actual lines. At least two positive, one-sided lines must balance exactly using Decimal. Line/account tenants, account branch and active/manual-entry policy are validated.
- `create_reversing_entry(entry, actor, reason, posting_date=...)` atomically creates and posts a dated opposite journal, links it to the original and changes the original to REVERSED. It requires a nonblank reason and cannot predate the original. The reversal uses its own date/month/year metadata and is subject to the destination period lock. Closed original periods can be corrected in an open destination period.
- `FiscalPeriod.close(actor)` finalizes balances and status atomically. `lock(actor)` makes a CLOSED period LOCKED. `reopen(actor)` can only reopen CLOSED periods and invalidates snapshots that are not still protected by another applicable closed/locked period. LOCKED periods cannot be reopened through this API.

Posting/reversal/closing require an active OWNER or FINANCE membership, an operational workspace and applicable branch assignment. Locking/reopening require OWNER. Background and administrative callers must supply the actor; a frontend check alone is insufficient. Existing healthcare accounting callers now acquire the ledger lock before journal, period and account locks.

## Serialization and period policy

All supported ledger mutations acquire the existing tenant row lock, then the relevant journal/period rows, within `transaction.atomic`. Draft line insertion, change and deletion use the same mutex. This prevents duplicate posting, numbering races, concurrent close/post inconsistencies and edits slipping between validation and posting. The tenant mutex also protects the absence of a row, including first-number and first-period creation. It is a correctness-first choice; it serializes financial writes in one tenant and should be measured before introducing a dedicated sequence or finer locks.

An applicable period covers the journal date and either the journal's branch or the whole company (`branch=None`). Any matching CLOSED or LOCKED period blocks posting even if an overlapping period is OPEN. Another tenant's or unrelated branch's period does not block it. For compatibility, workspaces without a matching configured period may still post; this batch does not enforce a mandatory complete fiscal calendar. Draft planning records may exist in a closed period, but cannot be posted there.

Company-wide closing snapshots include branch-owned and shared accounts. Branch closing scopes shared-account activity to that branch; a company-wide opening amount is not arbitrarily assigned to a branch. Reclosing refreshes opening and closing values. Calendar-year journal metadata remains the existing convention; statutory fiscal-year configuration is a separate backlog item.

## Immutability and audit boundaries

Normal model/manager writes cannot overwrite or delete POSTED/REVERSED journals or their lines, change period status directly, alter closed-period definitions, or perform unchecked bulk writes. Reconstructing a model instance with an existing primary key does not bypass these guards. Serializer status fields and period metadata are read-only, and legacy admin mutation controls follow the same policy.

The supported transitions persist audit records in the same transaction as the financial change. An audit or snapshot failure rolls back posting, reversal or closing. Audit metadata includes the actual branch scope, including company-wide scope, because the existing AuditLog model may assign a default branch.

These are application/normal-ORM invariants, not database-owner security controls. Raw SQL, Django's base manager, fixture loading and privileged maintenance can bypass model guards. Reporting tests explicitly use the base manager to construct legacy/corrupt read-side fixtures; application services do not. A database-trigger/RLS hardening layer is not claimed. Master-data mutation and unrelated tenant deletion paths still need their own integrity review.

## Validation

`backend/ledger/test_posting.py` covers invalid/empty/unbalanced journals, stale cached totals, foreign tenants/accounts, permissions, immutability, rollback, closed/locked periods, shared-account snapshots, serializers, reversals and real PostgreSQL thread races. Each worker closes its own database connections. `test_reporting.py` retains historical read-side regressions.

Run from backend with `.venv/Scripts/python.exe scripts/test_erp_reporting.py ledger/test_posting.py ledger/test_reporting.py`. The runner uses a randomly named disposable local PostgreSQL database and blocks unmocked external provider connections. The runner's default uses schema synchronization; `--with-migrations` requests historical migrations. No ledger schema change is required (`makemigrations ledger --check --dry-run` reports no changes). All 21 new posting/period cases pass; the focused regression run passes 65 cases. The full after-run passes 709 with the existing 168 failures, 15 setup errors and 1 skip unchanged; no previously passing case regressed. Exact outcomes are recorded in IMPLEMENTATION_PROGRESS.md and TEST_BASELINE_*.json.
