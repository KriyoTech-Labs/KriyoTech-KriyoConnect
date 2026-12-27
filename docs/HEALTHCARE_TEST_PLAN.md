# KriyoHealth test plan

| Area | Required verification |
| --- | --- |
| Import and revenue | CSV and XLSX, valid matched billing, missing billing, duplicate replay, conflicting replay rollback, effective rules and money precision |
| Review | Claim, confirm, reject stale writes and self-approval, approve through another account, capture evidence and recovery, verify dashboard calculations |
| Access | Disabled entitlement, tenant and branch isolation, disallowed roles, stale version, read-only workspace behavior |
| Department access | Exact branch/department grants, rejected mixed-department imports, hidden object and procurement reads, revoked snapshots, and an empty restricted policy |
| Advanced rules and reports | Tariff, duplicate charge, final insurer settlement, refund and receipt evidence, scoped CSV/PDF exports, scheduling, and personal snapshot ownership |
| Procurement | Tagged invoice subsets, existing duplicate and three-way matching rules, verification entitlement |
| Contract amendments | Independent approval, stale proposals, future effective terms, historic invoice rates, rate mismatch rejection, prior snapshots and evidence audit |
| Asset AMC | Approved matching tenant/branch/department contract, role boundaries, version conflicts, effective amendment coverage, updated alerts, unlink fallback and persistence |
| Insurer tariffs | Insurer draft mappings, independent activation, overlap rejection, immutable mappings, service-date amendments, rate × quantity net and reporting currency, retained submitted evidence |
| Private contract documents | Type/signature/size validation, scanner failure and rejection, duplicate/version behavior, authenticated byte-exact download, revoked access, tenant/department isolation, no public URLs and rollback cleanup |
| Inventory | Expiry counts, low stock, earliest valid batch first, insufficient eligible stock atomicity and held stock isolation |
| Frontend | Healthcare links, workspace route guard, branch and date filters, review action state, accessible labels and mobile layout |
| Regression | Warehouse workflows, universal reconciliation, invoice integrations, shared navigation and wider tests where available |
| Before pilot | PostgreSQL concurrent workload, upload latency and memory, restore drill and security assessment with deployment-specific requirements |

Run from `backend` with an isolated test database.

```powershell
.venv/Scripts/python.exe manage.py check
.venv/Scripts/python.exe manage.py makemigrations --check --dry-run
.venv/Scripts/python.exe -m pytest healthcare/tests.py inventory/test_warehouse_work.py rule_reconciliation/tests_universal.py -q
```

Run frontend type checks and navigation tests from `Frontend`. Use synthetic data for browser and pilot demonstrations.

The live-Django browser scenario `Frontend/src/e2e/healthcare-contracts.spec.ts` covers contract creation and approval, invoice matching, equipment registration, AMC linking, amendment submission and independent approval, invoice recheck rejection after a rate change, updated AMC coverage, mobile layout, unlinking and reload persistence. `healthcare-automation.spec.ts` covers task generation, deduplication, completion and disabled-rule persistence. These scenarios require `HEALTHCARE_INSURANCE_E2E` pointing to disposable Django fixture metadata; auth shell responses are fixtures and Healthcare requests reach Django. The tests skip without that fixture. The corresponding backend cases are in `healthcare/test_contracts.py` and `healthcare/test_automation.py`.

`healthcare-tariffs-documents.spec.ts` extends the live fixture with an existing payer/policy, a synthetic PDF and a scanner protocol fixture that accepts only those PDF bytes. It verifies private upload/download, rejection, mapping activation, claim validation/submission, amendment history and retained submitted tariff evidence. Backend cases in `healthcare/test_tariffs_documents.py` also verify overlap/currency rejection, scanner unavailability, cross-tenant and revoked access, legacy-file exclusion, upload limits and file cleanup after audit failure. Configure a writable, isolated pytest basetemp when the host's system temporary directory is restricted. Real ClamAV and remote S3 must be validated separately in the deployment environment.

