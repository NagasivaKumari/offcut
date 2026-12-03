#!/usr/bin/env node
/**
 * E4 and E7 (W1d design section 8): full Playwright runs through scripts/e2e.mjs. Each takes a few minutes.
 *
 *   node scripts/tests/e2e-runs.mjs e7   two runs, each from a deleted .next-e2e: both pass, the BUILD_IDs differ,
 *                                         the manifest probe gives 200, and BUILD_ID is unchanged by each run
 *   node scripts/tests/e2e-runs.mjs e4   a run while `next dev` (port 3100) holds .next.lock: it passes, and the
 *                                         dev lock is held by the same nonce before and after
 *   node scripts/tests/e2e-runs.mjs reuse   an Offcut engine already on port 8000 is reused and left running
 *                                         (needs port 8000 free at the start)
 *
 * Results are printed and written to test-results/e2e-diagnostics/e-runs-<utc>.json. Exit code 0 only if every
 * assertion held. Nothing is retried.
 *
 * Limitations: deleting .next-e2e happens after checking that .next-e2e.lock is absent, outside the lock; a run
 * started by hand in that moment could lose its build. E4 stops next dev with a forced kill, and then removes the
 * lock it observed once that pid is gone.
 */
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { PROJECT_DIR, pidState, readLock, resolveDistDir } from "../build-lock.mjs";
import { ENGINE_PORT, probeEngine } from "../engine-identity.mjs";

const isWin = process.platform === "win32";
const e2e = resolveDistDir(".next-e2e");
const main = resolveDistDir(".next");
const failures = [];
const report = { started_utc: new Date().toISOString(), runs: [], checks: [], failures };

