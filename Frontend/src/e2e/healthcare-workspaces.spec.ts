import { expect, expectNoPageOverflow, ownerEmail, password, test } from "./fixtures";

test("opens all Healthcare workspaces and keeps them usable on mobile", async ({ api, page }) => {
  const workspace = { tenant: "Synthetic Hospital", workspace_key: "synthetic-health", role: "OWNER" };
  api.reply("/auth/login", { account_type: "WORKSPACE", browser_session: true, access: "workspace-access" }, { method: "POST" });
  api.reply("/auth/refresh", { access: "workspace-access" }, { method: "POST" });
  api.reply("/auth/workspaces", [workspace]);
  api.reply("/auth/me", { ...workspace, id: "owner", email: ownerEmail, workspace_writable: true,
    entitlements: { features: { healthcare: { enabled: true }, healthcare_claims: { enabled: true }, po_grn_matching: { enabled: true } } } });
  api.reply("/healthcare/options", { branches: [], currency: "INR", procurement: true, department_admin: true,
    revenue_write: true, procurement_write: true, inventory_write: true });
  const empty = { results: [], count: 0, next: null, previous: null };
  api.reply("/healthcare/procurement", empty);
  api.reply("/healthcare/inventory", { valuation: "0.00", expired_count: 0, expiring_count: 0, low_count: 0, lots: [], low_stock: [] });
  api.reply("/healthcare/reports", []);
  api.reply("/healthcare/report-schedules", []);
  api.reply("/healthcare/department-access", empty);
  api.reply("/healthcare/insurance/claims", empty);
  api.reply("/healthcare/insurance/policies", empty);
  await page.goto("/login?next=/healthcare/import");
  await page.locator('input[name="email"]').fill(ownerEmail);
  await page.locator('input[name="password"]').fill(password);
  await page.getByRole("button", { name: "Sign in to your workspace" }).click();
  await expect(page.getByRole("heading", { name: "Import service evidence", exact: true })).toBeVisible({ timeout: 60_000 });
  for (const [route, title] of [
    ["import", "Import service evidence"], ["procurement", "Healthcare procurement"], ["inventory", "Inventory intelligence"],
    ["reports", "Healthcare reports"], ["settings", "Department access"], ["insurance", "Insurance Claims Intelligence"],
  ]) {
    await page.goto(`/healthcare/${route}`);
    await expect(page.getByRole("heading", { name: title, exact: true })).toBeVisible();
    await page.setViewportSize({ width: 390, height: 844 });
    await expectNoPageOverflow(page);
    await page.setViewportSize({ width: 1440, height: 960 });
  }
});

