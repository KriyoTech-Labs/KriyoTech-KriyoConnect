# Healthcare implementation-first delivery ledger

The requested scope is the full remaining Phase 2–6 roadmap. Build functional API and UI workflows first. Defer the consolidated automated, browser, security, regression and performance acceptance pass until implementation is finished. Compilation and migration consistency checks may run during construction. A feature is not accepted or production-ready merely because code exists.

| Phase | Remaining delivery scope | Status |
| --- | --- | --- |
| 2 | Private claim evidence; payables handoff; maintenance invoice links; downtime/utilization/spares; asset labels; notification and escalation rules; advanced reports and budgets | API/UI implemented; consolidated validation pending |
| 3 | Read-only adapter configuration; staged financial imports; mappings; replay/conflict handling; retries/dead letters; schedules; connection monitoring | API/UI implemented; provider-specific interoperability and validation pending |
| 4 | Optional patient/consent administration; practitioner availability, booking/queues/waitlist; wards/beds/admissions/transfers/discharge; pharmacy and laboratory administration; HR-backed credentials and rosters; patient self-service and posted billing evidence | API/UI implemented; clinical and workflow validation pending |
| 5 | Explainable advisory demand/anomaly/no-show/maintenance/rejection analytics; telemetry ingestion; optional existing OCR handoff | Deterministic advisory API/UI implemented; calibrated forecasting models and evaluation remain future work |
| 6 | Retention and access controls; rollout/readiness dashboard; migration and rollback guide; backup/restore/performance/security acceptance procedures | Controls and runbook implemented; environment exercises and production sign-offs pending |

Existing services remain canonical for ERP suppliers, employees, stock, invoices, reconciliation, financial notes, journals, payout instructions, notifications and document storage. New clinical modules stay disabled until explicitly enabled with scoped access. No autonomous clinical decisions, external writes, bank transfers, invented payer connectivity or compliance certification are included.

Live integrations need actual interface specifications, approved destinations and credential references. Real malware scanning, remote private storage, backup restoration, penetration testing, clinical validation and customer pilots require the deployment environment. Track these as external acceptance requirements, not as completed development features.

Implementation limits: FHIR and DICOMweb adapters read configured financial metadata only; HL7 accepts mapped FT1 financial segments. This is not a complete EHR, imaging archive, payer submission network or clinical decision system. SFTP requires the optional connector dependency and pinned host configuration. Patient privacy export/deidentification covers administrative contacts; it does not erase legally retained clinical or financial history. Workforce administration links existing HR records; attendance, leave and payroll remain in HR. Patient portal access currently requires an existing verified workspace account. One practitioner profile per branch/employee is supported. Published availability and administrative directories are bounded; large deployments require pagination and workload evaluation before rollout.

See [rollout and acceptance runbook](HEALTHCARE_ROLLOUT_RUNBOOK.md) for migration, recovery and deferred acceptance steps.
