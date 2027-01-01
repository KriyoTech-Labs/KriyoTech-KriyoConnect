# Patient Digital Front Desk

## Implementation plan

Implement all five capabilities before acceptance testing:

1. Hospital staff verify identity and email, then issue a single-use, expiring email invitation. Activation sets an independent patient password. Patient sessions never mint ERP JWTs or grant memberships. Login, logout, credential recovery, revocation and consent remain scoped to one patient registration and its reviewed identity group.
2. Reuse published practitioner availability, booking validation, appointment cancellation and branch locking. Issue short-lived QR check-in passes; reception validates and consumes them once within the arrival window.
3. Deliver only owned, currently consented, verified lab/radiology reports, signed discharge records, and posted invoices/receipts as private attachments. Preserve original clinical and accounting records.
4. Reuse the existing Razorpay transport/signature verification and hospital invoice/receipt services. Bind orders to server-calculated outstanding balances and currency. Independently verify captured payments against the provider. Record a pending bank receipt for existing independent finance approval; never treat browser success as ledger posting. Keep retryable, idempotent order/payment evidence.
5. Store explicit reminder opt-in and current communication consent. Send generic email reminders with no clinical content, with deduplicated delivery evidence. Store encrypted patient/staff messages with department-scoped access and audit history. This is not an emergency channel.

Then test registration/login/isolation, scheduling/QR replay protection, private downloads, payment retries and ledger approval, reminder consent and secure messaging using synthetic API and browser fixtures. Run existing Healthcare regressions afterward.

## Architecture and deployment

The public UI is `/portal/healthcare`, outside ERP identity gates. Patient-only bearer sessions are hashed at rest, expire, and stay in browser memory. Invitation credentials travel in the URL fragment and are removed immediately. Patient authentication is accepted only on the dedicated front-desk API. Staff APIs keep normal ERP membership, entitlement and exact clinical department grants. Every request rechecks patient, branch, workspace lifecycle and Healthcare operations entitlement. Existing patients are linked only through staff verification; registration does not guess patient ownership from demographics.

New tables hold independent credentials, invitation/session digests, check-in pass digests, payment attempts, reminder delivery evidence and encrypted messages. Canonical clinical records, appointments and ERP journals remain in existing tables. Private export queries expand only reviewed identity links. Patient-facing messages and exports require current purpose-specific consent.

Email uses the configured Django email backend. Configure a trusted HTTPS `FRONTEND_BASE_URL`, working email delivery, encryption keys, the existing Razorpay API credentials, and the scheduled reminder worker before live rollout. Checkout is default-off even when the platform gateway is configured. An organization-wide owner must separately verify and approve that merchant for the hospital's patient collections in the staff front desk; approval is bound to the current public key ID and requires an audit reference. Key rotation invalidates that approval. Configure `POST /api/v1/healthcare/frontdesk/payments/webhook` for the provider's signed `payment.captured` callbacks. Local tests replace only outbound email/provider transport; they never move money or contact real patients. Financial capture and ledger posting are shown separately. No SMS transport or emergency paging is implied.

Identity verification is performed by authorized hospital registration staff and confirmed by email possession; this is not government-document or biometric verification. Staff can revoke an account and all sessions. Recovery requires a new staff-verified invitation and replaces the independent patient password. Reminders provide at-least-once delivery with stable email message IDs; an email transport failure is retryable and does not claim delivery.

## Acceptance evidence

The implementation was completed before acceptance. Backend regression: 93 passing cases, including 12 front-desk cases; frontend access/navigation: 24 passing cases; `tsconfig.healthcare.json`: clean. The dedicated Chromium patient scenario completes staff invitation/email verification, patient activation, existing scheduling, one-time reception QR arrival, private report/invoice downloads, provider-confirmed payment, independent ERP receipt posting, opt-in reminder delivery/deduplication, encrypted patient/staff replies, a 390px layout and sign-out. Only provider/email transport and the ERP auth shell are synthetic; domain APIs and ledger posting are real disposable services. A complete Healthcare browser rerun is recorded in the progress report.

Browser acceptance found and fixed invitation parsing under React's repeated mount effect and the asynchronous reminder checkbox state. The fixture's reminder trigger is authenticated and CSRF-exempt only in the disposable test URL configuration. Production front-desk mutation endpoints require patient-only bearer authentication or normal staff authorization.

The final browser regression passes all 11 Healthcare scenarios. The shared finance service also reserves open online-order balances against ordinary receipts and invoice credits, and prevents cancellation of captured-payment receipt evidence; the backend acceptance case verifies those boundaries before independent ERP posting.

The staff registration selector uses `GET frontdesk-staff/access`, a paginated minimal reference/department directory for reception, administrators and patient-services staff. Patient-services messaging therefore works without granting access to encrypted clinical/contact profiles or invitation/revocation privileges. Registration lookup is included in the API permission acceptance case.

The final follow-up pass also verifies shared-finance reservation guards and the minimal PATIENT_SERVICES registration directory: all 12 patient API acceptance cases pass, the Healthcare type check remains clean, and the complete patient browser scenario passes again after those final changes. Generated Next compiler settings were restored to the verified pre-task snapshot; existing next-env changes were preserved.
