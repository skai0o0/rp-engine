import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  testIgnore: "recovery.spec.ts",
  workers: 1,
  use: { baseURL: process.env.RP_WEB_TEST_URL ?? "http://127.0.0.1:3000", browserName: "chromium" },
});
