import { writeFileSync } from "node:fs";
import path from "node:path";
import { probeEngine } from "../scripts/engine-identity.mjs";

/**
 * Runs after the web servers are up and before any test (W1d design 7.4, step 6).
 * Requires the BUILD_ID that scripts/e2e.mjs read after its build, and requires the server to serve that build's
 * manifest with status 200. The result is written to the run's diagnostics directory.
 */
const BUILD_ID_RE = /^[A-Za-z0-9_-]+$/;

export default async function globalSetup(): Promise<void> {
  const buildId = process.env.OFFCUT_E2E_BUILD_ID;
  if (buildId === undefined || !BUILD_ID_RE.test(buildId)) {
    throw new Error("Run the browser tests through pnpm test:e2e (scripts/e2e.mjs); OFFCUT_E2E_BUILD_ID is not set.");
  }
  const url = `http://localhost:3000/_next/static/${buildId}/_buildManifest.js`;
  let status: number | null = null;
  let error: string | null = null;
  try {
    status = (await fetch(url)).status;
  } catch (err) {
    error = err instanceof Error ? err.message : String(err);
  }
  const diagDir = process.env.OFFCUT_E2E_DIAG_DIR;
  if (diagDir !== undefined && diagDir !== "") {
    const record = { url, status, error, checked_utc: new Date().toISOString() };
    writeFileSync(path.join(diagDir, "probe.json"), JSON.stringify(record, null, 2) + "\n", "utf8");
  }
  if (status !== 200) {
    throw new Error(`Build manifest probe failed: GET ${url} gave ${status ?? error ?? "no response"}, expected 200.`);
  }
  // Third check of port 8000, now that the web servers are up: it must be the Offcut engine. Playwright's own
  // check of the engine URL looks only at the HTTP status, so it would reuse another program that answers
  // /api/health with 200 (the program seen on port 8000 during the milestone 6 audit did).
  const engine = await probeEngine();
  if (diagDir !== undefined && diagDir !== "") {
    writeFileSync(path.join(diagDir, "engine.json"), JSON.stringify({ ...engine, checked_utc: new Date().toISOString() }, null, 2) + "\n", "utf8");
  }
  if (engine.state !== "offcut") {
    throw new Error(engine.state === "free" ? `Port ${engine.port}: no engine is running after the web servers started.` : engine.message);
  }
}
