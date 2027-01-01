# Hospital Management System delivery plan

Extend the existing Healthcare workspace and ERP services rather than creating a second patient, finance, inventory or employee system. The requested scope is comprehensive hospital management. Delivery is incremental; a checked-in workflow is not equivalent to an accepted hospital system. The user's implementation-first instruction continues to defer full browser/end-to-end acceptance.

| Area | Existing foundation | Hospital extension / remaining delivery |
| --- | --- | --- |
| Registration and front desk | Patient references, encrypted contacts, consent, appointments, queues and verified-account portal | Longitudinal hospital chart, referral coordination; later duplicate-patient review/merge and external identity integration |
| OPD/IPD and emergency | Encounters, beds, transfers and discharge | Human-entered triage, nursing observations, clinical notes, signed discharge summaries and append-only addenda |
| Diagnostics | Laboratory catalogue, samples, result entry and independent verification | Radiology ordering, scheduling, report entry and independent verification; later actual LIS/PACS interoperability |
| Operating theatres | Practitioner credentials and availability | Theatre registry, conflict-checked surgery bookings, human-recorded checklist evidence and completion/cancellation |
| Nursing and patient services | Clinical grants and patient consent | Assigned care tasks, diet, transport, housekeeping and maintenance service requests with traceable status changes |
| Beds and housekeeping | Occupancy constraints | Dirty/cleaning/ready turnover, admission/transfer blockers until independently recorded release |
| Pharmacy | ERP FEFO dispensing and quarantined returns | Existing services remain canonical; clinical medication-administration records and formulary review remain separate delivery |
| Billing and insurance | Revenue evidence, claims, tariffs, ERP payables/ledger and posted patient billing links | Later patient invoice generation, deposits, package billing, cash-desk refunds and payment-provider reconciliation under existing ERP controls |
| Workforce and supplies | HR-linked credentials/duties, ERP procurement, inventory and assets | Reuse existing payroll/leave/attendance, purchasing and stock controls |
| Governance | Explicit clinical roles, audit, private claim files, contact retention and readiness | Signed-record amendment controls, scoped hospital workspace; later clinical document uploads and jurisdiction-specific record policies |
| Specialist services | ERP warehouse and patient/encounter foundations | Blood-bank compatibility and issue controls, CSSD sterilization, maternity/neonatal care, dialysis, oncology, mortuary and ambulance dispatch require dedicated domain workflows and specialist acceptance |

## Build sequence

1. Add encrypted, encounter-linked chart entries with author identity, signing and immutable addenda; human-entered emergency triage and observations. Do not infer diagnoses, calculate treatment or invent observations.
2. Add radiology workflow, operating theatre booking, assigned care/service tasks, referrals and bed turnover; connect admission and transfer checks to cleanliness state.
3. Add a Hospital Management workspace that uses the current schema-driven forms, scoped references, audited detail reads and versioned actions. Expose human-readable statuses and pending-validation notices.
4. Generate migrations and run system/compilation consistency checks. Update the implementation ledger with exact delivered scope and unresolved modules.
5. Implement remaining specialist and billing workflows in later increments, retaining the existing ERP posting and independent approval boundaries. Integrate real external systems only against approved specifications and credentials.
6. After implementation, run consolidated PostgreSQL/API/browser/access/concurrency/security acceptance, followed by clinical/operational review and an authorized pilot.

All clinical values are entered by authorized staff. No automated triage, clinical interpretation, medication recommendations or production clinical certification is provided. New workflows use the default-off operations module and explicit branch/department clinical grants. Financial roles alone do not authorize chart access.

## Implemented hospital increment — pending acceptance

`/healthcare/hospital` provides the hospital workspace, current-scope activity counts and a bounded patient timeline, alongside links to existing registration, consent, appointments, admissions, beds, laboratory, prescriptions and billing evidence. New resources use the existing administration API:

| Resource | Implemented workflow |
| --- | --- |
| `chart-entries` | Encrypted notes, observations, staff-assigned triage priority and discharge summaries; author-only draft edits/sign/void; new signed-entry addenda without changing original content |
| `radiology-rooms` | Scoped modality/room register and guarded open/close actions |
| `radiology-orders` | Practitioner order, room/patient schedule conflict checks, staff-recorded acquisition, encrypted report entry and independent licensed verification |
| `theatres` | Scoped theatre register and guarded open/close actions |
| `surgeries` | Practitioner-authored booking, patient/surgeon/theatre overlap checks, checklist attestation, start/complete/cancel and reschedule with checklist reset |
| `care-tasks` | Nursing, diet, patient transport, housekeeping and maintenance instructions; authorized assigned staff start/completion; encrypted completion notes and cancellation evidence |
| `referrals` | Practitioner-authored encrypted coordination record, accept/complete/cancel and outcome evidence; no message is sent to external providers |
| `bed-turnovers` | Dirty → cleaning → clean → ready, with release by a different authorized clinical/administrative user; occupied beds cannot be cleaned or released |

Admissions/transfers reject beds with unfinished turnover. Discharge creates turnover automatically and rejects unresolved hospital care, radiology, referral or surgery workflows. Cross-department transfer requires resolution of these new workflows before moving the patient's scope. These are operational coordination checks, not clinical discharge clearance.

Clinical, radiology and surgery consent decisions are separate purposes. Current consent filters hospital lists, counts, timelines and detail/export access. Patient services staff see only their own assigned care tasks unless they also hold clinical/administrative grants. Clinical chart drafts are visible only to their author; signed entries remain visible to authorized clinical readers. Financial membership never replaces clinical grants.

