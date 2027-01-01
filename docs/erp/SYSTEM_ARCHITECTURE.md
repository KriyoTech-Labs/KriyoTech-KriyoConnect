# System architecture

Preserve the modular Django monolith and Next.js frontend. `kriyoconnect-microservices/` and `backend/apps/` are separate legacy/planned structures, not justification for a rewrite.

```mermaid
flowchart TD
  UI[Next.js workspace and portals] --> API[Django REST /api/v1]
  API --> Access[Authentication, tenant membership, branch scope, entitlements]
  Access --> Core[Tenant, Branch, User, shared settings and audit]
  Core --> CRM[CRM and commercial orders]
  Core --> Finance[Invoices, payments, reconciliation, ledger]
  Core --> Ops[Procurement, inventory and fleet]
  Core --> People[HR and healthcare]
  API --> PG[(PostgreSQL)]
  API --> Redis[(Redis)]
  Redis --> Jobs[Celery jobs and schedules]
  Jobs --> Adapters[Authorized provider adapters]
```

Current request context uses workspace and branch headers resolved through membership checks. Authentication, membership, branch assignments and commercial entitlements are separate gates; new endpoints must enforce all applicable gates. Frontend visibility alone is not authorization.

Dependency sequence: tenant identity → membership/branch scope → entitlements/module registry → shared contacts/products/documents → workflows/events/audit → domain transactions → analytics/integrations. Company hierarchy must distinguish CRM customer companies from legal operating companies. Introduce additive schema only after existing tenant semantics and migration compatibility are agreed.

Reuse admin_console Feature/Subscription/product-access services for module eligibility. Add dependency and lifecycle metadata there after reviewing overlapping standalone-product controls. Deactivation must only change access; never cascade-delete business records. Reliable asynchronous actions should persist an outbox event atomically with domain writes, then deliver after commit with idempotency and retry tracking. Existing transaction.on_commit callbacks are not by themselves a durable outbox.

Reuse business_analytics for scoped reporting, rule_reconciliation for deterministic financial matching, existing notification/audit models for shared activity, and existing connector security adapters. AI remains optional and cannot authorize consequential writes. Do not mount currently disconnected legacy CRUD endpoints before security and financial integrity tests pass.
