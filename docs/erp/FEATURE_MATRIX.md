# Feature matrix

Request-level discovery backlog, not a verified parity score. Every bullet in sections 4–29 is indexed, including architectural requirements. Duplicate requirements retain distinct IDs.

**Classification is provisional.** PARTIAL means related source candidates exist; NEEDS_INTEGRATION means mapping is unresolved. Neither establishes functional coverage. No feature is marked MISSING from a failed keyword match. No feature is marked IMPLEMENTED without the full definition of done.

Full rows in FEATURE_MATRIX.json contain module, subgroup, feature, status, frontend/backend candidates, models, local API declarations, gaps, dependencies, security, priority, test evidence, complexity and acceptance criteria. Paths and endpoints are candidate evidence, not verified feature ownership; API patterns must be resolved against the active root.

Indexed requirements: 935. Provisional statuses: {'NEEDS_INTEGRATION': 337, 'PARTIAL': 598}. Verified IMPLEMENTED: 0. Verified completion percentage: **not established**; 0 accepted features is an evidence count, not a claim that the existing product has zero functionality.

| ID | Module / group | Requirement | Provisional status | Priority |
|---|---|---|---|---|
| ERP-04-001 | Centralized ERP Core Architecture /  | Multi-tenant architecture | NEEDS_INTEGRATION | P0 |
| ERP-04-002 | Centralized ERP Core Architecture /  | Multi-company management | PARTIAL | P0 |
| ERP-04-003 | Centralized ERP Core Architecture /  | Multi-branch management | PARTIAL | P0 |
| ERP-04-004 | Centralized ERP Core Architecture /  | Organization hierarchy | NEEDS_INTEGRATION | P0 |
| ERP-04-005 | Centralized ERP Core Architecture /  | Department management | NEEDS_INTEGRATION | P0 |
| ERP-04-006 | Centralized ERP Core Architecture /  | Business units | NEEDS_INTEGRATION | P0 |
| ERP-04-007 | Centralized ERP Core Architecture /  | User management | PARTIAL | P0 |
| ERP-04-008 | Centralized ERP Core Architecture /  | Role-based access control | PARTIAL | P0 |
| ERP-04-009 | Centralized ERP Core Architecture /  | Granular permissions | NEEDS_INTEGRATION | P0 |
| ERP-04-010 | Centralized ERP Core Architecture /  | Record-level access control | PARTIAL | P0 |
| ERP-04-011 | Centralized ERP Core Architecture /  | Field-level permissions where required | PARTIAL | P0 |
| ERP-04-012 | Centralized ERP Core Architecture /  | Tenant-specific configuration | NEEDS_INTEGRATION | P0 |
| ERP-04-013 | Centralized ERP Core Architecture /  | Module activation and deactivation | PARTIAL | P0 |
| ERP-04-014 | Centralized ERP Core Architecture /  | Subscription-based feature entitlements | PARTIAL | P0 |
| ERP-04-015 | Centralized ERP Core Architecture /  | Multi-currency | NEEDS_INTEGRATION | P0 |
| ERP-04-016 | Centralized ERP Core Architecture /  | Multi-language | NEEDS_INTEGRATION | P0 |
| ERP-04-017 | Centralized ERP Core Architecture /  | Time zone management | NEEDS_INTEGRATION | P0 |
| ERP-04-018 | Centralized ERP Core Architecture /  | Financial year configuration | PARTIAL | P0 |
| ERP-04-019 | Centralized ERP Core Architecture /  | Regional tax configuration | PARTIAL | P0 |
| ERP-04-020 | Centralized ERP Core Architecture /  | Centralized audit logging | PARTIAL | P0 |
| ERP-04-021 | Centralized ERP Core Architecture /  | Activity tracking | PARTIAL | P0 |
| ERP-04-022 | Centralized ERP Core Architecture /  | Global search | PARTIAL | P0 |
| ERP-04-023 | Centralized ERP Core Architecture /  | Global notifications | PARTIAL | P0 |
| ERP-04-024 | Centralized ERP Core Architecture /  | Custom fields | PARTIAL | P0 |
| ERP-04-025 | Centralized ERP Core Architecture /  | Custom numbering sequences | NEEDS_INTEGRATION | P0 |
| ERP-04-026 | Centralized ERP Core Architecture /  | Document numbering | PARTIAL | P0 |
| ERP-04-027 | Centralized ERP Core Architecture /  | Tags and categories | PARTIAL | P0 |
| ERP-04-028 | Centralized ERP Core Architecture /  | Import and export framework | PARTIAL | P0 |
| ERP-04-029 | Centralized ERP Core Architecture /  | Data archival | PARTIAL | P0 |
| ERP-04-030 | Centralized ERP Core Architecture /  | Data retention policies | PARTIAL | P0 |
| ERP-04-031 | Centralized ERP Core Architecture /  | Configurable approval hierarchies | PARTIAL | P0 |
| ERP-04-032 | Centralized ERP Core Architecture /  | Centralized settings | PARTIAL | P0 |
| ERP-04-033 | Centralized ERP Core Architecture /  | Feature flags | PARTIAL | P0 |
| ERP-04-034 | Centralized ERP Core Architecture /  | Organization branding | NEEDS_INTEGRATION | P0 |
| ERP-04-035 | Centralized ERP Core Architecture /  | Customer and employee portals | PARTIAL | P0 |
| ERP-05-001 | Centralized Module Registry /  | Module name and description | PARTIAL | P1 |
| ERP-05-002 | Centralized Module Registry /  | Module icon | PARTIAL | P1 |
| ERP-05-003 | Centralized Module Registry /  | Module version | PARTIAL | P1 |
| ERP-05-004 | Centralized Module Registry /  | Dependencies | NEEDS_INTEGRATION | P1 |
| ERP-05-005 | Centralized Module Registry /  | Required permissions | PARTIAL | P1 |
| ERP-05-006 | Centralized Module Registry /  | Available features | PARTIAL | P1 |
| ERP-05-007 | Centralized Module Registry /  | Installation or activation status | PARTIAL | P1 |
| ERP-05-008 | Centralized Module Registry /  | Subscription eligibility | PARTIAL | P1 |
| ERP-05-009 | Centralized Module Registry /  | Configuration settings | PARTIAL | P1 |
| ERP-05-010 | Centralized Module Registry /  | Tenant-level activation | NEEDS_INTEGRATION | P1 |
| ERP-05-011 | Centralized Module Registry /  | Module-specific navigation | PARTIAL | P1 |
| ERP-05-012 | Centralized Module Registry /  | Usage analytics | PARTIAL | P1 |
| ERP-05-013 | Centralized Module Registry /  | Dependency validation | PARTIAL | P1 |
| ERP-06-001 | CRM and Sales Management / CRM | Lead management | PARTIAL | P1 |
| ERP-06-002 | CRM and Sales Management / CRM | Contact management | PARTIAL | P1 |
| ERP-06-003 | CRM and Sales Management / CRM | Account management | NEEDS_INTEGRATION | P1 |
| ERP-06-004 | CRM and Sales Management / CRM | Opportunity management | PARTIAL | P1 |
| ERP-06-005 | CRM and Sales Management / CRM | Custom sales pipelines | PARTIAL | P1 |
| ERP-06-006 | CRM and Sales Management / CRM | Kanban pipeline | PARTIAL | P1 |
| ERP-06-007 | CRM and Sales Management / CRM | Lead assignment | PARTIAL | P1 |
| ERP-06-008 | CRM and Sales Management / CRM | Lead scoring | PARTIAL | P1 |
| ERP-06-009 | CRM and Sales Management / CRM | Lead enrichment | PARTIAL | P1 |
| ERP-06-010 | CRM and Sales Management / CRM | Lead qualification | PARTIAL | P1 |
| ERP-06-011 | CRM and Sales Management / CRM | Duplicate lead detection | PARTIAL | P1 |
| ERP-06-012 | CRM and Sales Management / CRM | Lead merging | PARTIAL | P1 |
| ERP-06-013 | CRM and Sales Management / CRM | Lead source tracking | PARTIAL | P1 |
| ERP-06-014 | CRM and Sales Management / CRM | Sales teams | PARTIAL | P1 |
| ERP-06-015 | CRM and Sales Management / CRM | Sales territories | PARTIAL | P1 |
| ERP-06-016 | CRM and Sales Management / CRM | Sales targets | PARTIAL | P1 |
| ERP-06-017 | CRM and Sales Management / CRM | Sales forecasting | PARTIAL | P1 |
| ERP-06-018 | CRM and Sales Management / CRM | Customer segmentation | NEEDS_INTEGRATION | P1 |
| ERP-06-019 | CRM and Sales Management / CRM | Activity scheduling | PARTIAL | P1 |
| ERP-06-020 | CRM and Sales Management / CRM | Follow-up automation | PARTIAL | P1 |
| ERP-06-021 | CRM and Sales Management / CRM | Email communication history | PARTIAL | P1 |
| ERP-06-022 | CRM and Sales Management / CRM | Call logging | PARTIAL | P1 |
| ERP-06-023 | CRM and Sales Management / CRM | Meeting scheduling | PARTIAL | P1 |
| ERP-06-024 | CRM and Sales Management / CRM | Customer timeline | NEEDS_INTEGRATION | P1 |
| ERP-06-025 | CRM and Sales Management / CRM | Sales performance analytics | PARTIAL | P1 |
| ERP-06-026 | CRM and Sales Management / CRM | Lost opportunity analysis | PARTIAL | P1 |
| ERP-06-027 | CRM and Sales Management / CRM | Sales agent integration | PARTIAL | P1 |
| ERP-06-028 | CRM and Sales Management / CRM | B2B lead generation integrations | PARTIAL | P1 |
| ERP-06-029 | CRM and Sales Management / CRM | Website lead capture | PARTIAL | P1 |
| ERP-06-030 | CRM and Sales Management / CRM | Lead conversion tracking | PARTIAL | P1 |
| ERP-06-031 | CRM and Sales Management / Sales | Quotation management | PARTIAL | P1 |
| ERP-06-032 | CRM and Sales Management / Sales | Quotation templates | PARTIAL | P1 |
| ERP-06-033 | CRM and Sales Management / Sales | Sales orders | PARTIAL | P1 |
| ERP-06-034 | CRM and Sales Management / Sales | Product catalogues | NEEDS_INTEGRATION | P1 |
| ERP-06-035 | CRM and Sales Management / Sales | Product variants | NEEDS_INTEGRATION | P1 |
| ERP-06-036 | CRM and Sales Management / Sales | Price lists | NEEDS_INTEGRATION | P1 |
| ERP-06-037 | CRM and Sales Management / Sales | Customer-specific pricing | NEEDS_INTEGRATION | P1 |
| ERP-06-038 | CRM and Sales Management / Sales | Discount management | NEEDS_INTEGRATION | P1 |
| ERP-06-039 | CRM and Sales Management / Sales | Sales commissions | PARTIAL | P1 |
| ERP-06-040 | CRM and Sales Management / Sales | Online quotation acceptance | PARTIAL | P1 |
| ERP-06-041 | CRM and Sales Management / Sales | Digital signatures | NEEDS_INTEGRATION | P1 |
| ERP-06-042 | CRM and Sales Management / Sales | Sales order approvals | PARTIAL | P1 |
| ERP-06-043 | CRM and Sales Management / Sales | Partial deliveries | NEEDS_INTEGRATION | P1 |
| ERP-06-044 | CRM and Sales Management / Sales | Sales returns | PARTIAL | P1 |
| ERP-06-045 | CRM and Sales Management / Sales | Credit notes | NEEDS_INTEGRATION | P1 |
| ERP-06-046 | CRM and Sales Management / Sales | Sales invoicing | PARTIAL | P1 |
| ERP-06-047 | CRM and Sales Management / Sales | Recurring sales | PARTIAL | P1 |
| ERP-06-048 | CRM and Sales Management / Sales | Customer portals | NEEDS_INTEGRATION | P1 |
| ERP-06-049 | CRM and Sales Management / Sales | Sales profitability | PARTIAL | P1 |
| ERP-06-050 | CRM and Sales Management / Sales | Subscription management | NEEDS_INTEGRATION | P1 |
| ERP-06-051 | CRM and Sales Management / Sales | Rental management | NEEDS_INTEGRATION | P1 |
| ERP-06-052 | CRM and Sales Management / Sales | Contract renewals | NEEDS_INTEGRATION | P1 |
| ERP-06-053 | CRM and Sales Management / Sales | Revenue forecasting | NEEDS_INTEGRATION | P1 |
| ERP-07-001 | Finance and Accounting / General Accounting | Chart of accounts | PARTIAL | P0 |
| ERP-07-002 | Finance and Accounting / General Accounting | Double-entry bookkeeping | PARTIAL | P0 |
| ERP-07-003 | Finance and Accounting / General Accounting | General ledger | PARTIAL | P0 |
| ERP-07-004 | Finance and Accounting / General Accounting | Accounting journals | NEEDS_INTEGRATION | P0 |
| ERP-07-005 | Finance and Accounting / General Accounting | Journal entries | PARTIAL | P0 |
| ERP-07-006 | Finance and Accounting / General Accounting | Fiscal periods | PARTIAL | P0 |
| ERP-07-007 | Finance and Accounting / General Accounting | Financial year closing | PARTIAL | P0 |
| ERP-07-008 | Finance and Accounting / General Accounting | Opening balances | PARTIAL | P0 |
| ERP-07-009 | Finance and Accounting / General Accounting | Accrual accounting | NEEDS_INTEGRATION | P0 |
| ERP-07-010 | Finance and Accounting / General Accounting | Cash-basis accounting where applicable | PARTIAL | P0 |
| ERP-07-011 | Finance and Accounting / General Accounting | Analytic accounting | NEEDS_INTEGRATION | P0 |
| ERP-07-012 | Finance and Accounting / General Accounting | Cost centres | PARTIAL | P0 |
| ERP-07-013 | Finance and Accounting / General Accounting | Profit centres | PARTIAL | P0 |
| ERP-07-014 | Finance and Accounting / General Accounting | Intercompany transactions | NEEDS_INTEGRATION | P0 |
| ERP-07-015 | Finance and Accounting / General Accounting | Multi-currency accounting | PARTIAL | P0 |
| ERP-07-016 | Finance and Accounting / General Accounting | Exchange rate management | PARTIAL | P0 |
| ERP-07-017 | Finance and Accounting / General Accounting | Financial consolidation | PARTIAL | P0 |
| ERP-07-018 | Finance and Accounting / General Accounting | Recurring journal entries | PARTIAL | P0 |
| ERP-07-019 | Finance and Accounting / General Accounting | Accounting period locking | PARTIAL | P0 |
| ERP-07-020 | Finance and Accounting / General Accounting | Reversal entries | PARTIAL | P0 |
| ERP-07-021 | Finance and Accounting / Accounts Receivable | Customer invoices | PARTIAL | P0 |
| ERP-07-022 | Finance and Accounting / Accounts Receivable | Payment terms | PARTIAL | P0 |
| ERP-07-023 | Finance and Accounting / Accounts Receivable | Partial payments | PARTIAL | P0 |
| ERP-07-024 | Finance and Accounting / Accounts Receivable | Advance payments | PARTIAL | P0 |
| ERP-07-025 | Finance and Accounting / Accounts Receivable | Outstanding balances | PARTIAL | P0 |
| ERP-07-026 | Finance and Accounting / Accounts Receivable | Credit notes | PARTIAL | P0 |
| ERP-07-027 | Finance and Accounting / Accounts Receivable | Customer statements | PARTIAL | P0 |
| ERP-07-028 | Finance and Accounting / Accounts Receivable | Payment reminders | PARTIAL | P0 |
| ERP-07-029 | Finance and Accounting / Accounts Receivable | Receivables ageing | NEEDS_INTEGRATION | P0 |
| ERP-07-030 | Finance and Accounting / Accounts Receivable | Collection management | PARTIAL | P0 |
| ERP-07-031 | Finance and Accounting / Accounts Receivable | Credit limits | PARTIAL | P0 |
| ERP-07-032 | Finance and Accounting / Accounts Receivable | Customer payment portals | PARTIAL | P0 |
| ERP-07-033 | Finance and Accounting / Accounts Payable | Vendor bills | PARTIAL | P0 |
| ERP-07-034 | Finance and Accounting / Accounts Payable | Supplier credit notes | PARTIAL | P0 |
| ERP-07-035 | Finance and Accounting / Accounts Payable | Payment scheduling | PARTIAL | P0 |
| ERP-07-036 | Finance and Accounting / Accounts Payable | Payment approvals | PARTIAL | P0 |
| ERP-07-037 | Finance and Accounting / Accounts Payable | Supplier advances | PARTIAL | P0 |
| ERP-07-038 | Finance and Accounting / Accounts Payable | Payables ageing | NEEDS_INTEGRATION | P0 |
| ERP-07-039 | Finance and Accounting / Accounts Payable | Payment batches | PARTIAL | P0 |
| ERP-07-040 | Finance and Accounting / Accounts Payable | Supplier statements | PARTIAL | P0 |
| ERP-07-041 | Finance and Accounting / Accounts Payable | Payment reconciliation | PARTIAL | P0 |
| ERP-07-042 | Finance and Accounting / Accounts Payable | Duplicate payment prevention | PARTIAL | P0 |
| ERP-07-043 | Finance and Accounting / Accounts Payable | Maker-checker approval | PARTIAL | P0 |
| ERP-07-044 | Finance and Accounting / Accounts Payable | Payment audit trails | PARTIAL | P0 |
| ERP-07-045 | Finance and Accounting / Banking and Reconciliation | Bank account management | PARTIAL | P0 |
| ERP-07-046 | Finance and Accounting / Banking and Reconciliation | Bank statement imports | PARTIAL | P0 |
| ERP-07-047 | Finance and Accounting / Banking and Reconciliation | CSV and supported bank statement formats | PARTIAL | P0 |
| ERP-07-048 | Finance and Accounting / Banking and Reconciliation | Authorized bank API integrations | PARTIAL | P0 |
| ERP-07-049 | Finance and Accounting / Banking and Reconciliation | Transaction categorization | PARTIAL | P0 |
| ERP-07-050 | Finance and Accounting / Banking and Reconciliation | Rule-based bank reconciliation | PARTIAL | P0 |
| ERP-07-051 | Finance and Accounting / Banking and Reconciliation | Invoice-to-payment matching | PARTIAL | P0 |
| ERP-07-052 | Finance and Accounting / Banking and Reconciliation | One-to-one matching | PARTIAL | P0 |
| ERP-07-053 | Finance and Accounting / Banking and Reconciliation | One-to-many matching | PARTIAL | P0 |
| ERP-07-054 | Finance and Accounting / Banking and Reconciliation | Many-to-one matching | PARTIAL | P0 |
| ERP-07-055 | Finance and Accounting / Banking and Reconciliation | Partial payment reconciliation | PARTIAL | P0 |
| ERP-07-056 | Finance and Accounting / Banking and Reconciliation | Tolerance-based matching | PARTIAL | P0 |
| ERP-07-057 | Finance and Accounting / Banking and Reconciliation | Duplicate transaction detection | PARTIAL | P0 |
| ERP-07-058 | Finance and Accounting / Banking and Reconciliation | Unmatched transaction queues | PARTIAL | P0 |
| ERP-07-059 | Finance and Accounting / Banking and Reconciliation | Manual reconciliation | PARTIAL | P0 |
| ERP-07-060 | Finance and Accounting / Banking and Reconciliation | Reconciliation approval | PARTIAL | P0 |
| ERP-07-061 | Finance and Accounting / Banking and Reconciliation | Reconciliation history | PARTIAL | P0 |
| ERP-07-062 | Finance and Accounting / Banking and Reconciliation | Cash flow forecasting | PARTIAL | P0 |
| ERP-07-063 | Finance and Accounting / Invoice Reconciliation | Supplier invoices | PARTIAL | P0 |
| ERP-07-064 | Finance and Accounting / Invoice Reconciliation | Customer invoices | PARTIAL | P0 |
| ERP-07-065 | Finance and Accounting / Invoice Reconciliation | Freight invoices | PARTIAL | P0 |
| ERP-07-066 | Finance and Accounting / Invoice Reconciliation | Fuel bills | PARTIAL | P0 |
| ERP-07-067 | Finance and Accounting / Invoice Reconciliation | Maintenance invoices | PARTIAL | P0 |
| ERP-07-068 | Finance and Accounting / Invoice Reconciliation | Purchase orders | PARTIAL | P0 |
| ERP-07-069 | Finance and Accounting / Invoice Reconciliation | Goods receipt notes | PARTIAL | P0 |
| ERP-07-070 | Finance and Accounting / Invoice Reconciliation | Bank transactions | PARTIAL | P0 |
| ERP-07-071 | Finance and Accounting / Invoice Reconciliation | Payment gateway settlements | PARTIAL | P0 |
| ERP-07-072 | Finance and Accounting / Financial Planning | Budget creation | PARTIAL | P0 |
| ERP-07-073 | Finance and Accounting / Financial Planning | Department budgets | NEEDS_INTEGRATION | P0 |
| ERP-07-074 | Finance and Accounting / Financial Planning | Project budgets | NEEDS_INTEGRATION | P0 |
| ERP-07-075 | Finance and Accounting / Financial Planning | Budget approvals | PARTIAL | P0 |
| ERP-07-076 | Finance and Accounting / Financial Planning | Actual versus budget analysis | PARTIAL | P0 |
| ERP-07-077 | Finance and Accounting / Financial Planning | Expense forecasting | NEEDS_INTEGRATION | P0 |
| ERP-07-078 | Finance and Accounting / Financial Planning | Cash flow forecasting | PARTIAL | P0 |
| ERP-07-079 | Finance and Accounting / Financial Planning | Revenue forecasting | NEEDS_INTEGRATION | P0 |
| ERP-07-080 | Finance and Accounting / Financial Planning | Financial scenario planning | PARTIAL | P0 |
| ERP-07-081 | Finance and Accounting / Asset Management | Fixed asset register | PARTIAL | P0 |
| ERP-07-082 | Finance and Accounting / Asset Management | Asset categories | NEEDS_INTEGRATION | P0 |
| ERP-07-083 | Finance and Accounting / Asset Management | Depreciation schedules | NEEDS_INTEGRATION | P0 |
| ERP-07-084 | Finance and Accounting / Asset Management | Asset acquisition | NEEDS_INTEGRATION | P0 |
| ERP-07-085 | Finance and Accounting / Asset Management | Asset transfers | NEEDS_INTEGRATION | P0 |
| ERP-07-086 | Finance and Accounting / Asset Management | Asset disposal | NEEDS_INTEGRATION | P0 |
| ERP-07-087 | Finance and Accounting / Asset Management | Asset maintenance | PARTIAL | P0 |
| ERP-07-088 | Finance and Accounting / Asset Management | Asset valuation | NEEDS_INTEGRATION | P0 |
| ERP-07-089 | Finance and Accounting / Financial Reports | Balance sheet | PARTIAL | P0 |
| ERP-07-090 | Finance and Accounting / Financial Reports | Profit and loss statement | PARTIAL | P0 |
| ERP-07-091 | Finance and Accounting / Financial Reports | Cash flow statement | PARTIAL | P0 |
| ERP-07-092 | Finance and Accounting / Financial Reports | Trial balance | PARTIAL | P0 |
| ERP-07-093 | Finance and Accounting / Financial Reports | General ledger | PARTIAL | P0 |
| ERP-07-094 | Finance and Accounting / Financial Reports | Tax reports | PARTIAL | P0 |
| ERP-07-095 | Finance and Accounting / Financial Reports | Receivables ageing | NEEDS_INTEGRATION | P0 |
| ERP-07-096 | Finance and Accounting / Financial Reports | Payables ageing | NEEDS_INTEGRATION | P0 |
| ERP-07-097 | Finance and Accounting / Financial Reports | Bank reconciliation reports | PARTIAL | P0 |
| ERP-07-098 | Finance and Accounting / Financial Reports | Budget variance reports | PARTIAL | P0 |
| ERP-07-099 | Finance and Accounting / Financial Reports | Department profitability | NEEDS_INTEGRATION | P0 |
| ERP-07-100 | Finance and Accounting / Financial Reports | Project profitability | NEEDS_INTEGRATION | P0 |
| ERP-07-101 | Finance and Accounting / Financial Reports | Consolidated financial statements | PARTIAL | P0 |
| ERP-07-102 | Finance and Accounting / Indian Financial Localization | GST | PARTIAL | P0 |
| ERP-07-103 | Finance and Accounting / Indian Financial Localization | CGST, SGST and IGST | PARTIAL | P0 |
| ERP-07-104 | Finance and Accounting / Indian Financial Localization | GSTIN validation | PARTIAL | P0 |
| ERP-07-105 | Finance and Accounting / Indian Financial Localization | HSN and SAC codes | PARTIAL | P0 |
| ERP-07-106 | Finance and Accounting / Indian Financial Localization | TDS | PARTIAL | P0 |
| ERP-07-107 | Finance and Accounting / Indian Financial Localization | TCS | NEEDS_INTEGRATION | P0 |
| ERP-07-108 | Finance and Accounting / Indian Financial Localization | GST returns data preparation | PARTIAL | P0 |
| ERP-07-109 | Finance and Accounting / Indian Financial Localization | E-invoicing | PARTIAL | P0 |
| ERP-07-110 | Finance and Accounting / Indian Financial Localization | E-way bills | PARTIAL | P0 |
| ERP-07-111 | Finance and Accounting / Indian Financial Localization | Reverse charge mechanism | PARTIAL | P0 |
| ERP-07-112 | Finance and Accounting / Indian Financial Localization | Indian accounting formats | NEEDS_INTEGRATION | P0 |
| ERP-08-001 | Procurement and Supplier Management /  | Supplier onboarding | NEEDS_INTEGRATION | P1 |
| ERP-08-002 | Procurement and Supplier Management /  | Supplier master data | NEEDS_INTEGRATION | P1 |
| ERP-08-003 | Procurement and Supplier Management /  | Supplier documents | NEEDS_INTEGRATION | P1 |
| ERP-08-004 | Procurement and Supplier Management /  | Supplier categories | NEEDS_INTEGRATION | P1 |
| ERP-08-005 | Procurement and Supplier Management /  | Supplier performance scoring | NEEDS_INTEGRATION | P1 |
| ERP-08-006 | Procurement and Supplier Management /  | Supplier price lists | NEEDS_INTEGRATION | P1 |
| ERP-08-007 | Procurement and Supplier Management /  | Purchase requisitions | PARTIAL | P1 |
| ERP-08-008 | Procurement and Supplier Management /  | Request for quotation | NEEDS_INTEGRATION | P1 |
| ERP-08-009 | Procurement and Supplier Management /  | RFQ comparison | NEEDS_INTEGRATION | P1 |
| ERP-08-010 | Procurement and Supplier Management /  | Purchase agreements | PARTIAL | P1 |
| ERP-08-011 | Procurement and Supplier Management /  | Blanket purchase orders | PARTIAL | P1 |
| ERP-08-012 | Procurement and Supplier Management /  | Purchase orders | PARTIAL | P1 |
| ERP-08-013 | Procurement and Supplier Management /  | Purchase approvals | PARTIAL | P1 |
| ERP-08-014 | Procurement and Supplier Management /  | Goods receipt notes | PARTIAL | P1 |
| ERP-08-015 | Procurement and Supplier Management /  | Quality inspection | NEEDS_INTEGRATION | P1 |
| ERP-08-016 | Procurement and Supplier Management /  | Purchase returns | PARTIAL | P1 |
| ERP-08-017 | Procurement and Supplier Management /  | Supplier invoices | NEEDS_INTEGRATION | P1 |
| ERP-08-018 | Procurement and Supplier Management /  | Three-way matching | NEEDS_INTEGRATION | P1 |
| ERP-08-019 | Procurement and Supplier Management /  | Procurement budgeting | PARTIAL | P1 |
| ERP-08-020 | Procurement and Supplier Management /  | Procurement contracts | PARTIAL | P1 |
| ERP-08-021 | Procurement and Supplier Management /  | Vendor risk management | PARTIAL | P1 |
| ERP-08-022 | Procurement and Supplier Management /  | Supplier portals | NEEDS_INTEGRATION | P1 |
| ERP-08-023 | Procurement and Supplier Management /  | Automated replenishment | NEEDS_INTEGRATION | P1 |
| ERP-08-024 | Procurement and Supplier Management /  | Purchase analytics | PARTIAL | P1 |
| ERP-08-025 | Procurement and Supplier Management /  | Supplier lead-time tracking | NEEDS_INTEGRATION | P1 |
| ERP-08-026 | Procurement and Supplier Management /  | Spend analysis | NEEDS_INTEGRATION | P1 |
| ERP-09-001 | Inventory and Warehouse Management /  | Product master | PARTIAL | P1 |
| ERP-09-002 | Inventory and Warehouse Management /  | Product categories | PARTIAL | P1 |
| ERP-09-003 | Inventory and Warehouse Management /  | Product variants | PARTIAL | P1 |
| ERP-09-004 | Inventory and Warehouse Management /  | SKU management | NEEDS_INTEGRATION | P1 |
| ERP-09-005 | Inventory and Warehouse Management /  | Units of measurement | NEEDS_INTEGRATION | P1 |
| ERP-09-006 | Inventory and Warehouse Management /  | Multi-warehouse management | PARTIAL | P1 |
| ERP-09-007 | Inventory and Warehouse Management /  | Storage locations | PARTIAL | P1 |
| ERP-09-008 | Inventory and Warehouse Management /  | Bin management | PARTIAL | P1 |
| ERP-09-009 | Inventory and Warehouse Management /  | Stock receipts | PARTIAL | P1 |
| ERP-09-010 | Inventory and Warehouse Management /  | Stock issues | PARTIAL | P1 |
| ERP-09-011 | Inventory and Warehouse Management /  | Stock transfers | PARTIAL | P1 |
| ERP-09-012 | Inventory and Warehouse Management /  | Internal transfers | NEEDS_INTEGRATION | P1 |
| ERP-09-013 | Inventory and Warehouse Management /  | Inventory adjustments | PARTIAL | P1 |
| ERP-09-014 | Inventory and Warehouse Management /  | Cycle counting | PARTIAL | P1 |
| ERP-09-015 | Inventory and Warehouse Management /  | Barcode scanning | NEEDS_INTEGRATION | P1 |
| ERP-09-016 | Inventory and Warehouse Management /  | QR code scanning | PARTIAL | P1 |
| ERP-09-017 | Inventory and Warehouse Management /  | Batch tracking | PARTIAL | P1 |
| ERP-09-018 | Inventory and Warehouse Management /  | Serial number tracking | PARTIAL | P1 |
| ERP-09-019 | Inventory and Warehouse Management /  | Expiry date tracking | PARTIAL | P1 |
| ERP-09-020 | Inventory and Warehouse Management /  | Product traceability | PARTIAL | P1 |
| ERP-09-021 | Inventory and Warehouse Management /  | Reorder points | PARTIAL | P1 |
| ERP-09-022 | Inventory and Warehouse Management /  | Safety stock | PARTIAL | P1 |
| ERP-09-023 | Inventory and Warehouse Management /  | Automated replenishment | NEEDS_INTEGRATION | P1 |
| ERP-09-024 | Inventory and Warehouse Management /  | Stock reservations | PARTIAL | P1 |
| ERP-09-025 | Inventory and Warehouse Management /  | Stock forecasting | PARTIAL | P1 |
| ERP-09-026 | Inventory and Warehouse Management /  | Picking and packing | PARTIAL | P1 |
| ERP-09-027 | Inventory and Warehouse Management /  | Batch picking | PARTIAL | P1 |
| ERP-09-028 | Inventory and Warehouse Management /  | Wave picking | NEEDS_INTEGRATION | P1 |
| ERP-09-029 | Inventory and Warehouse Management /  | Putaway rules | PARTIAL | P1 |
| ERP-09-030 | Inventory and Warehouse Management /  | FIFO and FEFO removal strategies | PARTIAL | P1 |
| ERP-09-031 | Inventory and Warehouse Management /  | FIFO, average and standard costing | PARTIAL | P1 |
| ERP-09-032 | Inventory and Warehouse Management /  | Landed cost allocation | PARTIAL | P1 |
| ERP-09-033 | Inventory and Warehouse Management /  | Inventory valuation | PARTIAL | P1 |
| ERP-09-034 | Inventory and Warehouse Management /  | Consignment inventory | PARTIAL | P1 |
| ERP-09-035 | Inventory and Warehouse Management /  | Dropshipping | NEEDS_INTEGRATION | P1 |
| ERP-09-036 | Inventory and Warehouse Management /  | Cross-docking | PARTIAL | P1 |
| ERP-09-037 | Inventory and Warehouse Management /  | Shipping carrier integration | NEEDS_INTEGRATION | P1 |
| ERP-09-038 | Inventory and Warehouse Management /  | Delivery tracking | PARTIAL | P1 |
| ERP-09-039 | Inventory and Warehouse Management /  | Reverse logistics | PARTIAL | P1 |
| ERP-09-040 | Inventory and Warehouse Management /  | Inventory ageing | PARTIAL | P1 |
| ERP-09-041 | Inventory and Warehouse Management /  | Dead stock analysis | PARTIAL | P1 |
| ERP-09-042 | Inventory and Warehouse Management /  | Stock movement reports | PARTIAL | P1 |
| ERP-09-043 | Inventory and Warehouse Management /  | Warehouse dashboards | PARTIAL | P1 |
| ERP-10-001 | Manufacturing ERP / Manufacturing and Production | Material requirements planning | PARTIAL | P2 |
| ERP-10-002 | Manufacturing ERP / Manufacturing and Production | Manufacturing orders | PARTIAL | P2 |
| ERP-10-003 | Manufacturing ERP / Manufacturing and Production | Bill of materials | PARTIAL | P2 |
| ERP-10-004 | Manufacturing ERP / Manufacturing and Production | Multi-level BOMs | PARTIAL | P2 |
| ERP-10-005 | Manufacturing ERP / Manufacturing and Production | BOM versioning | NEEDS_INTEGRATION | P2 |
| ERP-10-006 | Manufacturing ERP / Manufacturing and Production | Production routing | PARTIAL | P2 |
| ERP-10-007 | Manufacturing ERP / Manufacturing and Production | Work orders | PARTIAL | P2 |
| ERP-10-008 | Manufacturing ERP / Manufacturing and Production | Work centres | PARTIAL | P2 |
| ERP-10-009 | Manufacturing ERP / Manufacturing and Production | Production scheduling | NEEDS_INTEGRATION | P2 |
| ERP-10-010 | Manufacturing ERP / Manufacturing and Production | Capacity planning | PARTIAL | P2 |
| ERP-10-011 | Manufacturing ERP / Manufacturing and Production | Material availability | PARTIAL | P2 |
| ERP-10-012 | Manufacturing ERP / Manufacturing and Production | Production reservations | NEEDS_INTEGRATION | P2 |
| ERP-10-013 | Manufacturing ERP / Manufacturing and Production | Shop-floor management | NEEDS_INTEGRATION | P2 |
| ERP-10-014 | Manufacturing ERP / Manufacturing and Production | Production instructions | NEEDS_INTEGRATION | P2 |
| ERP-10-015 | Manufacturing ERP / Manufacturing and Production | Production progress tracking | NEEDS_INTEGRATION | P2 |
| ERP-10-016 | Manufacturing ERP / Manufacturing and Production | Production costing | NEEDS_INTEGRATION | P2 |
| ERP-10-017 | Manufacturing ERP / Manufacturing and Production | Labour costing | NEEDS_INTEGRATION | P2 |
| ERP-10-018 | Manufacturing ERP / Manufacturing and Production | Machine costing | NEEDS_INTEGRATION | P2 |
| ERP-10-019 | Manufacturing ERP / Manufacturing and Production | Work-in-progress tracking | PARTIAL | P2 |
| ERP-10-020 | Manufacturing ERP / Manufacturing and Production | Scrap management | NEEDS_INTEGRATION | P2 |
| ERP-10-021 | Manufacturing ERP / Manufacturing and Production | By-product management | PARTIAL | P2 |
| ERP-10-022 | Manufacturing ERP / Manufacturing and Production | Subcontracting | NEEDS_INTEGRATION | P2 |
| ERP-10-023 | Manufacturing ERP / Manufacturing and Production | Production traceability | NEEDS_INTEGRATION | P2 |
| ERP-10-024 | Manufacturing ERP / Product Lifecycle Management | Engineering change orders | PARTIAL | P2 |
| ERP-10-025 | Manufacturing ERP / Product Lifecycle Management | Product revisions | PARTIAL | P2 |
| ERP-10-026 | Manufacturing ERP / Product Lifecycle Management | BOM revisions | NEEDS_INTEGRATION | P2 |
| ERP-10-027 | Manufacturing ERP / Product Lifecycle Management | Engineering approvals | NEEDS_INTEGRATION | P2 |
| ERP-10-028 | Manufacturing ERP / Product Lifecycle Management | Version history | PARTIAL | P2 |
| ERP-10-029 | Manufacturing ERP / Product Lifecycle Management | Product documentation | PARTIAL | P2 |
| ERP-10-030 | Manufacturing ERP / Quality Management | Quality control points | PARTIAL | P2 |
| ERP-10-031 | Manufacturing ERP / Quality Management | Quality inspections | PARTIAL | P2 |
| ERP-10-032 | Manufacturing ERP / Quality Management | Inspection templates | PARTIAL | P2 |
| ERP-10-033 | Manufacturing ERP / Quality Management | Quality alerts | PARTIAL | P2 |
| ERP-10-034 | Manufacturing ERP / Quality Management | Defect tracking | NEEDS_INTEGRATION | P2 |
| ERP-10-035 | Manufacturing ERP / Quality Management | Non-conformance reports | PARTIAL | P2 |
| ERP-10-036 | Manufacturing ERP / Quality Management | Corrective and preventive actions | PARTIAL | P2 |
| ERP-10-037 | Manufacturing ERP / Quality Management | Quality approval workflows | PARTIAL | P2 |
| ERP-10-038 | Manufacturing ERP / Quality Management | Supplier quality analysis | PARTIAL | P2 |
| ERP-10-039 | Manufacturing ERP / Quality Management | Quality analytics | PARTIAL | P2 |
| ERP-10-040 | Manufacturing ERP / Maintenance Management | Equipment register | PARTIAL | P2 |
| ERP-10-041 | Manufacturing ERP / Maintenance Management | Preventive maintenance | PARTIAL | P2 |
| ERP-10-042 | Manufacturing ERP / Maintenance Management | Corrective maintenance | PARTIAL | P2 |
| ERP-10-043 | Manufacturing ERP / Maintenance Management | Maintenance schedules | PARTIAL | P2 |
| ERP-10-044 | Manufacturing ERP / Maintenance Management | Maintenance requests | PARTIAL | P2 |
| ERP-10-045 | Manufacturing ERP / Maintenance Management | Maintenance work orders | PARTIAL | P2 |
| ERP-10-046 | Manufacturing ERP / Maintenance Management | Spare parts inventory | PARTIAL | P2 |
| ERP-10-047 | Manufacturing ERP / Maintenance Management | Equipment downtime | PARTIAL | P2 |
| ERP-10-048 | Manufacturing ERP / Maintenance Management | Machine maintenance costs | PARTIAL | P2 |
| ERP-10-049 | Manufacturing ERP / Maintenance Management | Mean time between failures | PARTIAL | P2 |
| ERP-10-050 | Manufacturing ERP / Maintenance Management | Mean time to repair | PARTIAL | P2 |
| ERP-10-051 | Manufacturing ERP / Maintenance Management | Overall equipment effectiveness | NEEDS_INTEGRATION | P2 |
| ERP-10-052 | Manufacturing ERP / Maintenance Management | IoT-based monitoring where supported | PARTIAL | P2 |
| ERP-11-001 | KriyoHR — Human Resource Management /  | Employee master data | PARTIAL | P1 |
| ERP-11-002 | KriyoHR — Human Resource Management /  | Employee self-service portal | PARTIAL | P1 |
| ERP-11-003 | KriyoHR — Human Resource Management /  | Manager self-service portal | NEEDS_INTEGRATION | P1 |
| ERP-11-004 | KriyoHR — Human Resource Management /  | Organizational chart | NEEDS_INTEGRATION | P1 |
| ERP-11-005 | KriyoHR — Human Resource Management /  | Departments and designations | PARTIAL | P1 |
| ERP-11-006 | KriyoHR — Human Resource Management /  | Employment contracts | NEEDS_INTEGRATION | P1 |
| ERP-11-007 | KriyoHR — Human Resource Management /  | Employee documents | PARTIAL | P1 |
| ERP-11-008 | KriyoHR — Human Resource Management /  | Recruitment management | PARTIAL | P1 |
| ERP-11-009 | KriyoHR — Human Resource Management /  | Job postings | PARTIAL | P1 |
| ERP-11-010 | KriyoHR — Human Resource Management /  | Applicant tracking system | NEEDS_INTEGRATION | P1 |
| ERP-11-011 | KriyoHR — Human Resource Management /  | Interview scheduling | NEEDS_INTEGRATION | P1 |
| ERP-11-012 | KriyoHR — Human Resource Management /  | Candidate evaluation | NEEDS_INTEGRATION | P1 |
| ERP-11-013 | KriyoHR — Human Resource Management /  | Offer letter management | PARTIAL | P1 |
| ERP-11-014 | KriyoHR — Human Resource Management /  | Employee referrals | PARTIAL | P1 |
| ERP-11-015 | KriyoHR — Human Resource Management /  | Employee onboarding | PARTIAL | P1 |
| ERP-11-016 | KriyoHR — Human Resource Management /  | Employee offboarding | PARTIAL | P1 |
| ERP-11-017 | KriyoHR — Human Resource Management /  | Attendance management | PARTIAL | P1 |
| ERP-11-018 | KriyoHR — Human Resource Management /  | Biometric attendance integration | PARTIAL | P1 |
| ERP-11-019 | KriyoHR — Human Resource Management /  | Attendance kiosk | PARTIAL | P1 |
| ERP-11-020 | KriyoHR — Human Resource Management /  | Shift management | PARTIAL | P1 |
| ERP-11-021 | KriyoHR — Human Resource Management /  | Workforce scheduling | NEEDS_INTEGRATION | P1 |
| ERP-11-022 | KriyoHR — Human Resource Management /  | Holiday calendars | NEEDS_INTEGRATION | P1 |
| ERP-11-023 | KriyoHR — Human Resource Management /  | Leave management | PARTIAL | P1 |
| ERP-11-024 | KriyoHR — Human Resource Management /  | Leave accrual | PARTIAL | P1 |
| ERP-11-025 | KriyoHR — Human Resource Management /  | Leave approvals | PARTIAL | P1 |
| ERP-11-026 | KriyoHR — Human Resource Management /  | Timesheets | NEEDS_INTEGRATION | P1 |
| ERP-11-027 | KriyoHR — Human Resource Management /  | Overtime management | NEEDS_INTEGRATION | P1 |
| ERP-11-028 | KriyoHR — Human Resource Management /  | Payroll processing | PARTIAL | P1 |
| ERP-11-029 | KriyoHR — Human Resource Management /  | Salary structures | PARTIAL | P1 |
| ERP-11-030 | KriyoHR — Human Resource Management /  | Payslips | NEEDS_INTEGRATION | P1 |
| ERP-11-031 | KriyoHR — Human Resource Management /  | Bonuses and incentives | PARTIAL | P1 |
| ERP-11-032 | KriyoHR — Human Resource Management /  | Employee deductions | PARTIAL | P1 |
| ERP-11-033 | KriyoHR — Human Resource Management /  | Reimbursements | NEEDS_INTEGRATION | P1 |
| ERP-11-034 | KriyoHR — Human Resource Management /  | Expense claims | NEEDS_INTEGRATION | P1 |
| ERP-11-035 | KriyoHR — Human Resource Management /  | Performance management | PARTIAL | P1 |
| ERP-11-036 | KriyoHR — Human Resource Management /  | Goal management | NEEDS_INTEGRATION | P1 |
| ERP-11-037 | KriyoHR — Human Resource Management /  | KPI and OKR tracking | PARTIAL | P1 |
| ERP-11-038 | KriyoHR — Human Resource Management /  | Employee appraisals | PARTIAL | P1 |
| ERP-11-039 | KriyoHR — Human Resource Management /  | 360-degree feedback | NEEDS_INTEGRATION | P1 |
| ERP-11-040 | KriyoHR — Human Resource Management /  | Training management | PARTIAL | P1 |
| ERP-11-041 | KriyoHR — Human Resource Management /  | Skills management | NEEDS_INTEGRATION | P1 |
| ERP-11-042 | KriyoHR — Human Resource Management /  | Certifications | NEEDS_INTEGRATION | P1 |
| ERP-11-043 | KriyoHR — Human Resource Management /  | Employee surveys | PARTIAL | P1 |
| ERP-11-044 | KriyoHR — Human Resource Management /  | Employee engagement | PARTIAL | P1 |
| ERP-11-045 | KriyoHR — Human Resource Management /  | Grievance management | PARTIAL | P1 |
| ERP-11-046 | KriyoHR — Human Resource Management /  | Employee asset allocation | PARTIAL | P1 |
| ERP-11-047 | KriyoHR — Human Resource Management /  | Travel requests | NEEDS_INTEGRATION | P1 |
| ERP-11-048 | KriyoHR — Human Resource Management /  | Full and final settlement | PARTIAL | P1 |
| ERP-11-049 | KriyoHR — Human Resource Management /  | HR analytics | NEEDS_INTEGRATION | P1 |
| ERP-12-001 | Logistics, Transportation and Fleet Management /  | Transport order management | PARTIAL | P1 |
| ERP-12-002 | Logistics, Transportation and Fleet Management /  | Customer freight bookings | PARTIAL | P1 |
| ERP-12-003 | Logistics, Transportation and Fleet Management /  | Shipment management | PARTIAL | P1 |
| ERP-12-004 | Logistics, Transportation and Fleet Management /  | Dispatch planning | PARTIAL | P1 |
| ERP-12-005 | Logistics, Transportation and Fleet Management /  | Trip management | PARTIAL | P1 |
| ERP-12-006 | Logistics, Transportation and Fleet Management /  | Truck management | PARTIAL | P1 |
| ERP-12-007 | Logistics, Transportation and Fleet Management /  | Trailer management | NEEDS_INTEGRATION | P1 |
| ERP-12-008 | Logistics, Transportation and Fleet Management /  | Driver management | PARTIAL | P1 |
| ERP-12-009 | Logistics, Transportation and Fleet Management /  | Vehicle assignments | PARTIAL | P1 |
| ERP-12-010 | Logistics, Transportation and Fleet Management /  | Driver assignments | PARTIAL | P1 |
| ERP-12-011 | Logistics, Transportation and Fleet Management /  | Route planning | PARTIAL | P1 |
| ERP-12-012 | Logistics, Transportation and Fleet Management /  | GPS tracking integration | PARTIAL | P1 |
| ERP-12-013 | Logistics, Transportation and Fleet Management /  | Real-time fleet location | PARTIAL | P1 |
| ERP-12-014 | Logistics, Transportation and Fleet Management /  | Geofencing | NEEDS_INTEGRATION | P1 |
| ERP-12-015 | Logistics, Transportation and Fleet Management /  | Estimated arrival times | PARTIAL | P1 |
| ERP-12-016 | Logistics, Transportation and Fleet Management /  | Pickup management | NEEDS_INTEGRATION | P1 |
| ERP-12-017 | Logistics, Transportation and Fleet Management /  | Delivery management | PARTIAL | P1 |
| ERP-12-018 | Logistics, Transportation and Fleet Management /  | Proof of delivery | PARTIAL | P1 |
| ERP-12-019 | Logistics, Transportation and Fleet Management /  | Electronic proof of delivery | PARTIAL | P1 |
| ERP-12-020 | Logistics, Transportation and Fleet Management /  | Freight rate management | PARTIAL | P1 |
| ERP-12-021 | Logistics, Transportation and Fleet Management /  | Freight quotations | PARTIAL | P1 |
| ERP-12-022 | Logistics, Transportation and Fleet Management /  | Trip expenses | PARTIAL | P1 |
| ERP-12-023 | Logistics, Transportation and Fleet Management /  | Fuel management | PARTIAL | P1 |
| ERP-12-024 | Logistics, Transportation and Fleet Management /  | Fuel consumption analytics | PARTIAL | P1 |
| ERP-12-025 | Logistics, Transportation and Fleet Management /  | Fuel anomaly detection | PARTIAL | P1 |
| ERP-12-026 | Logistics, Transportation and Fleet Management /  | Toll expense management | PARTIAL | P1 |
| ERP-12-027 | Logistics, Transportation and Fleet Management /  | Driver advances | PARTIAL | P1 |
| ERP-12-028 | Logistics, Transportation and Fleet Management /  | Driver settlements | PARTIAL | P1 |
| ERP-12-029 | Logistics, Transportation and Fleet Management /  | Trip settlement | PARTIAL | P1 |
| ERP-12-030 | Logistics, Transportation and Fleet Management /  | Trip profitability | PARTIAL | P1 |
| ERP-12-031 | Logistics, Transportation and Fleet Management /  | Return-load management | PARTIAL | P1 |
| ERP-12-032 | Logistics, Transportation and Fleet Management /  | Vehicle utilization | PARTIAL | P1 |
| ERP-12-033 | Logistics, Transportation and Fleet Management /  | Vehicle maintenance | PARTIAL | P1 |
| ERP-12-034 | Logistics, Transportation and Fleet Management /  | Odometer tracking | PARTIAL | P1 |
| ERP-12-035 | Logistics, Transportation and Fleet Management /  | Insurance management | PARTIAL | P1 |
| ERP-12-036 | Logistics, Transportation and Fleet Management /  | Vehicle permit management | PARTIAL | P1 |
| ERP-12-037 | Logistics, Transportation and Fleet Management /  | RC and PUC document tracking | PARTIAL | P1 |
| ERP-12-038 | Logistics, Transportation and Fleet Management /  | Document expiry alerts | PARTIAL | P1 |
| ERP-12-039 | Logistics, Transportation and Fleet Management /  | Accident reporting | NEEDS_INTEGRATION | P1 |
| ERP-12-040 | Logistics, Transportation and Fleet Management /  | Vehicle service history | PARTIAL | P1 |
| ERP-12-041 | Logistics, Transportation and Fleet Management /  | Freight invoicing | PARTIAL | P1 |
| ERP-12-042 | Logistics, Transportation and Fleet Management /  | Freight invoice reconciliation | PARTIAL | P1 |
| ERP-12-043 | Logistics, Transportation and Fleet Management /  | Logistics customer portal | PARTIAL | P1 |
| ERP-12-044 | Logistics, Transportation and Fleet Management /  | Driver mobile API | PARTIAL | P1 |
| ERP-12-045 | Logistics, Transportation and Fleet Management /  | Fleet analytics | PARTIAL | P1 |
| ERP-13-001 | Project Management and Professional Services /  | Project creation | PARTIAL | P2 |
| ERP-13-002 | Project Management and Professional Services /  | Project templates | PARTIAL | P2 |
| ERP-13-003 | Project Management and Professional Services /  | Project milestones | NEEDS_INTEGRATION | P2 |
| ERP-13-004 | Project Management and Professional Services /  | Tasks and subtasks | PARTIAL | P2 |
| ERP-13-005 | Project Management and Professional Services /  | Task dependencies | PARTIAL | P2 |
| ERP-13-006 | Project Management and Professional Services /  | Kanban boards | NEEDS_INTEGRATION | P2 |
| ERP-13-007 | Project Management and Professional Services /  | Gantt charts | NEEDS_INTEGRATION | P2 |
| ERP-13-008 | Project Management and Professional Services /  | Calendar views | PARTIAL | P2 |
| ERP-13-009 | Project Management and Professional Services /  | Sprint planning | NEEDS_INTEGRATION | P2 |
| ERP-13-010 | Project Management and Professional Services /  | Resource allocation | NEEDS_INTEGRATION | P2 |
| ERP-13-011 | Project Management and Professional Services /  | Workforce planning | NEEDS_INTEGRATION | P2 |
| ERP-13-012 | Project Management and Professional Services /  | Project budgets | NEEDS_INTEGRATION | P2 |
| ERP-13-013 | Project Management and Professional Services /  | Project expenses | NEEDS_INTEGRATION | P2 |
| ERP-13-014 | Project Management and Professional Services /  | Timesheets | NEEDS_INTEGRATION | P2 |
| ERP-13-015 | Project Management and Professional Services /  | Billable and non-billable hours | PARTIAL | P2 |
| ERP-13-016 | Project Management and Professional Services /  | Project invoicing | NEEDS_INTEGRATION | P2 |
| ERP-13-017 | Project Management and Professional Services /  | Milestone billing | NEEDS_INTEGRATION | P2 |
| ERP-13-018 | Project Management and Professional Services /  | Recurring tasks | PARTIAL | P2 |
| ERP-13-019 | Project Management and Professional Services /  | Project profitability | NEEDS_INTEGRATION | P2 |
| ERP-13-020 | Project Management and Professional Services /  | Client collaboration | PARTIAL | P2 |
| ERP-13-021 | Project Management and Professional Services /  | Project documents | PARTIAL | P2 |
| ERP-13-022 | Project Management and Professional Services /  | Risk management | PARTIAL | P2 |
| ERP-13-023 | Project Management and Professional Services /  | Issue tracking | NEEDS_INTEGRATION | P2 |
| ERP-13-024 | Project Management and Professional Services /  | Project reporting | NEEDS_INTEGRATION | P2 |
| ERP-13-025 | Project Management and Professional Services /  | Portfolio dashboards | NEEDS_INTEGRATION | P2 |
| ERP-13-026 | Project Management and Professional Services / Field Service Management | Service requests | PARTIAL | P2 |
| ERP-13-027 | Project Management and Professional Services / Field Service Management | Field technician assignments | NEEDS_INTEGRATION | P2 |
| ERP-13-028 | Project Management and Professional Services / Field Service Management | Service scheduling | PARTIAL | P2 |
| ERP-13-029 | Project Management and Professional Services / Field Service Management | Service worksheets | PARTIAL | P2 |
| ERP-13-030 | Project Management and Professional Services / Field Service Management | Location tracking with consent | PARTIAL | P2 |
| ERP-13-031 | Project Management and Professional Services / Field Service Management | On-site inventory consumption | NEEDS_INTEGRATION | P2 |
| ERP-13-032 | Project Management and Professional Services / Field Service Management | Customer signatures | NEEDS_INTEGRATION | P2 |
| ERP-13-033 | Project Management and Professional Services / Field Service Management | Service completion reports | PARTIAL | P2 |
| ERP-13-034 | Project Management and Professional Services / Field Service Management | Service contracts | PARTIAL | P2 |
| ERP-13-035 | Project Management and Professional Services / Field Service Management | Service invoicing | PARTIAL | P2 |
| ERP-13-036 | Project Management and Professional Services / Field Service Management | Preventive service schedules | PARTIAL | P2 |
| ERP-14-001 | Helpdesk and Customer Support /  | Support ticket management | NEEDS_INTEGRATION | P2 |
| ERP-14-002 | Helpdesk and Customer Support /  | Ticket categories | NEEDS_INTEGRATION | P2 |
| ERP-14-003 | Helpdesk and Customer Support /  | Ticket priorities | NEEDS_INTEGRATION | P2 |
| ERP-14-004 | Helpdesk and Customer Support /  | Support teams | NEEDS_INTEGRATION | P2 |
| ERP-14-005 | Helpdesk and Customer Support /  | Ticket assignment | NEEDS_INTEGRATION | P2 |
| ERP-14-006 | Helpdesk and Customer Support /  | Automated routing | NEEDS_INTEGRATION | P2 |
| ERP-14-007 | Helpdesk and Customer Support /  | SLA management | PARTIAL | P2 |
| ERP-14-008 | Helpdesk and Customer Support /  | Escalation rules | PARTIAL | P2 |
| ERP-14-009 | Helpdesk and Customer Support /  | Email-to-ticket | NEEDS_INTEGRATION | P2 |
| ERP-14-010 | Helpdesk and Customer Support /  | Customer support portal | NEEDS_INTEGRATION | P2 |
| ERP-14-011 | Helpdesk and Customer Support /  | Internal notes | NEEDS_INTEGRATION | P2 |
| ERP-14-012 | Helpdesk and Customer Support /  | Knowledge base | NEEDS_INTEGRATION | P2 |
| ERP-14-013 | Helpdesk and Customer Support /  | Live chat integration | NEEDS_INTEGRATION | P2 |
| ERP-14-014 | Helpdesk and Customer Support /  | Ticket communication history | NEEDS_INTEGRATION | P2 |
| ERP-14-015 | Helpdesk and Customer Support /  | Customer satisfaction surveys | NEEDS_INTEGRATION | P2 |
| ERP-14-016 | Helpdesk and Customer Support /  | Support analytics | NEEDS_INTEGRATION | P2 |
| ERP-14-017 | Helpdesk and Customer Support /  | Response time reporting | NEEDS_INTEGRATION | P2 |
| ERP-14-018 | Helpdesk and Customer Support /  | Resolution time reporting | NEEDS_INTEGRATION | P2 |
| ERP-14-019 | Helpdesk and Customer Support /  | Customer feedback | NEEDS_INTEGRATION | P2 |
| ERP-15-001 | Marketing Automation /  | Marketing campaigns | PARTIAL | P2 |
| ERP-15-002 | Marketing Automation /  | Email marketing | PARTIAL | P2 |
| ERP-15-003 | Marketing Automation /  | SMS marketing | NEEDS_INTEGRATION | P2 |
| ERP-15-004 | Marketing Automation /  | WhatsApp marketing through authorized providers | PARTIAL | P2 |
| ERP-15-005 | Marketing Automation /  | Social media management | PARTIAL | P2 |
| ERP-15-006 | Marketing Automation /  | Campaign scheduling | PARTIAL | P2 |
| ERP-15-007 | Marketing Automation /  | Marketing automation workflows | PARTIAL | P2 |
| ERP-15-008 | Marketing Automation /  | Customer segmentation | NEEDS_INTEGRATION | P2 |
| ERP-15-009 | Marketing Automation /  | Mailing lists | NEEDS_INTEGRATION | P2 |
| ERP-15-010 | Marketing Automation /  | Email templates | PARTIAL | P2 |
| ERP-15-011 | Marketing Automation /  | Lead nurturing | PARTIAL | P2 |
| ERP-15-012 | Marketing Automation /  | Automated follow-ups | NEEDS_INTEGRATION | P2 |
| ERP-15-013 | Marketing Automation /  | Campaign analytics | PARTIAL | P2 |
| ERP-15-014 | Marketing Automation /  | Conversion tracking | NEEDS_INTEGRATION | P2 |
| ERP-15-015 | Marketing Automation /  | UTM tracking | NEEDS_INTEGRATION | P2 |
| ERP-15-016 | Marketing Automation /  | Event management | NEEDS_INTEGRATION | P2 |
| ERP-15-017 | Marketing Automation /  | Event registrations | NEEDS_INTEGRATION | P2 |
| ERP-15-018 | Marketing Automation /  | Event ticketing | NEEDS_INTEGRATION | P2 |
| ERP-15-019 | Marketing Automation /  | Surveys | NEEDS_INTEGRATION | P2 |
| ERP-15-020 | Marketing Automation /  | Feedback forms | NEEDS_INTEGRATION | P2 |
| ERP-15-021 | Marketing Automation /  | Landing pages | NEEDS_INTEGRATION | P2 |
| ERP-15-022 | Marketing Automation /  | Marketing attribution | NEEDS_INTEGRATION | P2 |
| ERP-15-023 | Marketing Automation /  | Unsubscribe management | PARTIAL | P2 |
| ERP-15-024 | Marketing Automation /  | Consent management | PARTIAL | P2 |
| ERP-16-001 | Website and E-commerce /  | Website builder | NEEDS_INTEGRATION | P2 |
| ERP-16-002 | Website and E-commerce /  | Page builder | NEEDS_INTEGRATION | P2 |
| ERP-16-003 | Website and E-commerce /  | Reusable website components | PARTIAL | P2 |
| ERP-16-004 | Website and E-commerce /  | Custom domain configuration | PARTIAL | P2 |
| ERP-16-005 | Website and E-commerce /  | SEO settings | PARTIAL | P2 |
| ERP-16-006 | Website and E-commerce /  | Sitemap generation | NEEDS_INTEGRATION | P2 |
| ERP-16-007 | Website and E-commerce /  | Product catalogues | PARTIAL | P2 |
| ERP-16-008 | Website and E-commerce /  | Product categories | PARTIAL | P2 |
| ERP-16-009 | Website and E-commerce /  | Product variants | PARTIAL | P2 |
| ERP-16-010 | Website and E-commerce /  | Shopping cart | NEEDS_INTEGRATION | P2 |
| ERP-16-011 | Website and E-commerce /  | Checkout | PARTIAL | P2 |
| ERP-16-012 | Website and E-commerce /  | Payment gateway integrations | PARTIAL | P2 |
| ERP-16-013 | Website and E-commerce /  | Customer accounts | NEEDS_INTEGRATION | P2 |
| ERP-16-014 | Website and E-commerce /  | Order tracking | PARTIAL | P2 |
| ERP-16-015 | Website and E-commerce /  | Inventory synchronization | NEEDS_INTEGRATION | P2 |
| ERP-16-016 | Website and E-commerce /  | Shipping configuration | NEEDS_INTEGRATION | P2 |
| ERP-16-017 | Website and E-commerce /  | Discounts and coupons | PARTIAL | P2 |
| ERP-16-018 | Website and E-commerce /  | Gift cards | NEEDS_INTEGRATION | P2 |
| ERP-16-019 | Website and E-commerce /  | Loyalty programs | NEEDS_INTEGRATION | P2 |
| ERP-16-020 | Website and E-commerce /  | Product reviews | PARTIAL | P2 |
| ERP-16-021 | Website and E-commerce /  | Returns and refunds | PARTIAL | P2 |
| ERP-16-022 | Website and E-commerce /  | Blog management | NEEDS_INTEGRATION | P2 |
| ERP-16-023 | Website and E-commerce /  | Community forums | NEEDS_INTEGRATION | P2 |
| ERP-16-024 | Website and E-commerce /  | Live chat | PARTIAL | P2 |
| ERP-16-025 | Website and E-commerce /  | Website analytics | PARTIAL | P2 |
| ERP-16-026 | Website and E-commerce /  | Multi-website support | NEEDS_INTEGRATION | P2 |
| ERP-16-027 | Website and E-commerce /  | Multi-language support | NEEDS_INTEGRATION | P2 |
| ERP-16-028 | Website and E-commerce /  | E-learning platform | NEEDS_INTEGRATION | P2 |
| ERP-16-029 | Website and E-commerce /  | Course management | NEEDS_INTEGRATION | P2 |
| ERP-16-030 | Website and E-commerce /  | Quizzes and assessments | PARTIAL | P2 |
| ERP-16-031 | Website and E-commerce /  | Certificates | NEEDS_INTEGRATION | P2 |
| ERP-17-001 | Point of Sale /  | Retail POS | NEEDS_INTEGRATION | P2 |
| ERP-17-002 | Point of Sale /  | Restaurant POS | NEEDS_INTEGRATION | P2 |
| ERP-17-003 | Point of Sale /  | POS terminals | NEEDS_INTEGRATION | P2 |
| ERP-17-004 | Point of Sale /  | Product scanning | NEEDS_INTEGRATION | P2 |
| ERP-17-005 | Point of Sale /  | Barcode integration | NEEDS_INTEGRATION | P2 |
| ERP-17-006 | Point of Sale /  | Cart management | NEEDS_INTEGRATION | P2 |
| ERP-17-007 | Point of Sale /  | Discounts | NEEDS_INTEGRATION | P2 |
| ERP-17-008 | Point of Sale /  | Tax calculation | NEEDS_INTEGRATION | P2 |
| ERP-17-009 | Point of Sale /  | Multiple payment methods | PARTIAL | P2 |
| ERP-17-010 | Point of Sale /  | Split payments | PARTIAL | P2 |
| ERP-17-011 | Point of Sale /  | Cash register management | NEEDS_INTEGRATION | P2 |
| ERP-17-012 | Point of Sale /  | Opening and closing sessions | PARTIAL | P2 |
| ERP-17-013 | Point of Sale /  | Receipt generation | PARTIAL | P2 |
| ERP-17-014 | Point of Sale /  | Refunds and returns | PARTIAL | P2 |
| ERP-17-015 | Point of Sale /  | Customer management | NEEDS_INTEGRATION | P2 |
| ERP-17-016 | Point of Sale /  | Loyalty programs | NEEDS_INTEGRATION | P2 |
| ERP-17-017 | Point of Sale /  | Gift cards | PARTIAL | P2 |
| ERP-17-018 | Point of Sale /  | Inventory synchronization | PARTIAL | P2 |
| ERP-17-019 | Point of Sale /  | Restaurant table management | NEEDS_INTEGRATION | P2 |
| ERP-17-020 | Point of Sale /  | Floor plans | NEEDS_INTEGRATION | P2 |
| ERP-17-021 | Point of Sale /  | Kitchen display system | NEEDS_INTEGRATION | P2 |
| ERP-17-022 | Point of Sale /  | Order preparation status | PARTIAL | P2 |
| ERP-17-023 | Point of Sale /  | Offline transaction support | NEEDS_INTEGRATION | P2 |
| ERP-17-024 | Point of Sale /  | Safe offline synchronization | NEEDS_INTEGRATION | P2 |
| ERP-17-025 | Point of Sale /  | POS reporting | NEEDS_INTEGRATION | P2 |
| ERP-18-001 | Document and Contract Management / Document Management | Centralized document storage | PARTIAL | P1 |
| ERP-18-002 | Document and Contract Management / Document Management | Folder management | NEEDS_INTEGRATION | P1 |
| ERP-18-003 | Document and Contract Management / Document Management | Document tagging | PARTIAL | P1 |
| ERP-18-004 | Document and Contract Management / Document Management | Document categories | PARTIAL | P1 |
| ERP-18-005 | Document and Contract Management / Document Management | Document permissions | PARTIAL | P1 |
| ERP-18-006 | Document and Contract Management / Document Management | Document versioning | PARTIAL | P1 |
| ERP-18-007 | Document and Contract Management / Document Management | Document search | PARTIAL | P1 |
| ERP-18-008 | Document and Contract Management / Document Management | Document sharing | PARTIAL | P1 |
| ERP-18-009 | Document and Contract Management / Document Management | Document requests | PARTIAL | P1 |
| ERP-18-010 | Document and Contract Management / Document Management | PDF generation | PARTIAL | P1 |
| ERP-18-011 | Document and Contract Management / Document Management | PDF merging and splitting | PARTIAL | P1 |
| ERP-18-012 | Document and Contract Management / Document Management | OCR integration | NEEDS_INTEGRATION | P1 |
| ERP-18-013 | Document and Contract Management / Document Management | Document metadata extraction | PARTIAL | P1 |
| ERP-18-014 | Document and Contract Management / Document Management | Document approval workflows | PARTIAL | P1 |
| ERP-18-015 | Document and Contract Management / Document Management | Document expiry alerts | PARTIAL | P1 |
| ERP-18-016 | Document and Contract Management / Document Management | Document archival | PARTIAL | P1 |
| ERP-18-017 | Document and Contract Management / Contract Lifecycle Management | Contract creation | PARTIAL | P1 |
| ERP-18-018 | Document and Contract Management / Contract Lifecycle Management | Contract templates | PARTIAL | P1 |
| ERP-18-019 | Document and Contract Management / Contract Lifecycle Management | Contract categories | PARTIAL | P1 |
| ERP-18-020 | Document and Contract Management / Contract Lifecycle Management | Customer contracts | PARTIAL | P1 |
| ERP-18-021 | Document and Contract Management / Contract Lifecycle Management | Supplier contracts | PARTIAL | P1 |
| ERP-18-022 | Document and Contract Management / Contract Lifecycle Management | Employment contracts | PARTIAL | P1 |
| ERP-18-023 | Document and Contract Management / Contract Lifecycle Management | Service contracts | PARTIAL | P1 |
| ERP-18-024 | Document and Contract Management / Contract Lifecycle Management | Contract versioning | PARTIAL | P1 |
| ERP-18-025 | Document and Contract Management / Contract Lifecycle Management | Contract negotiation tracking | PARTIAL | P1 |
| ERP-18-026 | Document and Contract Management / Contract Lifecycle Management | Contract approval workflows | PARTIAL | P1 |
| ERP-18-027 | Document and Contract Management / Contract Lifecycle Management | Electronic signature integration | NEEDS_INTEGRATION | P1 |
| ERP-18-028 | Document and Contract Management / Contract Lifecycle Management | Contract obligations | PARTIAL | P1 |
| ERP-18-029 | Document and Contract Management / Contract Lifecycle Management | Contract milestones | PARTIAL | P1 |
| ERP-18-030 | Document and Contract Management / Contract Lifecycle Management | Contract renewal alerts | PARTIAL | P1 |
| ERP-18-031 | Document and Contract Management / Contract Lifecycle Management | Contract expiry alerts | PARTIAL | P1 |
| ERP-18-032 | Document and Contract Management / Contract Lifecycle Management | Contract repository | PARTIAL | P1 |
| ERP-18-033 | Document and Contract Management / Contract Lifecycle Management | Contract financial commitments | PARTIAL | P1 |
| ERP-18-034 | Document and Contract Management / Contract Lifecycle Management | Contract risk tracking | PARTIAL | P1 |
| ERP-18-035 | Document and Contract Management / Contract Lifecycle Management | Optional AI-assisted clause extraction | PARTIAL | P1 |
| ERP-19-001 | Communication and Productivity /  | Internal messaging | NEEDS_INTEGRATION | P2 |
| ERP-19-002 | Communication and Productivity /  | Group channels | NEEDS_INTEGRATION | P2 |
| ERP-19-003 | Communication and Productivity /  | Direct messages | PARTIAL | P2 |
| ERP-19-004 | Communication and Productivity /  | Record-level discussion | NEEDS_INTEGRATION | P2 |
| ERP-19-005 | Communication and Productivity /  | Comments | NEEDS_INTEGRATION | P2 |
| ERP-19-006 | Communication and Productivity /  | Mentions | NEEDS_INTEGRATION | P2 |
| ERP-19-007 | Communication and Productivity /  | Activity history | NEEDS_INTEGRATION | P2 |
| ERP-19-008 | Communication and Productivity /  | File attachments | NEEDS_INTEGRATION | P2 |
| ERP-19-009 | Communication and Productivity /  | Notification centre | PARTIAL | P2 |
| ERP-19-010 | Communication and Productivity /  | Calendar | NEEDS_INTEGRATION | P2 |
| ERP-19-011 | Communication and Productivity /  | Meeting scheduling | NEEDS_INTEGRATION | P2 |
| ERP-19-012 | Communication and Productivity /  | Appointment booking | NEEDS_INTEGRATION | P2 |
| ERP-19-013 | Communication and Productivity /  | Personal tasks | NEEDS_INTEGRATION | P2 |
| ERP-19-014 | Communication and Productivity /  | Shared tasks | NEEDS_INTEGRATION | P2 |
| ERP-19-015 | Communication and Productivity /  | Knowledge base | NEEDS_INTEGRATION | P2 |
| ERP-19-016 | Communication and Productivity /  | Internal wiki | NEEDS_INTEGRATION | P2 |
| ERP-19-017 | Communication and Productivity /  | Announcements | NEEDS_INTEGRATION | P2 |
| ERP-19-018 | Communication and Productivity /  | Email integration | PARTIAL | P2 |
| ERP-19-019 | Communication and Productivity /  | Email templates | PARTIAL | P2 |
| ERP-19-020 | Communication and Productivity /  | WhatsApp integration | PARTIAL | P2 |
| ERP-19-021 | Communication and Productivity /  | VoIP integration through supported providers | NEEDS_INTEGRATION | P2 |
| ERP-19-022 | Communication and Productivity /  | Centralized approvals | NEEDS_INTEGRATION | P2 |
| ERP-19-023 | Communication and Productivity /  | Activity reminders | NEEDS_INTEGRATION | P2 |
| ERP-19-024 | Communication and Productivity /  | Real-time notifications | PARTIAL | P2 |
| ERP-20-001 | Business Intelligence and Analytics /  | Executive dashboard | NEEDS_INTEGRATION | P2 |
| ERP-20-002 | Business Intelligence and Analytics /  | Department dashboards | NEEDS_INTEGRATION | P2 |
| ERP-20-003 | Business Intelligence and Analytics /  | Role-based dashboards | NEEDS_INTEGRATION | P2 |
| ERP-20-004 | Business Intelligence and Analytics /  | Custom dashboards | NEEDS_INTEGRATION | P2 |
| ERP-20-005 | Business Intelligence and Analytics /  | KPI widgets | NEEDS_INTEGRATION | P2 |
| ERP-20-006 | Business Intelligence and Analytics /  | Interactive charts | NEEDS_INTEGRATION | P2 |
| ERP-20-007 | Business Intelligence and Analytics /  | Pivot tables | PARTIAL | P2 |
| ERP-20-008 | Business Intelligence and Analytics /  | Dynamic filters | PARTIAL | P2 |
| ERP-20-009 | Business Intelligence and Analytics /  | Drill-down reports | NEEDS_INTEGRATION | P2 |
| ERP-20-010 | Business Intelligence and Analytics /  | Date-range comparisons | NEEDS_INTEGRATION | P2 |
| ERP-20-011 | Business Intelligence and Analytics /  | Financial analytics | PARTIAL | P2 |
| ERP-20-012 | Business Intelligence and Analytics /  | Sales analytics | PARTIAL | P2 |
| ERP-20-013 | Business Intelligence and Analytics /  | CRM analytics | PARTIAL | P2 |
| ERP-20-014 | Business Intelligence and Analytics /  | Procurement analytics | PARTIAL | P2 |
| ERP-20-015 | Business Intelligence and Analytics /  | Inventory analytics | PARTIAL | P2 |
| ERP-20-016 | Business Intelligence and Analytics /  | Manufacturing analytics | PARTIAL | P2 |
| ERP-20-017 | Business Intelligence and Analytics /  | HR analytics | PARTIAL | P2 |
| ERP-20-018 | Business Intelligence and Analytics /  | Logistics analytics | PARTIAL | P2 |
| ERP-20-019 | Business Intelligence and Analytics /  | Project analytics | PARTIAL | P2 |
| ERP-20-020 | Business Intelligence and Analytics /  | Customer analytics | PARTIAL | P2 |
| ERP-20-021 | Business Intelligence and Analytics /  | Supplier analytics | PARTIAL | P2 |
| ERP-20-022 | Business Intelligence and Analytics /  | Revenue analytics | PARTIAL | P2 |
| ERP-20-023 | Business Intelligence and Analytics /  | Profitability analytics | PARTIAL | P2 |
| ERP-20-024 | Business Intelligence and Analytics /  | Cash flow analytics | PARTIAL | P2 |
| ERP-20-025 | Business Intelligence and Analytics /  | Custom report builder | PARTIAL | P2 |
| ERP-20-026 | Business Intelligence and Analytics /  | Spreadsheet integration | NEEDS_INTEGRATION | P2 |
| ERP-20-027 | Business Intelligence and Analytics /  | CSV export | PARTIAL | P2 |
| ERP-20-028 | Business Intelligence and Analytics /  | Excel export | PARTIAL | P2 |
| ERP-20-029 | Business Intelligence and Analytics /  | PDF export | PARTIAL | P2 |
| ERP-20-030 | Business Intelligence and Analytics /  | Scheduled reports | NEEDS_INTEGRATION | P2 |
| ERP-20-031 | Business Intelligence and Analytics /  | Automated KPI digests | NEEDS_INTEGRATION | P2 |
| ERP-21-001 | Centralized Business Process Automation — KriyoFlow /  | Event-driven workflows | PARTIAL | P2 |
| ERP-21-002 | Centralized Business Process Automation — KriyoFlow /  | Scheduled workflows | PARTIAL | P2 |
| ERP-21-003 | Centralized Business Process Automation — KriyoFlow /  | Manual triggers | PARTIAL | P2 |
| ERP-21-004 | Centralized Business Process Automation — KriyoFlow /  | Conditional triggers | NEEDS_INTEGRATION | P2 |
| ERP-21-005 | Centralized Business Process Automation — KriyoFlow /  | Multi-step workflows | PARTIAL | P2 |
| ERP-21-006 | Centralized Business Process Automation — KriyoFlow /  | Conditional branching | NEEDS_INTEGRATION | P2 |
| ERP-21-007 | Centralized Business Process Automation — KriyoFlow /  | Approval workflows | PARTIAL | P2 |
| ERP-21-008 | Centralized Business Process Automation — KriyoFlow /  | Sequential approvals | PARTIAL | P2 |
| ERP-21-009 | Centralized Business Process Automation — KriyoFlow /  | Parallel approvals | PARTIAL | P2 |
| ERP-21-010 | Centralized Business Process Automation — KriyoFlow /  | Escalation rules | PARTIAL | P2 |
| ERP-21-011 | Centralized Business Process Automation — KriyoFlow /  | SLA timers | NEEDS_INTEGRATION | P2 |
| ERP-21-012 | Centralized Business Process Automation — KriyoFlow /  | Notification actions | NEEDS_INTEGRATION | P2 |
| ERP-21-013 | Centralized Business Process Automation — KriyoFlow /  | Email actions | PARTIAL | P2 |
| ERP-21-014 | Centralized Business Process Automation — KriyoFlow /  | Webhook actions | PARTIAL | P2 |
| ERP-21-015 | Centralized Business Process Automation — KriyoFlow /  | Record creation | PARTIAL | P2 |
| ERP-21-016 | Centralized Business Process Automation — KriyoFlow /  | Record updates | PARTIAL | P2 |
| ERP-21-017 | Centralized Business Process Automation — KriyoFlow /  | Cross-module actions | NEEDS_INTEGRATION | P2 |
| ERP-21-018 | Centralized Business Process Automation — KriyoFlow /  | Workflow templates | PARTIAL | P2 |
| ERP-21-019 | Centralized Business Process Automation — KriyoFlow /  | Workflow versioning | PARTIAL | P2 |
| ERP-21-020 | Centralized Business Process Automation — KriyoFlow /  | Workflow execution history | PARTIAL | P2 |
| ERP-21-021 | Centralized Business Process Automation — KriyoFlow /  | Workflow testing | PARTIAL | P2 |
| ERP-21-022 | Centralized Business Process Automation — KriyoFlow /  | Retry mechanisms | PARTIAL | P2 |
| ERP-21-023 | Centralized Business Process Automation — KriyoFlow /  | Idempotency | NEEDS_INTEGRATION | P2 |
| ERP-21-024 | Centralized Business Process Automation — KriyoFlow /  | Error handling | NEEDS_INTEGRATION | P2 |
| ERP-21-025 | Centralized Business Process Automation — KriyoFlow /  | Failed execution queues | PARTIAL | P2 |
| ERP-21-026 | Centralized Business Process Automation — KriyoFlow /  | Human-in-the-loop approvals | PARTIAL | P2 |
| ERP-21-027 | Centralized Business Process Automation — KriyoFlow /  | Visual workflow builder | PARTIAL | P2 |
| ERP-22-001 | AI and Intelligent Automation — KriyoAI /  | ERP AI assistant | PARTIAL | P2 |
| ERP-22-002 | AI and Intelligent Automation — KriyoAI /  | Natural-language business queries | NEEDS_INTEGRATION | P2 |
| ERP-22-003 | AI and Intelligent Automation — KriyoAI /  | AI-powered search | PARTIAL | P2 |
| ERP-22-004 | AI and Intelligent Automation — KriyoAI /  | Document extraction | PARTIAL | P2 |
| ERP-22-005 | AI and Intelligent Automation — KriyoAI /  | Invoice data extraction | PARTIAL | P2 |
| ERP-22-006 | AI and Intelligent Automation — KriyoAI /  | Lead enrichment | PARTIAL | P2 |
| ERP-22-007 | AI and Intelligent Automation — KriyoAI /  | Sales agent | PARTIAL | P2 |
| ERP-22-008 | AI and Intelligent Automation — KriyoAI /  | Customer support assistant | PARTIAL | P2 |
| ERP-22-009 | AI and Intelligent Automation — KriyoAI /  | Contract analysis | PARTIAL | P2 |
| ERP-22-010 | AI and Intelligent Automation — KriyoAI /  | Financial anomaly detection | PARTIAL | P2 |
| ERP-22-011 | AI and Intelligent Automation — KriyoAI /  | Expense anomaly detection | PARTIAL | P2 |
| ERP-22-012 | AI and Intelligent Automation — KriyoAI /  | Fuel anomaly detection | PARTIAL | P2 |
| ERP-22-013 | AI and Intelligent Automation — KriyoAI /  | Inventory demand forecasting | PARTIAL | P2 |
| ERP-22-014 | AI and Intelligent Automation — KriyoAI /  | Supplier risk suggestions | PARTIAL | P2 |
| ERP-22-015 | AI and Intelligent Automation — KriyoAI /  | Predictive maintenance suggestions | PARTIAL | P2 |
| ERP-22-016 | AI and Intelligent Automation — KriyoAI /  | Automated report summaries | PARTIAL | P2 |
| ERP-22-017 | AI and Intelligent Automation — KriyoAI /  | Email drafting | PARTIAL | P2 |
| ERP-22-018 | AI and Intelligent Automation — KriyoAI /  | Workflow recommendations | PARTIAL | P2 |
| ERP-22-019 | AI and Intelligent Automation — KriyoAI /  | AI testing agent | PARTIAL | P2 |
| ERP-22-020 | AI and Intelligent Automation — KriyoAI /  | Tenant-level AI configuration | NEEDS_INTEGRATION | P2 |
| ERP-22-021 | AI and Intelligent Automation — KriyoAI /  | Model selection | PARTIAL | P2 |
| ERP-22-022 | AI and Intelligent Automation — KriyoAI /  | Usage limits | PARTIAL | P2 |
| ERP-22-023 | AI and Intelligent Automation — KriyoAI /  | Cost tracking | PARTIAL | P2 |
| ERP-22-024 | AI and Intelligent Automation — KriyoAI /  | Prompt versioning | NEEDS_INTEGRATION | P2 |
| ERP-22-025 | AI and Intelligent Automation — KriyoAI /  | Output validation | PARTIAL | P2 |
| ERP-22-026 | AI and Intelligent Automation — KriyoAI /  | Sensitive data protection | PARTIAL | P2 |
| ERP-22-027 | AI and Intelligent Automation — KriyoAI /  | Prompt injection defenses | NEEDS_INTEGRATION | P2 |
| ERP-22-028 | AI and Intelligent Automation — KriyoAI /  | AI action audit logs | PARTIAL | P2 |
| ERP-22-029 | AI and Intelligent Automation — KriyoAI /  | Human approval for consequential actions | PARTIAL | P2 |
| ERP-23-001 | Low-Code Application Builder — KriyoStudio /  | Custom application builder | PARTIAL | P2 |
| ERP-23-002 | Low-Code Application Builder — KriyoStudio /  | Custom data models | PARTIAL | P2 |
| ERP-23-003 | Low-Code Application Builder — KriyoStudio /  | Custom fields | PARTIAL | P2 |
| ERP-23-004 | Low-Code Application Builder — KriyoStudio /  | Field validation | PARTIAL | P2 |
| ERP-23-005 | Low-Code Application Builder — KriyoStudio /  | Dynamic forms | NEEDS_INTEGRATION | P2 |
| ERP-23-006 | Low-Code Application Builder — KriyoStudio /  | Drag-and-drop form builder | PARTIAL | P2 |
| ERP-23-007 | Low-Code Application Builder — KriyoStudio /  | Custom list views | PARTIAL | P2 |
| ERP-23-008 | Low-Code Application Builder — KriyoStudio /  | Custom Kanban views | PARTIAL | P2 |
| ERP-23-009 | Low-Code Application Builder — KriyoStudio /  | Custom dashboards | NEEDS_INTEGRATION | P2 |
| ERP-23-010 | Low-Code Application Builder — KriyoStudio /  | Custom menus | NEEDS_INTEGRATION | P2 |
| ERP-23-011 | Low-Code Application Builder — KriyoStudio /  | Custom reports | PARTIAL | P2 |
| ERP-23-012 | Low-Code Application Builder — KriyoStudio /  | Custom approval workflows | PARTIAL | P2 |
| ERP-23-013 | Low-Code Application Builder — KriyoStudio /  | Custom business rules | PARTIAL | P2 |
| ERP-23-014 | Low-Code Application Builder — KriyoStudio /  | Custom relationships | NEEDS_INTEGRATION | P2 |
| ERP-23-015 | Low-Code Application Builder — KriyoStudio /  | Conditional field visibility | PARTIAL | P2 |
| ERP-23-016 | Low-Code Application Builder — KriyoStudio /  | Role-based form access | PARTIAL | P2 |
| ERP-23-017 | Low-Code Application Builder — KriyoStudio /  | Custom numbering sequences | NEEDS_INTEGRATION | P2 |
| ERP-23-018 | Low-Code Application Builder — KriyoStudio /  | Module templates | NEEDS_INTEGRATION | P2 |
| ERP-23-019 | Low-Code Application Builder — KriyoStudio /  | Application versioning | PARTIAL | P2 |
| ERP-23-020 | Low-Code Application Builder — KriyoStudio /  | Configuration import and export | PARTIAL | P2 |
| ERP-24-001 | IoT and Hardware Integration /  | Device registration | PARTIAL | P2 |
| ERP-24-002 | IoT and Hardware Integration /  | Device authentication | PARTIAL | P2 |
| ERP-24-003 | IoT and Hardware Integration /  | Device groups | PARTIAL | P2 |
| ERP-24-004 | IoT and Hardware Integration /  | Device configuration | PARTIAL | P2 |
| ERP-24-005 | IoT and Hardware Integration /  | Device health monitoring | PARTIAL | P2 |
| ERP-24-006 | IoT and Hardware Integration /  | Telemetry ingestion | NEEDS_INTEGRATION | P2 |
| ERP-24-007 | IoT and Hardware Integration /  | MQTT integration | NEEDS_INTEGRATION | P2 |
| ERP-24-008 | IoT and Hardware Integration /  | HTTP ingestion | NEEDS_INTEGRATION | P2 |
| ERP-24-009 | IoT and Hardware Integration /  | WebSocket updates | PARTIAL | P2 |
| ERP-24-010 | IoT and Hardware Integration /  | GPS devices | PARTIAL | P2 |
| ERP-24-011 | IoT and Hardware Integration /  | Temperature sensors | PARTIAL | P2 |
| ERP-24-012 | IoT and Hardware Integration /  | Fuel sensors | PARTIAL | P2 |
| ERP-24-013 | IoT and Hardware Integration /  | Manufacturing equipment | NEEDS_INTEGRATION | P2 |
| ERP-24-014 | IoT and Hardware Integration /  | Barcode scanners | NEEDS_INTEGRATION | P2 |
| ERP-24-015 | IoT and Hardware Integration /  | QR scanners | NEEDS_INTEGRATION | P2 |
| ERP-24-016 | IoT and Hardware Integration /  | RFID readers | NEEDS_INTEGRATION | P2 |
| ERP-24-017 | IoT and Hardware Integration /  | Biometric devices | PARTIAL | P2 |
| ERP-24-018 | IoT and Hardware Integration /  | Weighing scales | NEEDS_INTEGRATION | P2 |
| ERP-24-019 | IoT and Hardware Integration /  | Receipt printers | PARTIAL | P2 |
| ERP-24-020 | IoT and Hardware Integration /  | Label printers | PARTIAL | P2 |
| ERP-24-021 | IoT and Hardware Integration /  | Payment terminals | PARTIAL | P2 |
| ERP-24-022 | IoT and Hardware Integration /  | Industrial sensor gateways | PARTIAL | P2 |
| ERP-24-023 | IoT and Hardware Integration /  | Threshold-based alerts | PARTIAL | P2 |
| ERP-24-024 | IoT and Hardware Integration /  | Device event history | PARTIAL | P2 |
| ERP-24-025 | IoT and Hardware Integration /  | IoT analytics | PARTIAL | P2 |
| ERP-25-001 | Additional Industry-Specific ERP Modules / Healthcare ERP | Hospital administration | PARTIAL | P2 |
| ERP-25-002 | Additional Industry-Specific ERP Modules / Healthcare ERP | Patient registration | PARTIAL | P2 |
| ERP-25-003 | Additional Industry-Specific ERP Modules / Healthcare ERP | Appointment scheduling | PARTIAL | P2 |
| ERP-25-004 | Additional Industry-Specific ERP Modules / Healthcare ERP | Doctor management | PARTIAL | P2 |
| ERP-25-005 | Additional Industry-Specific ERP Modules / Healthcare ERP | Department management | PARTIAL | P2 |
| ERP-25-006 | Additional Industry-Specific ERP Modules / Healthcare ERP | OPD and IPD administration | PARTIAL | P2 |
| ERP-25-007 | Additional Industry-Specific ERP Modules / Healthcare ERP | Bed management | PARTIAL | P2 |
| ERP-25-008 | Additional Industry-Specific ERP Modules / Healthcare ERP | Pharmacy inventory | PARTIAL | P2 |
| ERP-25-009 | Additional Industry-Specific ERP Modules / Healthcare ERP | Medical equipment management | PARTIAL | P2 |
| ERP-25-010 | Additional Industry-Specific ERP Modules / Healthcare ERP | Laboratory workflows | PARTIAL | P2 |
| ERP-25-011 | Additional Industry-Specific ERP Modules / Healthcare ERP | Medical billing | PARTIAL | P2 |
| ERP-25-012 | Additional Industry-Specific ERP Modules / Healthcare ERP | Insurance administration | PARTIAL | P2 |
| ERP-25-013 | Additional Industry-Specific ERP Modules / Healthcare ERP | Hospital procurement | PARTIAL | P2 |
| ERP-25-014 | Additional Industry-Specific ERP Modules / Healthcare ERP | Hospital staff management | PARTIAL | P2 |
| ERP-25-015 | Additional Industry-Specific ERP Modules / Healthcare ERP | Healthcare analytics | PARTIAL | P2 |
| ERP-25-016 | Additional Industry-Specific ERP Modules / Real Estate ERP | Property management | NEEDS_INTEGRATION | P2 |
| ERP-25-017 | Additional Industry-Specific ERP Modules / Real Estate ERP | Property listings | NEEDS_INTEGRATION | P2 |
| ERP-25-018 | Additional Industry-Specific ERP Modules / Real Estate ERP | Property units | NEEDS_INTEGRATION | P2 |
| ERP-25-019 | Additional Industry-Specific ERP Modules / Real Estate ERP | Buyer management | NEEDS_INTEGRATION | P2 |
| ERP-25-020 | Additional Industry-Specific ERP Modules / Real Estate ERP | Tenant management | NEEDS_INTEGRATION | P2 |
| ERP-25-021 | Additional Industry-Specific ERP Modules / Real Estate ERP | Rental agreements | NEEDS_INTEGRATION | P2 |
| ERP-25-022 | Additional Industry-Specific ERP Modules / Real Estate ERP | Lease management | NEEDS_INTEGRATION | P2 |
| ERP-25-023 | Additional Industry-Specific ERP Modules / Real Estate ERP | Property bookings | NEEDS_INTEGRATION | P2 |
| ERP-25-024 | Additional Industry-Specific ERP Modules / Real Estate ERP | Rent collection | PARTIAL | P2 |
| ERP-25-025 | Additional Industry-Specific ERP Modules / Real Estate ERP | Property maintenance | PARTIAL | P2 |
| ERP-25-026 | Additional Industry-Specific ERP Modules / Real Estate ERP | Property expenses | NEEDS_INTEGRATION | P2 |
| ERP-25-027 | Additional Industry-Specific ERP Modules / Real Estate ERP | Property accounting | PARTIAL | P2 |
| ERP-25-028 | Additional Industry-Specific ERP Modules / Real Estate ERP | Broker management | NEEDS_INTEGRATION | P2 |
| ERP-25-029 | Additional Industry-Specific ERP Modules / Real Estate ERP | Real estate CRM | NEEDS_INTEGRATION | P2 |
| ERP-25-030 | Additional Industry-Specific ERP Modules / Real Estate ERP | Property profitability | NEEDS_INTEGRATION | P2 |
| ERP-25-031 | Additional Industry-Specific ERP Modules / Education ERP | Student administration | PARTIAL | P2 |
| ERP-25-032 | Additional Industry-Specific ERP Modules / Education ERP | Admission management | PARTIAL | P2 |
| ERP-25-033 | Additional Industry-Specific ERP Modules / Education ERP | Course management | NEEDS_INTEGRATION | P2 |
| ERP-25-034 | Additional Industry-Specific ERP Modules / Education ERP | Faculty management | NEEDS_INTEGRATION | P2 |
| ERP-25-035 | Additional Industry-Specific ERP Modules / Education ERP | Attendance | NEEDS_INTEGRATION | P2 |
| ERP-25-036 | Additional Industry-Specific ERP Modules / Education ERP | Fee management | NEEDS_INTEGRATION | P2 |
| ERP-25-037 | Additional Industry-Specific ERP Modules / Education ERP | Timetables | NEEDS_INTEGRATION | P2 |
| ERP-25-038 | Additional Industry-Specific ERP Modules / Education ERP | Examination administration | PARTIAL | P2 |
| ERP-25-039 | Additional Industry-Specific ERP Modules / Education ERP | Learning management | NEEDS_INTEGRATION | P2 |
| ERP-25-040 | Additional Industry-Specific ERP Modules / Education ERP | Student portals | NEEDS_INTEGRATION | P2 |
| ERP-25-041 | Additional Industry-Specific ERP Modules / Education ERP | Educational analytics | NEEDS_INTEGRATION | P2 |
| ERP-25-042 | Additional Industry-Specific ERP Modules / Sustainability and Equity Management | ESG metrics | NEEDS_INTEGRATION | P2 |
| ERP-25-043 | Additional Industry-Specific ERP Modules / Sustainability and Equity Management | Energy consumption reporting | NEEDS_INTEGRATION | P2 |
| ERP-25-044 | Additional Industry-Specific ERP Modules / Sustainability and Equity Management | Environmental data tracking | PARTIAL | P2 |
| ERP-25-045 | Additional Industry-Specific ERP Modules / Sustainability and Equity Management | Sustainability dashboards | NEEDS_INTEGRATION | P2 |
| ERP-25-046 | Additional Industry-Specific ERP Modules / Sustainability and Equity Management | Shareholder management | NEEDS_INTEGRATION | P2 |
| ERP-25-047 | Additional Industry-Specific ERP Modules / Sustainability and Equity Management | Shareholding records | PARTIAL | P2 |
| ERP-25-048 | Additional Industry-Specific ERP Modules / Sustainability and Equity Management | Capitalization tables | NEEDS_INTEGRATION | P2 |
| ERP-25-049 | Additional Industry-Specific ERP Modules / Sustainability and Equity Management | Equity transaction history | PARTIAL | P2 |
| ERP-26-001 | Enterprise UI/UX Requirements /  | Centralized application launcher | NEEDS_INTEGRATION | P2 |
| ERP-26-002 | Enterprise UI/UX Requirements /  | Module marketplace | PARTIAL | P2 |
| ERP-26-003 | Enterprise UI/UX Requirements /  | Collapsible sidebar | NEEDS_INTEGRATION | P2 |
| ERP-26-004 | Enterprise UI/UX Requirements /  | Module-specific navigation | PARTIAL | P2 |
| ERP-26-005 | Enterprise UI/UX Requirements /  | Global search | PARTIAL | P2 |
| ERP-26-006 | Enterprise UI/UX Requirements /  | Command palette | PARTIAL | P2 |
| ERP-26-007 | Enterprise UI/UX Requirements /  | Breadcrumb navigation | NEEDS_INTEGRATION | P2 |
| ERP-26-008 | Enterprise UI/UX Requirements /  | Role-based home dashboard | PARTIAL | P2 |
| ERP-26-009 | Enterprise UI/UX Requirements /  | Global notification centre | PARTIAL | P2 |
| ERP-26-010 | Enterprise UI/UX Requirements /  | Organization switcher | NEEDS_INTEGRATION | P2 |
| ERP-26-011 | Enterprise UI/UX Requirements /  | Company switcher | PARTIAL | P2 |
| ERP-26-012 | Enterprise UI/UX Requirements /  | Branch switcher | PARTIAL | P2 |
| ERP-26-013 | Enterprise UI/UX Requirements /  | User profile menu | PARTIAL | P2 |
| ERP-26-014 | Enterprise UI/UX Requirements /  | Responsive layouts | NEEDS_INTEGRATION | P2 |
| ERP-26-015 | Enterprise UI/UX Requirements /  | Dark and light themes | PARTIAL | P2 |
| ERP-26-016 | Enterprise UI/UX Requirements /  | Consistent data tables | PARTIAL | P2 |
| ERP-26-017 | Enterprise UI/UX Requirements /  | Advanced filters | PARTIAL | P2 |
| ERP-26-018 | Enterprise UI/UX Requirements /  | Saved filters | PARTIAL | P2 |
| ERP-26-019 | Enterprise UI/UX Requirements /  | Group-by functionality | NEEDS_INTEGRATION | P2 |
| ERP-26-020 | Enterprise UI/UX Requirements /  | Column customization | NEEDS_INTEGRATION | P2 |
| ERP-26-021 | Enterprise UI/UX Requirements /  | Bulk actions | PARTIAL | P2 |
| ERP-26-022 | Enterprise UI/UX Requirements /  | Kanban views | PARTIAL | P2 |
| ERP-26-023 | Enterprise UI/UX Requirements /  | Calendar views | PARTIAL | P2 |
| ERP-26-024 | Enterprise UI/UX Requirements /  | Gantt views | PARTIAL | P2 |
| ERP-26-025 | Enterprise UI/UX Requirements /  | Pivot views | PARTIAL | P2 |
| ERP-26-026 | Enterprise UI/UX Requirements /  | Graph views | PARTIAL | P2 |
| ERP-26-027 | Enterprise UI/UX Requirements /  | Activity views | PARTIAL | P2 |
| ERP-26-028 | Enterprise UI/UX Requirements /  | Form views | PARTIAL | P2 |
| ERP-26-029 | Enterprise UI/UX Requirements /  | Record detail pages | PARTIAL | P2 |
| ERP-26-030 | Enterprise UI/UX Requirements /  | Related-record smart buttons | PARTIAL | P2 |
| ERP-26-031 | Enterprise UI/UX Requirements /  | Record activity timeline | PARTIAL | P2 |
| ERP-26-032 | Enterprise UI/UX Requirements /  | Loading skeletons | NEEDS_INTEGRATION | P2 |
| ERP-26-033 | Enterprise UI/UX Requirements /  | Empty states | PARTIAL | P2 |
| ERP-26-034 | Enterprise UI/UX Requirements /  | Error states | PARTIAL | P2 |
| ERP-26-035 | Enterprise UI/UX Requirements /  | Confirmation dialogs | PARTIAL | P2 |
| ERP-26-036 | Enterprise UI/UX Requirements /  | Accessible keyboard navigation | PARTIAL | P2 |
| ERP-27-001 | Database Architecture /  | Tenant-aware database models | NEEDS_INTEGRATION | P0 |
| ERP-27-002 | Database Architecture /  | Shared master data | PARTIAL | P0 |
| ERP-27-003 | Database Architecture /  | Foreign key relationships | NEEDS_INTEGRATION | P0 |
| ERP-27-004 | Database Architecture /  | Unique constraints | PARTIAL | P0 |
| ERP-27-005 | Database Architecture /  | Check constraints | PARTIAL | P0 |
| ERP-27-006 | Database Architecture /  | Appropriate indexes | NEEDS_INTEGRATION | P0 |
| ERP-27-007 | Database Architecture /  | Composite indexes | NEEDS_INTEGRATION | P0 |
| ERP-27-008 | Database Architecture /  | Transaction management | NEEDS_INTEGRATION | P0 |
| ERP-27-009 | Database Architecture /  | Optimistic or pessimistic locking where required | NEEDS_INTEGRATION | P0 |
| ERP-27-010 | Database Architecture /  | Financial data integrity | PARTIAL | P0 |
| ERP-27-011 | Database Architecture /  | Inventory data integrity | PARTIAL | P0 |
| ERP-27-012 | Database Architecture /  | Record lifecycle management | NEEDS_INTEGRATION | P0 |
| ERP-27-013 | Database Architecture /  | Soft deletion where appropriate | NEEDS_INTEGRATION | P0 |
| ERP-27-014 | Database Architecture /  | Audit history | PARTIAL | P0 |
| ERP-27-015 | Database Architecture /  | Database migration strategies | NEEDS_INTEGRATION | P0 |
| ERP-27-016 | Database Architecture /  | Data retention | PARTIAL | P0 |
| ERP-27-017 | Database Architecture /  | Database backups | NEEDS_INTEGRATION | P0 |
| ERP-27-018 | Database Architecture /  | Query optimization | NEEDS_INTEGRATION | P0 |
| ERP-27-019 | Database Architecture /  | Connection pooling | NEEDS_INTEGRATION | P0 |
| ERP-27-020 | Database Architecture /  | Organizations | NEEDS_INTEGRATION | P0 |
| ERP-27-021 | Database Architecture /  | Companies | NEEDS_INTEGRATION | P0 |
| ERP-27-022 | Database Architecture /  | Branches | PARTIAL | P0 |
| ERP-27-023 | Database Architecture /  | Users | NEEDS_INTEGRATION | P0 |
| ERP-27-024 | Database Architecture /  | Contacts | NEEDS_INTEGRATION | P0 |
| ERP-27-025 | Database Architecture /  | Customers | NEEDS_INTEGRATION | P0 |
| ERP-27-026 | Database Architecture /  | Suppliers | NEEDS_INTEGRATION | P0 |
| ERP-27-027 | Database Architecture /  | Employees | NEEDS_INTEGRATION | P0 |
| ERP-27-028 | Database Architecture /  | Products | NEEDS_INTEGRATION | P0 |
| ERP-27-029 | Database Architecture /  | Currencies | NEEDS_INTEGRATION | P0 |
| ERP-27-030 | Database Architecture /  | Taxes | NEEDS_INTEGRATION | P0 |
| ERP-27-031 | Database Architecture /  | Addresses | NEEDS_INTEGRATION | P0 |
| ERP-27-032 | Database Architecture /  | Documents | NEEDS_INTEGRATION | P0 |
| ERP-27-033 | Database Architecture /  | Activities | NEEDS_INTEGRATION | P0 |
| ERP-27-034 | Database Architecture /  | Approvals | NEEDS_INTEGRATION | P0 |
| ERP-27-035 | Database Architecture /  | Notifications | NEEDS_INTEGRATION | P0 |
| ERP-28-001 | API and Integration Architecture /  | API versioning | PARTIAL | P1 |
| ERP-28-002 | API and Integration Architecture /  | OpenAPI and Swagger documentation | PARTIAL | P1 |
| ERP-28-003 | API and Integration Architecture /  | Standard response formats | PARTIAL | P1 |
| ERP-28-004 | API and Integration Architecture /  | Standard error formats | PARTIAL | P1 |
| ERP-28-005 | API and Integration Architecture /  | Pagination | PARTIAL | P1 |
| ERP-28-006 | API and Integration Architecture /  | Filtering | NEEDS_INTEGRATION | P1 |
| ERP-28-007 | API and Integration Architecture /  | Searching | NEEDS_INTEGRATION | P1 |
| ERP-28-008 | API and Integration Architecture /  | Sorting | NEEDS_INTEGRATION | P1 |
| ERP-28-009 | API and Integration Architecture /  | Bulk operations | PARTIAL | P1 |
| ERP-28-010 | API and Integration Architecture /  | Idempotency keys | PARTIAL | P1 |
| ERP-28-011 | API and Integration Architecture /  | API rate limiting | PARTIAL | P1 |
| ERP-28-012 | API and Integration Architecture /  | Scoped API credentials | PARTIAL | P1 |
| ERP-28-013 | API and Integration Architecture /  | Webhook management | PARTIAL | P1 |
| ERP-28-014 | API and Integration Architecture /  | Webhook signature verification | PARTIAL | P1 |
| ERP-28-015 | API and Integration Architecture /  | Integration health monitoring | PARTIAL | P1 |
| ERP-28-016 | API and Integration Architecture /  | Retry mechanisms | PARTIAL | P1 |
| ERP-28-017 | API and Integration Architecture /  | Integration logs | NEEDS_INTEGRATION | P1 |
| ERP-28-018 | API and Integration Architecture /  | External service adapters | PARTIAL | P1 |
| ERP-28-019 | API and Integration Architecture /  | Payment gateways | PARTIAL | P1 |
| ERP-28-020 | API and Integration Architecture /  | Authorized banking APIs | PARTIAL | P1 |
| ERP-28-021 | API and Integration Architecture /  | Email providers | NEEDS_INTEGRATION | P1 |
| ERP-28-022 | API and Integration Architecture /  | WhatsApp Business API | PARTIAL | P1 |
| ERP-28-023 | API and Integration Architecture /  | SMS providers | NEEDS_INTEGRATION | P1 |
| ERP-28-024 | API and Integration Architecture /  | GPS tracking platforms | NEEDS_INTEGRATION | P1 |
| ERP-28-025 | API and Integration Architecture /  | Mapping providers | PARTIAL | P1 |
| ERP-28-026 | API and Integration Architecture /  | Shipping carriers | NEEDS_INTEGRATION | P1 |
| ERP-28-027 | API and Integration Architecture /  | E-signature providers | PARTIAL | P1 |
| ERP-28-028 | API and Integration Architecture /  | Accounting platforms | PARTIAL | P1 |
| ERP-28-029 | API and Integration Architecture /  | Government tax APIs | PARTIAL | P1 |
| ERP-28-030 | API and Integration Architecture /  | OCR providers | NEEDS_INTEGRATION | P1 |
| ERP-28-031 | API and Integration Architecture /  | AI providers | NEEDS_INTEGRATION | P1 |
| ERP-28-032 | API and Integration Architecture /  | Biometric systems | NEEDS_INTEGRATION | P1 |
| ERP-28-033 | API and Integration Architecture /  | IoT devices | NEEDS_INTEGRATION | P1 |
| ERP-29-001 | Security and Compliance /  | Tenant isolation | NEEDS_INTEGRATION | P0 |
| ERP-29-002 | Security and Compliance /  | RBAC | NEEDS_INTEGRATION | P0 |
| ERP-29-003 | Security and Compliance /  | Object-level permissions | NEEDS_INTEGRATION | P0 |
| ERP-29-004 | Security and Compliance /  | Field-level permissions where required | PARTIAL | P0 |
| ERP-29-005 | Security and Compliance /  | Secure authentication | PARTIAL | P0 |
| ERP-29-006 | Security and Compliance /  | Multi-factor authentication | PARTIAL | P0 |
| ERP-29-007 | Security and Compliance /  | Session management | PARTIAL | P0 |
| ERP-29-008 | Security and Compliance /  | Password policies | PARTIAL | P0 |
| ERP-29-009 | Security and Compliance /  | Account lockout | NEEDS_INTEGRATION | P0 |
| ERP-29-010 | Security and Compliance /  | Secure token handling | PARTIAL | P0 |
| ERP-29-011 | Security and Compliance /  | CSRF protection | NEEDS_INTEGRATION | P0 |
| ERP-29-012 | Security and Compliance /  | XSS prevention | NEEDS_INTEGRATION | P0 |
| ERP-29-013 | Security and Compliance /  | SQL injection prevention | NEEDS_INTEGRATION | P0 |
| ERP-29-014 | Security and Compliance /  | SSRF prevention | NEEDS_INTEGRATION | P0 |
| ERP-29-015 | Security and Compliance /  | Secure file uploads | NEEDS_INTEGRATION | P0 |
| ERP-29-016 | Security and Compliance /  | Malware scanning where available | PARTIAL | P0 |
| ERP-29-017 | Security and Compliance /  | API rate limiting | PARTIAL | P0 |
| ERP-29-018 | Security and Compliance /  | Encryption in transit | PARTIAL | P0 |
| ERP-29-019 | Security and Compliance /  | Encryption at rest where supported | PARTIAL | P0 |
| ERP-29-020 | Security and Compliance /  | Secret management | NEEDS_INTEGRATION | P0 |
| ERP-29-021 | Security and Compliance /  | Security audit logs | PARTIAL | P0 |
| ERP-29-022 | Security and Compliance /  | Data access logs | PARTIAL | P0 |
| ERP-29-023 | Security and Compliance /  | Backup and recovery | PARTIAL | P0 |
| ERP-29-024 | Security and Compliance /  | Privacy controls | NEEDS_INTEGRATION | P0 |
| ERP-29-025 | Security and Compliance /  | Data export and deletion workflows | PARTIAL | P0 |
| ERP-29-026 | Security and Compliance /  | Separation of financial duties | NEEDS_INTEGRATION | P0 |
| ERP-29-027 | Security and Compliance /  | Maker-checker controls | NEEDS_INTEGRATION | P0 |
| ERP-29-028 | Security and Compliance /  | Dependency vulnerability scanning | NEEDS_INTEGRATION | P0 |

Status vocabulary: IMPLEMENTED, PARTIAL, MISSING, BROKEN, DUPLICATE, NEEDS_REFACTOR, NEEDS_INTEGRATION, NOT_APPLICABLE, BLOCKED. Confirmed defects/duplicates are recorded in CODEBASE_AUDIT and SECURITY_AUDIT; feature-level reassignment requires manual evidence.