Signed chart and verified radiology PDFs recheck access and audit delivery. Signatures represent recorded staff attestation, not certificate-based digital signatures. The verified-account patient portal releases signed discharge summaries and verified radiology text under current consent; private internal notes are not released through this portal.

Five hospital operational reports reuse existing CSV/PDF exports and personal schedules: radiology, theatres, assigned care, bed turnover and chart signing. Reports contain scoped department/status counts, not clinical note contents. They group by record creation date, not procedure completion date or occupied theatre minutes.

Migrations `0015` and `0016` introduce the hospital records, clinical roles/consent purposes and triage priority. Migrations have been generated, not applied to production. System and compilation consistency checks do not establish workflow acceptance. See [hospital acceptance scenarios](HOSPITAL_MANAGEMENT_ACCEPTANCE.md).

## Remaining-plan implementation pass

The second implementation pass adds the following working API/UI resources. They record authorized staff decisions and evidence; they do not prescribe or interpret care.

| Area | Implemented behavior |
| --- | --- |
| Patient accounting | Department accounting profiles selecting existing ERP asset/revenue/liability accounts; service/package invoice lines, explicit discounts/taxes, independent invoice posting, cash/bank evidence, deposits, deposit allocation, bounded refunds, full credits on uncollected invoices, cashier shifts and independent cash reconciliation. Every approved transaction uses a balanced ERP journal and checks fiscal-period state. Currency is retained; cross-currency allocation is rejected. |
| Medication administration | Practitioner-authorized plan linked to a dispensed ERP prescription; manual instructions and allergy/problem history; given/omitted/refused entries; base-unit quantity caps after prior administrations and returns; distinct witness where required; hold/resume/stop and reviewed voids. No second stock issue or dose recommendation is generated. |
| Observation charts | Encrypted structured temperature, pulse, respiration, saturation, blood pressure and weight observations with explicit units, recorded time and source reference; reviewed voids preserve evidence. Values are not interpreted. |
| Emergency | Paginated open-encounter queue sorted by staff-selected signed triage priority/time; emergency specialist episodes retain review/start/monitor/complete history. No computed triage score or autonomous escalation decision. |
| Blood bank | Donor consent/eligibility evidence and deferral; uniquely labelled ERP quarantine unit, collection/expiry/component/group; explicit passed/failed screening, independent licensed release, patient request, explicit compatible/incompatible crossmatch, independent verification, unique posted ERP issue attribution, transfusion/reaction records and cancellation/discard evidence. No automatic ABO/Rh compatibility inference. |
| CSSD | Tray/instrument manifest, active-equipment cycle, cleaning/processing evidence, distinct release operator, staff-certified expiry, surgery handover, failure and soiled-tray reprocessing. No device control or inferred sterilization success. |
| Specialist departments | Maternity, neonatal, dialysis, oncology and emergency episodes with independent licensed plan approval, equipment-booking checks where equipment is linked, start/monitor/complete/cancel and append-only encrypted events. Maternity delivery links a separately registered newborn identity. Treatment details and local protocols are entered by staff. |
| Transport and custody | Existing ERP vehicle/HR crew assignment and overlap checks; dispatch/arrival/transport/completion and human-entered location history; physician-certified mortuary record, independent verification, custody admission and reviewed recipient release. No live GPS or external dispatch messages. |
| Diet and waste | Practitioner diet instructions, preparation, service-time validation and unique posted inventory issue attribution; waste quantity/category/unit, container/seal evidence and authorized-carrier handover manifest. No inferred dietary prescription or regulatory certification. |
| Identity and files | Independent duplicate-identity review and canonical alias links; no destructive rewrite of signed notes, stock or finance history. Reviewed aliases reject new care registration under the duplicate ID, move verified portal access to the canonical profile, aggregate historical visits/billing, and preserve deposit applications across reviewed aliases. The latest consent decision applies to the entire reviewed identity group. Historical financial records and signed-note addenda retain original links. Scanner-gated private clinical PDF/PNG/JPEG uploads/downloads recheck clinical grants and consent. |
| Directories and notifications | Searchable, paginated record-reference directories beyond the initial 100 hints. Generic daily-deduplicated work-queue reminders, plus administrative escalation after 24 hours for eligible overdue work; current role, workspace, consent and branch/department access rechecked. These reminders are not emergency paging. |
| Portal, reports and exports | Owned posted invoices/transactions join existing released reports in patient self-service. Private invoice/transaction PDFs and 16 operational report types reuse existing authorized exports/schedules. Operational reports group department/status counts; financial detail remains in authorized invoice/transaction documents and existing ERP ledger reports. |

Migrations `0017`–`0020` add these records, accounting currencies and the active-identity-link constraint. All modules remain off by default under the operations flag. API/browser/regression acceptance is now underway; results belong in [Healthcare progress](HEALTHCARE_PROGRESS.md), not inferred from code or this feature table.

## External integration and deployment acceptance still required

Actual online checkout/payment-provider reconciliation, LIS/PACS/RIS/HIS/e-prescribing interfaces, external referral communications, certified signatures and live ambulance GPS require the organization's selected systems, approved specifications and credentials. Existing transport adapters and recorded bank evidence do not claim these live connections. Blood screening, compatibility, sterile indicators, recipient identity and specialist protocols require qualified staff and approved local procedures; these features record their attestations.

PostgreSQL upgrade/concurrency testing, real scanner/private-storage behavior, accessibility/load evaluation, recovery exercises and specialty/security/privacy review remain deployment acceptance requirements. Directory and task processing are bounded; workload testing must establish capacity and alerting ownership. No complete clinical certification, legal-retention determination or production approval is asserted. Follow the rollout runbook before patient-care use.
