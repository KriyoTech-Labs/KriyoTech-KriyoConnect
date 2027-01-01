import { readFileSync } from "node:fs";
import { expect, expectNoPageOverflow, ownerEmail, password, test } from "./fixtures";

test.use({ timezoneId: "UTC" });
test.afterEach(async ({ page }) => {
  await page.unrouteAll({ behavior: "wait" });
});

test("hospital invoices, independent posting, clinical observations and specialist review use live APIs", async ({ api, page }) => {
  test.setTimeout(240_000);
  const file = process.env.HEALTHCARE_INSURANCE_E2E;
  test.skip(!file, "Requires the disposable Healthcare Django fixture.");
  const seed = JSON.parse(readFileSync(file!, "utf8")) as {
    base: string; workspace: string; branch: string; today: string;
    maker: { id: string; token: string }; checker: { id: string; token: string };
    hospital?: { patient: string; encounter: string; practitioner: string };
  };
  test.skip(!seed.hospital, "Requires the Hospital Management fixture extension.");
  const hospital = seed.hospital!;
  const workspace = { tenant: "Synthetic Hospital", workspace_key: seed.workspace, role: "OWNER" };
  api.reply("/auth/me", { ...workspace, id: seed.maker.id, workspace_writable: true,
    entitlements: { features: { healthcare: { enabled: true } } } });
  api.reply("/auth/workspaces", [workspace]);
  api.reply("/auth/login", { account_type: "WORKSPACE", browser_session: true, access: "workspace-access" }, { method: "POST" });
  api.reply("/auth/refresh", { access: "workspace-access" }, { method: "POST" });
  let token = seed.maker.token;
  const failed: string[] = [];
  page.on("pageerror", (error) => failed.push(error.message));
  await page.route((url) => url.pathname.startsWith("/api/v1/healthcare/"), async (route) => {
    const url = new URL(route.request().url());
    const headers = { ...route.request().headers(), authorization: `Bearer ${token}`, "x-workspace": seed.workspace };
    const response = await route.fetch({ url: seed.base + url.pathname + url.search, headers });
    await route.fulfill({ response });
  });
  await page.goto("/login?next=/healthcare/hospital");
  await page.locator('input[name="email"]').fill(ownerEmail);
  await page.locator('input[name="password"]').fill(password);
  await page.getByRole("button", { name: "Sign in to your workspace" }).click();
  await expect(page.getByRole("heading", { name: "Hospital Management System", exact: true })).toBeVisible({ timeout: 120_000 });
  await page.locator("main").getByLabel("Branch", { exact: true }).selectOption(seed.branch);
  await page.getByRole("button", { name: "Patient Invoices", exact: true }).click();
  await page.getByLabel("Department", { exact: true }).fill("diagnostics");
  await page.getByLabel("Patient", { exact: true }).fill(hospital.patient);
  await page.getByLabel("Encounter", { exact: true }).fill(hospital.encounter);
  await page.getByLabel("Reference", { exact: true }).fill("BROWSER-HMS-INVOICE");
  await page.getByLabel("Issued On", { exact: true }).fill(seed.today);
  await page.getByLabel("Due On", { exact: true }).fill(seed.today);
  await page.getByLabel("Service code 1", { exact: true }).fill("PACKAGE");
  await page.getByLabel("Service description 1", { exact: true }).fill("Synthetic hospital package");
  await page.getByLabel("Line type 1", { exact: true }).selectOption("PACKAGE");
  await page.getByLabel("Unit price 1", { exact: true }).fill("100.00");
  await page.getByRole("button", { name: "Save Patient Invoices", exact: true }).click();
  await expect(page.getByRole("cell", { name: "BROWSER-HMS-INVOICE", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Open BROWSER-HMS-INVOICE", exact: true }).click();
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toHaveCount(0);
  token = seed.checker.token;
  await page.getByRole("button", { name: "Open BROWSER-HMS-INVOICE", exact: true }).click();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByRole("row").filter({ has: page.getByRole("cell", { name: "BROWSER-HMS-INVOICE", exact: true }) }).getByRole("cell", { name: "POSTED", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Open BROWSER-HMS-INVOICE", exact: true }).click();
  const downloaded = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download accounting document", exact: true }).click();
  expect((await downloaded).suggestedFilename()).toBe("patient-accounting.pdf");

  token = seed.maker.token;
  await page.getByRole("button", { name: "Observations", exact: true }).click();
  await page.getByLabel("Department", { exact: true }).fill("diagnostics");
  await page.getByLabel("Patient", { exact: true }).fill(hospital.patient);
  await page.getByLabel("Encounter", { exact: true }).fill(hospital.encounter);
  await page.getByLabel("Reference", { exact: true }).fill("BROWSER-HMS-OBS");
  await page.getByLabel("Recorded At", { exact: true }).fill(new Date().toISOString().slice(0, 16));
  await page.getByLabel("Observation source reference", { exact: true }).fill("SYNTHETIC-MONITOR");
  await page.getByLabel("Pulse (per minute)", { exact: true }).fill("80.00");
  await page.getByRole("button", { name: "Save Observations", exact: true }).click();
  await expect(page.getByRole("cell", { name: "BROWSER-HMS-OBS", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Open BROWSER-HMS-OBS", exact: true }).click();
  await expect(page.getByText("SYNTHETIC-MONITOR", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Specialist Episodes", exact: true }).click();
  await page.getByLabel("Department", { exact: true }).fill("diagnostics");
  await page.getByLabel("Patient", { exact: true }).fill(hospital.patient);
  await page.getByLabel("Encounter", { exact: true }).fill(hospital.encounter);
  await page.getByLabel("Practitioner", { exact: true }).fill(hospital.practitioner);
  await page.getByLabel("Specialty", { exact: true }).selectOption("DIALYSIS");
  await page.getByLabel("Starts At", { exact: true }).fill(new Date(Date.now()-300_000).toISOString().slice(0, 16));
  await page.getByLabel("Ends At", { exact: true }).fill(new Date(Date.now()+3_600_000).toISOString().slice(0, 16));
  await page.getByLabel("Reference", { exact: true }).fill("BROWSER-HMS-SPECIALIST");
  await page.getByLabel("Content", { exact: true }).fill("Synthetic treating-practitioner plan and locally approved protocol evidence.");
  await page.getByRole("button", { name: "Save Specialist Episodes", exact: true }).click();
  await expect(page.getByRole("cell", { name: "BROWSER-HMS-SPECIALIST", exact: true })).toBeVisible();
  token = seed.checker.token;
  await page.getByRole("button", { name: "Open BROWSER-HMS-SPECIALIST", exact: true }).click();
  const approval = page.locator("form").filter({ has: page.getByRole("button", { name: "Approve", exact: true }) });
  await approval.getByLabel("Content", { exact: true }).fill("Independent qualified review of the recorded protocol.");
  await approval.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.getByRole("cell", { name: "APPROVED", exact: true })).toBeVisible();
  token = seed.maker.token;
  await page.getByRole("button", { name: "Open BROWSER-HMS-SPECIALIST", exact: true }).click();
  const start = page.locator("form").filter({ has: page.getByRole("button", { name: "Start", exact: true }) });
  await start.getByLabel("Content", { exact: true }).fill("Human-recorded readiness checks complete.");
  await start.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page.getByRole("cell", { name: "ACTIVE", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Open BROWSER-HMS-SPECIALIST", exact: true }).click();
  const complete = page.locator("form").filter({ has: page.getByRole("button", { name: "Complete", exact: true }) });
  await complete.getByLabel("Content", { exact: true }).fill("Treating-practitioner completion evidence.");
  await complete.getByRole("button", { name: "Complete", exact: true }).click();
  await expect(page.getByRole("cell", { name: "COMPLETED", exact: true })).toBeVisible();
  await expectNoPageOverflow(page);
  expect(failed).toEqual([]);
});

test("all hospital screens load live schemas and private clinical files upload and download", async ({ api, page }) => {
  test.setTimeout(240_000);
  const file = process.env.HEALTHCARE_INSURANCE_E2E;
  test.skip(!file, "Requires disposable Hospital Management services.");
  const seed = JSON.parse(readFileSync(file!, "utf8")) as { base: string; workspace: string; branch: string; document_base64: string;
    maker: { id: string; token: string }; hospital?: { patient: string; encounter: string } };
  test.skip(!seed.hospital, "Requires Hospital Management fixture extension.");
  const workspace = { tenant: "Synthetic Hospital", workspace_key: seed.workspace, role: "OWNER" };
  api.reply("/auth/me", { ...workspace, id: seed.maker.id, workspace_writable: true, entitlements: { features: { healthcare: { enabled: true } } } });
  api.reply("/auth/workspaces", [workspace]);
  api.reply("/auth/login", { account_type: "WORKSPACE", browser_session: true, access: "workspace-access" }, { method: "POST" });
  api.reply("/auth/refresh", { access: "workspace-access" }, { method: "POST" });
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));
  await page.route((url) => url.pathname.startsWith("/api/v1/healthcare/"), async (route) => {
    const url = new URL(route.request().url());
    const response = await route.fetch({ url: seed.base + url.pathname + url.search,
      headers: { ...route.request().headers(), authorization: `Bearer ${seed.maker.token}`, "x-workspace": seed.workspace } });
    if (response.status() >= 500) failures.push(`${route.request().method()} ${url.pathname}: ${response.status()}`);
    await route.fulfill({ response });
  });
  await page.goto("/login?next=/healthcare/hospital");
  await page.locator('input[name="email"]').fill(ownerEmail);
  await page.locator('input[name="password"]').fill(password);
  await page.getByRole("button", { name: "Sign in to your workspace" }).click();
  await expect(page.getByRole("heading", { name: "Hospital Management System", exact: true })).toBeVisible({ timeout: 120_000 });
  await page.locator("main").getByLabel("Branch", { exact: true }).selectOption(seed.branch);
  for (const resource of ["patient-problems", "observations", "medication-plans", "medication-administrations", "patient-identity-links",
    "radiology-orders", "radiology-rooms", "surgeries", "theatres", "care-tasks", "referrals", "bed-turnovers", "patient-invoices", "patient-money",
    "cash-shifts", "finance-profiles", "blood-donors", "blood-units", "blood-issues", "sterile-trays", "sterilization-cycles", "specialist-episodes",
    "ambulance-dispatches", "mortuary-cases", "diet-orders", "waste-batches", "patients", "consents", "appointments", "encounters", "beds", "lab-orders", "prescriptions", "billing-evidence"]) {
    const title = resource.replaceAll("-", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
    const response = page.waitForResponse((res) => {
      const url = new URL(res.url());
      return url.pathname.endsWith(`/administration/${resource}`) && url.searchParams.get("schema") === "1";
    });
    await page.getByRole("button", { name: title, exact: true }).click();
    expect((await response).status(), title).toBe(200);
    await expect(page.getByRole("heading", { name: title, exact: true })).toBeVisible();
  }
  await page.getByRole("button", { name: "Clinical Documents", exact: true }).click();
  await page.getByLabel("Department", { exact: true }).fill("diagnostics");
  await page.getByLabel("Patient", { exact: true }).fill(seed.hospital!.patient);
  await page.getByLabel("Encounter", { exact: true }).fill(seed.hospital!.encounter);
  await page.getByLabel("Reference", { exact: true }).fill("BROWSER-CLINICAL-FILE");
  await page.getByLabel("File", { exact: true }).setInputFiles({ name: "synthetic.pdf", mimeType: "application/pdf", buffer: Buffer.from(seed.document_base64, "base64") });
  await page.getByRole("button", { name: "Save Clinical Documents", exact: true }).click();
  await expect(page.getByRole("cell", { name: "BROWSER-CLINICAL-FILE", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Open BROWSER-CLINICAL-FILE", exact: true }).click();
  const document = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download private clinical document", exact: true }).click();
  expect((await document).suggestedFilename()).toBe("synthetic.pdf");
  await page.setViewportSize({ width: 390, height: 844 });
  await expectNoPageOverflow(page);
  expect(failures).toEqual([]);
});
