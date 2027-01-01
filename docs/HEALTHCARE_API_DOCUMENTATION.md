# KriyoHealth API

## Discharge planning and post-discharge coordination

All routes below use the existing `/api/v1/healthcare/` prefix. Staff require operations enablement, current workspace/branch/department access, a PRACTITIONER or NURSE grant and current ADMINISTRATION and CLINICAL patient consent. Mutations are branch-locked and require the current plan `version` and an evidence `reference`.

| Route | Behavior |
| --- | --- |
| `GET/POST discharge/plans` | Paginated readiness board and create from an accessible open encounter; search/status filters and hospital `as_of` date |
| `GET/POST discharge/plans/{id}` | Private detail and EDIT, SAVE_REVIEW, APPROVE, READY, REOPEN, RELEASE, CLOSE or CANCEL |
| `GET discharge/options?kind=encounters/assignees/practitioners&plan={id}` | Scoped paginated staff selectors |
| `POST discharge/plans/{id}/tasks` | Assigned READINESS, PENDING_RESULT, FOLLOW_UP, CALLBACK or ESCALATION; optional future appointment uses existing booking validator |
| `POST discharge/plans/{id}/tasks/{task}` | COMPLETE by assignee, evidence-based CANCEL, or current-scope REASSIGN; linked appointments must be resolved in scheduling |
| `POST discharge/plans/{id}/checkins` | Schedule an owned-patient questionnaire after release |
| `POST discharge/plans/{id}/checkins/{checkin}` | REVIEW after the assigned review task is completed; CANCEL only unanswered questionnaires |
| `GET discharge/plans/{id}/document` | Private PDF of released clinician instructions, reconciliation and signed summary |
| `GET frontdesk/discharge` | Patient-only session lists that patient's released/closed plans; no ERP membership granted |
| `GET/POST frontdesk/discharge/{id}` | Owned private PDF or one versioned questionnaire response; all responses create staff work, explicit callback requests create escalation work |

Medication comparisons have admission/discharge text, CONTINUE/CHANGE/STOP/START decisions and rationale. SAVE_REVIEW also requires instructions and a reconciliation note, including an explicit no-medicines review when applicable. Only a current verified licensed practitioner may approve the saved review or release a plan. Source changes or reopening invalidate readiness approval. READY requires resolved readiness tasks; RELEASE also requires actual discharge and an existing signed DISCHARGE chart entry. Released content is immutable. CLOSE requires resolved tasks, linked appointments and questionnaires. Cancel unresolved work before cancelling an unreleased plan; cancelled plans retain history and permit replanning. Department transfers require cancellation/replanning first. There is no financial prerequisite for clinical discharge or release. Each plan is bounded to 200 tasks, 50 questionnaires and 100 medicine comparisons. Due task reminders are generic and deduplicated daily under current access/consent checks.

Base URL is `/api/v1/healthcare/`. Use the workspace session or bearer token with `X-Workspace`. Set `branch` to a branch UUID or `all` for an aggregate over accessible branches. When omitted, `X-Branch` applies. Import and inventory options require a specific branch.

