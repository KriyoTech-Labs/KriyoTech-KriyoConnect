import {
  expect,
  expectNoPageOverflow,
  signIn,
  staffEmail,
  submitLogin,
  test,
} from "./fixtures";

test("requires a valid verification code before issuing a staff session", async ({
  page,
}) => {
  await page.goto("/admin-login");
  await expect(page).toHaveURL(/\/login$/);
  await submitLogin(page, staffEmail);
  await expect(page).toHaveURL(/\/admin-mfa$/);
  await page.getByLabel("Six-digit code").fill("654321");
  await page.getByRole("button", { name: "Verify and continue" }).click();
  await expect(
    page.getByText("Invalid two-factor authentication code."),
  ).toBeVisible();
  await page.getByLabel("Six-digit code").fill("123456");
  await page.getByRole("button", { name: "Verify and continue" }).click();
  await expect(
    page.getByRole("heading", { name: "Your business, at a glance." }),
  ).toBeVisible();
});

test("keeps the admin dashboard and company navigation usable", async ({
  page,
  isMobile,
}) => {
  await signIn(page, "staff");
  await expect(
    page.getByText("Total companies", { exact: true }),
  ).toBeVisible();
  await expectNoPageOverflow(page);
  if (isMobile)
    await page.getByRole("button", { name: "Open navigation" }).click();
  await page
    .getByRole("navigation", { name: "Admin navigation" })
    .getByRole("link", { name: "Companies" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Companies", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Example Logistics", exact: true }),
  ).toBeVisible();
  await expectNoPageOverflow(page);
});

test("opens staff billing, audit, and branding pages", async ({ page }) => {
  test.slow();
  await signIn(page, "staff");
  for (const [path, title] of [
    ["/admin-console/plans", "Plans & features"],
    ["/admin-console/subscriptions", "Subscriptions"],
    ["/admin-console/payments", "Payments"],
    ["/admin-console/audit-logs", "Admin audit log"],
    ["/admin-console/white-label", "White Label Configuration"],
  ]) {
    await page.goto(path);
    await expect(
      page.getByRole("heading", { name: title, exact: true }).first(),
    ).toBeVisible();
    if (path.endsWith("/payments"))
      await expect(page.getByRole("grid")).toHaveCount(3);
    await expectNoPageOverflow(page);
  }
  await page.getByLabel("Company", { exact: true }).selectOption("company-1");
  await expect(page.getByRole("tab", { name: "Branding" })).toBeVisible();
  await expect(page.getByText("Company Name", { exact: true })).toBeVisible();
  await expectNoPageOverflow(page);
});

test("blocks a read-only staff member from direct navigation to payments", async ({
  page,
  api,
}) => {
  api.reply("/admin/auth/me", {
    email: staffEmail,
    role: "READ_ONLY",
    is_platform: true,
  });
  await page.addInitScript(() => {
    localStorage.setItem("kriyopay_access", "staff-access");
  });
  await page.goto("/admin-console/payments");
  await expect(
    page.getByText(
      "Your staff role does not have access to this administration page.",
    ),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Payments", exact: true }),
  ).toHaveCount(0);
  await page.goto("/admin-console/companies-dashboard");
  await expect(
    page.getByText(
      "Your staff role does not have access to this administration page.",
    ),
  ).toBeVisible();
});

test("loads audit log pages and sends search to the server", async ({
  page,
  api,
}) => {
  api.reply("/admin/audit-logs", {
    results: [],
    page: 1,
    pages: 1,
    total: 0,
    page_size: 25,
  });
  await page.addInitScript(() => {
    localStorage.setItem("kriyopay_access", "staff-access");
  });
  await page.goto("/admin-console/audit-logs");
  const search = page.getByPlaceholder("Search audit records…");
  const [request] = await Promise.all([
    page.waitForRequest(
      (request) =>
        request.url().includes("/admin/audit-logs?") &&
        new URL(request.url()).searchParams.get("q") === "billing",
    ),
    search.fill("billing"),
  ]);
  expect(new URL(request.url()).searchParams.get("page_size")).toBe("25");
  const actor = "audit@example.invalid";
  const [filteredRequest] = await Promise.all([
    page.waitForRequest(
      (request) =>
        request.url().includes("/admin/audit-logs?") &&
        new URL(request.url()).searchParams.get("actor") === actor,
    ),
    page.getByLabel("Filter by actor").fill(actor),
  ]);
  expect(new URL(filteredRequest.url()).searchParams.get("page")).toBe("1");
});

