# Healthcare automation and contracts

Healthcare uses the existing ERP contract repository, invoice reconciliation service, supplier records and audit log.

## Automation workflow

At `/healthcare/automation`, a finance user selects a branch, department, trigger, eligible reviewer, look-ahead window and task due-day offset. A manual run or the existing five-minute Celery schedule creates review tasks for revenue exceptions, maintenance deadlines, calibration deadlines or approved contract expiry.

Task occurrence keys contain the source identifier and, for scheduled deadlines, the source due date. Repeated or concurrent runs reuse the same occurrence. The assigned reviewer completes the task with an evidence reference. Completing a task leaves the source business decision in its existing approval workflow. Tenant and branch lifecycle checks and department grants constrain rules and tasks.

## Supplier contract workflow

At `/healthcare/contracts`, Owner and Finance users prepare supplier contract drafts using an existing approved ERP supplier, a branch and department, effective and expiry dates, currency, and item/unit rates. A draft is submitted for approval. Approval requires a different finance user. All actions check the current record version and write an audit event.

At `/healthcare/procurement`, an approved contract ID can be linked while running existing ERP three-way matching. Contract validation checks the approved state, supplier, branch, department, reporting currency, invoice date and each item/unit rate. A failure returns explicit findings and stops that Healthcare matching request. Once linked, subsequent Healthcare runs recheck the same contract. Successful findings are retained in the audit log. Existing supplier matching still controls PO, GRN, tax, duplicate and payment-readiness checks.

Approved contracts also feed the `CONTRACT_EXPIRING` automation trigger. This creates a review task for the contract expiry occurrence.

## Amendments

Open an approved contract at `/healthcare/contracts` and choose **Prepare amendment**. Record the effective and expiry dates, reason, evidence reference and the complete replacement item/unit rate schedule. Create the draft, submit it and have another finance user approve it. Only independently approved contracts can be amended. Amendments start today or later, and each approved amendment must start after the previous approved amendment. Backdated changes are rejected.

The base contract remains intact. Invoice checks select the latest approved amendment effective on the invoice date, preserving earlier rates for earlier invoice dates. Draft and pending amendments do not change coverage or matching. Approval stores a prior-terms snapshot in the existing ERP ContractVersion repository and writes an audit event. Version checks serialize competing approvals: proposals based on an older contract version must be prepared again against the latest version. An amendment changes dates and rates; the supplier or insurer, currency, branch and department stay on the base contract.

## Insurer tariff mappings

At `/healthcare/contracts`, select **Insurer tariff agreement** and an existing active insurer ID instead of an ERP supplier. Insurance Claims Intelligence must be enabled. Record item/unit rates, then open the draft and map service codes and service units to those rate entries. Adding a mapping checks the contract version. Mappings are fixed when the draft is submitted and become usable only after independent contract approval. At least one mapping is required. Overlapping approved mappings for the same payer, branch, department and service/unit are rejected. Amendments must retain all mapped item/unit entries; the replacement rates apply by service date.

At `/healthcare/insurance`, supply the optional tariff service code, service unit and quantity together when preparing or editing a claim. Validation requires a single approved matching tariff, the workspace reporting currency and a net value equal to rate × quantity, rounded to two decimals using half-up rounding. Gross billing, contractual deduction and claimed net are still explicit evidence; tariff validation does not rewrite them. Missing, ambiguous or mismatched mappings block submission. Existing manual claims without tariff fields retain their evidence-based workflow.

Submission rechecks the tariff and retains its mapping, contract version, amendment, rate, quantity and expected net in the existing ClaimActivity evidence snapshot. Subsequent contract amendments do not rewrite the tariff evidence or receivable value on a submitted claim. Corrected and resubmitted claims are evaluated against their service-date terms again. Insurer contracts cannot be used as supplier invoice agreements or medical asset AMCs.

## Private contract documents

Open a contract and upload a signed PDF, PNG or JPEG up to 10 MB, with an evidence reference and optionally an amendment ID belonging to that contract. Uploads are append-only versions in the existing ContractDocument repository; earlier files remain downloadable to currently authorized readers. A duplicate file on the same contract is rejected. Upload versions identify evidence history and do not approve or alter commercial terms.

Private files use `documents.storage.PrivateDocumentStorage`, following the existing private HR storage policy. Local contract files live outside MEDIA_ROOT in `backend/private_contracts_documents` by default; deployments may set `CONTRACTS_PRIVATE_ROOT`. S3 uses the private/contracts namespace and private object ACLs. Storage URLs are unavailable. The upload API checks filename extension, declared type, file signature, actual size and the existing ClamAV scanner result before saving. It reuses `HR_CLAMD_HOST`, `HR_CLAMD_PORT` and `HR_CLAMD_TIMEOUT_SECONDS`. If scanning is unconfigured or unavailable, uploads return 503; rejected files return 400 and are not retained. Failed database/audit writes remove the saved file.

