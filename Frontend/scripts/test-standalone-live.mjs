// Real browser -> Next proxy -> Django -> PostgreSQL. No API mocks.
import { spawn } from "node:child_process";
import {
  mkdirSync,
  openSync,
  closeSync,
  readFileSync,
  writeFileSync,
} from "node:fs";
import { resolve } from "node:path";
import { chromium, expect } from "@playwright/test";

let input = "";
for await (const chunk of process.stdin) input += chunk;
const config = JSON.parse(input);
const baseURL = `http://127.0.0.1:${config.port}`;
const output = resolve("../.dev-runtime/standalone-live");
mkdirSync(output, { recursive: true });
writeFileSync(
  resolve(output, "acceptance.json"),
  JSON.stringify({ passed: false, status: "running" }),
);
const log = openSync(resolve(output, "next.log"), "w");
const generatedConfig = new Map(
  ["tsconfig.json", "next-env.d.ts"].map((path) => [path, readFileSync(path)]),
);
const server = spawn(
  process.execPath,
  [
    "node_modules/next/dist/bin/next",
    "dev",
    "-H",
    "127.0.0.1",
    "-p",
    String(config.port),
  ],
  {
    cwd: process.cwd(),
    windowsHide: true,
    stdio: ["ignore", log, log],
    env: {
      ...process.env,
      NEXT_DIST_DIR: ".next-standalone-live",
      KRIYO_LOCAL_BACKEND_URL: config.backend,
      NEXT_PUBLIC_API_URL: "/api/v1",
      NEXT_TELEMETRY_DISABLED: "1",
    },
  },
);
let browser;
try {
  let ready = false;
  for (let attempt = 0; attempt < 120; attempt++) {
    if (server.exitCode != null)
      throw new Error(
        "Next server exited; see .dev-runtime/standalone-live/next.log",
      );
    try {
      const response = await fetch(`${baseURL}/api/v1/health/live`, {
        signal: AbortSignal.timeout(1500),
      });
      ready = response.status < 500;
    } catch {}
    if (ready) break;
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  if (!ready) throw new Error("Next server did not start");
  browser = await chromium.launch({
    channel: process.env.PLAYWRIGHT_CHANNEL || "chrome",
    headless: true,
  });
  const admin = await browser.newContext({ baseURL });
  await admin.addInitScript(
    (token) => localStorage.setItem("kriyopay_access", token),
    config.adminToken,
  );
  const page = await admin.newPage();
  const proof = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aGk0AAAAASUVORK5CYII=",
    "base64",
  );
  const savedReceipts = {};
  const checkDownload = async (browserPage, button, filename) => {
    const promise = browserPage.waitForEvent("download");
    await button.click();
    const download = await promise;
    expect(download.suggestedFilename()).toBe(filename);
    const chunks = [];
    for await (const chunk of await download.createReadStream())
      chunks.push(chunk);
    expect(Buffer.concat(chunks).equals(proof)).toBe(true);
    expect(await download.failure()).toBeNull();
  };
  page.setDefaultTimeout(60_000);
  page.setDefaultNavigationTimeout(120_000);
  const api = async (
    path,
    token = config.adminToken,
    workspace = config.workspace,
  ) => {
    const response = await admin.request.get(
      `${config.backend}/api/v1${path}`,
      {
        headers: {
          Authorization: `Bearer ${token}`,
          "X-Workspace": workspace,
        },
      },
    );
    expect(response.status(), path).toBe(200);
    return response.json();
  };
  for (const [product, label, feature, excluded] of [
    ["kriyocrm", "KriyoCRM", "lead_management", "ai_lead_scoring"],
    ["healthcare", "KriyoHealth", "healthcare", "healthcare_claims"],
  ]) {
    const dashboard = product === "kriyocrm" ? "crm" : "healthcare";
    await page.goto(
      `/admin-console/${dashboard}-dashboard?tenant=${config.tenantId}`,
    );
    await expect(
      page.getByRole("heading", { name: `${label} Dashboard`, exact: true }),
    ).toBeVisible();
    const pricing = page.getByRole("region", {
      name: `${label} standalone pricing`,
    });
    await pricing
      .getByRole("button", { name: "Add plan", exact: true })
      .click();
    const plan = pricing.locator("form > fieldset").first();
    // Input labels are also checked by the browser acceptance suite.
    await plan
      .getByRole("textbox", { name: "Plan code", exact: true })
      .fill("starter");
    await plan
      .getByRole("textbox", { name: "Plan name", exact: true })
      .fill(`${label} Starter`);
    await plan
      .getByRole("checkbox", { name: "Available for checkout" })
      .check();
    const catalog = await api(`/admin/products/${product}/pricing`);
    const includedName = catalog.features.find(
      (item) => item.key === feature,
    ).name;
    await plan
      .getByRole("checkbox", { name: includedName, exact: true })
      .check();
    await plan.getByRole("spinbutton", { name: /Monthly/ }).fill("499.50");
    await plan.getByRole("spinbutton", { name: /Quarterly/ }).fill("1498.50");
    await plan.getByRole("spinbutton", { name: /Annual \(12/ }).fill("4995.00");
    await pricing
      .getByRole("textbox", { name: "Reason for price or plan change" })
      .fill("Live browser acceptance pricing");
    await pricing
      .getByRole("checkbox", { name: "Enable standalone checkout" })
      .check();
    const savedResponse = page.waitForResponse(
      (response) =>
        response.url().endsWith(`/products/${product}/pricing`) &&
        response.request().method() === "PATCH",
    );
    await pricing.getByRole("button", { name: "Save product plans" }).click();
    expect((await savedResponse).status()).toBe(200);
    const saved = await api(`/admin/products/${product}/pricing`);
    expect(saved.plans[0].monthly_price).toBe(49950);
    expect(saved.plans[0].included_features).toEqual([feature]);
    await expect(
      page.getByRole("combobox", { name: /Client company/ }),
    ).toHaveValue(`${config.companyName} · ${config.workspace}`);
    await page
      .getByRole("combobox", { name: /Client company/ })
      .fill(config.companyName);
    await page
      .getByRole("option", {
        name: `${config.companyName} · ${config.workspace}`,
        exact: true,
      })
      .click();
    await page
      .getByRole("combobox", { name: "Assignment type", exact: true })
      .selectOption("trial");
    await page
      .getByRole("textbox", { name: "Grant reason", exact: true })
      .fill("Live browser acceptance client assignment");
    const grantedResponse = page.waitForResponse(
      (response) =>
        response.url().endsWith(`/products/${product}/trial`) &&
        response.request().method() === "POST",
    );
    await page
      .getByRole("button", { name: "Grant audited product trial" })
      .click();
    expect((await grantedResponse).status()).toBe(200);
    await expect(
      page
        .getByRole("cell", { name: config.companyName, exact: false })
        .first(),
    ).toBeVisible();
    const billing = await api(
      `/standalone-products/${product}/billing`,
      config.ownerToken,
    );
    await expect(
      page.getByRole("cell", { name: "₹499.50", exact: true }),
    ).toBeVisible();
    expect(billing.enabled).toBe(true);
    expect(billing.subscription.included_features).toEqual([feature]);
    const identity = await api("/auth/me", config.ownerToken);
    expect(identity.entitlements.features[feature].enabled).toBe(true);
    expect(identity.entitlements.features[excluded].enabled).toBe(false);
    await api(
      product === "kriyocrm" ? "/sales/leads" : "/healthcare/overview",
      config.ownerToken,
    );
    const deniedPath =
      product === "kriyocrm"
        ? "/sales/ai/discover"
        : "/healthcare/insurance/claims";
    const denied = await admin.request.get(
      `${config.backend}/api/v1${deniedPath}`,
      {
        headers: {
          Authorization: `Bearer ${config.ownerToken}`,
          "X-Workspace": config.workspace,
        },
      },
    );
    expect(denied.status(), `${label} excluded feature API`).toBe(403);
    await page.screenshot({
      path: resolve(output, `${product}.png`),
      fullPage: true,
    });
    console.log(
      `${label}: pricing saved as 49950 paise; selected feature assigned; excluded feature denied; client trial persisted.`,
    );
  }
  // Assign directly to a new client, with no trial or online payment step.
  for (const [product, label, cycle, amount] of [
    ["kriyocrm", "KriyoCRM", "ANNUAL", 499500],
    ["healthcare", "KriyoHealth", "QUARTERLY", 149850],
  ]) {
    const dashboard = product === "kriyocrm" ? "crm" : "healthcare";
    await page.goto(
      `/admin-console/${dashboard}-dashboard?tenant=${config.paidTenantId}`,
    );
    await expect(
      page.getByRole("combobox", { name: /Client company/ }),
    ).toHaveValue(`${config.paidCompanyName} · ${config.paidWorkspace}`);
    const chooseClient = async () => {
      await page
        .getByRole("combobox", { name: /Client company/ })
        .fill(config.paidCompanyName);
      await page
        .getByRole("option", {
          name: `${config.paidCompanyName} · ${config.paidWorkspace}`,
          exact: true,
        })
        .click();
    };
    await chooseClient();
    await page
      .getByRole("combobox", { name: "Assignment type", exact: true })
      .selectOption("paid");
    await page
      .getByRole("combobox", { name: "Assignment billing cycle", exact: true })
      .selectOption(cycle);
    await page
      .getByRole("textbox", { name: "Assignment reason", exact: true })
      .fill("Agreed paid client direct assignment");
    const assignmentResponse = () =>
      page.waitForResponse(
        (response) =>
          response.url().endsWith(`/products/${product}/assign`) &&
          response.request().method() === "POST",
      );
    const assigned = assignmentResponse();
    await page
      .getByRole("button", { name: "Assign paid plan", exact: true })
      .click();
    expect((await assigned).status()).toBe(201);
    const first = await api(
      `/standalone-products/${product}/billing`,
      config.ownerToken,
      config.paidWorkspace,
    );
    expect(first.enabled).toBe(true);
    expect(first.subscription.status).toBe("ACTIVE");
    expect(first.subscription.billing_cycle).toBe(cycle);
    expect(first.subscription.price_amount_paise).toBe(amount);
    expect(first.subscription.trial_ends_at).toBeNull();
    expect(
      new Date(first.subscription.current_period_end).getTime(),
    ).toBeGreaterThan(Date.now());

    // An accidental second assignment must leave paid access intact until explicitly confirmed.
    await chooseClient();
    await page
      .getByRole("textbox", { name: "Assignment reason", exact: true })
      .fill("Confirm paid subscription replacement");
    const blocked = assignmentResponse();
    await page
      .getByRole("button", { name: "Assign paid plan", exact: true })
      .click();
    expect((await blocked).status()).toBe(409);
    const unchanged = await api(
      `/standalone-products/${product}/billing`,
      config.ownerToken,
      config.paidWorkspace,
    );
    expect(unchanged.subscription.starts_at).toBe(first.subscription.starts_at);
    await page
      .getByRole("checkbox", { name: /Replace existing paid access/ })
      .check();
    const replaced = assignmentResponse();
    await page
      .getByRole("button", { name: "Assign paid plan", exact: true })
      .click();
    expect((await replaced).status()).toBe(200);
    const current = await api(
      `/standalone-products/${product}/billing`,
      config.ownerToken,
      config.paidWorkspace,
    );
    expect(current.subscription.status).toBe("ACTIVE");
    expect(current.subscription.price_amount_paise).toBe(amount);
    const identity = await api(
      "/auth/me",
      config.ownerToken,
      config.paidWorkspace,
    );
    const feature = product === "kriyocrm" ? "lead_management" : "healthcare";
    const excluded =
      product === "kriyocrm" ? "ai_lead_scoring" : "healthcare_claims";
    expect(identity.entitlements.features[feature].enabled).toBe(true);
    expect(identity.entitlements.features[excluded].enabled).toBe(false);
    await api(
      product === "kriyocrm" ? "/sales/leads" : "/healthcare/overview",
      config.ownerToken,
      config.paidWorkspace,
    );
    const denied = await admin.request.get(
      `${config.backend}/api/v1${product === "kriyocrm" ? "/sales/ai/discover" : "/healthcare/insurance/claims"}`,
      {
        headers: {
          Authorization: `Bearer ${config.ownerToken}`,
          "X-Workspace": config.paidWorkspace,
        },
      },
    );
    expect(denied.status()).toBe(403);
    const history = await api(
      `/admin/analytics/products/${product}/subscriptions/${current.subscription.id}/payments`,
    );
    expect(history.results).toEqual([]);
    const metrics = await api(`/admin/analytics/products/${product}/dashboard`);
    expect(metrics.summary.this_month_collected_paise).toBe(0);
    expect(metrics.summary.total_mrr_paise).toBe(
      amount / (cycle === "ANNUAL" ? 12 : 3),
    );
    await page
      .getByRole("row")
      .filter({ hasText: config.paidCompanyName })
      .getByRole("button", { name: "Payments", exact: true })
      .click();
    const offline = page.getByRole("region", {
      name: `${label} offline payment`,
      exact: true,
    });
    const paymentDate = `${history.assignment.today.slice(0, 8)}01`;
    const filename = `${product}-bank-proof.png`;
    const references = [];
    let firstRecorded;
    for (const installment of [1, 2]) {
      const reference = `${product.toUpperCase()}-OFFLINE-00${installment}`;
      references.push(reference);
      await offline
        .getByLabel("Payment amount", { exact: true })
        .fill((amount / 2 / 100).toFixed(2));
      await offline
        .getByLabel("Payment date", { exact: true })
        .fill(paymentDate);
      await offline
        .getByLabel("Payment reference", { exact: true })
        .fill(reference);
      await offline
        .getByLabel("Payment receipt", { exact: true })
        .setInputFiles({
          name: filename,
          mimeType: "image/png",
          buffer: proof,
        });
      await offline
        .getByLabel("Payment recording reason", { exact: true })
        .fill("Verified offline bank receipt and payment date");
      const pending = page.waitForResponse(
        (response) =>
          response
            .url()
            .endsWith(
              `/subscriptions/${current.subscription.id}/offline-payments`,
            ) && response.request().method() === "POST",
      );
      await offline
        .getByRole("button", { name: "Record offline payment", exact: true })
        .click();
      const response = await pending;
      expect(response.status()).toBe(201);
      const body = await response.json();
      expect(body.payment.receipt.payment_date).toBe(paymentDate);
      expect(body.assignment.remaining_paise).toBe(
        installment === 1 ? amount / 2 : 0,
      );
      if (installment === 1) {
        firstRecorded = body.payment;
        const retry = await admin.request.post(
          `${config.backend}/api/v1/admin/products/${product}/subscriptions/${current.subscription.id}/offline-payments`,
          {
            headers: { Authorization: `Bearer ${config.adminToken}` },
            multipart: {
              assignment_id: history.assignment.id,
              request_key: body.payment.receipt.request_key,
              amount_paise: String(amount / 2),
              payment_date: paymentDate,
              reference,
              payment_method: "BANK_TRANSFER",
              reason: "Verified offline bank receipt and payment date",
              receipt: { name: filename, mimeType: "image/png", buffer: proof },
            },
          },
        );
        expect(retry.status()).toBe(200);
        expect((await retry.json()).payment.id).toBe(body.payment.id);
        await expect(
          offline.getByLabel("Payment amount", { exact: true }),
        ).toHaveValue((amount / 2 / 100).toFixed(2));
      }
    }
    await expect(
      offline.getByText("This assignment is fully paid."),
    ).toBeVisible();
    await checkDownload(
      page,
      page.getByRole("button", {
        name: `Download receipt ${firstRecorded.receipt.number}`,
        exact: true,
      }),
      filename,
    );
    const recorded = await api(
      `/admin/analytics/products/${product}/subscriptions/${current.subscription.id}/payments`,
    );
    expect(recorded.results.length).toBe(2);
    expect(recorded.assignment.remaining_paise).toBe(0);
    const afterMoney = await api(
      `/standalone-products/${product}/billing`,
      config.ownerToken,
      config.paidWorkspace,
    );
    expect(afterMoney.subscription.current_period_end).toBe(
      current.subscription.current_period_end,
    );
    expect(afterMoney.subscription.starts_at).toBe(
      current.subscription.starts_at,
    );
    expect(afterMoney.payments.length).toBe(2);
    const collected = await api(
      `/admin/analytics/products/${product}/dashboard`,
    );
    expect(collected.summary.this_month_collected_paise).toBe(amount);
    expect(collected.summary.total_mrr_paise).toBe(
      amount / (cycle === "ANNUAL" ? 12 : 3),
    );
    const wrongProduct = product === "kriyocrm" ? "healthcare" : "kriyocrm";
    const wrong = await admin.request.get(
      `${config.backend}/api/v1/admin/products/${wrongProduct}/payments/${firstRecorded.id}/receipt`,
      { headers: { Authorization: `Bearer ${config.adminToken}` } },
    );
    expect(wrong.status()).toBe(404);
    const wrongClient = await admin.request.get(
      `${config.backend}/api/v1/standalone-products/${product}/payments/${firstRecorded.id}/receipt`,
      {
        headers: {
          Authorization: `Bearer ${config.ownerToken}`,
          "X-Workspace": config.workspace,
        },
      },
    );
    expect(wrongClient.status()).toBe(404);
    savedReceipts[product] = { first: firstRecorded, filename, references };
    await page.screenshot({
      path: resolve(output, `${product}-paid.png`),
      fullPage: true,
    });
    console.log(
      `${label}: directly assigned ${cycle} plan to a new client; replacement requires confirmation; feature access and billing verified.`,
    );
  }
  const client = await browser.newContext({ baseURL });
  await client.addInitScript(
    ({ token, workspace }) => {
      localStorage.setItem("kriyopay_access", token);
      localStorage.setItem("kriyopay_workspace", workspace);
    },
    { token: config.ownerToken, workspace: config.paidWorkspace },
  );
  const clientPage = await client.newPage();
  clientPage.setDefaultTimeout(60_000);
  await clientPage.goto("/billing", { timeout: 120_000 });
  await expect(
    clientPage.getByText("KriyoCRM Starter", { exact: false }).first(),
  ).toBeVisible();
  await expect(
    clientPage.getByText("KriyoHealth Starter", { exact: false }).first(),
  ).toBeVisible();
  await expect(clientPage.getByText(/₹499\.50/).first()).toBeVisible();
  await expect(
    clientPage.getByText(/ACTIVE.*ANNUAL.*KriyoCRM Starter/).first(),
  ).toBeVisible();
  await expect(
    clientPage.getByText(/ACTIVE.*QUARTERLY.*KriyoHealth Starter/).first(),
  ).toBeVisible();
  for (const [product, label] of [
    ["kriyocrm", "KriyoCRM"],
    ["healthcare", "KriyoHealth"],
  ]) {
    const section = clientPage.getByRole("region", {
      name: `${label} billing payments`,
      exact: true,
    });
    const record = savedReceipts[product];
    for (const reference of record.references)
      await expect(
        section.getByRole("cell", { name: reference, exact: true }),
      ).toBeVisible();
    await checkDownload(
      clientPage,
      section.getByRole("button", {
        name: `Download receipt ${record.first.receipt.number}`,
        exact: true,
      }),
      record.filename,
    );
    const other =
      savedReceipts[product === "kriyocrm" ? "healthcare" : "kriyocrm"];
    await expect(
      section.getByText(other.references[0], { exact: true }),
    ).toHaveCount(0);
  }
  await clientPage.screenshot({
    path: resolve(output, "client-billing.png"),
    fullPage: true,
  });
  console.log(
    "Client billing: both independently assigned product plans are visible.",
  );
  writeFileSync(
    resolve(output, "acceptance.json"),
    JSON.stringify(
      {
        passed: true,
        receipt_scanner_stubbed: config.receiptScannerStubbed,
        completedAt: new Date().toISOString(),
        products: ["kriyocrm", "healthcare"],
        checks: [
          "pricing and paise conversion",
          "included features",
          "client assignment",
          "excluded feature API denial",
          "client billing",
          "fractional price display",
          "direct paid plan assignment",
          "paid access replacement confirmation",
          "paid client feature API access",
          "no fabricated payment or collected revenue",
          "offline partial and full payments with dates and references",
          "idempotent payment retries",
          "private receipt upload and admin/client downloads",
          "product and tenant receipt isolation",
          "offline collections do not extend access",
        ],
      },
      null,
      2,
    ),
  );
  await browser.close();
  browser = undefined;
} finally {
  await browser?.close();
  if (process.platform === "win32") {
    await new Promise((resolve) => {
      const stop = spawn("taskkill", ["/PID", String(server.pid), "/T", "/F"], {
        windowsHide: true,
        stdio: "ignore",
      });
      stop.on("exit", resolve);
    });
  } else server.kill("SIGTERM");
  closeSync(log);
  for (const [path, contents] of generatedConfig) writeFileSync(path, contents);
}
