/**
 * The /api/* rewrite's proxy timeout, against a real Next build and server (about 4 minutes).
 * Run from frontend/: node --test --test-timeout=600000 scripts/tests/proxy-timeout.test.mjs
 *
 * Takes `.next-e2e.lock`, builds `.next-e2e` with OFFCUT_API_URL pointing at a stub engine on a free port, and
 * starts `next start` on a free port. Afterwards `.next-e2e` holds that build; `pnpm test:e2e` rebuilds it.
 *
 * Next 15.3.3 answers 500 when proxying fails, and logs "Failed to proxy <url> [Error: socket hang up]" for a
 * timeout. With no `experimental.proxyTimeout` the limit is 30 s; that was reproduced once by hand during the
 * milestone 6 audit (35 s upstream: 500 after 30 044 ms) and is recorded in tasks.md, not repeated here.
 *
 * Preconditions: no `.next-e2e.lock`.
 */
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import http from "node:http";
import net from "node:net";
import { after, before, describe, test } from "node:test";
import { setTimeout as sleep } from "node:timers/promises";
import { PROJECT_DIR, acquireLock, readLock, releaseLock, resolveDistDir } from "../build-lock.mjs";
import { PROXY_TIMEOUT_MS } from "../../lib/engineTimeouts.ts";

const nextBin = `${PROJECT_DIR}/node_modules/next/dist/bin/next`;
const e2e = resolveDistDir(".next-e2e");
const SLACK_MS = 3_000;

function freePort() {
  return new Promise((resolve) => {
    const s = net.createServer().listen(0, "127.0.0.1", () => {
      const { port } = s.address();
      s.close(() => resolve(port));
    });
  });
}

function killTree(pid) {
  if (process.platform === "win32") spawnSync("taskkill", ["/pid", String(pid), "/T", "/F"], { stdio: "ignore" });
  else process.kill(pid, "SIGKILL");
}

let lock;
let stub;
let next;
let nextPort;
const nextLog = [];
const upstream = { received: [] };

before(async () => {
  assert.equal(readLock(e2e.lockPath).status, "absent", `${e2e.lockPath} exists; stop the e2e run first`);
  const enginePort = await freePort();
  nextPort = await freePort();
  stub = http.createServer((req, res) => {
    upstream.received.push(req.url);
    if (req.url === "/api/slow35") {
      const t = setTimeout(() => {
        res.writeHead(200, { "content-type": "application/json" });
        res.end('{"late":true}');
      }, 35_000);
      req.on("close", () => clearTimeout(t));
    } else if (req.url === "/api/never") {
      // never answers
    } else if (req.url === "/api/reset") {
      req.socket.destroy();
    } else {
      res.writeHead(200, { "content-type": "application/json" });
      res.end('{"status":"ok"}');
    }
  });
  await new Promise((r) => stub.listen(enginePort, "127.0.0.1", r));

  const got = acquireLock({ lockPath: e2e.lockPath, command: "proxy-timeout test", distDir: e2e.name });
  assert.equal(got.ok, true, got.message);
  lock = got.lock;
  const env = {
    ...process.env,
    NEXT_TELEMETRY_DISABLED: "1",
    OFFCUT_NEXT_DIST_DIR: e2e.name,
    OFFCUT_BUILD_LOCK_NONCE: lock.nonce,
    OFFCUT_API_URL: `http://127.0.0.1:${enginePort}`,
  };
  const build = spawnSync(process.execPath, [nextBin, "build"], { cwd: PROJECT_DIR, env, encoding: "utf8", timeout: 400_000 });
  assert.equal(build.status, 0, `${build.stdout}\n${build.stderr}`);

  next = spawn(process.execPath, [nextBin, "start", "--port", String(nextPort)], { cwd: PROJECT_DIR, env, stdio: ["ignore", "pipe", "pipe"] });
  const t0 = Date.now();
  const onData = (d) => {
    for (const line of String(d).split(/\r?\n/)) if (line.trim()) nextLog.push({ at: Date.now(), line: line.trim() });
  };
  next.stdout.on("data", onData);
  next.stderr.on("data", onData);
  while (Date.now() - t0 < 60_000) {
    try {
      const r = await fetch(`http://127.0.0.1:${nextPort}/api/health`);
      await r.arrayBuffer();
      if (r.status === 200) return;
    } catch {
      await sleep(250);
    }
  }
  throw new Error(`next start did not answer:\n${nextLog.map((l) => l.line).join("\n")}`);
});

after(() => {
  if (next) killTree(next.pid);
  if (stub) stub.close();
  if (lock) releaseLock(e2e.lockPath, lock.nonce);
});

/** A request through Next on a fresh client connection, with its status, body and duration. */
function viaNext(path) {
  return new Promise((resolve) => {
    const t0 = performance.now();
    const req = http.request({ host: "127.0.0.1", port: nextPort, path, agent: false }, (res) => {
      let body = "";
      res.on("data", (d) => (body += d));
      res.on("end", () => resolve({ status: res.statusCode, body, ms: performance.now() - t0, endedAt: Date.now() }));
    });
    req.on("error", (e) => resolve({ status: `client error ${e.code}`, body: "", ms: performance.now() - t0, endedAt: Date.now() }));
    req.end();
  });
}

function proxyErrorsFor(path, since) {
  return nextLog.filter((l) => l.at >= since && l.line.includes("Failed to proxy") && l.line.includes(path)).map((l) => l.line);
}

describe("proxy timeout of the /api/* rewrite (real next start)", () => {
  test("an engine answer after 35 s, past Next's 30 s default, reaches the browser", async (t) => {
    const since = Date.now();
    const r = await viaNext("/api/slow35");
    t.diagnostic(`status ${r.status} after ${Math.round(r.ms)} ms`);
    assert.equal(r.status, 200, r.body);
    assert.equal(r.body, '{"late":true}');
    assert.ok(r.ms >= 35_000, `${r.ms}`);
    assert.deepEqual(proxyErrorsFor("/api/slow35", since), []);
  });

  test(`an engine that never answers is cut at the configured ${PROXY_TIMEOUT_MS} ms with a 500 (bounded)`, async (t) => {
    const since = Date.now();
    const r = await viaNext("/api/never");
    t.diagnostic(`status ${r.status} after ${Math.round(r.ms)} ms`);
    assert.equal(r.status, 500);
    assert.equal(r.body, "Internal Server Error");
    assert.ok(r.ms >= PROXY_TIMEOUT_MS - 50, `cut early: ${r.ms} ms`);
    assert.ok(r.ms <= PROXY_TIMEOUT_MS + SLACK_MS, `not bounded: ${r.ms} ms`);
    const errors = proxyErrorsFor("/api/never", since);
    assert.equal(errors.length, 1, nextLog.map((l) => l.line).join("\n"));
    assert.match(errors[0], /socket hang up/);
    assert.ok(upstream.received.includes("/api/never"), "the request reached the engine");
  });

  test("an engine that drops the connection gives a 500 at once, not a hang", async (t) => {
    const since = Date.now();
    const r = await viaNext("/api/reset");
    t.diagnostic(`status ${r.status} after ${Math.round(r.ms)} ms`);
    assert.equal(r.status, 500);
    assert.ok(r.ms < 5_000, `${r.ms}`);
    assert.equal(proxyErrorsFor("/api/reset", since).length, 1);
  });
});
