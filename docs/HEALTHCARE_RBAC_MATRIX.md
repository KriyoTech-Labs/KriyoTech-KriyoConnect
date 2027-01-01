# KriyoHealth access matrix

Discharge coordination requires PRACTITIONER or NURSE in the current patient/encounter department and current ADMINISTRATION plus CLINICAL consent. Licensed verified practitioners approve medication reconciliation/instructions and release existing signed discharge summaries. Assigned clinicians/nurses complete their own transition-of-care work; reassignment rechecks active membership, branch and department policy. Patient-only sessions can read/download only their own released/closed plans and submit each scheduled questionnaire once. Clinical plans grant no additional finance access; administrative clearance remains independent. Generic due-task notifications contain no patient identifiers or clinical content.

Healthcare requires an active workspace membership, supported billing state and the explicit `healthcare` entitlement. Tenant and branch scope apply to all operational reads and writes. Procurement also requires KriyoVerify and `po_grn_matching`.

| Existing role | Revenue | Procurement | Inventory |
| --- | --- | --- | --- |
| Owner | Import, review and approve a different reviewer's correction. Organization-wide owners configure rules. | Read, match as organization-wide owner | Read and pick |
| Finance | Import, review and approve a different reviewer's correction | Read, match when organization-wide | Read and pick |
| Approver | Read and approve a different reviewer's correction | Read | — |
| Purchase | — | Read | Read |
| Store | — | Read | Read and pick |
| Auditor | Read | Read | Read |

Use tenant role assignments to map hospital owners and administrators, finance managers, accountants, procurement and inventory managers, and compliance auditors where appropriate. Assign branch restrictions as needed. Review work is claimed by the first reviewer, and only the assigned reviewer can confirm or dismiss it. The approval step requires another actor. Existing ERP roles continue to control supplier invoice approvals and finance actions.

Organization-wide owners manage Healthcare department access for other workspace members. Existing members have access to all departments in their accessible branches until a restricted grant list is assigned. Each grant matches an exact branch and department code. An empty restricted list denies all departmental records.

Department scope constrains the executive dashboard, revenue imports and decisions, tagged invoices, and report generation and export. Shared inventory and unclassified supplier invoice selection and matching require broader access because those records span departments. Scheduled reports are personal. Access and the current branch/department scope are verified again when opening or exporting a snapshot.

Optional administration now requires an explicit `HealthcareRoleGrant` for an exact membership, branch and department in addition to normal workspace access. Roles are administrator, practitioner, nurse, reception, laboratory, pharmacy and compliance. Finance membership alone exposes no clinical records. Patient contacts and result detail reads are audited; lists avoid decrypted sensitive fields. Current consent is checked for administration, laboratory release, dispensing and communications.

| Sensitive operation | Additional boundary |
| --- | --- |
| Clinical grants and module configuration | Organization-wide owner; changes audited |
| Practitioner authorization | Active HR employee, valid independently verified credential and matching practitioner user |
| Laboratory verification | Authorized licensed practitioner different from result-entering user |
| Patient account link | Clinical administrator, existing active account and identity-verification reference |
| Patient portal | Explicit linked user ownership, current branch membership and applicable consent |
| Pharmacy dispense/return | Clinical pharmacy grant plus existing shared ERP stock permissions and warehouse rules |
| Duty approval | Clinical administrator independent from creator; current employee and leave conflicts checked |
| Contact export/deidentification | Compliance grant, independent review, current patient scope and retention/active-care holds |
| Payables and settlements | Existing finance permissions and independent ERP approval; no transfer execution |
| Import conflict retention | Different authorized finance reviewer and retained resolution reference |

Scheduled imports and reminders recheck workspace, module, current membership and relevant scope. Report snapshots include current clinical grants in their authorization stamp. Consolidated cross-tenant/branch/department, revoked-grant, consent and concurrency acceptance remains pending.

Hospital Management adds `RADIOLOGY` and `PATIENT_SERVICES` grants and separate `CLINICAL`, `RADIOLOGY` and `SURGERY` consent purposes. Practitioner/nurse grants authorize chart access; author identity controls drafts and signatures. Radiology staff schedule/acquire/enter reports; an independently licensed practitioner verifies them. Practitioner authors control surgery transitions. Patient-services users see only assigned care-task instructions and cannot complete nursing tasks without current nursing/practitioner authority. Bed release requires a different actor from the cleaner with administrator/nurse/practitioner authority. Clinical-record lists, detail, overview, timeline and document delivery apply current consent. All remain pending consolidated acceptance.

Additional explicit roles are `BILLING`, `BLOOD_BANK`, `CSSD`, `AMBULANCE` and `MORTUARY`. Billing grants additionally require ERP owner/finance roles for mutations and independent approval; financial auditors remain read-only. Blood screening/crossmatch and independent licensed verification are separate operations; inventory posting also requires current ERP warehouse access and blood-bank scope. CSSD release requires a different operator from processing. Medication administration/witnessing requires practitioner/nurse grants, with a different witness where required. Mortuary certification/verification and custody/release retain different responsible actors. HR/employee accounts may now enter the entitlement-protected Healthcare route boundary while retaining restrictions on other ERP routes; explicit clinical grants and current workspace checks still apply.

