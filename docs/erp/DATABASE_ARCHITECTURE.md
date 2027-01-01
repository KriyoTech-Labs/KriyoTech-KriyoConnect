# Database architecture

The database uses shared tables with explicit tenant foreign keys. PostgreSQL is the production target; SQLite is an existing test option. SOURCE_INVENTORY.json enumerates direct model declarations and string foreign-key targets. REGISTERED_MODELS.json additionally enumerates 535 loaded project models, including inherited models, their resolved relationships, indexes and constraint names. This metadata export queries no business tables and does not verify deployed migration state.

| Shared entity | Existing owner | Integration decision |
|---|---|---|
| Workspace and branch | tenants.Tenant, tenants.Branch | Preserve IDs, workspace keys and default branch behavior. |
| User and access | accounts.User, Membership, BranchMembership | Require active membership and authorized branch on each operation. |
| Subscription/features | admin_console Plan, Feature, PlanFeature, Subscription, TenantFeatureOverride, CompanyProductAccess | Extend existing eligibility rules for modules. |
| Customer/contact | sales_crm.Company, Contact; fleet customer records | Map duplicates before consolidation; no destructive merge. |
| Supplier | vendors.Vendor | Reuse across invoices, procurement and reconciliation. |
| Product/stock | inventory.StockItem; fleet spare-part masters | Reconcile master semantics before introducing sales/manufacturing variants. |
| Employee | hr employee models | Keep payroll/health data behind domain permissions. |
| Procurement | procurement.PurchaseOrder, PurchaseOrderLine, GRN, GRNLine | Existing relationship spine for three-way matching. |
| Finance | invoices.Invoice, payments.Payment, ledger.Account, JournalEntry, JournalEntryLine | Decimal fields; preserve posted journal history. |
| Files/activity | documents, audit, notifications, approvals | Reuse tenant ownership and existing references. |

```mermaid
erDiagram
  Tenant ||--o{ Branch : owns
  Tenant ||--o{ Membership : authorizes
  User ||--o{ Membership : holds
  Membership ||--o{ BranchMembership : scopes
  Tenant ||--o{ Vendor : owns
  Vendor ||--o{ PurchaseOrder : supplies
  PurchaseOrder ||--o{ PurchaseOrderLine : contains
  Tenant ||--o{ Account : owns
  Tenant ||--o{ JournalEntry : owns
  JournalEntry ||--o{ JournalEntryLine : contains
  Account ||--o{ JournalEntryLine : records
```

Tenant foreign keys alone do not prevent cross-tenant related objects; require service validation and scoped related-field querysets. Account parent uniqueness/cycles and null-branch uniqueness still need PostgreSQL-specific review. Batch 4 replaces the prior DRAFT-validation defect with atomic validation of persisted lines and serializes posting, numbering, draft-line changes and period transitions on the existing tenant row. Reversed originals remain in historical calculations alongside dated reversing entries. See LEDGER_POSTING.md for guard boundaries and performance implications. Legacy ledger mutation APIs remain unmounted.

No database migration is required for the first report repair. Future changes must use additive migrations, backfill with reconciliation counts, dual-read compatibility where necessary, and a tested restore plan. Production migrations, backups and restore drills were not executed. Data retention and archival need per-domain policy, especially payroll, financial records and patient data; no retention duration is assumed.
