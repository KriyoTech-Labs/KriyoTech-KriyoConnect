# Implementation roadmap

Dependencies and release gates take precedence over feature count. Preserve existing customer data and uncommitted work. No paid service, production deployment, external financial action or destructive migration is authorized by this plan.

| Batch | Priority / complexity | Work | Acceptance gate |
|---|---|---|---|
| 0A | P0 / L | Recursive inventory, actual route/config mapping, requested feature backlog and architecture/security review | Publish evidence and distinguish static discovery from runtime results. |
| 0B | P0 / L | Full test collection and PostgreSQL baseline; isolate invalid legacy source and generator templates | Record collected/passing/failing/blocked counts without suppressing failures. |
| 1A | P0 / M | Correct existing ledger reversal and signed-report calculations | Persisted regression fixtures: before/after reversal dates, contra revenue/expense/assets, cross-tenant exclusion, exact Decimal results. No schema or write-API exposure. |
| 1B | P0 / L | Atomic ledger posting/reversal/numbering and period locks (service batch delivered; broader acceptance pending) | Targeted PostgreSQL concurrency, duplicate prevention, persisted-line validation, normal-ORM immutability, snapshots and audit rollback now covered. See LEDGER_POSTING.md and the full baseline comparison before mounting write workflows. |
| 1C | P0 / L | Tenant/branch/object and related-field authorization sweep | Foreign-tenant/branch IDs rejected for APIs, exports, jobs, portals and nested writes. |
| 1D | P1 / L | Extend existing product/feature registry with lifecycle/dependency metadata and Apps UI | Owner-only eligible activation, dependency validation, atomic updates, deactivation preserves records, tenant tests and Playwright flow. Company semantics decided before migrations. |
| 2 | P1 / XL | Complete existing CRM, HR, reconciliation, AP, contracts, fleet and healthcare workflows | End-to-end business scenarios, permission matrix and provider contract tests; distinguish simulated telemetry. |
| 3 | P1 / XL | Sales/accounting/procurement/inventory integration and shared master mapping | PO → receipt → bill → reconciliation → approved payment instruction; lead → order → invoice → receipt. No real money movement. |
| 4 | P2 / XL | Projects/helpdesk/field service/documents/communication/marketing | Persistent lifecycle and scoped UI; provider/consent requirements resolved. |
| 5 | P2 / XL | Manufacturing/quality/maintenance/commerce/POS | Stock/accounting atomicity and offline idempotency validated before launch. |
| 6 | P2 / XL | Safe shared workflow/Studio/AI/IoT | Versioned metadata, allowlisted actions, quotas, durable outbox, no tenant code execution. |
| 7 | P3 / XL | Real estate, education, sustainability and equity | Domain discovery, privacy review and reuse of shared masters. |
| 8 | P0 release gate / XL | Security/performance/deployment/restore validation | PostgreSQL concurrency, load budget, dependency scans, restore rehearsal and explicit deployment authorization. |

Credentials, commercial licenses, provider fees and government API access are feature-specific blockers. Tax/payroll statutory rules need official validation and versioned configuration before compliance claims. Significant company-hierarchy changes require a concrete migration design and approval. This roadmap is not a promise that all phases can be completed in one development batch.
