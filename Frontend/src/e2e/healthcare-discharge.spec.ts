import { readFileSync } from "node:fs";
import { expect, expectNoPageOverflow, ownerEmail, password, test } from "./fixtures";

test.use({ timezoneId: "UTC" });
test.afterEach(async ({ page }) => { await page.unrouteAll({ behavior: "wait" }); });

test("discharge readiness, clinician reconciliation, booking, private patient instructions and callback review use live services", async ({ api, page, request }) => {
  test.setTimeout(360_000);
  const file = process.env.HEALTHCARE_INSURANCE_E2E;
  test.skip(!file, "Requires disposable Healthcare fixture.");
  const seed = JSON.parse(readFileSync(file!, "utf8")) as { base: string; workspace: string; branch: string; today: string;
    maker: { id: string; token: string }; discharge: { patient: string; encounter: string; assignee: string; email: string; password: string; practitioner: string; starts_at: string; ends_at: string } };
  const root = seed.base+"/api/v1/healthcare/";
  const headers = { Authorization: `Bearer ${seed.maker.token}`, "X-Workspace": seed.workspace, "X-Branch": seed.branch };
  const workspace = { tenant: "Synthetic Hospital", workspace_key: seed.workspace, role: "OWNER" };
  api.reply("/auth/me", { ...workspace, id: seed.maker.id, workspace_writable: true, entitlements: { features: { healthcare: { enabled: true } } } });
  api.reply("/auth/workspaces", [workspace]); api.reply("/auth/login", { account_type: "WORKSPACE", browser_session: true, access: "workspace-access" }, { method: "POST" });
  api.reply("/auth/refresh", { access: "workspace-access" }, { method: "POST" });
  await page.route((url) => url.pathname.startsWith("/api/v1/healthcare/"), async (route) => {
    const url = new URL(route.request().url()); const patient = url.pathname.startsWith("/api/v1/healthcare/frontdesk/");
    const response = await route.fetch({ url: seed.base+url.pathname+url.search, headers: patient ? route.request().headers() : {
      ...route.request().headers(), authorization: `Bearer ${seed.maker.token}`, "x-workspace": seed.workspace, "x-branch": seed.branch } });
    await route.fulfill({ response });
  });
  const errors: string[] = []; page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/login?next=/healthcare/discharge");
  await page.locator('input[name="email"]').fill(ownerEmail); await page.locator('input[name="password"]').fill(password);
  await page.getByRole("button", { name: "Sign in to your workspace" }).click();
  await expect(page.getByRole("heading", { name: "Discharge & Follow-up", exact: true })).toBeVisible({ timeout: 120_000 });
  await page.getByLabel("Open encounter", { exact: true }).selectOption(seed.discharge.encounter);
  await page.getByLabel("Initial coordinator", { exact: true }).selectOption(seed.discharge.assignee);
  await page.getByLabel("Plan reference", { exact: true }).fill("DISCHARGE-BROWSER");
  await page.getByLabel("Planned discharge date", { exact: true }).fill(seed.today);
  await page.getByRole("button", { name: "Create discharge plan", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Discharge plan created");
  await expect(page.getByRole("heading", { name: "Care plan · DISCHARGE-BROWSER", exact: true })).toBeVisible();
  type Detail = { id: string; version: number; status: string; tasks: { id: string; reference: string; kind: string; appointment: string | null }[]; checkins: { id: string; reference: string; status: string }[] };
  const list = await (await request.get(root+"discharge/plans", { headers })).json();
  const id = list.results.find((row: { reference: string }) => row.reference === "DISCHARGE-BROWSER").id as string;
  async function detail(): Promise<Detail> { return (await request.get(root+`discharge/plans/${id}`, { headers })).json(); }
  async function status(text: string) { await expect(page.getByRole("status")).toContainText(text); await expect(page.getByRole("heading", { name: "Care plan · DISCHARGE-BROWSER", exact: true })).toBeVisible(); }
  async function addWork(kind: string, reference: string, booking = false) {
    await page.getByLabel("Work category", { exact: true }).selectOption(kind);
    await page.getByLabel("Work reference", { exact: true }).fill(reference);
    await page.getByLabel("Work assignee", { exact: true }).selectOption(seed.discharge.assignee);
    await page.getByLabel("Work due", { exact: true }).fill(seed.discharge.starts_at.slice(0, 16));
    await page.getByLabel("Work instructions", { exact: true }).fill("Synthetic assigned coordination task");
    if (booking) {
      await page.getByText("Book a follow-up appointment", { exact: true }).click();
      await page.getByLabel("Follow-up practitioner", { exact: true }).selectOption(seed.discharge.practitioner);
      await page.getByLabel("Follow-up starts", { exact: true }).fill(seed.discharge.starts_at.slice(0, 16));
      await page.getByLabel("Follow-up ends", { exact: true }).fill(seed.discharge.ends_at.slice(0, 16));
    }
    await page.getByRole("button", { name: "Add assigned work", exact: true }).click(); await status("Assigned work created");
  }
  async function complete(reference: string) {
    await page.getByLabel(`Task action ${reference}`, { exact: true }).selectOption("COMPLETE");
    await page.getByLabel(`Outcome ${reference}`, { exact: true }).fill("Synthetic staff review and recorded outcome");
    await page.getByLabel(`Evidence ${reference}`, { exact: true }).fill("REVIEWED-"+reference);
    await page.getByRole("button", { name: `Record task ${reference}`, exact: true }).click(); await status("Task decision recorded");
  }
  await addWork("READINESS", "READY-CHECK");
  await page.getByRole("button", { name: "Add medicine comparison", exact: true }).click();
  await page.getByLabel("admission medicine 1", { exact: true }).fill("Synthetic admission medicine regimen");
  await page.getByLabel("discharge medicine 1", { exact: true }).fill("Synthetic clinician-approved discharge regimen");
  await page.getByLabel("rationale medicine 1", { exact: true }).fill("Synthetic clinician review");
  await page.getByLabel("Medication reconciliation note", { exact: true }).fill("Admission history and existing sources reviewed");
  await page.getByLabel("Patient care instructions", { exact: true }).fill("Synthetic clinician-approved home care instructions.");
  await page.getByRole("button", { name: "Save reconciliation and instructions", exact: true }).click(); await status("save review recorded");
  await page.getByRole("button", { name: "Clinician approve saved review", exact: true }).click(); await status("approve recorded");
  await page.getByRole("button", { name: "Mark ready", exact: true }).click(); await expect(page.getByRole("alert").filter({ hasText: "completed readiness tasks" })).toBeVisible();
  await complete("READY-CHECK");
  await page.getByRole("button", { name: "Mark ready", exact: true }).click(); await status("ready recorded");
  const encounter = await (await request.get(root+`administration/encounters/${seed.discharge.encounter}`, { headers })).json();
  const discharged = await request.patch(root+`administration/encounters/${seed.discharge.encounter}`, { headers, data: { action: "DISCHARGE", version: encounter.version, discharged_at: new Date().toISOString() } });
  expect(discharged.status()).toBe(200);
  const chartResponse = await request.post(root+"administration/chart-entries", { headers, data: { patient: seed.discharge.patient, encounter: seed.discharge.encounter,
    department: "diagnostics", practitioner: seed.discharge.practitioner, kind: "DISCHARGE", recorded_at: new Date().toISOString(), reference: "DISCHARGE-BROWSER-SUMMARY", content: "Synthetic signed discharge handoff" } });
  expect(chartResponse.status()).toBe(201); const chart = await chartResponse.json();
  expect((await request.patch(root+`administration/chart-entries/${chart.id}`, { headers, data: { action: "SIGN", version: chart.version } })).status()).toBe(200);
  await page.getByRole("button", { name: "Refresh board", exact: true }).click();
  await page.getByLabel("Signed discharge summary", { exact: true }).selectOption(chart.id);
  await page.getByRole("button", { name: "Release instructions to patient", exact: true }).click(); await status("release recorded");
  await addWork("PENDING_RESULT", "PENDING-RESULT");
  await addWork("FOLLOW_UP", "FOLLOWUP-VISIT", true);
  await page.getByLabel("Check-in reference", { exact: true }).fill("RECOVERY-CHECK");
  await page.getByLabel("Check-in due", { exact: true }).fill(seed.discharge.starts_at.slice(0, 16));
  await page.getByRole("button", { name: "Schedule patient check-in", exact: true }).click(); await status("Patient check-in scheduled");
  await page.goto(`/portal/healthcare?branch=${seed.branch}`);
  await page.getByLabel("Email", { exact: true }).fill(seed.discharge.email);
  await page.getByLabel("Patient password", { exact: true }).fill(seed.discharge.password);
  await page.getByRole("button", { name: "Sign in to patient services", exact: true }).click();
  await expect(page.getByText("Patient registration: DISCHARGE-SYNTHETIC-PATIENT", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Care plans", exact: true }).click();
  await expect(page.getByText("Synthetic clinician-approved home care instructions.", { exact: true })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download care plan DISCHARGE-BROWSER", exact: true }).click();
  expect((await download).suggestedFilename()).toBe("my-discharge-care.pdf");
  await page.getByRole("combobox", { name: "How are you feeling? RECOVERY-CHECK", exact: true }).selectOption("SAME");
  await page.getByRole("combobox", { name: "Request a staff callback? RECOVERY-CHECK", exact: true }).selectOption("yes");
  await page.getByRole("textbox", { name: "Your update RECOVERY-CHECK", exact: true }).fill("Synthetic request to speak with staff");
  await page.getByRole("button", { name: "Submit check-in RECOVERY-CHECK", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Submitted for staff review");
  await page.goto("/healthcare/discharge");
  await page.getByRole("button", { name: "DISCHARGE-BROWSER", exact: true }).click();
  await expect(page.getByText("Synthetic request to speak with staff", { exact: false })).toBeVisible();
  const current = await detail();
  const escalation = current.tasks.find((row) => row.kind === "ESCALATION")!;
  await complete(escalation.reference);
  await page.getByLabel("Review note RECOVERY-CHECK", { exact: true }).fill("Synthetic callback completed and response reviewed");
  await page.getByLabel("Review evidence RECOVERY-CHECK", { exact: true }).fill("CHECKIN-REVIEW");
  await page.getByRole("button", { name: "Acknowledge reviewed RECOVERY-CHECK", exact: true }).click(); await status("Check-in decision recorded");
  const followup = current.tasks.find((row) => row.reference === "FOLLOWUP-VISIT")!;
  const appointment = await (await request.get(root+`administration/appointments/${followup.appointment}`, { headers })).json();
  expect((await request.patch(root+`administration/appointments/${followup.appointment}`, { headers, data: { action: "CANCEL", version: appointment.version } })).status()).toBe(200);
  await complete("FOLLOWUP-VISIT"); await complete("PENDING-RESULT");
  await page.getByRole("button", { name: "Close coordinated care", exact: true }).click(); await status("close recorded");
  expect((await detail()).status).toBe("CLOSED");
  await page.setViewportSize({ width: 390, height: 844 }); await expectNoPageOverflow(page);
  expect(errors).toEqual([]);
});
