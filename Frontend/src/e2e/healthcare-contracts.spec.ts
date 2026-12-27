import { readFileSync } from "node:fs";
import { expect, expectNoPageOverflow, ownerEmail, password, test } from "./fixtures";

test("approves and amends supplier contracts, rechecks invoices, and updates asset AMC coverage", async ({ api, page }) => {
  test.setTimeout(240_000);
  const seedFile = process.env.HEALTHCARE_INSURANCE_E2E;
  test.skip(!seedFile, "Requires the disposable Healthcare Django fixture.");
  const seed = JSON.parse(readFileSync(seedFile!, "utf8")) as {
    base: string; workspace: string; branch: string; today: string; vendor: string; invoice: string;
    maker: { id: string; token: string }; checker: { id: string; token: string };
  };
  let actor = seed.maker;
  const workspace = { tenant: "Synthetic Hospital", workspace_key: seed.workspace, role: "OWNER" };
  const profile = () => api.reply("/auth/me", { ...workspace, id: actor.id, workspace_writable: true,
    entitlements: { features: { healthcare: { enabled: true }, po_grn_matching: { enabled: true } } } });
  profile();
  api.reply("/auth/workspaces", [workspace]);
  api.reply("/auth/login", { account_type: "WORKSPACE", browser_session: true, access: "workspace-access" }, { method: "POST" });
  api.reply("/auth/refresh", { access: "workspace-access" }, { method: "POST" });
  await page.route((url) => url.pathname.includes("/api/v1/healthcare/"), async (route) => {
    const url = new URL(route.request().url());
    const response = await route.fetch({ url: seed.base + url.pathname + url.search,
      headers: { authorization: `Bearer ${actor.token}`, "x-workspace": seed.workspace, "content-type": "application/json" } });
    await route.fulfill({ response });
  });
  await page.goto("/login?next=/healthcare/contracts");
  await page.locator('input[name="email"]').fill(ownerEmail);
  await page.locator('input[name="password"]').fill(password);
  await page.getByRole("button", { name: "Sign in to your workspace" }).click();
  await expect(page.getByRole("heading", { name: "Healthcare contracts" })).toBeVisible({ timeout: 60_000 });
  await page.locator("main").getByLabel("Branch", { exact: true }).selectOption(seed.branch);
  for (const [field, value] of [
    ["Contract number", "BROWSER-CONTRACT"], ["Contract title", "Browser supplier terms"],
    ["Department code", "diagnostics"], ["ERP supplier ID", seed.vendor], ["Effective date", seed.today],
    ["Expiry date", "2099-01-01"], ["Rate 1 item code", "SKU-1"], ["Rate 1 unit", "EA"], ["Rate 1 amount", "100"],
  ]) await page.getByLabel(field, { exact: true }).fill(value);
  const [created] = await Promise.all([
    page.waitForResponse((res) => new URL(res.url()).pathname.endsWith("/healthcare/contracts") && res.request().method() === "POST"),
    page.getByRole("button", { name: "Create contract draft" }).click(),
  ]);
  expect(created.status()).toBe(201);
  const contract = await created.json();
  await page.getByRole("button", { name: "Open BROWSER-CONTRACT" }).click();
  await page.getByRole("button", { name: "Submit contract for approval" }).click();
  await expect(page.getByRole("cell", { name: "APPROVAL_PENDING", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Open BROWSER-CONTRACT" }).click();
  await page.getByRole("button", { name: "Approve contract", exact: true }).click();
  await expect(page.getByText("Another finance user must approve this contract.")).toBeVisible();

  actor = seed.checker; profile();
  await page.reload();
  await page.getByRole("button", { name: "Open BROWSER-CONTRACT" }).click();
  await page.getByRole("button", { name: "Approve contract", exact: true }).click();
  await expect(page.getByRole("cell", { name: "APPROVED", exact: true })).toBeVisible();

  await page.goto("/healthcare/procurement");
  await page.locator("main").getByLabel("Branch", { exact: true }).selectOption(seed.branch);
  await page.locator('select[name="invoice"]').selectOption(seed.invoice, { force: true });
  await page.getByLabel("Department code", { exact: true }).last().fill("diagnostics");
  await page.getByLabel("Approved contract ID", { exact: true }).fill(contract.id);
  const [checked] = await Promise.all([
    page.waitForResponse((res) => new URL(res.url()).pathname.endsWith(`/healthcare/procurement/${seed.invoice}`) && res.request().method() === "POST"),
    page.getByRole("button", { name: "Run three-way matching" }).click(),
  ]);
  expect(checked.status()).toBe(201);
  expect((await checked.json()).contract_checks.every((row: { status: string }) => row.status === "PASS")).toBe(true);
  await expect(page.getByText("Supplier reconciliation run recorded.")).toBeVisible();

  await page.goto("/healthcare/assets");
  await page.locator("main").getByLabel("Branch", { exact: true }).selectOption(seed.branch);
  await page.getByText("Add equipment", { exact: true }).click();
  for (const [field, value] of [["Department code", "diagnostics"], ["Equipment name", "AMC browser scanner"],
    ["Category", "Imaging"], ["Serial number", "BROWSER-AMC"], ["Asset tag", "BROWSER-AMC"], ["Purchase value", "1000"]]) {
    await page.getByLabel(field, { exact: true }).fill(value);
  }
  await page.getByRole("button", { name: "Register asset" }).click();
  await expect(page.getByText("Medical asset registered.")).toBeVisible();
  await page.getByText("Manage AMC for BROWSER-AMC", { exact: true }).click();
  await page.getByLabel("AMC contract ID for BROWSER-AMC", { exact: true }).fill(contract.id);
  await page.getByLabel("AMC evidence for BROWSER-AMC", { exact: true }).fill("BROWSER-AMC-EVIDENCE");
  await page.getByRole("button", { name: "Save AMC for BROWSER-AMC", exact: true }).click();
  await expect(page.getByText("BROWSER-CONTRACT · ACTIVE · 2099-01-01", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText("BROWSER-CONTRACT · ACTIVE · 2099-01-01", { exact: true })).toBeVisible();

  await page.goto("/healthcare/contracts");
  await page.locator("main").getByLabel("Branch", { exact: true }).selectOption(seed.branch);
  await page.getByRole("button", { name: "Open BROWSER-CONTRACT" }).click();
  await page.getByText("Prepare amendment", { exact: true }).click();
  await page.getByLabel("Amendment effective date", { exact: true }).fill(seed.today);
  await page.getByLabel("Amendment expiry date", { exact: true }).fill("2099-02-01");
  await page.getByLabel("Amendment reason", { exact: true }).fill("Extend AMC coverage and update rate");
  await page.getByLabel("Amendment evidence reference", { exact: true }).fill("BROWSER-SIGNED-AMENDMENT");
  await page.getByLabel("Amendment rate 1 amount", { exact: true }).fill("110");
  const [amended] = await Promise.all([
    page.waitForResponse((res) => new URL(res.url()).pathname.endsWith(`/contracts/${contract.id}/amendments`) && res.request().method() === "POST"),
    page.getByRole("button", { name: "Create amendment draft", exact: true }).click(),
  ]);
  expect(amended.status()).toBe(201);
  const amendment = await amended.json();
  await page.getByRole("button", { name: `Submit amendment ${amendment.id}`, exact: true }).click();
  await page.getByRole("button", { name: `Approve amendment ${amendment.id}`, exact: true }).click();
  await expect(page.getByText("Another finance user must approve this amendment.")).toBeVisible();
  actor = seed.maker; profile();
  await page.reload();
  await page.getByRole("button", { name: "Open BROWSER-CONTRACT" }).click();
  await page.getByRole("button", { name: `Approve amendment ${amendment.id}`, exact: true }).click();
  await expect(page.getByRole("heading", { name: `Amendment ${amendment.id} · APPROVED`, exact: true })).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "Open BROWSER-CONTRACT" }).click();
  await expect(page.getByText(`Current coverage: ${seed.today} to 2099-02-01`, { exact: true })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "BROWSER-CONTRACT" })).toContainText("2099-02-01");
  await page.setViewportSize({ width: 390, height: 844 });
  await expectNoPageOverflow(page);
  await page.setViewportSize({ width: 1280, height: 900 });

  await page.goto("/healthcare/procurement");
  await page.locator("main").getByLabel("Branch", { exact: true }).selectOption(seed.branch);
  const [mismatch] = await Promise.all([
    page.waitForResponse((res) => new URL(res.url()).pathname.endsWith(`/healthcare/procurement/${seed.invoice}`) && res.request().method() === "POST"),
    page.getByRole("button", { name: /^Recheck invoice / }).click(),
  ]);
  expect(mismatch.status()).toBe(400);
  expect((await mismatch.json()).contract_checks.some((row: { rule_code: string; status: string }) =>
    row.rule_code === "CONTRACT_RATE" && row.status === "FAIL")).toBe(true);
  await expect(page.getByRole("alert").filter({ hasText: "Contracted rate for invoice line" })).toContainText("Expected 110.000000");

  await page.goto("/healthcare/assets");
  await page.locator("main").getByLabel("Branch", { exact: true }).selectOption(seed.branch);
  await expect(page.getByText("BROWSER-CONTRACT · ACTIVE · 2099-02-01", { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expectNoPageOverflow(page);
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.getByText("Manage AMC for BROWSER-AMC", { exact: true }).click();
  await page.getByLabel("AMC contract ID for BROWSER-AMC", { exact: true }).fill("");
  await page.getByLabel("AMC evidence for BROWSER-AMC", { exact: true }).fill("BROWSER-AMC-UNLINK");
  await page.getByRole("button", { name: "Save AMC for BROWSER-AMC", exact: true }).click();
  await expect(page.getByRole("row").filter({ hasText: "AMC browser scanner" }).getByText("No AMC contract", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("row").filter({ hasText: "AMC browser scanner" }).getByText("No AMC contract", { exact: true })).toBeVisible();
});

