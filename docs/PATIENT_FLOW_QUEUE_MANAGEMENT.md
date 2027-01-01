# Patient Flow and Queue Management

## Implementation plan

Implement all five features before acceptance:

1. Define department/practitioner queues and daily sequential tokens. Reuse existing ARRIVED appointments; reception QR/manual arrival automatically issues a token when an active matching queue exists. Explicit issuance is idempotent and supports already-arrived registrations. Preserve one active queue visit per appointment and per patient identity group.
2. Provide polling live department boards with WAITING, CALLED, IN_CONSULTATION, COMPLETED, SKIPPED, CANCELLED and TRANSFERRED states. Record immutable events and versioned transitions. Pausing prevents new calls/starts while retaining the waiting list.
3. Add an assigned-doctor console: call next, recall, start, finish, skip/restore, pause/resume and transfer to another practitioner queue in the same department. Reuse existing OPD encounters and appointment completion. Consultation completion does not imply clinical discharge or billing clearance. Department changes continue through the existing care-transfer workflow; this increment does not silently move patient or signed clinical records between departments.
4. Add single-queue read-only kiosk credentials with rotation, expiry and revocation. Public screens release only token, room, state, waiting count and paused status. Add patient-only owned queue status to the existing front desk. Poll every five seconds and clear stale public data on errors. Never show names, patient IDs, appointment references, practitioner identities or clinical priority on public screens.
5. Add department/date-scoped waiting-time and consultation-duration reports and CSV/PDF exports through the existing exporter. Compute actual durations from immutable workflow timestamps, not predicted waits or clinical scoring. Retain transfer segments and skipped visits in operational counts.

Then run API acceptance, permission/identity/consent tests, migration application, Healthcare TypeScript/access tests and real Django-backed Chromium workflows for reception, doctors, patient status, public display, transfer and report exports. Run existing Healthcare regressions after implementation and fix failures.

## Boundaries

Queues serve routine outpatient visits. Emergency triage remains the existing separately authorized clinical workflow. Tokens are operational identifiers; they never determine clinical priority. Current workspace entitlement/lifecycle, branch/department scope, patient identity/consent and licensed practitioner identity are checked on every sensitive transition. Only the assigned practitioner starts/completes consultations. A doctor may not serve concurrent tickets across queues, and a patient may not hold concurrent active queue visits across reviewed aliases.

Branch locks serialize issuance, transfers, appointment completion/cancellation and doctor actions. Database uniqueness constraints protect daily numbers and active appointment/patient/practitioner allocations. Daily numbering uses the configured hospital timezone. Cross-midnight visits remain visible until resolved; kiosk screens show active calls only, without a patient list.

Existing appointment mutations cannot bypass an active consultation; encounter discharge/department transfer must resolve active queue work. New OPD encounters use the same admission validator as the administration API; ambiguous existing encounters require an explicit selection. Existing signed records, medications, inventory and ERP finance remain authoritative.

Staff route: `/healthcare/flow`. Patient status: `/portal/healthcare`, Appointments tab. Read-only screen: `/portal/healthcare/queue-display`, with the kiosk credential in the URL fragment and memory only. Kiosk links expire after 24 hours and require an authorized administrator to rotate/revoke. Public labels must be neutral room identifiers and contain no patient information.

## Acceptance evidence

Implementation was completed before acceptance. The backend regression now passes 104 cases, including 11 dedicated queue cases, and all 24 frontend access/navigation cases pass. The checked-in Healthcare TypeScript configuration is clean. Actual migration `0022` applied successfully to the disposable SQLite migration database, and migration generation reports no remaining Healthcare model changes.

The dedicated Chromium queue journey passes real Django scheduling/arrival/encounter/queue services: two administrator-configured queues, separate patient sign-in and booking, reception QR token issuance, owned patient status, FIFO call/recall, pause/resume, token-only kiosk polling, existing encounter reuse, practitioner transfer, second doctor start/finish, event history, CSV/PDF downloads, a 390px viewport, and display revocation. The full existing Healthcare browser regression is recorded in the progress report after completion. Browser acceptance found and fixed immediate follow-up actions using stale versions and historical reads incorrectly requiring an appointment to remain ARRIVED. Polling retains edits, waits for mutation refreshes, and has separate patient read throttling.

All data is synthetic. The auth shell is a test fixture; domain APIs are real disposable services. Production PostgreSQL locking/concurrency, hardware/network load, deployment migration and clinical/operational sign-off remain outside local acceptance.

The final complete Healthcare Chromium regression passes **all 12 scenarios**. Backend regression: **104 passed**; frontend access/navigation: **24 passed**; Healthcare TypeScript: clean. The queue implementation and prior scheduling, billing, insurance, asset, contract, front-desk and hospital flows remain covered by the completed regression pass.
