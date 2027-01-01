import { expect, ownerEmail, submitLogin, test } from "./fixtures";

test("downloads a large tenant archive from the existing Admin Console", async ({ page, api }) => {
  const tenant = "b02e7f05-51e5-48cb-8486-367887c02821";
  const job = {
    id: "archive-1",
    tenant_id: tenant,
    status: "COMMITTED",
    expires_at: "2027-01-01T00:00:00Z",
    includes_files: true,
  };
  api.reply("/admin/auth/me", {
    email: "archive@example.invalid",
    role: "SUPER_ADMIN",
    capabilities: ["data.export"],
  });
  api.reply("/platform/exports", { count: 0, results: [] });
  api.reply("/platform/tenant-archives", { results: [] });
  api.reply("/platform/tenant-archives", job, { method: "POST", status: 202 });
  api.reply("/platform/tenant-archives/archive-1", {
    ...job,
    status: "COMPLETED",
    datasets: 459,
    size_bytes: 29 * 1024 ** 2,
    file_counts: { included: 10, omitted: 1 },
  });
  api.reply("/platform/tenant-archives/archive-1/ticket", { ticket: "one-time-fixture" }, { method: "POST" });
  await page.addInitScript(() => {
    HTMLFormElement.prototype.submit = function () {
      document.documentElement.dataset.archiveDownload =
        `${this.method} ${new URL(this.action).pathname} ${new FormData(this).get("ticket")}`;
    };
  });
  await page.goto("/admin-console/tools/exports");
  await expect(page.getByRole("navigation", { name: "Admin navigation" })).toBeVisible();
  await page.getByLabel("Tenant ID for accounting export").fill(tenant);
  await page.getByLabel("Accounting recovery justification").fill("Approve full tenant backup archive");
  await page.getByLabel("I authorize this export of tenant records").check();
  const queued = page.waitForRequest((request) => request.url().endsWith("/tenant-archives") && request.method() === "POST");
  await page.getByRole("button", { name: "Create tenant ERP archive" }).click();
  expect((await queued).postDataJSON()).toMatchObject({ tenant_id: tenant, include_files: true, confirm: true });
  await expect(page.getByText(/Archive ready.*29.0 MiB.*1 files omitted/)).toBeVisible();
  await page.getByRole("button", { name: "Download tenant ERP ZIP" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-archive-download",
    "post /api/v1/platform/tenant-archives/archive-1/download one-time-fixture");
});

test.beforeEach(async ({ api, page }) => {
  api.reply("/platform/monitoring", {
    status: "NOT_CONFIGURED",
    metrics: {},
    module_requests: [],
  });
  await page.addInitScript(() =>
    localStorage.setItem("kriyo_browser_session_active", "1"),
  );
  api.reply(
    "/admin/auth/mfa/verify",
    {
      browser_session: true,
      access: "platform-test-access",
      role: "SUPER_ADMIN",
    },
    { method: "POST" },
  );
  api.reply(
    "/auth/refresh",
    { browser_session: true, access: "platform-test-access" },
    { method: "POST" },
  );
});

test("previews and confirms a ZIP archive selection in the existing Admin Console", async ({ page, api }) => {
  const tenant = "b02e7f05-51e5-48cb-8486-367887c02821";
  const vendor = "e3f3c799-47dc-4ac9-9526-f4e27dea0773";
  const expires = "2027-01-01T00:00:00Z";
  const stage = "/platform/archive-restore-sources";
  const projection = `${stage}/zip-source/selection`;
  api.reply("/admin/auth/me", {
    email: "zip-restore@example.invalid", role: "SUPER_ADMIN", capabilities: ["data.export", "data.restore"],
  });
  api.reply("/platform/exports", { count: 0, results: [] });
  api.reply("/platform/tenant-archives", { results: [{
    id: "large-archive", status: "COMPLETED", expires_at: expires, includes_files: true,
    datasets: 466, size_bytes: 30 * 1024 ** 2, file_counts: { included: 2, omitted: 0 },
  }] });
  const source = { id: "zip-source", scope: "tenant_zip_archive", status: "COMMITTED", expires_at: expires };
  api.reply(stage, source, { method: "POST", status: 202 });
  api.reply(`${stage}/zip-source`, { ...source, status: "COMPLETED" });
  api.reply(projection, { id: "selected-records", status: "COMMITTED" }, { method: "POST", status: 202 });
  api.reply(`${projection}/selected-records`, { id: "selected-records", status: "COMPLETED" });
  const business = "/platform/tenant-business-restore";
  const review = {
    fingerprint: "reviewed-zip-selection", vendor_count: 1, purchase_order_count: 0,
    line_count: 0, document_count: 0, company_count: 0, branch_count: 0,
  };
  api.reply(business, review, { method: "POST" });
  await page.goto("/admin-console/tools/exports");
  await page.getByLabel("Tenant ID for accounting export").fill(tenant);
  await page.getByLabel("Accounting recovery justification").fill("Recover reviewed vendor from ZIP");
  const opened = page.waitForRequest((request) => request.url().endsWith(stage) && request.method() === "POST");
  await page.getByRole("button", { name: "Use archive for selective restore" }).click();
  expect((await opened).postDataJSON()).toMatchObject({ tenant_id: tenant, archive_id: "large-archive" });
  await expect(page.getByText(/ZIP manifest verified/)).toBeVisible();
  await page.getByLabel("Vendor IDs to restore").fill(vendor);
  await expect(page.getByRole("button", { name: "Confirm selected business restore" })).toHaveCount(0);
  const selected = page.waitForRequest((request) => request.url().endsWith(projection) && request.method() === "POST");
  await page.getByRole("button", { name: "Preview selected business records" }).click();
  expect((await selected).postDataJSON()).toMatchObject({ kind: "business", selection: { vendor_ids: [vendor] } });
  await expect(page.getByText(/Ready to restore · 1 vendors/)).toBeVisible();
  api.reply(business, { ...review, restored: true }, { method: "POST" });
  const confirmed = page.waitForRequest((request) => request.url().endsWith(business) && request.method() === "POST");
  await page.getByRole("button", { name: "Confirm selected business restore" }).click();
  expect((await confirmed).postDataJSON()).toMatchObject({
    export_id: "selected-records", vendor_ids: [vendor], fingerprint: "reviewed-zip-selection", confirm: true,
  });
  await expect(page.getByText(/Restored · 1 vendors/)).toBeVisible();
});

test("requires justification before submitting an application definition", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    email: "staff@example.invalid",
    role: "ADMIN",
    capabilities: ["applications.read", "applications.manage"],
  });
  const application = {
    key: "crm",
    name: "Customer relations",
    version: "1.0",
    release_status: "STABLE",
    dependencies: [],
    required_permissions: [],
    configuration_schema: {},
  };
  api.reply("/platform/applications", { count: 1, results: [application] });
  api.reply("/platform/applications/crm", application, { method: "PUT" });
  await page.goto("/admin-console/tools/applications");
  await page.getByRole("button", { name: "Configure", exact: true }).click();
  const confirm = page.getByRole("button", {
    name: "Confirm application change",
  });
  await expect(confirm).toBeDisabled();
  await page
    .getByLabel("Change justification")
    .fill("Reviewed application schema release");
  const mutation = page.waitForRequest(
    (request) =>
      request.url().includes("/platform/applications/crm") &&
      request.method() === "PUT",
  );
  await confirm.click();
  expect((await mutation).postDataJSON()).toMatchObject({
    version: "1.0",
    reason: "Reviewed application schema release",
  });
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("confirms typed maintenance settings without stringifying the value", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    email: "staff@example.invalid",
    role: "SUPER_ADMIN",
    capabilities: ["settings.read", "settings.manage"],
  });
  api.reply("/platform/settings", { maintenance_mode: false });
  api.reply(
    "/platform/settings",
    { key: "maintenance_mode", value: true },
    { method: "PATCH" },
  );
  await page.goto("/admin-console/tools/settings");
  await page.getByRole("combobox", { name: "Setting", exact: true }).click();
  await page.getByRole("option", { name: "maintenance mode" }).click();
  await page.getByRole("switch", { name: "maintenance mode" }).check();
  await page.getByRole("button", { name: "Review setting change" }).click();
  await expect(
    page.getByRole("button", { name: "Confirm setting change" }),
  ).toBeDisabled();
  await page
    .getByLabel("Setting change justification")
    .fill("Scheduled maintenance window");
  const mutation = page.waitForRequest(
    (request) =>
      request.url().includes("/platform/settings") &&
      request.method() === "PATCH",
  );
  await page.getByRole("button", { name: "Confirm setting change" }).click();
  expect((await mutation).postDataJSON()).toMatchObject({
    key: "maintenance_mode",
    value: true,
  });
});