| Method and path | Contract |
| --- | --- |
| GET options | Accessible branches, currency and capabilities |
| GET overview | Live dashboard totals and monthly series |
| GET import | CSV header template |
| POST import | Multipart `file` accepting CSV or a single-sheet XLSX. Maximum 2 MB and 1,000 data rows. Returns created, replayed and exception counts. |
| GET rules | Paginated rule revisions |
| POST rules | Code, optional service kind and source, effective date, tolerance, severity and enabled state |
| GET exceptions | Paginated financial discrepancies with next actions. Optional status filter. |
| GET exceptions/{uuid} | Exception evidence, version and history |
| POST exceptions/{uuid} | Status, current version, evidence reference and recovered amount on recovery |
| GET procurement | Paginated tagged supplier invoices and ERP reconciliation state |
| POST procurement/{invoice UUID} | Department code and optional approved contract UUID. Contract checks validate scope, approval, supplier, currency, invoice date and item/unit rates before ERP reconciliation. Linked contracts are checked again on later Healthcare runs. |
| GET inventory | Current expiry and low-stock results. Set `days` to 30, 60, 90 or 180. |
| GET inventory/options | Active warehouses, packing locations, staging locations and expiry-tracked items in the selected branch |
| POST inventory | Warehouse site, item, packing and staging locations, quantity and unique work reference. Creates and picks an ERP outbound work order. |
| GET department-access | Paginated active memberships and grants for organization-wide owners |
| PUT department-access/{membership UUID} | Replace access with `restricted` and a list of `{branch, department}` grants. An empty restricted list denies departmental records. |
| GET reports | Available report types. Pass `report` to load a filtered table and `export=csv` or `export=pdf` to download it. |
| GET, POST report-schedules | List personal schedules or create one using `report` and `interval_days` (1, 7 or 30). |
| GET, DELETE report-schedules/{id} | Read or download the latest authorized snapshot, or remove the schedule. |
| GET, POST assets | List or register scoped medical equipment |
| PUT assets/{uuid} | Update an authorized scoped equipment record |
| GET assets/overview | Asset counts, overdue schedules, open work-order count and completed maintenance expenditure |
| GET, POST assets/work-orders | List or open preventive, corrective or calibration work orders |
| PATCH assets/work-orders/{uuid} | Start, complete, or cancel a work order using its current version. Completion requires a completion date and expenditure. A preventive or calibration completion can supply `next_due_date` to update its corresponding schedule. |
| GET assets/alerts | Paginated, branch/department-scoped maintenance, calibration, warranty, and AMC alerts. `days` accepts 1–365 and defaults to 30. |
| GET, POST contracts | List scoped supplier contracts or create a draft with an approved ERP supplier and item/unit rates. |
| GET, POST contracts/{uuid} | Read a contract or SUBMIT/APPROVE it with its current version. Approval requires a different finance user. |
| POST contracts/{uuid}/amendments | Create a draft with base_version, effective_date, expiry_date, complete rates, reason and evidence_reference. |
| POST contracts/{uuid}/amendments/{id} | SUBMIT or independently APPROVE with amendment version. Stale proposals and backdated changes are rejected. |
| POST contracts/{uuid}/tariff-mappings | For insurer drafts only: version, service_code, service_unit, item_code and uom. Mappings become fixed on submission. |
| GET, POST contracts/{uuid}/documents | List private document metadata or upload multipart file, evidence_reference and optional same-contract amendment ID. PDF/PNG/JPEG up to 10 MB; scanning must succeed. |
| GET contracts/{uuid}/documents/{id}/download | Authenticated, currently scoped attachment download. No public storage URL; no-store and nosniff headers. |
| PATCH assets/{uuid}/amc | Link an approved same-branch/department contract, or unlink with null. Requires AMC version and evidence_reference; Owner/Finance only. |
| GET, POST automation | List or create review rules for revenue exceptions, maintenance, calibration or contract expiry. |
| POST, PATCH automation/{uuid} | Run a rule or change its enabled state. |
| GET automation/tasks | List authorized review tasks. |
| PATCH automation/tasks/{uuid} | Complete an assigned task with its current version and an evidence reference. |

Work orders start in `OPEN` and can move to `IN_PROGRESS` or `CANCELLED`; in-progress work can be completed or cancelled. Completed and cancelled work orders are terminal. Each transition requires the latest version and writes an immutable audit event. Asset alerts include overdue and due-today schedules, upcoming deadlines within the selected window, and expired warranty or AMC dates.

The import accepts the original template and the current extended template. The extended columns provide an opaque charge group and posted billing line ID, contracted tariff reference and total, claim reference and expected/posted amounts with a final-settlement flag, refund reference and authorized/posted amounts, and receipt reference and reconciled total. Each evidence group is optional. Provide every required value within a supplied group.

Overview, exception list and procurement support `department`, `start` and `end`. Revenue dates are service dates. Supplier invoice dates are invoice dates. Inventory metrics reflect current stock for the selected branches.

| KPI | Calculation |
| --- | --- |
| Billed and collected | Sum of source service-line billed and allocated collected amounts |
| Receivables | Sum of positive billed minus collected per service line |
| Potential leakage | Positive billing discrepancies awaiting confirmation |
| Confirmed leakage | Original discrepancy for each exception with a confirmation decision |
| Recovered | Approved recovery evidence amounts recorded against confirmed leakage |
| Procurement invoiced | Tagged supplier invoice totals excluding cancelled or rejected invoices |
| Tracked inventory valuation | Positive lot quantities multiplied by ERP balance average cost, including held and expired stock |
| Expiry counts | Positive lot rows whose expiry falls within the configured window, or on or before today for expired lots |
| Low stock | Expiry-tracked items below their ERP reorder level using saleable quantities capped by available ERP balance |

All reporting amounts are in the tenant's configured `healthcare_currency` (default INR). Backend money is represented as decimal strings. Monthly series contain the most recent 24 observed months per series.

