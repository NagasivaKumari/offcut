#!/usr/bin/env node
/**
 * Runs `next build | dev | start` while holding the lock of its build directory (W1d design 7.1 to 7.3).
 *
 *   node scripts/next-locked.mjs build
 *   node scripts/next-locked.mjs dev --port 3000
 *   node scripts/next-locked.mjs start --port 3000
 *   node scripts/next-locked.mjs start --inherit --port 3000   (Playwright web server inside scripts/e2e.mjs)
 *
 * The build directory is `.next`, or `.next-e2e` when OFFCUT_NEXT_DIST_DIR says so; nothing else is accepted.
 * The lock's nonce is passed to Next as OFFCUT_BUILD_LOCK_NONCE, and next.config.ts refuses to load without it.
 *
 * Limitations:
 * - `--inherit` neither takes nor releases a lock. It passes the parent's nonce on; next.config.ts checks it.
 * - Exit code 75 means the lock was not taken (busy, unreadable, another host, or lost to a concurrent
 *   recovery). There is no waiting.
 * - A forced kill of this process (`taskkill /F`) skips the release; the lock is then stale and is recovered
 *   by the next run. Ctrl+C and SIGTERM release it after Next exits. A second signal force-stops Next (on
 *   Windows its whole tree) and then releases.
 */
import { spawn } from "node:child_process";
import path from "node:path";
import {
  EXIT_LOCK_BUSY,
  PROJECT_DIR,
  acquireLock,
  forceStopChild,
  releaseLock,
  resolveDistDir,
} from "./build-lock.mjs";

const COMMANDS = new Set(["build", "dev", "start"]);
const nextBin = path.join(PROJECT_DIR, "node_modules", "next", "dist", "bin", "next");

function fail(message, code) {
  console.error(`[next-locked] ${message}`);
  process.exit(code);
}

const [command, ...rest] = process.argv.slice(2);
if (!command || !COMMANDS.has(command)) {
  fail(`Usage: node scripts/next-locked.mjs <build|dev|start> [--inherit] [next options]. Got ${JSON.stringify(command)}.`, 2);
}
const inherit = rest.includes("--inherit");
const nextArgs = rest.filter((a) => a !== "--inherit");

let dist;
try {
  dist = resolveDistDir(process.env.OFFCUT_NEXT_DIST_DIR);
} catch (err) {
  fail(err instanceof Error ? err.message : String(err), 2);
}

let nonce = process.env.OFFCUT_BUILD_LOCK_NONCE;
let ownsLock = false;
if (!inherit) {
  const result = acquireLock({
    lockPath: dist.lockPath,
    command: ["next-locked", command, ...nextArgs].join(" "),
    distDir: dist.name,
  });
  if (!result.ok) fail(result.message, EXIT_LOCK_BUSY);
  nonce = result.lock.nonce;
  ownsLock = true;
  if (result.recoveredFrom) console.error(`[next-locked] Recovered a stale lock; kept it as ${result.recoveredFrom}`);
}

function release() {
  if (ownsLock) {
    releaseLock(dist.lockPath, nonce);
    ownsLock = false;
  }
}
process.on("exit", release);

const env = { ...process.env, OFFCUT_NEXT_DIST_DIR: dist.name };
if (nonce === undefined) delete env.OFFCUT_BUILD_LOCK_NONCE;
else env.OFFCUT_BUILD_LOCK_NONCE = nonce;

const child = spawn(process.execPath, [nextBin, command, ...nextArgs], { cwd: PROJECT_DIR, env, stdio: "inherit" });

let signalled = null;
function onSignal(signal) {
  if (signalled !== null || child.exitCode !== null || child.signalCode !== null) {
    // Second signal, or Next already gone: make sure Next is stopped, then release and stop now.
    forceStopChild(child);
    release();
    process.exit(signal === "SIGINT" ? 130 : 143);
  }
  // First signal: pass it on and release once Next has exited (the "exit" handler below).
  signalled = signal;
  child.kill(signal);
}
process.on("SIGINT", () => onSignal("SIGINT"));
process.on("SIGTERM", () => onSignal("SIGTERM"));

child.on("error", (err) => {
  release();
  fail(`Could not start Next: ${err.message}`, 1);
});
child.on("exit", (code, signal) => {
  release();
  if (signalled !== null) process.exit(signalled === "SIGINT" ? 130 : 143);
  process.exit(code ?? (signal ? 1 : 0));
});
