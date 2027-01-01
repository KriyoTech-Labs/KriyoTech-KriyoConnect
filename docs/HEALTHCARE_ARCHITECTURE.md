# KriyoHealth architecture

[Discharge planning and care coordination](DISCHARGE_CARE_COORDINATION.md) adds encounter-linked plans, assigned readiness/pending-result/follow-up work, encrypted medication comparisons and care instructions, clinician approval against current medication-source snapshots, and owned patient check-ins. Existing clinical discharge, signed chart summaries, booking conflict/availability rules, patient authentication and PDF export remain canonical. Release follows actual clinical discharge; financial clearance stays independent. Check-in responses always create staff review work, with patient-requested callbacks recorded as assigned escalations.

[Cashless insurance and preauthorization](CASHLESS_INSURANCE_PREAUTHORIZATION.md) links existing patients, encounters, policies and posted hospital invoices. Explicit insurance consent and finance/BILLING department grants protect case evidence. Cumulative requests, private attachments, payer queries, independent response recording, final allocation and assigned appeals preserve versioned history. The existing claim validator, tariff/submission snapshots and settlement journal services remain canonical. Posted insurer settlements count against the linked invoice once; patient receipt and checkout services reserve the insurer share. Administrative billing clearance does not discharge the patient or transmit anything to an insurer.

[Patient Flow and Queue Management](PATIENT_FLOW_QUEUE_MANAGEMENT.md) wraps existing appointment arrival/completion and OPD encounter admission with versioned routine outpatient queues, daily visit tokens and append-only transfer/consultation events. Staff use `/healthcare/flow`; owned progress appears in the patient front desk. A separate expiring read-only kiosk credential releases only tokens and room labels. Reports reuse the existing CSV/PDF exporter and measure recorded times. Routine FIFO queues do not change emergency triage or perform clinical discharge.

The [Patient Digital Front Desk](PATIENT_DIGITAL_FRONT_DESK.md) adds a separate public patient identity boundary at `/portal/healthcare` and a staff workbench at `/healthcare/frontdesk`. Patient-only sessions grant no ERP membership. Scheduling, consent, released records and independently approved hospital finance journals remain canonical in the existing services. Online checkout reuses the existing Razorpay transport and creates captured-payment evidence plus a pending hospital receipt; independent finance approval posts the receipt through the ERP ledger.

KriyoHealth is an opt-in workspace in the existing Next.js dashboard and a Django REST app in the existing PostgreSQL database. It serves finance and operations teams using financial evidence imported from hospital systems. The tenant is the organization boundary. Existing branch memberships scope each query and mutation. The first release uses one configured reporting currency per tenant.

| Repository capability | Healthcare use |
| --- | --- |
| Accounts, tenant memberships and branch selectors | Resolve identity, workspace status and branch access on every request |
| Admin Console Feature and tenant overrides | Pilot enablement and frontend visibility |
| Invoices, vendors, procurement PO and GRN | Supplier documents and master data stay in their existing tables |
| Universal reconciliation and supplier-invoice strategy | Three-way matching, duplicate detection, tolerance checks and run history |
| Inventory item, location, balance and warehouse lot | Expiry risk, stock valuation and first-expiry-first-out planning |
| Audit, approvals, payments, ledger, contracts | Reuse audit events now and retain ERP approval and posting boundaries |
| CRM, HR, fleet and notifications | Existing CRM stays outside the patient data boundary. Later releases extend HR and notifications. Fleet stays independent. |
| Next.js dashboard shell, API client and UI components | Navigation, session lifecycle, workspace selection and shared interaction patterns |
| Django migrations, pytest, Vitest, Docker, Nginx, AWS CI/CD | Existing delivery and test paths |

Revenue assurance stores branch-scoped financial evidence with a stable source identifier, service date, department, service category, invoice reference and decimal amounts. Rules are tenant-scoped and effective dated. Exceptions retain a snapshot of amounts and evidence. A locked workflow records review, disposition, correction approval and recovery, with a second actor required for approval. Corrections and collections remain under existing finance controls.

Phase 1 accepts bounded CSV and XLSX imports with atomic validation and replay protection. Imports are financial metadata only. Inventory uses the existing warehouse stock ledger and excludes expired or quarantined stock from FEFO suggestions. Supplier matching uses existing ERP invoices and checks both Healthcare and the ERP verification entitlement.

The executive dashboard and financial reports use live tenant, branch, and department-scoped queries. Revenue evidence dates drive revenue filters. Inventory is a current snapshot. Final insurer shortfalls use imported evidence and are reported separately from service billing leakage.

Department policies attach to existing memberships and restrict healthcare records by branch and department pair. An organization-wide owner manages these policies. Operations with shared warehouse or unclassified invoice data require broader access. The existing Celery worker generates personal scheduled reports, saving the latest snapshot with its authorization scope so exports can be rechecked against current access.

Read-only integrations now use encrypted credentials, configured mappings, source identifiers, staged jobs, replay protection, scoped synchronization logs and bounded retries. HTTP retrieval reuses ERP destination protection; optional SFTP requires pinned host keys and approved paths. Import application uses the existing revenue evidence service. Conflict resolution retains the original submitted evidence and requires an independent reviewer before retaining existing source rows.

Optional administration adds encrypted contact and laboratory-result fields, append-only consent decisions, explicit clinical role grants, verified HR-linked practitioners, appointments, beds/encounters, prescriptions and duties. Financial memberships do not imply clinical access. Patient self-service requires an explicitly verified account link; the portal exposes only owned records, current consent and verified results. Posted billing evidence links patient administration to existing revenue evidence without charging the patient. Dispensing and quarantined returns use the warehouse workflow; payroll, leave and attendance remain in HR.

Advanced operations reuse ERP invoice balances, payout instruction approval, stock movements and journal reporting. Asset activity and work-order invoice/part links add operational evidence without posting duplicate stock or finance entries. Automation creates scoped review tasks and generic in-app notifications with current-access checks. Operational intelligence uses transparent historical aggregates and manufacturer due dates; it does not provide clinical inference or a trained predictive model.

New module flags default off independently of the base Healthcare entitlement. Tenant settings retain a configurable administrative-contact retention hold. Readiness indicators remain pending until deployment-specific privacy/security assessment, recovery exercises, source interoperability, clinical review and workflow acceptance are recorded. See the [rollout runbook](HEALTHCARE_ROLLOUT_RUNBOOK.md).
