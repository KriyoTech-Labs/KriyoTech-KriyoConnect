import { defineConfig, devices } from "@playwright/test";

const baseURL = process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:3131";
export default defineConfig({
  testDir: "./src/e2e",
  testMatch: "platform.spec.ts",
  workers: 1,
  reporter: "list",
  timeout: 120000,
  expect: { timeout: 30000 },
  use: { baseURL, trace: "retain-on-failure", screenshot: "only-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: process.env.PLAYWRIGHT_BASE_URL
    ? undefined
    : {
        command:
          "node node_modules/next/dist/bin/next dev -H 127.0.0.1 -p 3131",
        url: baseURL,
        env: { NEXT_DIST_DIR: ".next-platform-verify" },
        reuseExistingServer: false,
        timeout: 120000,
      },
});