test("renders support articles without exposing write controls to a reader", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    email: "staff@example.invalid",
    role: "SUPPORT",
    capabilities: ["support.read"],
  });
  api.reply("/platform/support-articles", {
    count: 1,
    results: [
      {
        id: "article-1",
        title: "Reviewed setup instructions",
        category: "SETUP",
        body: "Contact your organization owner.",
        published: true,
      },
    ],
  });
  await page.goto("/admin-console/tools/knowledge");
  await expect(page.getByText("Reviewed setup instructions")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Create help article" }),
  ).toHaveCount(0);
});

test("opens the existing Administration dashboard and its company tools from legacy links", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    email: "staff@example.invalid",
    role: "SUPER_ADMIN",
    capabilities: [
      "overview.read",
      "organizations.read",
      "applications.read",
      "support.request",
    ],
  });
  api.reply("/platform/overview", {
    organizations: 12,
    registered_users: 31,
    active: 8,
    trial: 3,
    suspended: 1,
    as_of: "2026-12-29T12:00:00Z",
  });
  api.reply("/platform/organizations", {
    count: 1,
    results: [
      {
        id: "organization-1",
        name: "Platform Test Organization",
        workspace_key: "platform-test",
        status: "ACTIVE",
        created_at: "2026-12-29",
      },
    ],
  });
  await page.goto("/super-admin");
  await expect(page).toHaveURL(/\/admin-console$/);
  await expect(
    page.getByRole("heading", { name: "Your business, at a glance." }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Customer activity" }),
  ).toBeVisible();
  await expect(page.getByText("31", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("navigation", { name: "Admin navigation" }),
  ).toBeVisible();
  await expect(
    page.getByRole("navigation", { name: "Workspace navigation" }),
  ).toHaveCount(0);
  await page
    .getByRole("link", { name: "Company lifecycle", exact: true })
    .click();
  await expect(page).toHaveURL(/\/admin-console\/tools\/organizations$/);
  await expect(
    page.getByRole("table", { name: "Organizations" }),
  ).toBeVisible();
  await expect(page.getByText("Platform Test Organization")).toBeVisible();
});