test("centers collapsed admin icons when the navigation scrolls", async ({
  page,
  isMobile,
}) => {
  test.skip(isMobile, "Desktop sidebar");
  await page.setViewportSize({ width: 1280, height: 500 });
  await page.addInitScript(() => {
    localStorage.setItem("kriyopay_access", "staff-access");
  });
  await page.goto("/admin-console");
  await page.getByRole("button", { name: "Collapse sidebar" }).click();
  const sidebar = page.getByRole("navigation", { name: "Admin navigation" });
  const logo = page.getByRole("link", { name: "KriyoConnect admin home" });

  await expect
    .poll(() => sidebar.evaluate((nav) => nav.scrollHeight > nav.clientHeight))
    .toBe(true);
  await expect
    .poll(async () => {
      const logoBox = (await logo.boundingBox())!;
      const center = logoBox.x + logoBox.width / 2;
      const centers = await sidebar.getByRole("link").evaluateAll((links) =>
        links.map((link) => {
          const { x, width } = link
            .querySelector("svg")!
            .getBoundingClientRect();
          return x + width / 2;
        }),
      );
      return Math.max(
        ...centers.map((iconCenter) => Math.abs(iconCenter - center)),
      );
    })
    .toBeLessThanOrEqual(1);
  await sidebar.getByRole("link", { name: "Companies", exact: true }).click();
  await expect(page).toHaveURL(/\/admin-console\/companies$/);
});

test("finds the chatbot and manages its plan entitlement", async ({
  page,
  api,
}) => {
  const plan = {
    id: "starter",
    slug: "starter",
    name: "Starter",
    description: "",
    is_active: true,
    is_public: true,
    monthly_price: 249900,
    quarterly_price: 749700,
    annual_price: 2499000,
    invoice_limit: 200,
    user_limit: 10,
    trial_days: 14,
  };
  const feature = {
    key: "ai_copilot",
    name: "AI Operations Copilot & Chatbot",
    description: "Workspace chat powered by NVIDIA.",
    solution_name: "Transport",
    monthly_price: 79900,
  };
  const catalog = (enabled: boolean) => ({
    features: [feature],
    plan_entitlements: [
      {
        plan_id: plan.id,
        feature_key: feature.key,
        enabled,
        limit_value: null,
      },
    ],
  });
  api.reply("/admin/plans", [plan]);
  api.reply("/admin/features", catalog(true));
  await signIn(page, "staff");
  await page.goto("/admin-console/plans");
  await expect(
    page.getByText("AI Assistant Chatbot", { exact: true }),
  ).toBeVisible();
  await page.getByRole("tab", { name: /^Starter / }).click();
  const details = page.getByRole("dialog", { name: "Starter plan" });
  await details
    .getByRole("textbox", { name: "Search features" })
    .fill("chatbot");
  const toggle = details.getByRole("switch", {
    name: `${feature.name} access`,
  });
  await expect(toggle).toBeChecked();
  await expect(
    page.getByText(/role and branch permissions apply/i),
  ).toBeVisible();
  const path = "/admin/plans/starter/features";
  api.reply(path, { enabled: false }, { method: "PATCH" });
  api.reply("/admin/features", catalog(false));
  const [request] = await Promise.all([
    page.waitForRequest(
      (request) => request.method() === "PATCH" && request.url().endsWith(path),
    ),
    toggle.click(),
  ]);
  expect(request.postDataJSON()).toEqual({
    feature_key: feature.key,
    enabled: false,
  });
  await expect(toggle).not.toBeChecked();
  await details.getByRole("button", { name: "Close", exact: true }).click();
  await expect(
    page.getByText("AI Assistant Chatbot", { exact: true }),
  ).toHaveCount(0);
  await expectNoPageOverflow(page);
});