function check(name, ok, detail) {
  report.checks.push({ name, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail === undefined ? "" : ` — ${typeof detail === "string" ? detail : JSON.stringify(detail)}`}`);
  if (!ok) failures.push(name);
}

function plainEnv() {
  const env = { ...process.env, NEXT_TELEMETRY_DISABLED: "1" };
  for (const key of ["OFFCUT_BUILD_LOCK_NONCE", "OFFCUT_NEXT_DIST_DIR", "OFFCUT_E2E_BUILD_ID", "OFFCUT_E2E_DIAG_DIR"]) delete env[key];
  return env;
}

function runE2e(label) {
  return new Promise((resolve) => {
    const child = spawn(process.execPath, [path.join(PROJECT_DIR, "scripts", "e2e.mjs")], { cwd: PROJECT_DIR, env: plainEnv(), stdio: ["ignore", "pipe", "pipe"] });
    let out = "";
    child.stdout.on("data", (d) => (out += d));
    child.stderr.on("data", (d) => (out += d));
    child.on("exit", (code) => {
      const m = out.match(/\[e2e\] Diagnostics: (.+)/);
      const diagDir = m ? m[1].trim() : null;
      let summary = null;
      try {
        summary = diagDir ? JSON.parse(fs.readFileSync(path.join(diagDir, "summary.json"), "utf8")) : null;
      } catch {
        summary = null;
      }
      const passed = out.match(/(\d+) passed/);
      const failed = out.match(/(\d+) failed/);
      const run = { label, exit: code, diag_dir: diagDir, passed: passed ? Number(passed[1]) : 0, failed: failed ? Number(failed[1]) : 0, summary };
      report.runs.push(run);
      console.log(`${label}: exit ${code}, ${run.passed} passed, ${run.failed} failed, BUILD_ID ${summary?.build_id ?? "?"}, diagnostics ${diagDir}`);
      resolve(run);
    });
  });
}

function checkRun(run) {
  const s = run.summary;
  check(`${run.label}: exit 0`, run.exit === 0, run.exit);
  check(`${run.label}: no failed test`, run.failed === 0 && run.passed > 0, { passed: run.passed, failed: run.failed });
  check(`${run.label}: summary recorded`, s !== null);
  if (!s) return;
  check(`${run.label}: manifest probe 200`, s.probe !== null && s.probe.status === 200, s.probe);
  check(`${run.label}: BUILD_ID unchanged by the run`, s.build_id !== null && s.build_id === s.build_id_after, [s.build_id, s.build_id_after]);
}

function deleteE2eDir() {
  const lock = readLock(e2e.lockPath);
  if (lock.status !== "absent") throw new Error(`${e2e.lockPath} exists (${lock.status}); refusing to delete ${e2e.abs}.`);
  fs.rmSync(e2e.abs, { recursive: true, force: true });
  check(`deleted ${e2e.name}`, !fs.existsSync(e2e.abs));
}

async function e7() {
  const ids = [];
  for (const n of [1, 2]) {
    deleteE2eDir();
    const run = await runE2e(`E7 run ${n}`);
    checkRun(run);
    ids.push(run.summary?.build_id ?? null);
  }
  check("E7: each run got a new BUILD_ID", ids[0] !== null && ids[1] !== null && ids[0] !== ids[1], ids);
}

async function e4() {
  if (readLock(main.lockPath).status !== "absent") throw new Error(`${main.lockPath} exists; stop the dev server first.`);
  const dev = spawn(process.execPath, [path.join(PROJECT_DIR, "scripts", "next-locked.mjs"), "dev", "--port", "3100"], {
    cwd: PROJECT_DIR,
    env: plainEnv(),
    stdio: ["ignore", "pipe", "pipe"],
  });
  let devOut = "";
  const ready = new Promise((resolve, reject) => {
    const onData = (d) => {
      devOut += d;
      if (/Ready in/.test(devOut)) resolve();
    };
    dev.stdout.on("data", onData);
    dev.stderr.on("data", onData);
    dev.on("exit", (code) => reject(new Error(`next dev exited ${code}:\n${devOut}`)));
  });
  try {
    await ready;
    const before = readLock(main.lockPath);
    check("E4: next dev holds .next.lock", before.status === "ok" && before.lock.command.startsWith("next-locked dev"), before.lock?.command);
    const run = await runE2e("E4 run");
    checkRun(run);
    const after = readLock(main.lockPath);
    check("E4: .next.lock held by the same nonce after the run", after.status === "ok" && after.lock.nonce === before.lock?.nonce);
  } finally {
    const held = readLock(main.lockPath);
    if (isWin) spawnSync("taskkill", ["/pid", String(dev.pid), "/T", "/F"], { stdio: "ignore" });
    else dev.kill("SIGKILL");
    await new Promise((resolve) => (dev.exitCode !== null ? resolve() : dev.once("exit", resolve)));
    const left = readLock(main.lockPath);
    if (held.status === "ok" && left.status === "ok" && left.lock.nonce === held.lock.nonce && pidState(left.lock.pid) === "dead") {
      fs.unlinkSync(main.lockPath);
    }
  }
}

/**
 * reuse: an Offcut engine already on port 8000 is identified, reused, and left running. Needs port 8000 free at the
 * start (the run starts that engine itself). The full suite is run, as in E7.
 */
async function reuse() {
  const before = await probeEngine(ENGINE_PORT);
  if (before.state !== "free") throw new Error(`port ${ENGINE_PORT} must be free at the start: ${before.message}`);
  const engine = spawn("python", ["-m", "uvicorn", "backend.main:app", "--port", String(ENGINE_PORT)], {
    cwd: path.resolve(PROJECT_DIR, ".."),
    stdio: "ignore",
  });
  try {
    let state;
    for (let i = 0; i < 150; i += 1) {
      state = await probeEngine(ENGINE_PORT, { timeoutMs: 1000 });
      if (state.state === "offcut") break;
      await new Promise((r) => setTimeout(r, 200));
    }
    check("reuse: our engine on port 8000 is identified as Offcut", state.state === "offcut", state.message);
    const run = await runE2e("reuse run");
    checkRun(run);
    const s = run.summary;
    check("reuse: e2e.mjs saw the Offcut engine before and after the build",
      s?.engine_before_build?.state === "offcut" && s?.engine_after_build?.state === "offcut",
      [s?.engine_before_build?.state, s?.engine_after_build?.state]);
    const log = run.diag_dir ? fs.readFileSync(path.join(run.diag_dir, "playwright.log"), "utf8") : "";
    check("reuse: Playwright did not start a second engine", !/Starting WebServer process python -m uvicorn/.test(log));
    check("reuse: the reused engine is still running afterwards", engine.exitCode === null && pidState(engine.pid) === "alive");
  } finally {
    if (isWin) spawnSync("taskkill", ["/pid", String(engine.pid), "/T", "/F"], { stdio: "ignore" });
    else engine.kill("SIGKILL");
  }
}

const which = process.argv[2];
if (!["e4", "e7", "reuse"].includes(which)) {
  console.error("Usage: node scripts/tests/e2e-runs.mjs <e4|e7|reuse>");
  process.exit(2);
}
try {
  if (which === "e7") await e7();
  else if (which === "e4") await e4();
  else await reuse();
} catch (err) {
  check(`${which}: completed`, false, err instanceof Error ? err.message : String(err));
}
report.finished_utc = new Date().toISOString();
const outDir = path.join(PROJECT_DIR, "test-results", "e2e-diagnostics");
fs.mkdirSync(outDir, { recursive: true });
const outFile = path.join(outDir, `e-runs-${which}-${report.started_utc.replace(/[:.]/g, "-")}.json`);
fs.writeFileSync(outFile, JSON.stringify(report, null, 2) + "\n", "utf8");
console.log(`${failures.length === 0 ? "ALL PASSED" : `${failures.length} FAILED`}; report ${outFile}`);
process.exit(failures.length === 0 ? 0 : 1);
