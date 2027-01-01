# CRM and Health acceptance tests

CRM (`kriyocrm`) and Health (`healthcare`) have independent pricing catalogs,
feature snapshots, subscriptions, client assignments, and payment history.
Amounts entered in Super Admin are rupees; backend amounts are integer paise.

## Direct paid-plan assignment

Open the KriyoCRM or KriyoHealth dashboard, select a client under **Assign a
product plan**, choose **Paid plan**, select the plan and billing cycle, enter a
reason, and click **Assign paid plan**. Access starts immediately and lasts for
one selected billing cycle. The configured price, currency, catalog revision,
and included features are saved as a subscription snapshot.

Existing active paid or grace-period access requires the explicit replacement
checkbox. Replacement starts a new period immediately and replaces the remaining
time. Trial access can be converted directly to paid-plan access. Changing the
client or selected plan clears the replacement checkbox.

Only Super Admin can call:

```text
POST /api/v1/admin/companies/{tenant_id}/products/{healthcare|kriyocrm}/assign
```

The JSON body accepts `plan_code`, `billing_cycle` (`MONTHLY`, `QUARTERLY`,
`SEMI_ANNUAL`, or `ANNUAL`), `reason` (8–500 characters), and optional
`replace_existing` (default `false`). The selected plan and catalog must be active
and the selected cycle must have a positive configured price. Client-supplied
prices, features, and unknown fields are rejected.

Assignment activates the paid tier without collecting money or claiming that
payment was received. It does not create a payment or paid invoice, and collected
revenue stays unchanged. MRR reflects the active plan price. The audit event
`PRODUCT_PLAN_ASSIGNED` records the actor, reason, previous access, and new snapshot.

## Offline payments and receipts

In each product dashboard, open **Payments** on the client's row. Under
**Record offline payment**, enter the amount in rupees, payment date, reference,
method and recording reason, then upload the original PDF/PNG/JPEG receipt
(maximum 10 MB). Submit **Record offline payment**.

Partial payments are supported. The remaining balance belongs to that specific
paid-plan assignment, not the current catalog price. Recording the remaining
balance marks the assignment fully paid and removes the entry form. Payment
recording never renews, extends, or otherwise changes the access period. A later
plan replacement has a new assignment and its own balance; existing payment
history and receipts remain available.

CRM and Health have separate payment histories, collection totals, receipt
numbers (`KCRM-…` and `KHLT-…`), and authenticated download routes. The client
owner/finance user can download their own product receipts from **Billing &
plan**. Receipts are uploaded evidence with a numbered payment record; this
feature does not generate a tax invoice.

The backend rejects future dates, zero/negative amounts, overpayments, duplicate
references for the same client/product, stale assignments, unsupported files,
and unauthorized users. References are case-normalized. The same reference may
be allocated separately to CRM and Health. Retrying the identical request key
returns the original payment and does not count the money twice. Collection
reporting uses the entered payment date, including the first local day of a month.

Only Super Admin can record payments:

```text
POST /api/v1/admin/products/{product}/subscriptions/{subscription_id}/offline-payments
```

The multipart fields are `assignment_id`, `request_key` (UUID), `amount_paise`,
`payment_date` (ISO date), `reference`, `payment_method`, `reason`, and `receipt`.
Payment history returns the current assignment ID, unpaid balance and local date:

```text
GET /api/v1/admin/analytics/products/{product}/subscriptions/{subscription_id}/payments
GET /api/v1/admin/products/{product}/payments/{payment_id}/receipt
GET /api/v1/standalone-products/{product}/payments/{payment_id}/receipt
```

Downloads are attachments with private/no-store headers. Files live outside
`MEDIA_ROOT`, have no public storage URLs, and use the existing private storage
backend. `PRODUCT_PAYMENTS_PRIVATE_ROOT` configures the local location; the
default is `backend/private_product_payments_documents`. S3 deployments use
`private/product_payments`. Apply migration `admin_console.0039_product_offline_receipts`
before deploying the code; it has been applied to local PostgreSQL.

Receipt uploads use the existing ClamAV INSTREAM integration. Configure a
reachable scanner with `HR_CLAMD_HOST`, `HR_CLAMD_PORT` (default `3310`), and
`HR_CLAMD_TIMEOUT_SECONDS` (default `20`), then restart the backend. Scanner
configuration was absent on the local machine during acceptance. An unavailable
scanner returns 503 without saving a payment or file; an infected file returns
400. The browser test stubs only the external scanner, while the browser, APIs,
PostgreSQL, storage, and receipt downloads run normally. Separate backend tests
verify scanner failure and rollback behavior.

An optional local Docker setup is provided in `docker-compose.receipt-scanner.yml`.
ClamAV's official container documentation recommends a 4 GB allocation. Only about
1.9 GB of host RAM was free during setup, so this service was deliberately left
stopped. After freeing sufficient memory, run:

```powershell
docker compose -f docker-compose.receipt-scanner.yml up -d
docker compose -f docker-compose.receipt-scanner.yml ps
```

