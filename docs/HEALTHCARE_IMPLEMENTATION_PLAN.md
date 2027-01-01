# KriyoHealth implementation plan

The approved [Discharge Planning & Post-Discharge Care Coordination increment](DISCHARGE_CARE_COORDINATION.md) implements all five features before acceptance: readiness board, clinician-approved medication reconciliation, private released instructions with existing signed summaries, existing-service follow-up booking and pending-result ownership, and patient questionnaires with assigned callbacks/escalations. Staff use `/healthcare/discharge`; patients use the existing portal's Care plans tab.

The approved cashless increment implements all five [coverage/preauthorization workflows](CASHLESS_INSURANCE_PREAUTHORIZATION.md): patient-linked source coverage verification, private evidenced requests/queries, cumulative enhancements, final billing coordination, and assigned denial/appeal/resubmission work. Implementation precedes API and browser acceptance. Reuse existing policy, consent, claim/tariff validation, financial journal, private-storage and notification services. Start with recorded insurer evidence; live integrations require approved provider specifications and credentials.

The next approved increment is [Patient Flow and Queue Management](PATIENT_FLOW_QUEUE_MANAGEMENT.md): automatic check-in tokens, live department boards, assigned-doctor consoles, privacy-safe waiting-room displays and owned patient progress, and measured waiting/consultation reports. Implement all five before API/browser acceptance. Reuse scheduling and encounter services, retain human emergency triage, and preserve separate discharge/billing clearance.

The approved next increment is [Patient Digital Front Desk](PATIENT_DIGITAL_FRONT_DESK.md): separate patient registration/authentication and consent, appointment booking/one-time QR arrival, private released-document downloads, provider-confirmed invoice payments through existing hospital finance approval, and opt-in reminders/secure department-scoped messages. Implementation precedes API and browser acceptance. The public patient route is `/portal/healthcare`; staff use `/healthcare/frontdesk`.

1. Register a default-off Healthcare entitlement and use the dashboard sidebar and API authorization boundary.
2. Add scoped revenue evidence, configurable rules, discrepancy history and distinct review and approval actions.
3. Add atomic CSV and XLSX imports, live dashboard metrics, a review queue and synthetic demo data.
4. Connect procurement to the existing supplier reconciliation engine and inventory visibility to warehouse lots and balances.
5. Test ordinary billing, exceptions, replay, state transitions, authorization, scope, expiry and existing ERP behavior. Verify migration generation and application.
6. Add insurance, asset lifecycle, financial automation and reporting after Phase 1. Follow with read-only integrations, then optional administration and workforce extensions. Evaluate forecasting and production readiness after core workflow validation.

Phase 2 begins with [Insurance Claims Intelligence](HEALTHCARE_INSURANCE_CLAIMS.md). It uses the ERP reconciliation rule contract and ledger journal services for partial and final insurer receipts. Payer integrations, private document management, asset lifecycle, and payables automation follow this release.

The contract integration supports scoped supplier and insurer drafts, independent approval, dated amendment approval with ERP ContractVersion snapshots, existing supplier reconciliation, recorded-invoice rechecks, medical asset AMC links, amendment-aware expiry tasks, insurer service-code tariff mappings with retained submission evidence, and scanner-gated private contract documents. See the [contracts and automation guide](HEALTHCARE_CONTRACTS_AUTOMATION.md).

## Current full-roadmap implementation pass

The user requested implementation of the remaining Phases 2–6 before consolidated testing. Phase 2 extensions now connect claim attachments, ERP payables, maintenance invoices, asset activities/spares, budgets, expanded reports and automation. Phase 3 adds staged read-only connectors, mapped financial imports and retry/conflict controls. Phase 4 adds optional consent-based patient administration, HR-linked practitioner credentials and duties, booking and beds, laboratory verification, ERP-backed dispensing/returns, posted billing evidence and an account-linked patient portal. Phase 5 adds explainable deterministic operational analytics and asset telemetry. Phase 6 adds retention controls, readiness visibility and an operational acceptance runbook.

These implementations are pending acceptance, not completed production phases. Source-specific connectivity, calibrated forecasting, deployment exercises and external assessments remain as documented in the [delivery ledger](HEALTHCARE_DELIVERY_BACKLOG.md). Run the [consolidated acceptance sequence](HEALTHCARE_ROLLOUT_RUNBOOK.md) after implementation, then fix failures before enabling an authorized pilot. Do not infer new workflow correctness from earlier Phase 1/2 test results.
