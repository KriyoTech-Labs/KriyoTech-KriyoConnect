import { readFileSync } from "node:fs";
import { expect, expectNoPageOverflow, ownerEmail, password, test } from "./fixtures";

test("registers equipment, shows due alerts, and completes fractional-cost maintenance", async ({ api, page }) => {
  const seedFile = process.env.HEALTHCARE_INSURANCE_E2E;
  test.skip(!seedFile, "Requires the disposable Healthcare Django fixture.");
  const seed = JSON.parse(readFileSync(seedFile!, "utf8")) as {
    base: string; workspace: string; branch: string; maker: { id: string; token: string }; today: string;
  };
  const workspace = { tenant: "Synthetic Hospital", workspace_key: seed.workspace, role: "OWNER" };
  api.reply("/auth/me", { ...workspace, id: seed.maker.id, workspace_writable: true,
    entitlements: { features: { healthcare: { enabled: true } } } });
  api.reply("/auth/workspaces", [workspace]);
  api.reply("/auth/login", { account_type: "WORKSPACE", browser_session: true, access: "workspace-access" }, { method: "POST" });
  api.reply("/auth/refresh", { access: "workspace-access" }, { method: "POST" });
  await page.route((url) => /\/api\/v1\/healthcare\/(assets(?:\/|$)|options$)/.test(url.pathname), async (route) => {
    const url = new URL(route.request().url());
    const response = await route.fetch({ url: seed.base + url.pathname + url.search,
      headers: { authorization: `Bearer ${seed.maker.token}`, "x-workspace": seed.workspace, "content-type": "application/json" } });
    await route.fulfill({ response });
  });
  await page.goto("/login?next=/healthcare/assets");
  await page.locator('input[name="email"]').fill(ownerEmail);
  await page.locator('input[name="password"]').fill(password);
  await page.getByRole("button", { name: "Sign in to your workspace" }).click();
  await expect(page.getByRole("heading", { name: "Medical assets", exact: true })).toBeVisible({ timeout: 60_000 });
  await page.locator("main").getByLabel("Branch", { exact: true }).selectOption(seed.branch);
  await page.getByText("Add equipment", { exact: true }).click();
  await page.getByLabel("Department code", { exact: true }).fill("diagnostics");
  await page.getByLabel("Equipment name").fill("QA Ultrasound");
  await page.getByLabel("Category").fill("Imaging");
  await page.getByLabel("Serial number").fill("QA-SERIAL");
  await page.getByLabel("Asset tag").fill("QA-ASSET");
  await page.getByLabel("Purchase value").fill("1200.50");
  await page.getByLabel("Next maintenance", { exact: true }).fill(seed.today);
  await page.getByRole("button", { name: "Register asset" }).click();
  await expect(page.getByText("Medical asset registered.")).toBeVisible();
  await expect(page.getByRole("cell", { name: "Maintenance · Due", exact: true })).toBeVisible();

  await page.getByText("Add equipment", { exact: true }).click();
  await page.getByLabel("Department code", { exact: true }).fill("diagnostics");
  await page.getByLabel("Equipment name").fill("Duplicate Ultrasound");
  await page.getByLabel("Category").fill("Imaging");
  await page.getByLabel("Serial number").fill("QA-SERIAL");
  await page.getByLabel("Asset tag").fill("DUP-ASSET");
  await page.getByLabel("Purchase value").fill("100");
  const [duplicate] = await Promise.all([
    page.waitForResponse((res) => new URL(res.url()).pathname.endsWith("/healthcare/assets") && res.request().method() === "POST"),
    page.getByRole("button", { name: "Register asset" }).click(),
  ]);
  expect(duplicate.status()).toBe(400);
  await expect(page.getByText(/serial number or asset tag is already registered/i)).toBeVisible();

  await page.getByText("New work order", { exact: true }).click();
  await page.getByLabel("Asset", { exact: true }).selectOption({ label: "QA Ultrasound · QA-ASSET" });
  await page.getByLabel("Scheduled date").fill(seed.today);
  await page.getByLabel("Work reference").fill("QA-WORK");
  await page.getByRole("button", { name: "Open work order" }).click();
  await page.getByRole("button", { name: "Start work", exact: true }).click();
  await page.getByText("Record completion", { exact: true }).click();
  await page.getByLabel("Completion date").fill(seed.today);
  await page.getByLabel("Final expenditure").fill("42.75");
  const nextDue = new Date(seed.today + "T12:00:00Z");
  nextDue.setUTCDate(nextDue.getUTCDate() + 60);
  await page.getByLabel("Next due date").fill(nextDue.toISOString().slice(0, 10));
  await page.getByRole("button", { name: "Complete work order" }).click();
  await expect(page.getByRole("cell", { name: "Completed", exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "42.75", exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "Maintenance · Due", exact: true })).toHaveCount(0);
  await page.getByLabel("Look ahead").selectOption("90");
  await expect(page.getByRole("cell", { name: "Maintenance · Upcoming", exact: true })).toBeVisible();

  await page.getByText("New work order", { exact: true }).click();
  await page.getByLabel("Asset", { exact: true }).selectOption({ label: "QA Ultrasound · QA-ASSET" });
  await page.getByLabel("Work type").selectOption("CALIBRATION");
  await page.getByLabel("Scheduled date").fill(seed.today);
  await page.getByLabel("Work reference").fill("QA-CANCEL");
  await page.getByRole("button", { name: "Open work order" }).click();
  await page.getByRole("button", { name: "Cancel work order", exact: true }).click();
  await expect(page.getByRole("row").filter({ hasText: "QA-CANCEL" })).toContainText("Cancelled");

  await page.reload();
  await expect(page.getByRole("cell", { name: "Completed", exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expectNoPageOverflow(page);
});