Wait for the scanner's image-provided health check to report healthy. Configure
the native Windows backend environment (or project `.env`) with
`HR_CLAMD_HOST=127.0.0.1` and `HR_CLAMD_PORT=3310`, then restart it. The port is
bound only to localhost and signature databases persist in a dedicated volume.
`KRIYO_RECEIPT_SCANNER_IMAGE` can pin a reviewed ClamAV version or image digest.
Containerized backends need a scanner address reachable on their Docker network.
Stop the optional local service with:

```powershell
docker compose -f docker-compose.receipt-scanner.yml stop
```

To exercise the real scanner once it is healthy, run acceptance from a temporary
backend shell with `RUN_STANDALONE_BROWSER=1`,
`RUN_STANDALONE_BROWSER_REAL_SCANNER=1`, and `HR_CLAMD_HOST=127.0.0.1` set before
starting pytest. This disables the scanner stub. The browser report records
whether scanning was stubbed. The real-scanner variant has not been run locally
because of the memory constraint above.

Reference: [Official ClamAV container and memory guidance](https://docs.clamav.net/manual/Installing/Docker.html).

## Local PostgreSQL

The local connection failure investigated during acceptance was a sandbox TCP
restriction (Windows socket error 10013), rather than a stopped PostgreSQL service
or invalid application credentials. PostgreSQL 18 was running and reachable on
127.0.0.1:5432 when the test process had permission to use local TCP.

Run database tests in a shell permitted to connect to local PostgreSQL. Do not
change database passwords or authentication rules to work around sandbox access.
The configured PostgreSQL user needs permission to create Django's test database.
Test credentials continue to come from the existing environment configuration.

From `backend`, run:

```powershell
.\.venv\Scripts\python.exe -m pytest admin_console/test_standalone_products.py admin_console/test_standalone_assignment.py admin_console/test_offline_product_payments.py --reuse-db -q --tb=short
```

The first run applies the project's migrations and can take several minutes.
`--reuse-db` retains only the dedicated test database for subsequent runs.

For acceptance against the current model schema without replaying historical
data migrations, use a separate PostgreSQL test database:

```powershell
$env:POSTGRES_DB = 'kriyopay_standalone_acceptance'
$env:RUN_STANDALONE_BROWSER = '1'
.\.venv\Scripts\python.exe -m pytest admin_console/test_standalone_products.py admin_console/test_standalone_assignment.py admin_console/test_offline_product_payments.py admin_console/test_standalone_browser.py --reuse-db --no-migrations -q --tb=short
Remove-Item Env:POSTGRES_DB, Env:RUN_STANDALONE_BROWSER
```

Django prefixes this database name with `test_`. This validates application
behavior against PostgreSQL; migration replay is a separate check. Run the
command in a temporary shell so existing environment values are preserved.

## Real browser acceptance

Install the frontend dependencies and Chrome first. From `backend`, run:

```powershell
$env:RUN_STANDALONE_BROWSER = '1'
.\.venv\Scripts\python.exe -m pytest admin_console/test_standalone_browser.py --reuse-db -q --tb=short
Remove-Item Env:RUN_STANDALONE_BROWSER
```

Set `PLAYWRIGHT_CHANNEL=msedge` to use installed Edge instead of Chrome.
The opt-in test starts Django's live test server and an isolated Next development
server. It uses the PostgreSQL test database, temporary test users, and real API
requests. API responses are not mocked. Test authentication tokens are passed to
the browser runner through stdin and are not written to the report.

The test saves separate CRM and Health plans through Super Admin, selects included
features, checks rupee-to-paise conversion, assigns both plans to a client, verifies
the client's billing and feature access, checks excluded-feature API denial, and
confirms audit records and persisted subscriptions. It also assigns annual CRM
and quarterly Health plans directly to a separate new client, checks replacement
confirmation, verifies allowed and excluded product APIs and client billing, and
checks that assignment alone did not create payments or collected revenue. The
test then records two offline installments per product,
checks retry protection, downloads each original receipt as Super Admin and the
client, verifies payment dates and separate collection totals, and confirms that
recording money did not extend access. Next and Chrome are stopped
when the test finishes. Local screenshots and the Next log are written under
`.dev-runtime/standalone-live/`.
The same directory contains `acceptance.json`, which records the last browser
run's result without authentication tokens.

Payment-gateway calls are mocked only in the backend checkout tests. Browser
acceptance grants trials, directly assigns paid tiers, and records simulated
offline payments in its isolated test database. It does not create real gateway
orders or charge money.

## Verified results

- Local PostgreSQL connectivity and Django database-aware system check passed.
- Full historical migration replay completed; the updated product suite then
  passed all 99 product, paid-assignment and offline-payment tests against that migrated PostgreSQL test database,
  including access expiry, private receipt downloads, duplicate retries and scanner failures.
- Real Chrome acceptance passed for both products, including client search,
  assignment, permitted and excluded product APIs, client billing, and decimal prices.
- TypeScript and all 15 focused frontend tests passed, covering paid/trial
  assignment and offline recording for each product.
