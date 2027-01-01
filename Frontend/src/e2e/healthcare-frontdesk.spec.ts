import { readFileSync } from "node:fs";
import { createHmac } from "node:crypto";
import { expect, expectNoPageOverflow, ownerEmail, password, test } from "./fixtures";

test.use({ timezoneId: "UTC" });
test.afterEach(async ({ page }) => { await page.unrouteAll({ behavior: "wait" }); });

test("patient front desk completes registration, QR arrival, private downloads, payment and secure communication", async ({ api, page, request }) => {
  test.setTimeout(300_000);
  const file = process.env.HEALTHCARE_INSURANCE_E2E;
  test.skip(!file, "Requires disposable Healthcare Django fixture.");
  const seed = JSON.parse(readFileSync(file!, "utf8")) as {
    base: string; workspace: string; branch: string; today: string;
    maker: { id: string; token: string }; checker: { id: string; token: string };
    hospital: { patient: string; encounter: string; practitioner: string };
    frontdesk: { starts_at: string; ends_at: string; report: string };
  };
  const headers = { Authorization: `Bearer ${seed.maker.token}`, "X-Workspace": seed.workspace, "X-Branch": seed.branch };
  const root = `${seed.base}/api/v1/healthcare/`;
  const workspace = { tenant: "Synthetic Hospital", workspace_key: seed.workspace, role: "OWNER" };
  api.reply("/auth/me", { ...workspace, id: seed.maker.id, workspace_writable: true, entitlements: { features: { healthcare: { enabled: true } } } });
  api.reply("/auth/workspaces", [workspace]);
  api.reply("/auth/login", { account_type: "WORKSPACE", browser_session: true, access: "workspace-access" }, { method: "POST" });
  api.reply("/auth/refresh", { access: "workspace-access" }, { method: "POST" });
  await page.route((url) => url.pathname.startsWith("/api/v1/healthcare/"), async (route) => {
    const url = new URL(route.request().url());
    const isPatient = url.pathname.startsWith("/api/v1/healthcare/frontdesk/");
    const response = await route.fetch({ url: seed.base+url.pathname+url.search,
      headers: isPatient ? route.request().headers() : { ...route.request().headers(), ...headers } });
    await route.fulfill({ response });
  });
  const pageErrors: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  // Real invoice creation and independent posting through the existing services.
  const created = await request.post(root+"administration/patient-invoices", { headers, data: {
    patient: seed.hospital.patient, encounter: seed.hospital.encounter, department: "diagnostics", reference: "FRONTDESK-INVOICE",
    issued_on: seed.today, due_on: seed.today, lines: [{ code: "VISIT", description: "Synthetic visit", kind: "SERVICE", quantity: "1", unit_price: "100", discount: "0", tax_amount: "0" }],
  } });
  expect(created.status()).toBe(201);
  const invoice = await created.json() as { id: string; version: number };
  const posted = await request.patch(root+`administration/patient-invoices/${invoice.id}`, {
    headers: { ...headers, Authorization: `Bearer ${seed.checker.token}` }, data: { version: invoice.version, action: "APPROVE" },
  });
  expect(posted.status()).toBe(200);
  await page.goto("/login?next=/healthcare/frontdesk");
  await page.locator('input[name="email"]').fill(ownerEmail);
  await page.locator('input[name="password"]').fill(password);
  await page.getByRole("button", { name: "Sign in to your workspace" }).click();
  await expect(page.getByRole("heading", { name: "Patient Front Desk", exact: true })).toBeVisible({ timeout: 120_000 });
  await page.getByLabel("Patient registration", { exact: true }).selectOption(seed.hospital.patient);
  await page.getByLabel("Verified patient email").fill("frontdesk.browser@example.test");
  await page.getByLabel("Identity verification reference").fill("SYNTHETIC-REGISTRATION-CHECK");
  await page.getByText("I verified this patient's identity and email.", { exact: true }).click();
  await page.getByRole("button", { name: "Send patient invitation", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Patient invitation sent");
  const mailbox = await request.get(seed.base+"/_fixture/frontdesk", { headers });
  const emails = (await mailbox.json()).emails as { body: string }[];
  const invitation = emails.at(-1)!.body.match(/#invite=([^&\s]+)/)![1];
  const patientPassword = "Patient-browser-739!";
  async function patientLogin() {
    await page.goto(`/portal/healthcare?branch=${seed.branch}`);
    await page.getByLabel("Email", { exact: true }).fill("frontdesk.browser@example.test");
    await page.getByLabel("Patient password", { exact: true }).fill(patientPassword);
    await page.getByRole("button", { name: "Sign in to patient services", exact: true }).click();
    await expect(page.getByText("Patient registration: HMS-SYNTHETIC-PATIENT", { exact: true })).toBeVisible();
  }
  await page.goto(`/portal/healthcare#invite=${invitation}&branch=${seed.branch}`);
  await page.getByLabel("New patient password").fill(patientPassword);
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Activate patient access", exact: true }).click();
  await expect(page.getByText("Patient registration: HMS-SYNTHETIC-PATIENT", { exact: true })).toBeVisible();
  expect(page.url()).not.toContain("invite=");
  await page.getByRole("combobox", { name: "Practitioner", exact: true }).selectOption(seed.hospital.practitioner);
  await page.getByLabel("Appointment start").fill(seed.frontdesk.starts_at.slice(0, 16));
  await page.getByLabel("Appointment end").fill(seed.frontdesk.ends_at.slice(0, 16));
  await page.getByRole("button", { name: "Book appointment", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Your appointment is booked");
  await page.getByRole("button", { name: /^Show check-in QR for/ }).click();
  await expect(page.getByAltText("One-time appointment check-in QR")).toBeVisible();
  await page.getByText("Accessible check-in code", { exact: true }).click();
  const pass = await page.locator("figure code").innerText();
  await page.goto("/healthcare/frontdesk");
  await page.getByLabel("Patient check-in code").fill(pass);
  await page.getByRole("button", { name: "Verify and check in", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Arrival recorded");
  await patientLogin();
  await expect(page.getByText(/APPT-.*ARRIVED/)).toBeVisible();
  await page.getByRole("button", { name: "Documents", exact: true }).click();
  let download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download discharge FRONTDESK-REPORT", exact: true }).click();
  expect((await download).suggestedFilename()).toBe("discharge.pdf");
  download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download invoice FRONTDESK-INVOICE", exact: true }).click();
  expect((await download).suggestedFilename()).toBe("invoice.pdf");
  // Only the provider's browser surface is simulated. Server capture verification,
  // patient ownership checks, receipt creation and finance posting are real.
  await page.exposeFunction("syntheticCheckout", (order: string) => {
    const payment = "pay_"+order.slice("order_".length);
    return { razorpay_order_id: order, razorpay_payment_id: payment,
      razorpay_signature: createHmac("sha256", "frontdesk-fixture-checkout-secret").update(`${order}|${payment}`).digest("hex") };
  });
  await page.evaluate(() => {
    type Options = { order_id: string; handler: (result: { razorpay_order_id: string; razorpay_payment_id: string; razorpay_signature: string }) => void };
    const fixture = window as unknown as { Razorpay: new (options: Options) => { open: () => void }; syntheticCheckout: (order: string) => Promise<Parameters<Options["handler"]>[0]> };
    fixture.Razorpay = class { constructor(private options: Options) {} open() { void fixture.syntheticCheckout(this.options.order_id).then(this.options.handler); } };
  });
  await page.getByRole("button", { name: "Payments", exact: true }).click();
  await page.getByRole("button", { name: "Pay FRONTDESK-INVOICE", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Payment captured");
  await expect(page.getByText(/CAPTURED · Ledger PENDING/)).toBeVisible();
  const attempts = await request.get(root+"frontdesk-staff/payments", { headers });
  const attempt = (await attempts.json()).attempts.find((row: { invoice_reference: string }) => row.invoice_reference === "FRONTDESK-INVOICE");
  const money = await request.get(root+"administration/patient-money", { headers });
  const receipt = (await money.json()).results.find((row: { reference: string }) => row.reference === "ONLINE-"+attempt.id.replaceAll("-", ""));
  expect(receipt).toBeTruthy();
  const approved = await request.patch(root+`administration/patient-money/${receipt.id}`, {
    headers: { ...headers, Authorization: `Bearer ${seed.checker.token}` }, data: { version: receipt.version, action: "APPROVE" },
  });
  expect(approved.status()).toBe(200);
  await page.getByRole("button", { name: "Messages", exact: true }).click();
  await page.getByRole("checkbox").check();
  await expect(page.getByRole("checkbox")).toBeChecked();
  await page.getByLabel("Message to hospital").fill("Synthetic appointment administration question");
  await page.getByRole("button", { name: "Send secure message", exact: true }).click();
  await expect(page.getByText("Synthetic appointment administration question", { exact: true })).toBeVisible();
  // ARRIVED appointments no longer receive upcoming reminders. Test a new future booking.
  await page.getByRole("button", { name: "Appointments", exact: true }).click();
  await page.getByRole("combobox", { name: "Practitioner", exact: true }).selectOption(seed.hospital.practitioner);
  const nextStart = new Date(new Date(seed.frontdesk.ends_at).getTime()+5*60_000).toISOString();
  const nextEnd = new Date(new Date(nextStart).getTime()+20*60_000).toISOString();
  await page.getByLabel("Appointment start").fill(nextStart.slice(0, 16));
  await page.getByLabel("Appointment end").fill(nextEnd.slice(0, 16));
  await page.getByRole("button", { name: "Book appointment", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Your appointment is booked");
  const reminders = await request.post(seed.base+"/_fixture/frontdesk", { headers });
  expect((await reminders.json()).delivered).toBe(1);
  expect((await (await request.post(seed.base+"/_fixture/frontdesk", { headers })).json()).delivered).toBe(0);
  await page.goto("/healthcare/frontdesk");
  await page.getByLabel("Patient registration", { exact: true }).selectOption(seed.hospital.patient);
  await page.getByRole("button", { name: "Load patient conversation", exact: true }).click();
  await expect(page.getByText("Synthetic appointment administration question", { exact: true })).toBeVisible();
  await page.getByLabel("Reply to patient", { exact: true }).fill("Synthetic hospital reply");
  await page.getByRole("button", { name: "Send hospital reply", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Secure reply sent");
  await patientLogin();
  await page.getByRole("button", { name: "Messages", exact: true }).click();
  await expect(page.getByText("Synthetic hospital reply", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Payments", exact: true }).click();
  await expect(page.getByText("FRONTDESK-INVOICE · INR 0.00 outstanding", { exact: true })).toBeVisible();
  await expect(page.getByText(/CAPTURED · Ledger POSTED/)).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expectNoPageOverflow(page);
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Patient sign in", exact: true })).toBeVisible();
  expect(pageErrors).toEqual([]);
});