test("blocks direct navigation to an unassigned platform capability", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    email: "staff@example.invalid",
    role: "READ_ONLY",
    capabilities: ["overview.read"],
  });
  await page.goto("/super-admin/access");
  await expect(page).toHaveURL(/\/admin-console\/tools\/access$/);
  await expect(
    page.getByText(
      "Your staff role does not have access to this administration page.",
    ),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Staff capabilities" }),
  ).toHaveCount(0);
});

test("shows a denied staff verification without rendering platform data", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", { detail: "MFA required" }, { status: 403 });
  await page.goto("/super-admin");
  await expect(page.getByText("MFA required")).toBeVisible();
  await expect(
    page.getByRole("navigation", { name: "Admin navigation" }),
  ).toHaveCount(0);
});

test("keeps organization drill-downs scoped and confirms an operational hold", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    email: "staff@example.invalid",
    role: "ADMIN",
    capabilities: ["organizations.read", "organizations.manage", "usage.read"],
  });
  api.reply("/platform/organizations/organization-1", {
    id: "organization-1",
    name: "Scoped organization",
    workspace_key: "scoped",
    users: 2,
    branches: 1,
    subscription: {
      id: "subscription-1",
      status: "TRIAL",
      plan: null,
      trial_ends_at: null,
      current_period_end: null,
    },
  });
  api.reply("/platform/usage", { count: 0, results: [] });
  api.reply("/platform/usage-reservations", { count: 0, results: [] });
  api.reply("/platform/organizations/organization-1/resource-budgets", {
    actual: {},
    limits: {},
    scope: {},
  });
  api.reply(
    "/platform/organizations/organization-1/lifecycle",
    { status: "SUSPENDED" },
    { method: "POST" },
  );
  await page.goto(
    "/admin-console/tools/organization?organization=organization-1",
  );
  await expect(
    page.getByRole("heading", { name: "Scoped organization" }),
  ).toBeVisible();
  const usage = page.waitForRequest(
    (request) =>
      request.url().includes("/platform/usage?") &&
      new URL(request.url()).searchParams.get("tenant_id") === "organization-1",
  );
  await page.getByRole("tab", { name: "Usage", exact: true }).click();
  await usage;
  await expect(page.getByText("No records found.")).toBeVisible();
  await page.getByRole("tab", { name: "Overview", exact: true }).click();
  await page
    .getByRole("button", { name: "Review organization suspension" })
    .click();
  await expect(
    page.getByRole("button", { name: "Confirm organization change" }),
  ).toBeDisabled();
  await page
    .getByLabel("Organization action justification")
    .fill("Review operational incident hold");
  const mutation = page.waitForRequest(
    (request) =>
      request.url().includes("/organization-1/lifecycle") &&
      request.method() === "POST",
  );
  await page
    .getByRole("button", { name: "Confirm organization change" })
    .click();
  expect((await mutation).postDataJSON()).toMatchObject({
    expected_status: "TRIAL",
    confirm: true,
    action: "suspend",
  });
});