Reports support revenue by department, exception and recovery details, purchasing by department, supplier reconciliation and spend, and inventory planning. Finance reports use the existing branch, department and date filters. Inventory planning uses current reorder settings and posted issues over the last 30 days. Scheduled reports run through the existing Celery beat worker and use the last 30 days across accessible branches. An export limit of 2,000 rows requires narrowing oversized results. Claim shortfalls and recoveries appear separately from service-line billing leakage.

## Optional roadmap endpoints — acceptance pending

All paths below are relative to the existing Healthcare API root. Existing authentication, tenant, branch and department checks remain mandatory. Optional modules return access errors while disabled; UI visibility is not authorization.

| Endpoints | Behavior |
| --- | --- |
| `modules`, `readiness` | Module configuration, administrative-contact retention and pending deployment checks; organization-wide owner controls changes |
| `insurance/claims/{id}/documents`, `.../{document}/download` | Scanner-gated private evidence upload and current-access downloads |
| `payables`, `payables/instructions/{id}` | Scoped ERP payout instruction request and independent decision; no bank execution |
| `assets/activity`, `assets/parts`, `assets/work-orders/{id}/invoice`, `assets/{id}/label` | Operational intervals, existing posted stock attribution, supplier invoice linking and opaque asset QR |
| `budgets` | Department/date budgets with separate approval and ERP actuals |
| `integrations`, `integrations/{id}`, `integrations/jobs`, `integrations/jobs/{id}` | Configure mappings/secrets, read-only pulls or uploads, stage/apply/discard/review retained-source conflicts; versioned configuration actions |
| `administration/grants` | Explicit clinical role assignments, separate from finance membership |
| `administration/{resource}` | Schema, scoped list/create, detail and versioned domain actions for patients, consent, practitioners, availability, appointments, beds, encounters, lab tests/orders, prescriptions, duties and privacy requests |
| `administration/billing-evidence` | Link existing posted financial evidence to an authorized patient without generating charges |
| `administration/lab-orders/{id}/report` | Authorized sample label or independently verified report download |
| `administration/privacy-requests/{id}/export` | Independently reviewed administrative-contact export; not a complete clinical-record export |
| `portal`, `portal/availability` | Verified linked account's own profiles, consent, booking/waitlist/cancel, verified results and posted billing history |
| `intelligence`, `telemetry` | Explainable operational aggregates and immutable asset metric evidence |
| `automation/history` | Paginated audit history restricted to currently visible rules |

Reports additionally support claims, settlements, assets, downtime, budgets, cost-centers, cashflow, ledger-finance, appointments, lab-operations and workforce, subject to module entitlements and current clinical grants where applicable. Action payloads and permitted fields are returned by the administration schema and row action metadata; clients must use the current version and handle rejected transitions by refreshing. No new workflow has consolidated acceptance yet; see the delivery ledger and rollout runbook.

## Hospital Management increment

`GET hospital/overview` returns current scoped department/status counts. Optional `patient=<uuid>` adds a bounded chronological patient timeline (20 rows per workflow, 100 overall), with current clinical consent and patient access checked. No note/result content is returned by the overview.

The existing `administration/{resource}` collection/detail/schema/action routes now also support `chart-entries`, `radiology-rooms`, `radiology-orders`, `theatres`, `surgeries`, `care-tasks`, `referrals` and `bed-turnovers`. Use `?schema=1` for write fields and action payload names. Clinical content is write-only on input and encrypted at rest; it is exposed only by an authorized, audited detail read. `EDIT_DRAFT` is author-only; signing makes chart content immutable and amendments require new addendum rows. `triage_priority` is explicitly selected by staff for triage entries; no score or clinical inference is calculated.

`GET hospital/chart-entries/{uuid}/document` and `GET hospital/radiology-orders/{uuid}/document` deliver signed/verified private PDFs after current scope and consent checks. These contain recorded staff attestations, not certificate-backed signatures. The patient portal returns only the linked patient's signed discharge summaries and independently verified radiology text under current consent, alongside existing laboratory and billing history.

Hospital operational report keys are `hospital-radiology`, `hospital-theatres`, `hospital-care`, `hospital-beds` and `hospital-chart`; they group counts by branch, department and state using record creation dates. Existing report export/scheduling authorization applies. See [hospital delivery scope](HOSPITAL_MANAGEMENT_PLAN.md) and [deferred acceptance scenarios](HOSPITAL_MANAGEMENT_ACCEPTANCE.md).

