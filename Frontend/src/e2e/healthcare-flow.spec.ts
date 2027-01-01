import { readFileSync } from "node:fs";
import { expect, expectNoPageOverflow, ownerEmail, password, test } from "./fixtures";

test.use({ timezoneId: "UTC" });
test.afterEach(async ({ page }) => { await page.unrouteAll({ behavior: "wait" }); });

test("patient booking, QR token, doctor consoles, private patient progress, kiosk and queue exports use live services", async ({ api, page, request }) => {
  test.setTimeout(300_000);
  const file = process.env.HEALTHCARE_INSURANCE_E2E;
  test.skip(!file, "Requires disposable Healthcare fixture.");
  const seed = JSON.parse(readFileSync(file!, "utf8")) as {
    base: string; workspace: string; branch: string; today: string;
    maker: { id: string; token: string }; checker: { id: string; token: string };
    hospital: { practitioner: string }; frontdesk: { starts_at: string; ends_at: string };
    flow: { patient: string; encounter: string; email: string; password: string; second_practitioner: string };
  };
  const root = seed.base+"/api/v1/healthcare/";
  const headers = { Authorization: `Bearer ${seed.maker.token}`, "X-Workspace": seed.workspace, "X-Branch": seed.branch };
  let actor = seed.maker;
  const workspace = { tenant: "Synthetic Hospital", workspace_key: seed.workspace, role: "OWNER" };
  api.reply("/auth/me", { ...workspace, id: actor.id, workspace_writable: true, entitlements: { features: { healthcare: { enabled: true } } } });
  api.reply("/auth/workspaces", [workspace]);
  api.reply("/auth/login", { account_type: "WORKSPACE", browser_session: true, access: "workspace-access" }, { method: "POST" });
  api.reply("/auth/refresh", { access: "workspace-access" }, { method: "POST" });
  await page.route((url) => url.pathname.startsWith("/api/v1/healthcare/"), async (route) => {
    const url = new URL(route.request().url());
    const isPublicBoundary = url.pathname.startsWith("/api/v1/healthcare/frontdesk/") || url.pathname === "/api/v1/healthcare/flow/display";
    const response = await route.fetch({ url: seed.base+url.pathname+url.search, headers: isPublicBoundary ? route.request().headers() : {
      ...route.request().headers(), authorization: `Bearer ${actor.token}`, "x-workspace": seed.workspace, "x-branch": seed.branch } });
    await route.fulfill({ response });
  });
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/login?next=/healthcare/flow");
  await page.locator('input[name="email"]').fill(ownerEmail);
  await page.locator('input[name="password"]').fill(password);
  await page.getByRole("button", { name: "Sign in to your workspace" }).click();
  await expect(page.getByRole("heading", { name: "Patient Flow & Queue Management", exact: true })).toBeVisible({ timeout: 120_000 });
  for (const [code, practitioner, room] of [["flowa", seed.hospital.practitioner, "Room 11"], ["flowb", seed.flow.second_practitioner, "Room 12"]]) {
    await page.getByLabel("Queue practitioner", { exact: true }).selectOption(practitioner);
    await page.getByLabel("Queue code", { exact: true }).fill(code);
    await page.getByLabel("Public room label", { exact: true }).fill(room);
    await page.getByRole("button", { name: "Create queue", exact: true }).click();
    await expect(page.getByRole("status")).toContainText("Practitioner queue created");
    await expect(page.getByLabel("Queue", { exact: true }).locator("option", { hasText: code.toUpperCase() })).toHaveCount(1);
  }
  const queueList = (await (await request.get(root+"flow/queues", { headers })).json()).results as { id: string; code: string; version: number }[];
  const source = queueList.find((row) => row.code === "flowa")!;
  const target = queueList.find((row) => row.code === "flowb")!;
  async function patientLogin() {
    await page.goto(`/portal/healthcare?branch=${seed.branch}`);
    await page.getByLabel("Email", { exact: true }).fill(seed.flow.email);
    await page.getByLabel("Patient password", { exact: true }).fill(seed.flow.password);
    await page.getByRole("button", { name: "Sign in to patient services", exact: true }).click();
    await expect(page.getByText("Patient registration: FLOW-SYNTHETIC-PATIENT", { exact: true })).toBeVisible();
  }
  await patientLogin();
  await page.getByRole("combobox", { name: "Practitioner", exact: true }).selectOption(seed.hospital.practitioner);
  await page.getByLabel("Appointment start").fill(seed.frontdesk.starts_at.slice(0, 16));
  await page.getByLabel("Appointment end").fill(seed.frontdesk.ends_at.slice(0, 16));
  await page.getByRole("button", { name: "Book appointment", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Your appointment is booked");
  await page.getByRole("button", { name: /^Show check-in QR for/ }).click();
  await page.getByText("Accessible check-in code", { exact: true }).click();
  const pass = await page.locator("figure code").innerText();
  await page.goto("/healthcare/frontdesk");
  await page.getByLabel("Patient check-in code").fill(pass);
  await page.getByRole("button", { name: "Verify and check in", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Arrival recorded");
  const tickets = (await (await request.get(root+`flow/tickets?queue=${source.id}`, { headers })).json()).results as { id: string; token: string }[];
  expect(tickets).toHaveLength(1);
  const first = tickets[0];
  await patientLogin();
  await expect(page.getByText(`Your token ${first.token}`, { exact: true })).toBeVisible();
  await expect(page.getByText("WAITING · Room 11", { exact: true })).toBeVisible();
  await page.goto("/healthcare/flow");
  await page.getByLabel("Queue", { exact: true }).selectOption(source.id);
  await page.getByRole("button", { name: "Pause", exact: true }).click();
  await expect(page.getByRole("button", { name: "Resume", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Resume", exact: true }).click();
  await expect(page.getByRole("button", { name: "Call next", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Call next", exact: true }).click();
  await expect(page.getByRole("status")).toContainText(`Called ${first.token}`);
  await page.getByRole("button", { name: "Rotate display", exact: true }).click();
  const display = page.getByRole("link", { name: "Open waiting-area display", exact: true });
  await expect(display).toBeVisible();
  const displayUrl = (await display.getAttribute("href"))!;
  await page.goto(displayUrl);
  await expect(page.getByRole("heading", { name: first.token, exact: true })).toBeVisible();
  expect(page.url()).not.toContain("display=");
  await expect(page.locator("main")).not.toContainText("FLOW-SYNTHETIC-PATIENT");
  await expect(page.locator("main")).not.toContainText(seed.flow.patient);
  async function queueAction(id: string, action: string) {
    const queues = (await (await request.get(root+"flow/queues", { headers })).json()).results as { id: string; version: number }[];
    const queue = queues.find((item) => item.id === id)!;
    const result = await request.post(root+`flow/queues/${id}`, { headers, data: { action, version: queue.version } });
    expect(result.status()).toBe(200);
  }
  await queueAction(source.id, "PAUSE");
  await expect(page.getByText("Queue paused — please wait", { exact: true })).toBeVisible({ timeout: 20_000 });
  await queueAction(source.id, "RESUME");
  await page.goto("/healthcare/flow");
  await page.getByLabel("Queue", { exact: true }).selectOption(source.id);
  async function tokenAction(token: string, action: string, reference = "", destination = "") {
    await page.getByLabel(`Action for ${token}`, { exact: true }).selectOption(action);
    if (reference) await page.getByLabel(`Reference for ${token}`, { exact: true }).fill(reference);
    if (destination) await page.getByLabel(`Transfer destination for ${token}`, { exact: true }).selectOption(destination);
    await page.getByRole("button", { name: `Apply to ${token}`, exact: true }).click();
  }
  await tokenAction(first.token, "RECALL");
  await expect(page.getByRole("status")).toContainText(`${first.token}: CALLED`);
  await page.getByLabel(`Encounter for ${first.token}`, { exact: true }).fill(seed.flow.encounter);
  await tokenAction(first.token, "START");
  await expect(page.getByRole("cell", { name: "IN_CONSULTATION", exact: true })).toBeVisible();
  await tokenAction(first.token, "TRANSFER", "Synthetic second practitioner review", target.id);
  await expect(page.getByRole("status")).toContainText(`${first.token}: TRANSFERRED`);
  actor = seed.checker;
  api.reply("/auth/me", { ...workspace, id: actor.id, role: "FINANCE", workspace_writable: true, entitlements: { features: { healthcare: { enabled: true } } } });
  await page.goto("/healthcare/flow");
  await page.getByLabel("Queue", { exact: true }).selectOption(target.id);
  const transferred = (await (await request.get(root+`flow/tickets?queue=${target.id}`, { headers })).json()).results[0] as { token: string };
  await expect(page.getByRole("cell", { name: transferred.token, exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Call next", exact: true }).click();
  await expect(page.getByRole("status")).toContainText(`Called ${transferred.token}`);
  await tokenAction(transferred.token, "START");
  await expect(page.getByRole("cell", { name: "IN_CONSULTATION", exact: true })).toBeVisible();
  await tokenAction(transferred.token, "FINISH");
  await expect(page.getByRole("status")).toContainText(`${transferred.token}: COMPLETED`);
  await page.getByText("Show visit history for the report end date", { exact: true }).click();
  await expect(page.getByRole("cell", { name: "COMPLETED", exact: true })).toBeVisible();
  await page.getByRole("button", { name: `History ${transferred.token}`, exact: true }).click();
  await expect(page.getByRole("cell", { name: "TRANSFER_RECEIVED", exact: true })).toBeVisible();
  for (const output of ["CSV", "PDF"]) {
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: `Export queue ${output}`, exact: true }).click();
    expect((await download).suggestedFilename()).toBe(`patient-flow.${output.toLowerCase()}`);
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await expectNoPageOverflow(page);
  await patientLogin();
  await expect(page.getByText(`Your token ${transferred.token}`, { exact: true })).toBeVisible();
  await expect(page.getByText("COMPLETED · Room 12", { exact: true })).toBeVisible();
  await queueAction(source.id, "REVOKE_DISPLAY");
  await page.goto(displayUrl);
  await expect(page.getByRole("status")).toContainText("Queue information unavailable");
  await expect(page.getByRole("heading", { name: first.token, exact: true })).toHaveCount(0);
  await queueAction(source.id, "CLOSE");
  await queueAction(target.id, "CLOSE");
  expect(errors).toEqual([]);
});
