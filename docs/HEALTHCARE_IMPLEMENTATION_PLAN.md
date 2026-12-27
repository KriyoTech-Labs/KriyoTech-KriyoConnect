# KriyoHealth implementation plan

1. Register a default-off Healthcare entitlement and use the dashboard sidebar and API authorization boundary.
2. Add scoped revenue evidence, configurable rules, discrepancy history and distinct review and approval actions.
3. Add atomic CSV and XLSX imports, live dashboard metrics, a review queue and synthetic demo data.
4. Connect procurement to the existing supplier reconciliation engine and inventory visibility to warehouse lots and balances.
5. Test ordinary billing, exceptions, replay, state transitions, authorization, scope, expiry and existing ERP behavior. Verify migration generation and application.
6. Add insurance, asset lifecycle, financial automation and reporting after Phase 1. Follow with read-only integrations, then optional administration and workforce extensions. Evaluate forecasting and production readiness after core workflow validation.

Phase 2 begins with [Insurance Claims Intelligence](HEALTHCARE_INSURANCE_CLAIMS.md). It uses the ERP reconciliation rule contract and ledger journal services for partial and final insurer receipts. Payer integrations, private document management, asset lifecycle, and payables automation follow this release.

The contract integration now supports scoped supplier and insurer drafts, independent approval, dated amendment approval with ERP ContractVersion snapshots, existing supplier reconciliation, recorded-invoice rechecks, medical asset AMC links, amendment-aware expiry tasks, insurer service-code tariff mappings with retained submission evidence, and scanner-gated private contract documents. See the [contracts and automation guide](HEALTHCARE_CONTRACTS_AUTOMATION.md). Maintenance payables, payer API transport and private claim/clinical attachments remain follow-on work.