The administration resource registry also exposes `finance-profiles`, `cash-shifts`, `patient-invoices`, `patient-money`, `patient-problems`, `medication-plans`, `medication-administrations`, `observations`, `blood-donors`, `blood-units`, `blood-issues`, `sterile-trays`, `sterilization-cycles`, `specialist-episodes`, `ambulance-dispatches`, `mortuary-cases`, `waste-batches`, `diet-orders` and `patient-identity-links`. `GET administration/reference-options?resource=...&field=...&search=...&page=...` provides paginated minimal authorized FK choices. Create fields and available versioned action payloads remain discoverable through `?schema=1` and detail metadata.

`GET hospital/emergency` returns the paginated staff-prioritized queue. `hospital/documents` and `hospital/documents/{uuid}` provide scanner-gated multipart upload and private metadata; `hospital/documents/{uuid}/download` rechecks current clinical access/consent. `hospital/patient-invoices/{uuid}/document` and `hospital/patient-money/{uuid}/document` export authorized posted accounting evidence. The patient portal exposes owned posted invoices/transactions, without executing payment-provider calls.

Additional operational report keys: `hospital-invoices`, `hospital-transactions`, `hospital-cash`, `hospital-medication`, `hospital-blood`, `hospital-cssd`, `hospital-specialists`, `hospital-ambulance`, `hospital-mortuary`, `hospital-diet`, `hospital-waste`. These are scoped status counts, not clinical outcome analytics or a substitute for detailed ledger statements.


## Patient Digital Front Desk

Patient-only routes use `Authorization: Patient <opaque session>` and never accept ERP JWTs or create workspace memberships. `POST frontdesk/auth` activates a single-use staff-issued email invitation (`action=ACTIVATE`, `invitation`, `password`, `accept_terms`) or signs in (`action=LOGIN`, `email`, `branch`, `password`). `DELETE frontdesk/session` revokes the current session. Sessions expire after two hours; invitations after 24 hours.

- `GET/POST frontdesk/portal`: owned profiles/history and existing CONSENT/BOOK/WAITLIST/CANCEL actions.
- `GET frontdesk/availability?patient={uuid}&page=1`: existing published practitioner directory and scheduling validation.
- `POST frontdesk/check-in`: appointment UUID to short-lived one-time pass; QR contains only that opaque pass.
- `GET frontdesk/documents/{invoice|receipt|laboratory|radiology|discharge}/{uuid}`: currently consented, owned, released PDF attachment.
- `GET/POST frontdesk/communications`: encrypted conversation or explicit `reminders` boolean preference. Message creation accepts `content` up to 4,000 characters.
- `GET/POST frontdesk/payments`: attempts and new order (`invoice`, UUID retry `key`), with server-derived INR outstanding balance. Resume existing orders; uncertain orders require finance reconciliation rather than another charge.
- `POST frontdesk/payments/{uuid}/verify`: `payment_id` and checkout `signature`; signature plus server-to-provider captured amount/order/currency verification creates one pending bank receipt. Independent approval uses the existing patient-money action, creating the ERP journal.
- `POST frontdesk/payments/webhook`: dedicated signed provider callback for `payment.captured`; idempotent with browser verification. It uses the existing webhook secret and server-side provider verification.

Staff routes retain ERP membership, Healthcare entitlement, operations flag, current branch/department scope and explicit clinical grants. `POST frontdesk-staff/access` requires ADMINISTRATOR/RECEPTION, `patient`, verified email, `identity_verified=true` and `verification_reference`; it sends an invitation without exposing the credential in its response. `action=REVOKE` disables an account and all outstanding credentials. Reissuing an invitation is the identity-verified password recovery flow. `POST frontdesk-staff/check-in` consumes `pass` once and transitions the existing appointment to ARRIVED. `GET/POST frontdesk-staff/messages` use `patient` and PATIENT_SERVICES/ADMINISTRATOR/RECEPTION grants.

`GET/POST frontdesk-staff/payment-configuration` is restricted to organization-wide owners. Enabling requires `enabled=true`, the configured public `key_id`, `merchant_verified=true`, and an approval `reference`. Approval is invalidated by key rotation. Checkout otherwise remains default-off. `GET/POST frontdesk-staff/payments` requires OWNER/FINANCE plus BILLING grants; reconciliation accepts `attempt`, verified provider `order_id`, and optional captured `payment_id`, and retains independent ledger approval. All APIs above are relative to `/api/v1/healthcare/`.