test("edits an organization profile through the lifecycle tab with its current revision", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    email: "staff@example.invalid",
    role: "ADMIN",
    capabilities: ["organizations.read", "organizations.manage"],
  });
  api.reply("/platform/organizations/organization-1", {
    id: "organization-1",
    name: "Lifecycle customer",
    workspace_key: "lifecycle",
    users: 1,
    branches: 1,
    subscription: null,
  });
  const profile = {
    id: "organization-1",
    name: "Lifecycle customer",
    workspace_key: "lifecycle",
    archived: false,
    revision: 4,
    verification_status: "PENDING",
    verification_reference: "",
    retention_days: 365,
    legal_hold: false,
    profile: {
      industry: "Logistics",
      currency: "USD",
      timezone: "UTC",
      language: "en",
      contact_email: "owner@example.invalid",
      phone: "",
      city: "",
      state: "",
      gstin: "",
    },
  };
  api.reply("/platform/organizations/organization-1/profile", profile);
  api.reply(
    "/platform/organizations/organization-1/profile",
    { ...profile, revision: 5 },
    { method: "PUT" },
  );
  api.reply("/platform/organizations/organization-1/branding", {});
  api.reply("/platform/organizations/organization-1/domain", {});
  api.reply("/platform/organizations/organization-1/offboarding", {
    count: 0,
    results: [],
  });
  await page.goto(
    "/admin-console/tools/organization?organization=organization-1",
  );
  await page.getByRole("tab", { name: "Onboarding and lifecycle" }).click();
  await page.getByRole("button", { name: "Edit organization profile" }).click();
  await expect(
    page.getByRole("button", { name: "Confirm lifecycle change" }),
  ).toBeDisabled();
  await page
    .getByLabel("Organization name", { exact: true })
    .fill("Reviewed lifecycle customer");
  await page
    .getByLabel("Lifecycle change justification")
    .fill("Reviewed customer identity details");
  const mutation = page.waitForRequest(
    (request) =>
      request.url().includes("/organization-1/profile") &&
      request.method() === "PUT",
  );
  await page.getByRole("button", { name: "Confirm lifecycle change" }).click();
  expect((await mutation).postDataJSON()).toMatchObject({
    revision: 4,
    name: "Reviewed lifecycle customer",
    currency: "USD",
  });
});

test("confirms a globally enforced integration policy with a typed rate", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    email: "staff@example.invalid",
    role: "SUPER_ADMIN",
    capabilities: ["integrations.read", "integrations.manage"],
  });
  api.reply("/platform/integration-providers", {
    results: [
      {
        provider: "erp.ERPNEXT",
        name: "ERPNext",
        revision: 3,
        available: true,
        requests_per_minute: 0,
        effective: { available: true, requests_per_minute: 0 },
        configuration_present: true,
        secret_fields: ["api_key", "api_secret"],
        connection_count: 0,
        limited_calls_24h: null,
      },
    ],
    other_sources: [],
  });
  for (const path of [
    "integrations",
    "integration-sync-runs",
    "integration-webhook-deliveries",
    "integration-uncertain-writes",
  ])
    api.reply(`/platform/${path}`, { count: 0, results: [] });
  api.reply(
    "/platform/integration-providers",
    { revision: 4 },
    { method: "PUT" },
  );
  await page.goto("/admin-console/tools/integrations");
  await page.getByRole("button", { name: "Edit provider policy" }).click();
  await page.getByRole("switch", { name: "Provider available" }).uncheck();
  await page.getByLabel("Requests per minute (0 means unlimited)").fill("25");
  await expect(
    page.getByRole("button", { name: "Confirm integration change" }),
  ).toBeDisabled();
  await page
    .getByLabel("Integration change justification")
    .fill("Restrict approved integration provider");
  const mutation = page.waitForRequest(
    (request) =>
      request.url().includes("/platform/integration-providers") &&
      request.method() === "PUT",
  );
  await page
    .getByRole("button", { name: "Confirm integration change" })
    .click();
  expect((await mutation).postDataJSON()).toMatchObject({
    revision: 3,
    available: false,
    requests_per_minute: 25,
    tenant_id: null,
    confirm: true,
  });
});

test("requires provider evidence before releasing uncertain AI capacity", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    email: "staff@example.invalid",
    role: "SUPER_ADMIN",
    capabilities: ["usage.read", "usage.manage"],
  });
  api.reply("/platform/usage", { count: 0, results: [] });
  api.reply("/platform/usage-reservations", {
    count: 1,
    results: [
      {
        id: "reservation-1",
        tenant_id: "organization-1",
        status: "UNCERTAIN",
        capacity: 5000,
        actual_quantity: null,
        created_at: "2026-12-30T12:00:00Z",
        period_start: "2026-12-01",
      },
    ],
  });
  api.reply(
    "/platform/usage-reservations",
    { status: "SETTLED" },
    { method: "POST" },
  );
  await page.goto("/admin-console/tools/usage");
  await page.getByRole("button", { name: "Reconcile measured usage" }).click();
  await page.getByLabel("Measured token quantity").fill("30");
  await page
    .getByLabel("Usage reconciliation justification")
    .fill("Review provider usage statement");
  await expect(
    page.getByRole("button", { name: "Confirm measured usage" }),
  ).toBeDisabled();
  await page
    .getByLabel("Provider usage evidence reference")
    .fill("reviewed-provider-statement");
  const mutation = page.waitForRequest(
    (request) =>
      request.url().includes("/platform/usage-reservations") &&
      request.method() === "POST",
  );
  await page.getByRole("button", { name: "Confirm measured usage" }).click();
  expect((await mutation).postDataJSON()).toMatchObject({
    reservation_id: "reservation-1",
    actual_quantity: 30,
    confirm: true,
  });
});

