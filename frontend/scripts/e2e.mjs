#!/usr/bin/env node
/**
 * `pnpm test:e2e`: builds into `.next-e2e` and runs Playwright while holding `.next-e2e.lock` for the whole run
 * (W1d design 7.4). Extra arguments are passed to `playwright test`.
 *
 * Steps, with no delays or retries:
 *  1. take the e2e lock (exit 75 if busy);
 *  2. refuse if port 3000 is in use, or if port 8000 is used by a program that is not the Offcut engine
 *     (scripts/engine-identity.mjs; an Offcut engine there is reused, and another program is never touched);
 *  3. `next build` into `.next-e2e`; read BUILD_ID, fail if missing;
 *  4. repeat both port checks after the build (the global setup checks port 8000 a third time);
 *  5. Playwright starts the web server with the inherited nonce and waits on its URL; the global setup
 *     probes `/_next/static/<BUILD_ID>/_buildManifest.js` and requires 200;
 *  6. after the tests, BUILD_ID must be unchanged;
 *  7. release the lock.
 *
 * Diagnostics for every run are kept in `test-results/e2e-diagnostics/<utc>-<nonce prefix>/`: lock.json,
 * build.log, playwright.log (with DEBUG=pw:webserver,pw:browser, so Chromium's stderr and exit are in it),
 * fswatch.log (events in `.next-e2e` from after the build to the end of the run), tree-diff.json (paths, sizes and
 * mtimes of `.next-e2e` after the build compared with after the tests), resources.jsonl (free memory and browser
 * processes every 2 s while Playwright runs), playwright/ (Playwright's own traces, screenshots and error contexts
 * for this run), probe.json and summary.json. Nothing is deleted.
 *
 * Limitations:
 * - The port check is a connect and listen probe at two moments; a process could still take the port between
 *   the check and the server start. Playwright then fails at web-server start, because reuse is off.
 * - fs.watch is not guaranteed to report every event on every platform; an empty log is not proof of no change.
 *   On Windows it also reports access-time changes, so a "change" line can be a read. tree-diff.json shows
 *   writes (size or mtime). The BUILD_ID comparison is the check; the log and the diff are evidence.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";
import { EXIT_LOCK_BUSY, PROJECT_DIR, acquireLock, forceStopChild, releaseLock, resolveDistDir } from "./build-lock.mjs";
import { diffTrees, snapshotTree } from "./tree-snapshot.mjs";
import { probeEngine } from "./engine-identity.mjs";
import { startResourceSampler } from "./resource-sampler.mjs";

const PORT = 3000;
const BUILD_ID_RE = /^[A-Za-z0-9_-]+$/;
const nextBin = path.join(PROJECT_DIR, "node_modules", "next", "dist", "bin", "next");
const playwrightCli = path.join(PROJECT_DIR, "node_modules", "@playwright", "test", "cli.js");

const dist = resolveDistDir(".next-e2e");
const lockResult = acquireLock({ lockPath: dist.lockPath, command: "test:e2e", distDir: dist.name });
if (!lockResult.ok) {
  console.error(`[e2e] ${lockResult.message}`);
  process.exit(EXIT_LOCK_BUSY);
}
const lock = lockResult.lock;
let released = false;
function release() {
  if (!released) {
    releaseLock(dist.lockPath, lock.nonce);
    released = true;
  }
}
process.on("exit", release);

const diagDir = path.join(
  PROJECT_DIR,
  "test-results",
  "e2e-diagnostics",
  `${lock.started_utc.replace(/[:.]/g, "-")}-${lock.nonce.slice(0, 8)}`,
);
fs.mkdirSync(diagDir, { recursive: true });
fs.writeFileSync(path.join(diagDir, "lock.json"), JSON.stringify({ ...lock, recovered_from: lockResult.recoveredFrom ?? null }, null, 2) + "\n", "utf8");

const summary = {
  started_utc: lock.started_utc,
  finished_utc: null,
  dist_dir: dist.abs,
  playwright_args: process.argv.slice(2),
  port_free_before_build: null,
  build_exit: null,
  build_id: null,
  port_free_after_build: null,
  engine_before_build: null,
  engine_after_build: null,
  playwright_exit: null,
  probe: null,
  build_id_after: null,
  tree_changes: null,
  result: "failed",
  failure: null,
};

function finish(code, failure) {
  summary.finished_utc = new Date().toISOString();
  summary.failure = failure;
  summary.result = code === 0 ? "passed" : "failed";
  try {
    const probePath = path.join(diagDir, "probe.json");
    if (fs.existsSync(probePath)) summary.probe = JSON.parse(fs.readFileSync(probePath, "utf8"));
  } catch {
    summary.probe = "unreadable";
  }
  fs.writeFileSync(path.join(diagDir, "summary.json"), JSON.stringify(summary, null, 2) + "\n", "utf8");
  if (failure) console.error(`[e2e] ${failure}`);
  console.error(`[e2e] Diagnostics: ${diagDir}`);
  release();
  process.exit(code);
}

function connects(host) {
  return new Promise((resolve) => {
    const socket = net.connect({ port: PORT, host });
    socket.once("connect", () => {
      socket.destroy();
      resolve(true);
    });
    socket.once("error", () => resolve(false));
  });
}

function canListen() {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.once("error", () => resolve(false));
    server.listen(PORT, () => server.close(() => resolve(true)));
  });
}

async function portFree() {
  const [v4, v6] = await Promise.all([connects("127.0.0.1"), connects("::1")]);
  if (v4 || v6) return false;
  return canListen();
}

let current = null;
function run(args, env, logName) {
  return new Promise((resolve) => {
    const log = fs.createWriteStream(path.join(diagDir, logName), { encoding: "utf8" });
    const child = spawn(process.execPath, args, { cwd: PROJECT_DIR, env, stdio: ["ignore", "pipe", "pipe"] });
    current = child;
    child.stdout.on("data", (d) => {
      process.stdout.write(d);
      log.write(d);
    });
    child.stderr.on("data", (d) => {
      process.stderr.write(d);
      log.write(d);
    });
    child.on("error", (err) => log.end(`\n[e2e] spawn error: ${err.message}\n`, () => resolve(1)));
    child.on("exit", (code, signal) => log.end(() => resolve(code ?? (signal ? 1 : 0))));
  });
}

function readBuildId() {
  try {
    const id = fs.readFileSync(path.join(dist.abs, "BUILD_ID"), "utf8").trim();
    return BUILD_ID_RE.test(id) ? id : null;
  } catch {
    return null;
  }
}

function watchDist() {
  const log = fs.createWriteStream(path.join(diagDir, "fswatch.log"), { encoding: "utf8" });
  log.write(`# fs.watch of ${dist.abs}, started ${new Date().toISOString()}\n`);
  const watcher = fs.watch(dist.abs, { recursive: true }, (event, filename) => {
    log.write(`${new Date().toISOString()} ${event} ${filename ?? "?"}\n`);
  });
  watcher.on("error", (err) => log.write(`${new Date().toISOString()} watcher error ${err.message}\n`));
  return () => new Promise((resolve) => {
    watcher.close();
    log.end(`# stopped ${new Date().toISOString()}\n`, resolve);
  });
}

const childEnv = {
  ...process.env,
  NEXT_TELEMETRY_DISABLED: "1",
  OFFCUT_NEXT_DIST_DIR: dist.name,
  OFFCUT_BUILD_LOCK_NONCE: lock.nonce,
};

// On a signal, stop the running child and release the lock only after it has exited.
// On Windows, `child.kill` terminates only Playwright and leaves its web servers (next start, uvicorn) running,
// so the whole tree is stopped with taskkill. Elsewhere the signal is passed on and Playwright stops its servers.
// A second signal force-stops whatever still runs and finishes now.
let signalled = false;
function onSignal(signal, code) {
  const reason = signal === "SIGINT" ? "Interrupted." : "Terminated.";
  if (signalled || current === null || current.exitCode !== null || current.signalCode !== null) {
    forceStopChild(current);
    finish(code, reason);
  }
  signalled = true;
  current.once("exit", () => finish(code, reason));
  if (process.platform === "win32") forceStopChild(current);
  else current.kill(signal);
}
process.on("SIGINT", () => onSignal("SIGINT", 130));
process.on("SIGTERM", () => onSignal("SIGTERM", 143));

summary.port_free_before_build = await portFree();
if (!summary.port_free_before_build) finish(1, `Port ${PORT} is in use. Stop the server on it first; the e2e run never reuses one.`);
// The engine port: reused only if the Offcut engine is on it, refused if another program is.
const engineBefore = await probeEngine();
summary.engine_before_build = engineBefore;
if (engineBefore.state === "foreign") finish(1, engineBefore.message);

summary.build_exit = await run([nextBin, "build"], childEnv, "build.log");
if (summary.build_exit !== 0) finish(1, `next build into ${dist.name} failed with exit code ${summary.build_exit}.`);

summary.build_id = readBuildId();
if (summary.build_id === null) finish(1, `${path.join(dist.abs, "BUILD_ID")} is missing or malformed after the build.`);

const treeAfterBuild = snapshotTree(dist.abs);
const stopWatch = watchDist();

summary.port_free_after_build = await portFree();
if (!summary.port_free_after_build) {
  await stopWatch();
  finish(1, `Port ${PORT} became busy during the build. Stop the server on it first.`);
}
const engineAfter = await probeEngine();
summary.engine_after_build = engineAfter;
if (engineAfter.state === "foreign") {
  await stopWatch();
  finish(1, engineAfter.message);
}

const stopSampler = startResourceSampler(diagDir);
summary.playwright_exit = await run(
  [playwrightCli, "test", ...process.argv.slice(2)],
  {
    ...childEnv,
    // pw:browser adds Chromium's stderr and its exit code or signal to playwright.log.
    DEBUG: process.env.DEBUG ? `${process.env.DEBUG},pw:webserver,pw:browser` : "pw:webserver,pw:browser",
    OFFCUT_E2E_BUILD_ID: summary.build_id,
    OFFCUT_E2E_DIAG_DIR: diagDir,
  },
  "playwright.log",
);
await stopSampler();
await stopWatch();
const treeDiff = diffTrees(treeAfterBuild, snapshotTree(dist.abs));
fs.writeFileSync(path.join(diagDir, "tree-diff.json"), JSON.stringify(treeDiff, null, 2) + "\n", "utf8");
summary.tree_changes = {
  identical: treeDiff.identical,
  added: treeDiff.added.length,
  removed: treeDiff.removed.length,
  changed: treeDiff.changed.length,
  dir_mtime_changed: treeDiff.dir_mtime_changed.length,
};

summary.build_id_after = readBuildId();
if (summary.build_id_after !== summary.build_id) {
  finish(1, `BUILD_ID changed during the run: ${summary.build_id} before, ${summary.build_id_after ?? "missing"} after.`);
}
if (summary.playwright_exit !== 0) finish(summary.playwright_exit, `Playwright exited with code ${summary.playwright_exit}.`);
finish(0, null);