The `healthcare.frontdesk_tasks.send_patient_reminders` worker runs every five minutes. It requires account opt-in, active patient/branch/workspace and current communication/administration consent; only future BOOKED appointments within 24 hours are eligible. Delivery is deduplicated by account, appointment and scheduled start. Transport failures remain retryable. See [the deployment and acceptance guide](PATIENT_DIGITAL_FRONT_DESK.md).

`GET frontdesk-staff/access?search=...&page=1` returns only authorized active patient IDs, references and departments. It supports PATIENT_SERVICES conversation lookup without requiring the broader registration-profile reader grant. Invitation/revocation POST authorization remains ADMINISTRATOR/RECEPTION.

## Patient Flow and Queue Management

All staff routes below are relative to `/api/v1/healthcare/`, require the Healthcare operations module, ERP membership, current branch/department scope and explicit clinical roles. `GET flow/queues?page=1` returns paginated queue capabilities; `target_for={queue_uuid}` returns a separate paginated same-department transfer directory. `POST flow/queues` accepts an administrator-authorized `practitioner`, neutral public `room`, and branch-unique `code` (1–12 letters/digits/hyphens, beginning with a letter). `POST flow/queues/{uuid}` accepts `version` and `action`: PAUSE, RESUME, CALL_NEXT, ROTATE_DISPLAY, REVOKE_DISPLAY, CLOSE or OPEN. Only the assigned licensed practitioner calls patients; administrators manage display links and queue activation. Pausing retains waiting visits and prevents new calls/starts.

`GET flow/tickets?queue={uuid}&page=1` provides the active board. `history=1&date=YYYY-MM-DD` selects historical segments for that issue date. `GET flow/arrivals?queue={uuid}&search=...&page=1` supplies eligible already-arrived appointment references. `POST flow/tickets` accepts `queue` and `appointment`; repeats return the existing active token. Existing manual and QR arrival paths issue the token automatically when a matching active queue is configured.

`POST flow/tickets/{uuid}` requires `version` and RECALL, START, FINISH, SKIP, RESTORE, TRANSFER or CANCEL. Skip/restore/transfer/cancel require an operational `reference`. START optionally accepts an existing `encounter`; ambiguous open OPD encounters require explicit selection. FINISH completes the original appointment and records consultation duration, without discharging the encounter or posting billing. TRANSFER requires `target`, preserves the original appointment/encounter and creates a new token segment in another authorized queue within the same department. Source segments and event history remain unchanged. `GET flow/tickets/{uuid}/history` returns paginated events under current administrative consent, including after appointment completion. Routine tokens do not set medical priority.

The dedicated patient-only `GET frontdesk/flow` uses `Authorization: Patient <session>`. It releases only owned identity-group tokens, states, rooms, paused status and counts of eligible patients ahead. Queue polling has its own read budget and cannot exhaust the patient's account-action budget.

`GET flow/display` uses `Authorization: QueueDisplay <opaque credential>`. Rotation returns a one-time raw credential to authorized staff; only its digest is stored. Links expire after 24 hours. The read-only `/portal/healthcare/queue-display#display=...` UI removes the fragment and keeps credentials in memory. Display responses expose only paused status, waiting count, token/room/state for called or consulting visits, and refresh time. There are no names, patient or appointment IDs, practitioner identities or clinical priority fields. Rotation, revocation, expiry, workspace/module disable, branch inactivity and current consent are rechecked. The UI clears old display content when fetching fails.

`GET flow/reports?start=YYYY-MM-DD&end=YYYY-MM-DD&queue={uuid}` provides department/date/queue aggregates. Add `output=csv` or `output=pdf` for private exports. Ranges are limited to 366 days and 10,000 segments; the existing exporter also caps exported group rows. Wait is issuance-to-consultation-start; consultation duration is start-to-end for finished/transferred/cancelled consultations. Empty averages mean no measured samples. Counts distinguish issued segments, completed, skipped, cancelled and transferred states; sample counts accompany averages. Exports contain no patient-level data. All timestamps use server-recorded events and hospital-local issue dates; no waiting-time predictions are inferred.

## Cashless insurance and preauthorization

All routes below are relative to `/api/v1/healthcare/`. They require Healthcare and Insurance Claims entitlements, the operations module, current branch/department scope, OWNER/FINANCE or read-only AUDITOR membership, and an explicit BILLING grant. Current ADMINISTRATION and INSURANCE consent protects both new endpoints and linked claims accessed through existing claim endpoints.