test("schedules a published renewal version without starting a payment", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    email: "staff@example.invalid",
    role: "BILLING_ADMIN",
    capabilities: ["organizations.read", "billing.read", "billing.manage"],
  });
  api.reply("/platform/organizations/organization-1", {
    id: "organization-1",
    name: "Renewal customer",
    workspace_key: "renewal",
    users: 1,
    branches: 1,
    subscription: {
      id: "subscription-1",
      status: "ACTIVE",
      current_period_end: "2027-02-01T00:00:00Z",
      trial_ends_at: null,
      plan: "Original plan",
    },
  });
  api.reply("/platform/organizations/organization-1/subscription-transitions", {
    count: 0,
    results: [],
  });
  api.reply(
    "/platform/organizations/organization-1/subscription-transitions",
    { status: "SCHEDULED" },
    { method: "POST" },
  );
  api.reply("/platform/plans", {
    count: 1,
    results: [{ id: "plan-1", name: "Target plan", active: true }],
  });
  api.reply("/platform/plans/plan-1/versions", {
    count: 1,
    results: [
      {
        id: 2,
        number: 2,
        definition: {
          name: "Target plan",
          currency: "USD",
          monthly_price: 5600,
        },
      },
    ],
  });
  await page.goto(
    "/admin-console/tools/organization?organization=organization-1",
  );
  await page.getByRole("tab", { name: "Subscription", exact: true }).click();
  await page
    .getByRole("button", { name: "Schedule versioned contract change" })
    .click();
  await page.getByRole("combobox", { name: "Target plan" }).click();
  await page.getByRole("option", { name: "Target plan" }).click();
  await page
    .getByRole("combobox", { name: "Published contract version" })
    .click();
  await page.getByRole("option", { name: /Version 2/ }).click();
  await expect(
    page.getByRole("button", { name: "Confirm subscription action" }),
  ).toBeDisabled();
  await page
    .getByLabel("Subscription change justification")
    .fill("Review renewal contract transition");
  const mutation = page.waitForRequest(
    (request) =>
      request.url().includes("/subscription-transitions") &&
      request.method() === "POST",
  );
  await page
    .getByRole("button", { name: "Confirm subscription action" })
    .click();
  expect((await mutation).postDataJSON()).toMatchObject({
    target_version_id: 2,
    subscription_id: "subscription-1",
    billing_cycle: "MONTHLY",
    confirm: true,
  });
});

test("creates an organization branch only after reviewing its justification", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    email: "staff@example.invalid",
    role: "ADMIN",
    capabilities: ["organizations.read", "organizations.manage"],
  });
  api.reply("/platform/organizations/organization-1/legal-companies", {
    count: 0,
    results: [],
    organization_archived: false,
  });
  api.reply("/platform/organizations/organization-1/structure", {
    count: 0,
    results: [],
    organization_archived: false,
  });
  api.reply(
    "/platform/organizations/organization-1/structure",
    { id: "branch-1" },
    { method: "POST" },
  );
  await page.goto("/admin-console/tools/structure?organization=organization-1");
  await page
    .getByRole("button", { name: "Create organization branch" })
    .click();
  await page.getByLabel("Branch name").fill("Reviewed branch");
  await page.getByLabel("Branch code").fill("reviewed");
  await expect(
    page.getByRole("button", { name: "Confirm structure change" }),
  ).toBeDisabled();
  await page
    .getByLabel("Structure change justification")
    .fill("Register reviewed organization branch");
  const mutation = page.waitForRequest(
    (request) =>
      request.url().includes("/organization-1/structure") &&
      request.method() === "POST",
  );
  await page.getByRole("button", { name: "Confirm structure change" }).click();
  expect((await mutation).postDataJSON()).toMatchObject({
    name: "Reviewed branch",
    code: "reviewed",
    company_id: null,
    active: true,
  });
});

test("lets an archived customer owner sign in and authorize without an active workspace", async ({
  page,
  api,
}) => {
  api.reply(
    "/auth/login",
    {
      account_type: "USER",
      browser_session: true,
      access: "owner-approval-test-access",
      role: "OWNER",
    },
    { method: "POST" },
  );
  api.reply("/auth/workspaces", []);
  api.reply("/support/offboarding", {
    count: 1,
    results: [
      {
        id: "offboarding-1",
        status: "REQUESTED",
        created_at: "2026-12-30",
        reason: "Customer requested planned closure",
      },
    ],
  });
  api.reply(
    "/support/offboarding",
    { status: "AUTHORIZED" },
    { method: "POST" },
  );
  const workspaces: string[] = [];
  page.on("request", (request) => {
    if (new URL(request.url()).pathname.endsWith("/auth/workspaces"))
      workspaces.push(request.url());
  });
  const destination = "/organization-approvals?organization=organization-1";
  await page.goto(`/login?next=${encodeURIComponent(destination)}`);
  await page.getByLabel("Work email").fill("owner@example.invalid");
  await page.getByLabel("Password", { exact: true }).fill("BrowserTest!2026");
  await page
    .getByRole("button", { name: "Sign in to your workspace", exact: true })
    .click();
  await expect(page).toHaveURL(
    /\/organization-approvals\?organization=organization-1/,
  );
  await expect(
    page.getByRole("heading", { name: "Customer organization approvals" }),
  ).toBeVisible();
  await expect(
    page.getByRole("navigation", { name: "Workspace navigation" }),
  ).toHaveCount(0);
  await page
    .getByRole("button", { name: "Review offboarding request" })
    .click();
  const mutation = page.waitForRequest(
    (request) =>
      request
        .url()
        .includes("/support/offboarding?organization_id=organization-1") &&
      request.method() === "POST",
  );
  await page.getByRole("button", { name: "Authorize archival" }).click();
  expect((await mutation).postDataJSON()).toEqual({
    workflow_id: "offboarding-1",
    approve: true,
  });
  expect(workspaces).toEqual([]);
});

