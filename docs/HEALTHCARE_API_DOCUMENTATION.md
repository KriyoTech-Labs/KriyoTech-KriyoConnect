# KriyoHealth API

Base URL is `/api/v1/healthcare/`. Use the workspace session or bearer token with `X-Workspace`. Set `branch` to a branch UUID or `all` for an aggregate over accessible branches. When omitted, `X-Branch` applies. Import and inventory options require a specific branch.

| Method and path | Contract |
| --- | --- |
| GET options | Accessible branches, currency and capabilities |
| GET overview | Live dashboard totals and monthly series |
| GET import | CSV header template |
| POST import | Multipart `file` accepting CSV or a single-sheet XLSX. Maximum 2 MB and 1,000 data rows. Returns created, replayed and exception counts. |
| GET rules | Paginated rule revisions |
| POST rules | Code, optional service kind and source, effective date, tolerance, severity and enabled state |
| GET exceptions | Paginated financial discrepancies with next actions. Optional status filter. |
| GET exceptions/{uuid} | Exception evidence, version and history |
| POST exceptions/{uuid} | Status, current version, evidence reference and recovered amount on recovery |
| GET procurement | Paginated tagged supplier invoices and ERP reconciliation state |
| POST procurement/{invoice UUID} | Department code and optional approved contract UUID. Contract checks validate scope, approval, supplier, currency, invoice date and item/unit rates before ERP reconciliation. Linked contracts are checked again on later Healthcare runs. |
| GET inventory | Current expiry and low-stock results. Set `days` to 30, 60, 90 or 180. |
| GET inventory/options | Active warehouses, packing locations, staging locations and expiry-tracked items in the selected branch |
| POST inventory | Warehouse site, item, packing and staging locations, quantity and unique work reference. Creates and picks an ERP outbound work order. |
| GET department-access | Paginated active memberships and grants for organization-wide owners |
| PUT department-access/{membership UUID} | Replace access with `restricted` and a list of `{branch, department}` grants. An empty restricted list denies departmental records. |
| GET reports | Available report types. Pass `report` to load a filtered table and `export=csv` or `export=pdf` to download it. |
| GET, POST report-schedules | List personal schedules or create one using `report` and `interval_days` (1, 7 or 30). |
| GET, DELETE report-schedules/{id} | Read or download the latest authorized snapshot, or remove the schedule. |
| GET, POST assets | List or register scoped medical equipment |
| PUT assets/{uuid} | Update an authorized scoped equipment record |
| GET assets/overview | Asset counts, overdue schedules, open work-order count and completed maintenance expenditure |
| GET, POST assets/work-orders | List or open preventive, corrective or calibration work orders |
| PATCH assets/work-orders/{uuid} | Start, complete, or cancel a work order using its current version. Completion requires a completion date and expenditure. A preventive or calibration completion can supply `next_due_date` to update its corresponding schedule. |
| GET assets/alerts | Paginated, branch/department-scoped maintenance, calibration, warranty, and AMC alerts. `days` accepts 1–365 and defaults to 30. |
| GET, POST contracts | List scoped supplier contracts or create a draft with an approved ERP supplier and item/unit rates. |
| GET, POST contracts/{uuid} | Read a contract or SUBMIT/APPROVE it with its current version. Approval requires a different finance user. |
| POST contracts/{uuid}/amendments | Create a draft with base_version, effective_date, expiry_date, complete rates, reason and evidence_reference. |
| POST contracts/{uuid}/amendments/{id} | SUBMIT or independently APPROVE with amendment version. Stale proposals and backdated changes are rejected. |
| POST contracts/{uuid}/tariff-mappings | For insurer drafts only: version, service_code, service_unit, item_code and uom. Mappings become fixed on submission. |
| GET, POST contracts/{uuid}/documents | List private document metadata or upload multipart file, evidence_reference and optional same-contract amendment ID. PDF/PNG/JPEG up to 10 MB; scanning must succeed. |
| GET contracts/{uuid}/documents/{id}/download | Authenticated, currently scoped attachment download. No public storage URL; no-store and nosniff headers. |
| PATCH assets/{uuid}/amc | Link an approved same-branch/department contract, or unlink with null. Requires AMC version and evidence_reference; Owner/Finance only. |
| GET, POST automation | List or create review rules for revenue exceptions, maintenance, calibration or contract expiry. |
| POST, PATCH automation/{uuid} | Run a rule or change its enabled state. |
| GET automation/tasks | List authorized review tasks. |
| PATCH automation/tasks/{uuid} | Complete an assigned task with its current version and an evidence reference. |

Work orders start in `OPEN` and can move to `IN_PROGRESS` or `CANCELLED`; in-progress work can be completed or cancelled. Completed and cancelled work orders are terminal. Each transition requires the latest version and writes an immutable audit event. Asset alerts include overdue and due-today schedules, upcoming deadlines within the selected window, and expired warranty or AMC dates.

The import accepts the original template and the current extended template. The extended columns provide an opaque charge group and posted billing line ID, contracted tariff reference and total, claim reference and expected/posted amounts with a final-settlement flag, refund reference and authorized/posted amounts, and receipt reference and reconciled total. Each evidence group is optional. Provide every required value within a supplied group.

Overview, exception list and procurement support `department`, `start` and `end`. Revenue dates are service dates. Supplier invoice dates are invoice dates. Inventory metrics reflect current stock for the selected branches.

| KPI | Calculation |
| --- | --- |
| Billed and collected | Sum of source service-line billed and allocated collected amounts |
| Receivables | Sum of positive billed minus collected per service line |
| Potential leakage | Positive billing discrepancies awaiting confirmation |
| Confirmed leakage | Original discrepancy for each exception with a confirmation decision |
| Recovered | Approved recovery evidence amounts recorded against confirmed leakage |
| Procurement invoiced | Tagged supplier invoice totals excluding cancelled or rejected invoices |
| Tracked inventory valuation | Positive lot quantities multiplied by ERP balance average cost, including held and expired stock |
| Expiry counts | Positive lot rows whose expiry falls within the configured window, or on or before today for expired lots |
| Low stock | Expiry-tracked items below their ERP reorder level using saleable quantities capped by available ERP balance |

All reporting amounts are in the tenant's configured `healthcare_currency` (default INR). Backend money is represented as decimal strings. Monthly series contain the most recent 24 observed months per series.

Reports support revenue by department, exception and recovery details, purchasing by department, supplier reconciliation and spend, and inventory planning. Finance reports use the existing branch, department and date filters. Inventory planning uses current reorder settings and posted issues over the last 30 days. Scheduled reports run through the existing Celery beat worker and use the last 30 days across accessible branches. An export limit of 2,000 rows requires narrowing oversized results. Claim shortfalls and recoveries appear separately from service-line billing leakage.

