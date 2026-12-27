import { readFileSync } from "node:fs";
import { expect, expectNoPageOverflow, ownerEmail, password, test } from "./fixtures";

test("runs an automation once per occurrence and completes the assigned review", async ({ api, page }) => {
  const seedFile = process.env.HEALTHCARE_INSURANCE_E2E;
  test.skip(!seedFile, "Requires the disposable Healthcare API fixture.");
  const seed = JSON.parse(readFileSync(seedFile!, "utf8")) as {
    base: string; workspace: string; branch: string; maker: { id: string; token: string }; today: string;
  };
  const headers = { authorization: `Bearer ${seed.maker.token}`, "x-workspace": seed.workspace, "content-type": "application/json" };
  const created = await page.request.post(`${seed.base}/api/v1/healthcare/assets?branch=${seed.branch}`, {
    headers, data: { name: "Automation QA equipment", department: "diagnostics", category: "monitor",
      serial_number: "AUTO-QA", asset_tag: "AUTO-QA", purchase_value: "100", next_maintenance: seed.today },
  });
  expect(created.status()).toBe(201);
  const options = await page.request.get(seed.base + "/api/v1/healthcare/options?branch=all", { headers });
  const member = (await options.json()).membership_id;
  const workspace = { tenant: "Synthetic Hospital", workspace_key: seed.workspace, role: "OWNER" };
  api.reply("/auth/me", { ...workspace, id: seed.maker.id, workspace_writable: true,
    entitlements: { features: { healthcare: { enabled: true } } } });
  api.reply("/auth/workspaces", [workspace]);
  api.reply("/auth/login", { account_type: "WORKSPACE", browser_session: true, access: "workspace-access" }, { method: "POST" });
  api.reply("/auth/refresh", { access: "workspace-access" }, { method: "POST" });
  await page.route((url) => url.pathname.includes("/api/v1/healthcare/"), async (route) => {
    const url = new URL(route.request().url());
    const response = await route.fetch({ url: seed.base + url.pathname + url.search, headers });
    await route.fulfill({ response });
  });
  await page.goto("/login?next=/healthcare/automation");
  await page.locator('input[name="email"]').fill(ownerEmail);
  await page.locator('input[name="password"]').fill(password);
  await page.getByRole("button", { name: "Sign in to your workspace" }).click();
  await expect(page.getByRole("heading", { name: "Healthcare Automation Center" })).toBeVisible({ timeout: 60_000 });
  await page.locator("main").getByLabel("Branch", { exact: true }).selectOption(seed.branch);
  await page.getByLabel("Rule name", { exact: true }).fill("QA maintenance review");
  await page.getByLabel("Department code", { exact: true }).fill("diagnostics");
  await page.getByLabel("Trigger", { exact: true }).selectOption("MAINTENANCE_DUE");
  await page.getByLabel("Reviewer membership ID", { exact: true }).fill(member);
  await page.getByRole("button", { name: "Create automation", exact: true }).click();
  await page.getByRole("button", { name: "Run QA maintenance review", exact: true }).click();
  await expect(page.getByText("Created 1 review tasks.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Run QA maintenance review", exact: true }).click();
  await expect(page.getByText("Created 0 review tasks.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Complete QA maintenance review", exact: true }).click();
  await page.getByLabel("Completion evidence reference").fill("QA-CHECK-001");
  await page.getByRole("button", { name: "Complete review task", exact: true }).click();
  await expect(page.getByRole("cell", { name: "COMPLETED", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Disable QA maintenance review", exact: true }).click();
  await expect(page.getByRole("button", { name: "Enable QA maintenance review", exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("cell", { name: "COMPLETED", exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expectNoPageOverflow(page);
});

