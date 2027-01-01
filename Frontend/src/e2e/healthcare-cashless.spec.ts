import { readFileSync } from "node:fs";
import { expect, expectNoPageOverflow, ownerEmail, password, test } from "./fixtures";

test.use({ timezoneId: "UTC" });
test.afterEach(async ({ page }) => { await page.unrouteAll({ behavior: "wait" }); });

test("cashless coverage, query, enhancement, final allocation, appeal and existing ERP settlement work end to end", async ({ api, page, request }) => {
  test.setTimeout(360_000);
  const file = process.env.HEALTHCARE_INSURANCE_E2E;
  test.skip(!file, "Requires isolated Healthcare Django fixture.");
  const seed = JSON.parse(readFileSync(file!, "utf8")) as {
    base: string; workspace: string; today: string; branch: string; document_base64: string;
    maker: { id: string; token: string }; checker: { id: string; token: string };
    cashless: { patient: string; encounter: string; policy: string; assignee: string; bank: string; receivable: string };
  };
  let actor = seed.maker;
  const root = seed.base+"/api/v1/healthcare/";
  const header = (who = seed.maker) => ({ Authorization: `Bearer ${who.token}`, "X-Workspace": seed.workspace, "X-Branch": seed.branch });
  const workspace = { tenant: "Synthetic Hospital", workspace_key: seed.workspace, role: "OWNER" };
  function profile() { api.reply("/auth/me", { ...workspace, id: actor.id, role: actor === seed.maker ? "OWNER" : "FINANCE", workspace_writable: true,
    entitlements: { features: { healthcare: { enabled: true }, healthcare_claims: { enabled: true } } } }); }
  profile(); api.reply("/auth/workspaces", [workspace]);
  api.reply("/auth/login", { account_type: "WORKSPACE", browser_session: true, access: "workspace-access" }, { method: "POST" });
  api.reply("/auth/refresh", { access: "workspace-access" }, { method: "POST" });
  await page.route((url) => url.pathname.startsWith("/api/v1/healthcare/"), async (route) => {
    const url = new URL(route.request().url());
    const response = await route.fetch({ url: seed.base+url.pathname+url.search,
      headers: { ...route.request().headers(), authorization: `Bearer ${actor.token}`, "x-workspace": seed.workspace, "x-branch": seed.branch } });
    await route.fulfill({ response });
  });
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const billResponse = await request.post(root+"administration/patient-invoices", { headers: header(), data: { patient: seed.cashless.patient,
    encounter: seed.cashless.encounter, department: "diagnostics", reference: "CASHLESS-BROWSER-INVOICE", issued_on: seed.today, due_on: seed.today,
    lines: [{ code: "PACKAGE", description: "Synthetic admission package", kind: "PACKAGE", quantity: "1", unit_price: "100", discount: "0", tax_amount: "0" }] } });
  expect(billResponse.status()).toBe(201);
  const bill = await billResponse.json() as { id: string; version: number };
  expect((await request.patch(root+`administration/patient-invoices/${bill.id}`, { headers: header(seed.checker), data: { version: bill.version, action: "APPROVE" } })).status()).toBe(200);
  await page.goto("/login?next=/healthcare/cashless");
  await page.locator('input[name="email"]').fill(ownerEmail); await page.locator('input[name="password"]').fill(password);
  await page.getByRole("button", { name: "Sign in to your workspace" }).click();
  await expect(page.getByRole("heading", { name: "Cashless Insurance & Preauthorization", exact: true })).toBeVisible({ timeout: 120_000 });
  await page.getByLabel("Case patient", { exact: true }).selectOption(seed.cashless.patient);
  await page.getByLabel("Case encounter", { exact: true }).selectOption(seed.cashless.encounter);
  await page.getByLabel("Case policy", { exact: true }).selectOption(seed.cashless.policy);
  await page.getByLabel("Case reference", { exact: true }).fill("CASHLESS-BROWSER");
  await page.getByLabel("Coverage service date", { exact: true }).fill(seed.today);
  await page.getByRole("button", { name: "Create cashless case", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Case CASHLESS-BROWSER", exact: true })).toBeVisible();
  const caseId = (await (await request.get(root+"cashless/cases", { headers: header() })).json()).results.find((row: { reference: string }) => row.reference === "CASHLESS-BROWSER").id as string;
  async function detail() { return (await (await request.get(root+`cashless/cases/${caseId}`, { headers: header() })).json()) as {
    version: number; claim: string | null; insurer_received: string; patient_outstanding: string; status: string;
    documents: { id: string }[]; requests: { id: string; reference: string; status: string; version: number; queries: { id: string }[] }[];
    followups: { id: string; reference: string; status: string }[];
  }; }
  async function asActor(who: typeof seed.maker) { actor = who; profile(); await page.goto("/healthcare/cashless"); await page.getByRole("button", { name: "Open CASHLESS-BROWSER", exact: true }).click(); await expect(page.getByRole("heading", { name: "Case CASHLESS-BROWSER", exact: true })).toBeVisible(); }
  async function begin(label: string, action: string) { await page.getByLabel(`Action for ${label}`, { exact: true }).selectOption(action); }
  async function fill(label: string, values: Record<string, string>) {
    for (const [name, value] of Object.entries(values)) { const field = page.getByLabel(`${name} for ${label}`, { exact: true });
      if (await field.evaluate((element) => element.tagName === "SELECT")) await field.selectOption(value); else await field.fill(value); }
  }
  async function record(label: string) { await page.getByRole("button", { name: `Record ${label} action`, exact: true }).click(); await expect(page.getByRole("status")).toContainText("Insurance workflow recorded"); }
  await begin("CASHLESS-BROWSER", "VERIFY_COVERAGE");
  await fill("CASHLESS-BROWSER", { Reference: "COVERAGE-SOURCE", "Coverage limit": "150", "Expires on": seed.today, Content: "Synthetic source-verified benefit evidence" });
  await record("CASHLESS-BROWSER");
  await page.getByLabel("Evidence reference", { exact: true }).fill("AUTHORIZATION-EVIDENCE");
  await page.getByLabel("Evidence kind", { exact: true }).selectOption("AUTHORIZATION");
  await page.getByLabel("Private evidence file", { exact: true }).setInputFiles({ name: "authorization.pdf", mimeType: "application/pdf", buffer: Buffer.from(seed.document_base64, "base64") });
  await page.getByRole("button", { name: "Upload insurance evidence", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Private insurance evidence uploaded");
  await expect(page.getByRole("button", { name: "Download AUTHORIZATION-EVIDENCE", exact: true })).toBeVisible();
  const doc = (await detail()).documents[0].id;
  const downloaded = page.waitForEvent("download"); await page.getByRole("button", { name: "Download AUTHORIZATION-EVIDENCE", exact: true }).click(); expect((await downloaded).suggestedFilename()).toBe("authorization.pdf");
  async function createRound(kind: string, ref: string, amount: string) {
    await page.getByLabel("Request kind", { exact: true }).selectOption(kind);
    await page.getByLabel("Request reference", { exact: true }).fill(ref);
    await page.getByLabel("Cumulative requested amount", { exact: true }).fill(amount);
    await page.getByLabel("Request deadline", { exact: true }).fill(seed.today);
    await page.getByLabel("Request assignee", { exact: true }).selectOption(seed.cashless.assignee);
    if (kind === "FINAL") await page.getByLabel("Final posted invoice", { exact: true }).selectOption(bill.id);
    await page.getByRole("button", { name: "Create authorization request", exact: true }).click();
    await expect(page.getByRole("heading", { name: `${ref} · ${kind} · DRAFT`, exact: true })).toBeVisible();
    await begin(ref, "SUBMIT"); await fill(ref, { Reference: ref+"-SUBMITTED", Document: doc }); await record(ref);
    await expect(page.getByRole("heading", { name: `${ref} · ${kind} · SUBMITTED`, exact: true })).toBeVisible();
  }
  async function approve(ref: string, kind: string, amount: string) {
    await asActor(seed.checker); await begin(ref, "APPROVE");
    await fill(ref, { Reference: ref+"-APPROVED", "Approved amount": amount, Document: doc, Content: "Recorded payer approval evidence" });
    await record(ref); await expect(page.getByRole("heading", { name: `${ref} · ${kind} · APPROVED`, exact: true })).toBeVisible();
  }
  await createRound("INITIAL", "AUTH-INITIAL", "60");
  expect((await (await request.post(seed.base+"/_fixture/cashless", { headers: header() })).json()).delivered).toBe(1);
  expect((await (await request.post(seed.base+"/_fixture/cashless", { headers: header() })).json()).delivered).toBe(0);
  await asActor(seed.checker); await begin("AUTH-INITIAL", "QUERY"); await fill("AUTH-INITIAL", { Reference: "PAYER-QUERY", Content: "Synthetic insurer requests supporting evidence" }); await record("AUTH-INITIAL");
  await expect(page.getByRole("heading", { name: "AUTH-INITIAL · INITIAL · QUERY", exact: true })).toBeVisible();
  await asActor(seed.maker); await begin("AUTH-INITIAL", "ANSWER");
  await fill("AUTH-INITIAL", { Query: (await detail()).requests[0].queries[0].id, Reference: "QUERY-ANSWER", Document: doc, Content: "Synthetic query answer with evidence" }); await record("AUTH-INITIAL");
  await approve("AUTH-INITIAL", "INITIAL", "50");
  await asActor(seed.maker); await createRound("ENHANCEMENT", "AUTH-ENHANCEMENT", "90"); await approve("AUTH-ENHANCEMENT", "ENHANCEMENT", "80");
  await asActor(seed.maker); await createRound("FINAL", "AUTH-FINAL", "70"); await approve("AUTH-FINAL", "FINAL", "70");
  await asActor(seed.maker); await begin("CASHLESS-BROWSER", "ACK_FINAL");
  await fill("CASHLESS-BROWSER", { Request: (await detail()).requests.find((row) => row.reference === "AUTH-FINAL")!.id, Reference: "FINAL-BILLING-ACK" }); await record("CASHLESS-BROWSER");
  await begin("CASHLESS-BROWSER", "PREPARE_CLAIM"); await fill("CASHLESS-BROWSER", { Reference: "CLAIM-PREPARED" }); await record("CASHLESS-BROWSER");
  const claimId = (await detail()).claim!;
  await page.getByRole("link", { name: "Open linked claim and settlement journals", exact: true }).click();
  await page.getByRole("button", { name: "Validate claim", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "Validation recorded" })).toBeVisible();
  await page.getByLabel("Payer submission reference", { exact: true }).fill("CASHLESS-CLAIM-SUBMITTED");
  await page.getByLabel("Submission date", { exact: true }).fill(seed.today);
  await page.getByRole("button", { name: "Record external submission", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "Submission recorded" })).toBeVisible();
  await page.getByRole("link", { name: "Cashless decisions and appeals", exact: true }).click();
  let claim: { version: number; history: { action: string }[] };
  let response;
  await begin("CASHLESS-BROWSER", "RECORD_CLAIM_DENIAL");
  await fill("CASHLESS-BROWSER", { Reference: "PAYER-DENIAL", Reason: "DOCUMENTS", Document: doc, Assignee: seed.cashless.assignee, "Due on": seed.today, Content: "Recorded payer denial pending appeal" }); await record("CASHLESS-BROWSER");
  await expect(page.getByRole("heading", { name: "PAYER-DENIAL · CLAIM · OPEN", exact: true })).toBeVisible();
  await begin("PAYER-DENIAL", "APPEAL"); await fill("PAYER-DENIAL", { Reference: "APPEAL-SUBMITTED", Document: doc, Content: "Appeal evidence recorded" }); await record("PAYER-DENIAL");
  await asActor(seed.checker); await begin("PAYER-DENIAL", "OVERTURNED"); await fill("PAYER-DENIAL", { Reference: "APPEAL-ACCEPTED", Document: doc, Content: "Recorded payer overturn response" }); await record("PAYER-DENIAL");
  await asActor(seed.maker); await begin("PAYER-DENIAL", "RESUBMIT_CLAIM"); await fill("PAYER-DENIAL", { Reference: "CASHLESS-CLAIM-RESUBMITTED", Content: "Original claim resubmitted with retained evidence" }); await record("PAYER-DENIAL");
  claim = await (await request.get(root+`insurance/claims/${claimId}`, { headers: header() })).json();
  expect(claim.history.filter((row: { action: string }) => row.action === "SUBMIT")).toHaveLength(2);
  response = await request.post(root+`insurance/claims/${claimId}/settlements`, { headers: header(), data: { version: claim.version, amount: "70", reference: "PAYER-REMITTANCE", received_on: seed.today, final: true, reported_deduction: "0", cash_account_id: seed.cashless.bank, receivable_account_id: seed.cashless.receivable } });
  expect(response.status()).toBe(201); const receipt = await response.json();
  expect((await request.post(root+`insurance/claims/${claimId}/settlements/${receipt.id}`, { headers: header(seed.checker), data: { version: receipt.version, action: "RECONCILE" } })).status()).toBe(200);
  response = await request.post(root+"administration/patient-money", { headers: header(), data: { patient: seed.cashless.patient, invoice: bill.id, department: "diagnostics", reference: "CASHLESS-PATIENT-SHARE", kind: "RECEIPT", tender: "BANK", amount: "30", recorded_on: seed.today } });
  expect(response.status()).toBe(201); const patientReceipt = await response.json();
  expect((await request.patch(root+`administration/patient-money/${patientReceipt.id}`, { headers: header(seed.checker), data: { version: patientReceipt.version, action: "APPROVE" } })).status()).toBe(200);
  await page.getByRole("button", { name: "Refresh insurance", exact: true }).click();
  await begin("CASHLESS-BROWSER", "CLOSE"); await fill("CASHLESS-BROWSER", { Reference: "BILLING-CLEARED", Content: "Both balances reconciled; clinical discharge is separate" }); await record("CASHLESS-BROWSER");
  expect((await detail()).status).toBe("CLOSED"); expect(Number((await detail()).patient_outstanding)).toBe(0);
  await expect(page.getByLabel("Insurance report end", { exact: true })).toHaveValue(seed.today);
  await expect(page.getByRole("table").last().getByRole("row").filter({ hasText: "CASHLESS-BROWSER" })).toContainText("CLOSED");
  for (const output of ["CSV", "PDF"]) { const download = page.waitForEvent("download"); await page.getByRole("button", { name: `Export cashless ${output}`, exact: true }).click(); expect((await download).suggestedFilename()).toBe(`cashless.${output.toLowerCase()}`); }
  await page.setViewportSize({ width: 390, height: 844 }); await expectNoPageOverflow(page); expect(errors).toEqual([]);
});