- `GET/POST cashless/cases`: paginated/searchable cases, or create using `patient`, `encounter`, `policy`, unique `reference` and a recorded `service_date` between admission and today.
- `GET/POST cashless/cases/{uuid}`: protected detail/capability metadata, or versioned VERIFY_COVERAGE, MARK_INELIGIBLE, ACK_FINAL, PREPARE_CLAIM, RECORD_CLAIM_DENIAL, RECORD_SHORTFALL, CLOSE or CANCEL_CASE. The detail response describes current action fields. Coverage review includes a source reference, benefit limit, review expiry and encrypted evidence; policy verification remains in the existing policy service. Source policy mutations invalidate the review fingerprint. Review expiry is distinct from the policy's service-date validity.
- `POST cashless/cases/{uuid}/requests`: current case `version`, INITIAL/ENHANCEMENT/FINAL `kind`, unique round `reference`, cumulative `requested_amount`, scoped finance `assignee` and `due_on`. FINAL also selects a posted same-encounter/currency `invoice`. There is at most one pending round; pending/rejected enhancements never inflate the prior approved ceiling.
- `POST cashless/cases/{uuid}/requests/{request_uuid}`: current request `version`, action and source reference. SUBMIT records a private document snapshot; QUERY/ANSWER retain encrypted question/answer evidence; APPROVE/REJECT require independent staff recording and private proof. Authors/submitters cannot record their own approval. Final billing acknowledgement requires a different user from the decision recorder, rechecks invoice receipts/reservations, and freezes one insurer allocation per invoice. CANCEL retains history.
- `POST cashless/cases/{uuid}/followups/{followup_uuid}`: versioned APPEAL, independent OVERTURNED/UPHELD, RESUBMIT_CLAIM, REASSIGN or RESOLVE, as applicable. Claim appeals retain the original claim and use its existing validate/submit transitions. Short-paid final remittances remain insurer balances; resolution never silently transfers the deduction to the patient.
- `POST cashless/cases/{uuid}/documents`: scanner-gated multipart `file`, `reference` and IDENTITY/COVERAGE/ESTIMATE/AUTHORIZATION/FINAL_BILL/APPEAL/OTHER kind. `GET .../documents/{document_uuid}/download` rechecks current authorization/consent and returns a private no-store attachment. Existing PDF/PNG/JPEG validation, size limit, malware scanner and claims private-storage namespace are reused. Rollback removes failed uploads.
- `GET cashless/options?kind=patients|encounters|policies|invoices|assignees&patient={uuid}&case={uuid}&search=...&page=...`: paginated minimal authorized directories. Assignees require active finance membership, a matching BILLING grant and current branch/department policy.
- `GET cashless/reports?start=YYYY-MM-DD&end=YYYY-MM-DD&output=csv|pdf`: scoped status, allocation, posted-receipt, patient-share, pending authorization and overdue follow-up reports. Date ranges are limited to 366 days and exports to 2,000 cases.

PREPARE_CLAIM reuses the existing claim creation/validation contract, optional tariff fields and submission snapshots. Source invoice/encounter references incompatible with the existing claim reference format use stable internal IDs while retaining original human references in the frozen cashless evidence. Deep links open the linked claim and return to its cashless case. Linked claims cannot alter acknowledged amounts/coverage evidence, reject without a cashless denial record, or bypass appeal review when resubmitting. Supporting document hashes and final allocation are frozen with every submission.

Settlement uses existing `insurance/claims/{uuid}/settlements` and `.../settlements/{uuid}` with RECONCILE by another finance user. For cashless invoices, selected accounts must be the hospital profile's bank and invoice receivable accounts. No second receipt/revenue journal is created; posted settlement amounts contribute to existing hospital `paid()` balances. Actual remittances can still be reconciled after coverage-review expiry, under current scope/consent and retained allocation. Patient receipts/deposit application and online checkout reserve the unpaid insurer portion. Invoice crediting is blocked while an active allocation exists. Pending requests must be resolved before case cancellation, and submitted claims/settlement evidence cannot be cancelled through the case. Closed/cancelled records retain history.

`healthcare.cashless_support.send_cashless_followups` runs every five minutes, sends generic daily-deduplicated in-app notifications to current authorized assignees, and does not contact insurers or patients. Existing registrations must explicitly record INSURANCE consent; the migration grants no consent automatically. Cases retain up to 100 authorization rounds and 200 private evidence files in this UI increment; all event records remain stored even when detail views show only recent history.