Owner and Finance can upload. Current contract readers can download through the authenticated endpoint, with tenant, branch, department, entitlement and membership checks on every request. Revoking access also revokes subsequent downloads. Downloads are attachments with no-store and nosniff headers; metadata never returns a public URL or storage path. Existing legacy document fields are excluded from these endpoints. This slice handles commercial contract evidence; private claim/clinical attachments, OCR and legal signature verification remain separate work.

## Medical asset AMC links

At `/healthcare/assets`, expand **Manage AMC** in an equipment row. Owner and Finance users record the approved contract ID and an evidence reference. Contracts and assets must share the tenant, branch and department. Retired assets and contracts without approved current or upcoming coverage cannot receive new links. Store users can maintain equipment but cannot change financial AMC links.

The equipment register displays contract number, supplier, coverage status and expiry. Dates come from the contract terms effective today, so approved amendments update linked coverage, asset AMC alerts and contract-expiry automation without copying dates into asset records. Upcoming and expired coverage remain visible as such. Generic asset edits cannot override linked coverage or move a linked asset to another department. Link updates require the current AMC version and are audited. Clear the contract ID with an evidence reference to unlink; the asset then uses its original manually recorded AMC date again. These links record coverage associations and do not automatically approve maintenance expenditure or execute payments.

## API paths

| Path | Methods and behavior |
| --- | --- |
| `/api/v1/healthcare/contracts` | GET scoped contracts and rates, POST a draft |
| `/api/v1/healthcare/contracts/{id}` | GET details, POST SUBMIT or APPROVE with version |
| `/api/v1/healthcare/contracts/{id}/amendments` | POST draft with base_version, dates, rates, reason and evidence_reference |
| `/api/v1/healthcare/contracts/{id}/amendments/{amendment_id}` | POST SUBMIT or APPROVE with amendment version |
| `/api/v1/healthcare/contracts/{id}/tariff-mappings` | POST service_code, service_unit, item_code, uom and draft contract version |
| `/api/v1/healthcare/contracts/{id}/documents` | GET private document metadata, POST multipart file/evidence_reference and optional amendment ID |
| `/api/v1/healthcare/contracts/{id}/documents/{document_id}/download` | GET authorized private attachment |
| `/api/v1/healthcare/assets/{id}/amc` | PATCH version, contract UUID or null, and evidence_reference |
| `/api/v1/contracts/` | Shared repository collection with the same Healthcare entitlement and authorization boundary |
| `/api/v1/contracts/{id}` | Shared repository detail and approval |
| `/api/v1/healthcare/procurement/{invoice_id}` | POST department and optional contract ID |
| `/api/v1/healthcare/automation` | GET rules, POST a new rule |
| `/api/v1/healthcare/automation/{id}` | POST to run, PATCH enabled state |
| `/api/v1/healthcare/automation/tasks` | GET scoped tasks |
| `/api/v1/healthcare/automation/tasks/{id}` | PATCH version and completion evidence reference |

The general contract app now loads, has migrations, and uses scoped API entry points. Optional legacy AI extraction and document-processing modules remain outside the active routes. They require separate integration and validation. This release covers supplier and insurer rate agreements, approved amendments, asset AMC associations and private commercial evidence uploads. Rate-based invoice corrections, clinical attachments, payer transport and payment execution remain follow-on workflows.

## Current verification

The supplier/AMC Chromium workflow and the new insurer/document Chromium workflow pass against disposable Django APIs. The latter covers an insurer draft, private upload and byte-exact authenticated download, scanner rejection, service mapping, independent approval, a mapped claim submission, an insurer amendment and unchanged submitted tariff evidence after that amendment. Both include mobile overflow checks. The Automation Center browser workflow was verified in the preceding slice.

Browser authentication shell responses are fixtures; Healthcare data and storage operations reach Django. Malware scanning uses an isolated protocol fixture that accepts only the generated synthetic PDF and rejects modified bytes. This verifies the scanner integration and fail-closed behavior, not a real ClamAV installation or its detection effectiveness. Configure the existing ClamAV service before using real uploads. All 26 targeted SQLite backend tests pass, as do Django system checks, migration consistency and the scoped Healthcare and browser-test TypeScript checks.

The actual contracts and Healthcare migrations also applied successfully to a fresh in-memory SQLite database, including contracts 0001–0003 and Healthcare 0006–0010. Deploy with the normal Django migrate command so both apps and their dependencies are applied.

The latest PostgreSQL rerun could not authenticate to the older disposable cluster with the available test roles. Initializing a fresh test cluster was blocked by Windows Application Control. PostgreSQL verification must be repeated in an environment with a configured test database role. Production migrations have not been run.