test("reviews a privacy case with its current revision and identity evidence", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    capabilities: ["privacy.read", "privacy.manage"],
    email: "privacy@example.invalid",
    role: "SECURITY_ADMIN",
  });
  api.reply("/platform/privacy-requests", {
    count: 1,
    results: [
      {
        id: "case-1",
        tenant_id: "organization-1",
        request_type: "ACCESS",
        status: "PENDING",
        revision: 7,
        due_at: "2027-01-10",
        identity_verified: false,
      },
    ],
  });
  api.reply(
    "/platform/privacy-requests/case-1",
    { status: "IN_PROGRESS" },
    { method: "PATCH" },
  );
  await page.goto("/admin-console/tools/privacy");
  await page.getByRole("button", { name: "Review privacy case" }).click();
  await expect(
    page.getByRole("button", { name: "Confirm reviewed privacy action" }),
  ).toBeDisabled();
  await page
    .getByLabel("Reviewed identity evidence reference")
    .fill("reviewed-subject-reference");
  await page
    .getByLabel("Privacy decision justification")
    .fill("Validate independent subject identity evidence");
  const mutation = page.waitForRequest(
    (request) =>
      request.url().includes("/privacy-requests/case-1") &&
      request.method() === "PATCH",
  );
  await page
    .getByRole("button", { name: "Confirm reviewed privacy action" })
    .click();
  expect((await mutation).postDataJSON()).toMatchObject({
    revision: 7,
    status: "IN_PROGRESS",
    confirm: true,
  });
});

test("enables only a reviewed in-app lifecycle template", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    capabilities: ["notifications.read", "notifications.manage"],
    email: "notifications@example.invalid",
    role: "SUPER_ADMIN",
  });
  api.reply("/platform/notification-templates", [
    {
      key: "trial-ending",
      title: "Trial ending",
      body: "Ends on ${deadline}",
      enabled: false,
      updated_at: null,
      channel: "IN_APP",
    },
  ]);
  api.reply("/platform/notification-deliveries", { count: 0, results: [] });
  api.reply(
    "/platform/notification-templates",
    { key: "trial-ending" },
    { method: "PUT" },
  );
  await page.goto("/admin-console/tools/notification-templates");
  await page
    .getByRole("button", { name: "Review trial-ending template" })
    .click();
  await page.getByLabel("Enable scheduled lifecycle notice").check();
  await page
    .getByLabel("Template review justification")
    .fill("Approve customer-facing trial reminder text");
  const mutation = page.waitForRequest(
    (request) =>
      request.url().includes("/notification-templates") &&
      request.method() === "PUT",
  );
  await page
    .getByRole("button", { name: "Confirm reviewed notification template" })
    .click();
  expect((await mutation).postDataJSON()).toMatchObject({
    enabled: true,
    confirm: true,
    expected_updated_at: null,
  });
});

test("pages older support replies and scans a private customer attachment", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    capabilities: ["support.read", "support.manage"],
    email: "support@example.invalid",
    role: "SUPPORT",
  });
  api.reply("/platform/support-assignees", []);
  api.reply("/platform/support-slas", []);
  const ticket = {
    id: "ticket-1",
    subject: "Support evidence",
    status: "OPEN",
    priority: "NORMAL",
    tenant_id: "organization-1",
  };
  api.reply("/platform/tickets", { count: 1, results: [ticket] });
  api.reply("/platform/tickets/ticket-1", {
    ...ticket,
    messages: [
      { id: 2, body: "Recent support reply", created_at: "2026-12-30" },
    ],
    messages_next_cursor: "older-cursor",
    events: [],
  });
  api.reply("/platform/tickets/ticket-1/attachments", {
    count: 0,
    results: [],
  });
  api.reply(
    "/platform/tickets/ticket-1/attachments",
    { id: "attachment-1" },
    { method: "POST" },
  );
  await page.goto("/admin-console/tools/tickets");
  await page.getByRole("button", { name: "Open conversation" }).click();
  await expect(page.getByText("Recent support reply")).toBeVisible();
  api.reply("/platform/tickets/ticket-1", {
    ...ticket,
    messages: [
      { id: 1, body: "Older support reply", created_at: "2026-12-29" },
    ],
    messages_next_cursor: null,
    events: [],
  });
  await page.getByRole("button", { name: "Load older messages" }).click();
  await expect(page.getByText("Older support reply")).toBeVisible();
  await expect(page.getByText("Recent support reply")).toBeVisible();
  await page.getByLabel("Support attachment file").setInputFiles({
    name: "evidence.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.7 synthetic browser evidence"),
  });
  const upload = page.waitForRequest(
    (request) =>
      request.url().includes("/ticket-1/attachments") &&
      request.method() === "POST",
  );
  await page
    .getByRole("button", { name: "Scan and upload attachment" })
    .click();
  expect((await upload).headers()["content-type"]).toContain(
    "multipart/form-data",
  );
});

