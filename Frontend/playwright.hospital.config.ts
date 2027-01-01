import base from "./playwright.config";
import { resolve } from "node:path";

const url = "http://127.0.0.1:3229";
export default {
  ...base,
  testDir: resolve(__dirname, "src/e2e"),
  outputDir: resolve(__dirname, "../.dev-runtime/hospital-playwright-results"),
  // Cold development-route compilation can exceed the ordinary action deadline.
  use: { ...base.use, baseURL: url, actionTimeout: 60_000, navigationTimeout: 120_000 },
  webServer: { command: "npm run dev -- --port 3229", cwd: __dirname, url, timeout: 120_000 },
};
