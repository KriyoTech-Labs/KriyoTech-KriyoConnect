# KriyoHealth database design

Discharge coordination migration `0024` adds `DischargePlan` (encounter/patient, coordinator, planned date, encrypted saved review, clinician approval/source snapshot, existing signed summary and release state), `DischargeTask` (assigned readiness/pending-result/follow-up/callback/escalation with optional existing appointment), `DischargeCheckin` (scheduled owned-patient questionnaire, encrypted response and one staff review task), and append-only API `DischargeEvent` evidence. Records retain existing tenant-through-branch scope, departments, creators and optimistic versions. Each encounter has at most one non-cancelled plan; cancelled plans retain evidence and allow replanning. This does not duplicate medication prescriptions, clinical summaries, appointment masters or accounting journals.

Hospital migrations `0015` and `0016` add scoped chart entries, radiology rooms/orders, theatres/surgeries, assigned care tasks, referrals and bed turnover. All reference existing Healthcare patient/encounter records and HR-linked practitioners. Chart content, radiology reports, checklist attestations, care instructions/completion and referral outcomes use the existing application encryption key. Chart signature actor/time and addendum parent links preserve signed original content through API controls; direct database administrators remain outside the application immutability boundary.

Theatre and imaging-room codes are branch-unique. Interval constraints reject invalid surgery/radiology windows. A conditional uniqueness constraint allows only one unfinished bed turnover per bed. Existing admission occupancy constraints remain canonical. Hospital API writes lock current membership and branch before records, serializing same-branch scheduling and turnover operations; PostgreSQL concurrency acceptance remains pending.

Migrations `0017`–`0020` add branch/department accounting profiles, cashier shifts, patient invoice lines/totals/currency, source-linked patient money and ERP journal links; medication plans/administrations, structured observations and patient problems; donor/unit/compatibility/issue evidence; sterile trays/cycles; specialist episodes with encrypted event history; transport, custody, diet and waste records; reviewed identity aliases and scanner-gated private clinical documents. Money and invoice references are branch-unique. Positive-money, single-active-dose, single-unit-issue, single-active-cycle and active-identity-link constraints prevent conflicting allocations. Clinical detail remains encrypted; accounting amounts use decimal fields. Identity consolidation preserves original clinical/finance foreign keys and exposes a canonical reference group rather than rewriting signed history.

The shared inventory posting service checks registered blood-unit authorization before balance mutation, so generic ERP stock posting cannot bypass the hospital release/compatibility workflow or post a repeated unit issue. Existing warehouse balances, lots, movements and ERP journals remain canonical; specialist records do not create parallel stock or ledger balances.

| Model | Ownership and integrity |
| --- | --- |
| ServiceEvent | Required ERP branch FK, which determines tenant. Unique branch, source and source ID. Indexed by branch, service date and department. Decimal, nonnegative money fields. |
| RevenueRule | Tenant FK. Unique rule code, service kind, source and effective date per tenant. Nonnegative absolute tolerance. Empty kind or source covers all values in that dimension. |
| RevenueException | Service event FK and optional tenant rule revision FK. Unique code per event. Snapshots expected, actual, signed difference and severity. Stores reviewer, version and recovered amount. |
| RevenueDecision | Exception and actor FKs. Ordered decision history with the previous state, new state and opaque evidence reference. |
| HealthcareInvoice | One-to-one link to an existing supplier invoice, which determines branch and tenant. Stores a department code only. |
| DepartmentScope and DepartmentGrant | Optional membership policy with unique branch-and-department grants. An empty policy denies all department records. |
| ReportSchedule | Membership-owned recurring report with its next run and one latest scope-bound snapshot. |
| Warehouse and audit | Existing warehouse and audit tables hold FEFO work, stock movements, lot quantities and action audit events. |

Imports require a branch and take its write lock. The entire file commits or rolls back. Identical source payloads replay safely and conflicting evidence fails the file. Event evidence is immutable through healthcare APIs. Decision writes take a row lock and verify the submitted version. The billed and collected amounts are per service line and must be allocated upstream when several services share an invoice.

Department grants use source department codes within a branch. A future cross-system taxonomy can map those codes onto organization cost centers. Extended evidence lives on the immutable service event and stores decimal amounts as strings. The indexed charge group supports cross-row duplicate detection within the same branch, department and source. Imports replay the same source ID and reject a reused posted billing identity within a charge group.

The schema migration adds healthcare-only tables. A separate migration registers the entitlement. Before reversing a migration in an environment with healthcare records, disable access, back up the data and confirm the retention and rollback plan. Rolling back the schema removes healthcare tables. The feature catalog marker survives reversal to preserve tenant configuration.

