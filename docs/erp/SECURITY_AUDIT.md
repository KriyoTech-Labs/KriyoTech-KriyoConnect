# Security audit

This is a source review and targeted-test plan, not a penetration test, vulnerability clearance or compliance certification. Secrets and customer data are excluded from audit artifacts.

| Priority | Finding/evidence | Required action |
|---|---|---|
| P0 | Shared-table tenant isolation in accounts/permissions.py and domain querysets | Test every read, write, relation, export, background job and portal against foreign tenant and branch fixtures. |
| P0 repair | Prior JournalEntry.post DRAFT-validation defect | Replaced by transaction-locked persisted-line validation, service authorization, period checks and atomic audits; PostgreSQL corruption/race tests added. Keep legacy write router unmounted until full workflow acceptance. |
| P0 repair | Prior ledger reversal-history and contra-sign defects | Repaired and regression-tested without changing existing financial data. Full report UI acceptance remains pending. |
| P1 | Multiple route/config sources and unmounted legacy ERP/ledger routers | The missing Records import was repaired for test discovery. Retired ERP endpoints remain unavailable; ledger mutation endpoints remain unmounted pending route, entitlement and workflow acceptance. |
| P1 | Product eligibility defaults and overrides are layered across admin_console and accounts permissions | Preserve existing behavior; audit explicit deny, expired subscription and disabled-module handling before registry expansion. |
| P1 | Healthcare/payroll are sensitive domains with substantial in-progress changes | Dedicated object/field/portal access, consent, expiry and audit tests; do not infer authorization from UI navigation. |
| P1 | Legacy source/test defects and a broadly failing backend baseline | Test collection blockers repaired; full behavioral outcomes now recorded. Migration-dependent fixtures, legacy tests and existing business failures remain release blockers. |
| P1 | Environment files/key directories exist | Do not print values. Verify tracking and use provider-managed secrets/rotation; investigate exposure separately if established. |
| P1 | Redis/Celery/connector/file dependencies | Validate timeouts, SSRF protection, upload limits, signed webhooks, scoped credentials and replay defenses at adapter boundaries. |
| P2 | Per-account report aggregation and recursive account serialization | Measure query counts; batch aggregates and detect hierarchy cycles. |

Existing controls include password validators, CSRF middleware, security headers, browser sessions/MFA, branch membership, entitlement checks, audit records and security CI workflows. Each requires runtime verification; their presence alone is insufficient. Do not enable optional infrastructure or security products that incur costs without approval.

Ledger normal-ORM guards now reject unchecked bulk writes and edits/deletion of posted history. These do not protect against raw SQL, base-manager/fixture writes or database-owner access; do not describe them as database-enforced immutability. Posting and period mutations use a tenant mutex, including when no period row exists. Existing healthcare callers follow the same tenant-before-ledger-row lock order.

Batch 6 repairs a reproduced cross-branch invoice-health detail disclosure. Detail, summary and dashboard queries now reuse the existing tenant/branch scope helper, redact corrupt foreign-vendor links and return no-store responses. Four PostgreSQL regressions cover scope, exact financial evidence, tolerance/category consistency and bounded responses. The legacy financial-unlock CLI now fails closed without choosing an actor or modifying approval/lock state; retired ERP routes remain unmounted. All 15 original setup-error cases now pass; the remaining 146 full-suite failures are still release blockers. See INVOICE_HEALTH_AND_BASELINE.md and PRIORITY_TEST_BASELINE.md.

Official references verified during this audit: [OWASP ASVS 5.0.0](https://asvs.owasp.org/) and [OWASP API Security Top 10 2023](https://owasp.org/projects/api-security-project). These identify object/property/function authorization, resource limits, SSRF and integration trust boundaries for follow-up tests. They are validation references, not a claim that this application passes their requirements. Indian tax/payroll rules and patient privacy obligations are unvalidated; no regulatory compliance claim is made.