test("previews a selective accounting restore before committing the reviewed scope", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    email: "recovery@example.invalid",
    role: "SUPER_ADMIN",
    capabilities: ["data.export", "data.restore"],
  });
  api.reply("/platform/exports", { count: 0, results: [] });
  api.reply(
    "/platform/accounting-exports",
    { id: "books-export-1", expires_at: "2027-01-01T00:00:00Z" },
    { method: "POST" },
  );
  const preview = {
    account_count: 3,
    period_count: 0,
    fingerprint: "reviewed-preview",
  };
  api.reply("/platform/accounting-setup-restore", preview, { method: "POST" });
  await page.goto("/admin-console/tools/exports");
  await page
    .getByLabel("Tenant ID for accounting export")
    .fill("organization-1");
  await page
    .getByLabel("Accounting recovery justification")
    .fill("Review the example company chart recovery");
  await page.getByLabel("I authorize this export of tenant records").check();
  await page
    .getByRole("button", { name: "Create accounting snapshot" })
    .click();
  await page.getByLabel("Source company ID from snapshot").fill("source-1");
  await page.getByLabel("Target company ID in this tenant").fill("target-1");
  await page.getByLabel("Restore fiscal calendar").uncheck();
  await expect(
    page.getByRole("button", { name: "Confirm setup restore" }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Preview setup restore" }).click();
  await expect(
    page.getByText("Ready to restore · 3 accounts · 0 periods"),
  ).toBeVisible();
  api.reply(
    "/platform/accounting-setup-restore",
    { ...preview, restored: true },
    { method: "POST" },
  );
  const mutation = page.waitForRequest(
    (request) =>
      request.url().includes("/accounting-setup-restore") &&
      request.method() === "POST",
  );
  await page.getByRole("button", { name: "Confirm setup restore" }).click();
  expect((await mutation).postDataJSON()).toMatchObject({
    sections: ["chart"],
    fingerprint: "reviewed-preview",
    confirm: true,
  });
  await expect(
    page.getByText("Restored · 3 accounts · 0 periods"),
  ).toBeVisible();
});

test("creates a company fiscal period in the selected accounting book", async ({
  page,
  api,
}) => {
  api.reply(
    "/auth/login",
    {
      account_type: "USER",
      browser_session: true,
      access: "company-book-owner-test-access",
    },
    { method: "POST" },
  );
  api.reply("/accounting/companies", {
    count: 1,
    next: null,
    results: [
      { id: "company-1", name: "Example legal company", currency: "INR" },
    ],
  });
  api.reply("/accounting/accounts", { count: 0, results: [] });
  const route = "/accounting/companies/company-1/books";
  api.reply(route, {
    count: 0,
    results: [],
    starts_on: null,
    currency: "INR",
    can_manage: true,
    can_activate: true,
  });
  api.reply(route, { id: "period-1", status: "OPEN" }, { method: "POST" });
  await page.goto("/login?next=%2Faccounting");
  await submitLogin(page, ownerEmail);
  await expect(page).toHaveURL(/\/accounting/);
  await page.getByRole("combobox", { name: "Legal company" }).click();
  await page
    .getByRole("option", { name: "Example legal company (INR)" })
    .click();
  await page
    .getByRole("button", { name: "Company chart and calendar" })
    .click();
  await page.getByRole("button", { name: "Fiscal calendar" }).click();
  await page.getByRole("button", { name: "Create fiscal period" }).click();
  await page.getByLabel("Fiscal period name").fill("FY 2027 P01");
  const form = page.getByRole("dialog", { name: "Create fiscal period" });
  await form.getByLabel(/^Start date/).fill("2026-04-01");
  await form.getByLabel(/^End date/).fill("2026-04-30");
  await form.getByLabel(/^Fiscal year/).fill("2027");
  await page
    .getByLabel("Justification")
    .fill("Approve April fiscal period for the selected company");
  const mutation = page.waitForRequest(
    (request) => request.url().includes(route) && request.method() === "POST",
  );
  await page.getByRole("button", { name: "Confirm action" }).click();
  expect((await mutation).postDataJSON()).toMatchObject({
    action: "period",
    period_start: "2026-04-01",
    fiscal_year: "2027",
  });
});

