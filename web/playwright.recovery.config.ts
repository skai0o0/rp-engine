import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig } from "@playwright/test";

const root = resolve(__dirname, "..");
const venvPython = process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python";
const python = existsSync(resolve(root, venvPython)) ? venvPython : "python";
const backend = "http://127.0.0.1:38107";
const web = "http://127.0.0.1:38108";

export default defineConfig({
  testDir: "./tests",
  testMatch: "recovery.spec.ts",
  outputDir: "../.runtime/playwright-recovery",
  workers: 1,
  timeout: 45_000,
  expect: { timeout: 12_000 },
  use: { baseURL: web, browserName: "chromium" },
  webServer: [
    {
      command: `"${python}" -m web.tests.fixtures.recovery_backend --port 38107`,
      cwd: root,
      url: `${backend}/api/v1/health`,
      env: { RP_EMBEDDING_MODE: "local" },
    },
    {
      command: "npm run build && npm run start -- --port 38108",
      url: web,
      timeout: 120_000,
      env: { RP_BACKEND_URL: backend, RP_WEB_BUILD_DIR: "" },
    },
  ],
});
