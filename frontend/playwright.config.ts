import path from "node:path";
import { defineConfig, devices } from "@playwright/test";
/**
 * End-to-end tests against the production build and the real Python engine.
 * Run from frontend/: pnpm test:e2e   (or: node scripts/e2e.mjs [playwright args])
 * scripts/e2e.mjs takes the `.next-e2e` lock, builds into `.next-e2e`, and runs Playwright with the lock's nonce.
 * Running `playwright test` directly fails at web-server start: next.config.ts refuses to load without the nonce.
 * The frontend server is never reused. A running engine on :8000 is reused.
 */
export default defineConfig({
  testDir: "./e2e",
  // Playwright empties outputDir at the start of every run. Under scripts/e2e.mjs it is inside that run's own
  // diagnostics folder, so a failure's trace, screenshot and error context are never wiped by a later run.
  outputDir: process.env.OFFCUT_E2E_DIAG_DIR
    ? path.join(process.env.OFFCUT_E2E_DIAG_DIR, "playwright")
    : "./test-results/playwright",
  globalSetup: "./e2e/global-setup.ts",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "python -m uvicorn backend.main:app --port 8000",
      cwd: "..",
      url: "http://localhost:8000/api/health",
      reuseExistingServer: true,
      timeout: 60_000,
    },
    {
      command: "node scripts/next-locked.mjs start --inherit --port 3000",
      url: "http://localhost:3000",
      reuseExistingServer: false,
      timeout: 120_000,
      env: { OFFCUT_NEXT_DIST_DIR: ".next-e2e" },
    },
  ],
});
