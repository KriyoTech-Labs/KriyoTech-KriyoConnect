import { readFileSync } from "node:fs";
import { expect, expectNoPageOverflow, ownerEmail, password, test } from "./fixtures";

test("maps approved insurer tariffs, retains submitted evidence, and uploads private contract documents", async ({ api, page }) => {
  test.setTimeout(240_000);
  page.setDefaultNavigationTimeout(30_000);
  const seedFile = process.env.HEALTHCARE_INSURANCE_E2E;
  test.skip(!seedFile, "Requires the disposable Healthcare Django and scanner fixtures.");
  const seed = JSON.parse(readFileSync(seedFile!, "utf8")) as {
    base: string; workspace: string; branch: string; insurer: string; policy: string; today: string; document_base64: string;
    maker: { id: string; token: string }; checker: { id: string; token: string };
  };
  const pdf = Buffer.from(seed.document_base64, "base64");
  let uploadedDocument: { id: string; private_file?: string; url?: string } | undefined;
  let actor = seed.maker;
  const workspace = { tenant: "Synthetic Hospital", workspace_key: seed.workspace, role: "OWNER" };
  const profile = () => api.reply("/auth/me", { ...workspace, id: actor.id, workspace_writable: true,
    entitlements: { features: { healthcare: { enabled: true }, healthcare_claims: { enabled: true } } } });
  profile();
  api.reply("/auth/workspaces", [workspace]);
  api.reply("/auth/login", { account_type: "WORKSPACE", browser_session: true, access: "workspace-access" }, { method: "POST" });
  api.reply("/auth/refresh", { access: "workspace-access" }, { method: "POST" });
  await page.route((url) => url.pathname.includes("/api/v1/healthcare/"), async (route) => {
    const url = new URL(route.request().url());
    const type = route.request().headers()["content-type"];
    const response = await route.fetch({ url: seed.base + url.pathname + url.search,
      headers: { authorization: `Bearer ${actor.token}`, "x-workspace": seed.workspace, ...(type ? { "content-type": type } : {}) } });
    const body = await response.body();
    if (route.request().method() === "POST" && url.pathname.endsWith("/documents") && response.status() === 201) {
      uploadedDocument = JSON.parse(body.toString("utf8"));
    }
    const headers = { ...response.headers() };
    // The proxy forwards decoded bytes, so upstream transfer lengths and encodings no longer apply.
    delete headers["content-length"]; delete headers["content-encoding"]; delete headers["transfer-encoding"];
    await route.fulfill({ status: response.status(), headers, body });
  });
  await page.goto("/login?next=/healthcare/contracts");
  await page.locator('input[name="email"]').fill(ownerEmail);
  await page.locator('input[name="password"]').fill(password);
  await page.getByRole("button", { name: "Sign in to your workspace" }).click();
  await expect(page.getByRole("heading", { name: "Healthcare contracts" })).toBeVisible({ timeout: 60_000 });
  await page.locator("main").getByLabel("Branch", { exact: true }).selectOption(seed.branch);
  await page.getByLabel("Contract type", { exact: true }).selectOption("INSURER");
  for (const [field, value] of [["Contract number", "BROWSER-TARIFF"], ["Contract title", "Insurer lab tariff"],
    ["Department code", "diagnostics"], ["Insurer ID", seed.insurer], ["Effective date", seed.today],
    ["Expiry date", "2099-01-01"], ["Rate 1 item code", "LAB-PRICE"], ["Rate 1 unit", "EA"], ["Rate 1 amount", "100"]]) {
    await page.getByLabel(field, { exact: true }).fill(value);
  }
  const [created] = await Promise.all([
    page.waitForResponse((res) => new URL(res.url()).pathname.endsWith("/healthcare/contracts") && res.request().method() === "POST"),
    page.getByRole("button", { name: "Create contract draft" }).click(),
  ]);
  expect(created.status()).toBe(201);
  const contract = await created.json();
  await page.getByRole("button", { name: "Open BROWSER-TARIFF" }).click();
  await page.getByLabel("Private contract file", { exact: true }).setInputFiles({ name: "insurer-tariff.pdf", mimeType: "application/pdf", buffer: pdf });
  await page.getByLabel("Document evidence reference", { exact: true }).fill("BROWSER-SIGNED-TARIFF");
  const [uploaded] = await Promise.all([
    page.waitForResponse((res) => new URL(res.url()).pathname.endsWith(`/contracts/${contract.id}/documents`) && res.request().method() === "POST"),
    page.getByRole("button", { name: "Upload private document", exact: true }).click(),
  ]);
  expect(uploaded.status()).toBe(201);
  expect(uploaded.headers()["cache-control"]).toBe("private, no-store");
  expect(uploadedDocument).toBeDefined();
  const document = uploadedDocument!;
  expect(document.private_file).toBeUndefined();
  expect(document.url).toBeUndefined();
  await expect(page.getByText("Private document uploaded.", { exact: true })).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "Open BROWSER-TARIFF" }).click();
  const [download, source] = await Promise.all([
    page.waitForEvent("download"),
    page.waitForResponse((res) => new URL(res.url()).pathname.endsWith(`/documents/${document.id}/download`)),
    page.getByRole("button", { name: "Download insurer-tariff.pdf", exact: true }).click(),
  ]);
  expect(source.status()).toBe(200);
  expect(source.headers()["cache-control"]).toBe("private, no-store");
  expect(download.suggestedFilename()).toBe("insurer-tariff.pdf");
  expect(readFileSync((await download.path())!)).toEqual(pdf);
  await page.getByLabel("Private contract file", { exact: true }).setInputFiles({ name: "rejected.pdf", mimeType: "application/pdf", buffer: Buffer.concat([pdf, Buffer.from("unapproved fixture")]) });
  await page.getByLabel("Document evidence reference", { exact: true }).fill("BROWSER-REJECTED");
  await page.getByRole("button", { name: "Upload private document", exact: true }).click();
  await expect(page.getByText("The document was rejected by malware scanning.", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Download rejected.pdf" })).toHaveCount(0);

  for (const [field, value] of [["Mapped service code", "LAB_TARIFF"], ["Mapped service unit", "EA"],
    ["Mapped contract item", "LAB-PRICE"], ["Mapped rate unit", "EA"]]) await page.getByLabel(field, { exact: true }).fill(value);
  await page.getByRole("button", { name: "Add insurer service mapping", exact: true }).click();
  await expect(page.getByRole("cell", { name: "LAB_TARIFF", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Submit contract for approval", exact: true }).click();
  await expect(page.getByRole("row").filter({ hasText: "BROWSER-TARIFF" })).toContainText("APPROVAL_PENDING");
  actor = seed.checker; profile();
  await page.reload();
  await page.getByRole("button", { name: "Open BROWSER-TARIFF" }).click();
  await page.getByRole("button", { name: "Approve contract", exact: true }).click();
  await expect(page.getByRole("row").filter({ hasText: "BROWSER-TARIFF" })).toContainText("APPROVED");

  await page.goto("/healthcare/insurance");
  await page.locator("main").getByLabel("Branch", { exact: true }).selectOption(seed.branch);
  await page.locator('select[name="policy"]').selectOption(seed.policy, { force: true });
  for (const [field, value] of [["Claim source reference", "BROWSER-TARIFF-CLAIM"], ["Service date", seed.today],
    ["Gross billed amount", "250"], ["Contractual deduction", "50"], ["Claimed amount", "200"],
    ["Tariff service code", "LAB_TARIFF"], ["Tariff service unit", "EA"], ["Tariff service quantity", "2"],
    ["Invoice evidence reference", "BROWSER-INVOICE"], ["Service evidence reference", "BROWSER-SERVICE"]]) {
    await page.getByLabel(field, { exact: true }).fill(value);
  }
  await page.getByRole("button", { name: "Create claim", exact: true }).click();
  await expect(page.getByText("Claim created.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Open BROWSER-TARIFF-CLAIM", exact: true }).click();
  await page.getByRole("button", { name: "Validate claim", exact: true }).click();
  await expect(page.getByRole("heading", { name: "BROWSER-TARIFF-CLAIM · Ready", exact: true })).toBeVisible();
  await expect(page.getByText("BROWSER-TARIFF · Rate 100.000000 × 2.000 · Net 200.00", { exact: true })).toBeVisible();
  await page.getByLabel("Payer submission reference", { exact: true }).fill("BROWSER-TARIFF-SUBMITTED");
  await page.getByLabel("Submission date", { exact: true }).fill(seed.today);
  await page.getByRole("button", { name: "Record external submission", exact: true }).click();
  await expect(page.getByText("Tariff evidence retained from the recorded submission.", { exact: true })).toBeVisible();

  await page.goto("/healthcare/contracts");
  await page.getByRole("button", { name: "Open BROWSER-TARIFF" }).click();
  await page.getByText("Prepare amendment", { exact: true }).click();
  for (const [field, value] of [["Amendment effective date", seed.today], ["Amendment expiry date", "2099-02-01"],
    ["Amendment reason", "Revised insurer rate"], ["Amendment evidence reference", "BROWSER-TARIFF-AMENDMENT"],
    ["Amendment rate 1 amount", "110"]]) await page.getByLabel(field, { exact: true }).fill(value);
  const [proposed] = await Promise.all([
    page.waitForResponse((res) => new URL(res.url()).pathname.endsWith(`/contracts/${contract.id}/amendments`) && res.request().method() === "POST"),
    page.getByRole("button", { name: "Create amendment draft", exact: true }).click(),
  ]);
  expect(proposed.status()).toBe(201);
  const amendment = await proposed.json();
  await page.getByRole("button", { name: `Submit amendment ${amendment.id}`, exact: true }).click();
  await expect(page.getByRole("button", { name: `Approve amendment ${amendment.id}`, exact: true })).toBeVisible();
  actor = seed.maker; profile();
  await page.reload();
  await page.getByRole("button", { name: "Open BROWSER-TARIFF" }).click();
  await page.getByRole("button", { name: `Approve amendment ${amendment.id}`, exact: true }).click();
  await expect(page.getByRole("heading", { name: `Amendment ${amendment.id} · APPROVED`, exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Download insurer-tariff.pdf", exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expectNoPageOverflow(page);
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/healthcare/insurance");
  await page.getByRole("button", { name: "Open BROWSER-TARIFF-CLAIM", exact: true }).click();
  await expect(page.getByText("BROWSER-TARIFF · Rate 100.000000 × 2.000 · Net 200.00", { exact: true })).toBeVisible();
  await expect(page.getByText("Tariff evidence retained from the recorded submission.", { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expectNoPageOverflow(page);
});
