# Healthcare implementation-first delivery ledger

The requested scope is the full remaining Phase 2–6 roadmap. Build functional API and UI workflows first. Defer the consolidated automated, browser, security, regression and performance acceptance pass until implementation is finished. Compilation and migration consistency checks may run during construction. A feature is not accepted or production-ready merely because code exists.

| Phase | Remaining delivery scope | Status |
| --- | --- | --- |
| 2 | Private claim evidence; payables handoff; maintenance invoice links; downtime/utilization/spares; asset labels; notification and escalation rules; advanced reports and budgets | Building |
| 3 | Read-only adapter configuration; staged financial imports; mappings; replay/conflict handling; retries/dead letters; schedules; connection monitoring | Queued |
| 4 | Optional patient/consent administration; practitioner availability, booking/queues/waitlist; wards/beds/admissions/transfers/discharge; pharmacy and laboratory administration; HR-backed credentials and rosters | Queued |
| 5 | Explainable advisory demand/anomaly/no-show/maintenance/rejection analytics; telemetry ingestion; optional existing OCR handoff | Queued |
| 6 | Retention and access controls; rollout/readiness dashboard; migration and rollback guide; backup/restore/performance/security acceptance procedures | Queued |

Existing services remain canonical for ERP suppliers, employees, stock, invoices, reconciliation, financial notes, journals, payout instructions, notifications and document storage. New clinical modules stay disabled until explicitly enabled with scoped access. No autonomous clinical decisions, external writes, bank transfers, invented payer connectivity or compliance certification are included.

Live integrations need actual interface specifications, approved destinations and credential references. Real malware scanning, remote private storage, backup restoration, penetration testing, clinical validation and customer pilots require the deployment environment. Track these as external acceptance requirements, not as completed development features.