test("reviews selected business records in the existing Admin Console before restore", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    email: "recovery@example.invalid",
    role: "SUPER_ADMIN",
    capabilities: ["data.export", "data.restore"],
  });
  api.reply("/platform/exports", { count: 0, results: [] });
  api.reply(
    "/platform/tenant-business-exports",
    {
      id: "snapshot-1",
      scope: "tenant_business",
      expires_at: "2027-01-01T00:00:00Z",
    },
    { method: "POST" },
  );
  const preview = {
    company_count: 1,
    branch_count: 1,
    vendor_count: 1,
    purchase_order_count: 1,
    line_count: 2,
    document_count: 1,
    fingerprint: "reviewed-business",
  };
  api.reply("/platform/tenant-business-restore", preview, { method: "POST" });
  await page.goto("/admin-console/tools/exports");
  await expect(
    page.getByRole("navigation", { name: "Admin navigation" }),
  ).toBeVisible();
  await page.getByLabel("Tenant ID for accounting export").fill("tenant-1");
  await page
    .getByLabel("Accounting recovery justification")
    .fill("Approve recovery testing for this tenant");
  await page.getByLabel("I authorize this export of tenant records").check();
  await page.getByLabel(/Include verified document contents/).check();
  const exported = page.waitForRequest(
    (request) =>
      request.url().endsWith("/tenant-business-exports") &&
      request.method() === "POST",
  );
  await page
    .getByRole("button", { name: "Create tenant business snapshot" })
    .click();
  expect((await exported).postDataJSON()).toMatchObject({
    include_documents: true,
    confirm: true,
  });
  await page.getByLabel("Company IDs to restore").fill("company-1");
  await page.getByLabel("Branch IDs to restore").fill("branch-1");
  await page.getByLabel("Vendor IDs to restore").fill("vendor-1");
  await page.getByLabel("Draft purchase order IDs to restore").fill("po-1");
  await page.getByLabel("Document IDs to restore").fill("document-1");
  await expect(
    page.getByRole("button", { name: "Confirm selected business restore" }),
  ).toHaveCount(0);
  await page
    .getByRole("button", { name: "Preview selected business records" })
    .click();
  await expect(page.getByText(/Ready to restore · 1 vendors/)).toBeVisible();
  await expect(page.getByText(/1 companies · 1 branches/)).toBeVisible();
  api.reply(
    "/platform/tenant-business-restore",
    { ...preview, restored: true },
    { method: "POST" },
  );
  const committed = page.waitForRequest(
    (request) =>
      request.url().endsWith("/tenant-business-restore") &&
      request.method() === "POST",
  );
  await page
    .getByRole("button", { name: "Confirm selected business restore" })
    .click();
  expect((await committed).postDataJSON()).toMatchObject({
    company_ids: ["company-1"],
    branch_ids: ["branch-1"],
    vendor_ids: ["vendor-1"],
    purchase_order_ids: ["po-1"],
    document_ids: ["document-1"],
    fingerprint: "reviewed-business",
    confirm: true,
  });
  const journal = {
    fingerprint: "reviewed-journal",
    entry_number: "JE-42",
    date: "2025-12-31",
    currency: "INR",
    total_debit: "120.00",
    line_count: 2,
  };
  api.reply("/platform/journal-recovery", journal, { method: "POST" });
  await page.getByLabel("Journal ID to recover").fill("journal-1");
  await page.getByRole("button", { name: "Preview journal recovery" }).click();
  await expect(page.getByText(/JE-42.*120\.00/)).toBeVisible();
  api.reply("/platform/journal-recovery", { ...journal, restored: true }, { method: "POST" });
  const draft = page.waitForRequest((request) =>
    request.url().endsWith("/journal-recovery") && request.method() === "POST",
  );
  await page.getByRole("button", { name: "Confirm journal draft recovery" }).click();
  expect((await draft).postDataJSON()).toMatchObject({
    journal_id: "journal-1",
    fingerprint: "reviewed-journal",
    confirm: true,
  });
  const paidInvoice = {
    kind: "paid_invoice",
    number: "INV-100",
    line_count: 2,
    allocation_count: 1,
    payment_count: 1,
    total: "120.00",
    fingerprint: "reviewed-paid-invoice",
  };
  api.reply("/platform/workflow-record-recovery", paidInvoice, { method: "POST" });
  await page.getByLabel("Workflow record ID").fill("invoice-1");
  await page.getByRole("button", { name: "Preview workflow record recovery" }).click();
  await expect(page.getByText(/INV-100.*120\.00.*1 payment allocations/)).toBeVisible();
  api.reply("/platform/workflow-record-recovery", { ...paidInvoice, restored: true }, { method: "POST" });
  const recoveredInvoice = page.waitForRequest((request) =>
    request.url().endsWith("/workflow-record-recovery") && request.method() === "POST",
  );
  await page.getByRole("button", { name: "Confirm workflow record recovery" }).click();
  expect((await recoveredInvoice).postDataJSON()).toMatchObject({
    record_id: "invoice-1",
    kind: "paid_invoice",
    fingerprint: "reviewed-paid-invoice",
    confirm: true,
  });
});
