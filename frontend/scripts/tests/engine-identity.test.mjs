/**
 * Port 8000 identity (milestone 6 audit, part B). Run from frontend/:
 *   node --test --test-concurrency=1 --test-timeout=300000 scripts/tests/engine-identity.test.mjs
 *
 * probeEngine is tested against real servers on free ports: the real Offcut engine (Uvicorn), and stand-ins for other
 * programs. The last test runs scripts/e2e.mjs while port 8000 is held by a program that is not Offcut: if one is
 * already there (as during the audit) it is used as found and must be left exactly as it was; otherwise the test
 * starts a stand-in on port 8000 itself. If the Offcut engine holds port 8000, that test fails its precondition.
 */
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import http from "node:http";
import net from "node:net";
import path from "node:path";
import { after, describe, test } from "node:test";
import { setTimeout as sleep } from "node:timers/promises";
import { PROJECT_DIR, pidState, readLock, resolveDistDir } from "../build-lock.mjs";
import { ENGINE_IDENTITY, ENGINE_PORT, probeEngine } from "../engine-identity.mjs";
import { diffTrees, snapshotTree } from "../tree-snapshot.mjs";

const ROOT = path.resolve(PROJECT_DIR, "..");
const cleanups = [];
after(async () => {
  for (const c of cleanups.reverse()) await c();
});

function freePort() {
  return new Promise((resolve) => {
    const s = net.createServer().listen(0, "127.0.0.1", () => {
      const { port } = s.address();
      s.close(() => resolve(port));
    });
  });
}

function serve(handler, { host = "127.0.0.1", port } = {}) {
  return new Promise((resolve, reject) => {
    const server = http.createServer(handler);
    server.once("error", reject);
    server.listen(port ?? 0, host, () => {
      cleanups.push(() => new Promise((r) => server.close(() => r())));
      resolve(server);
    });
  });
}

function json(res, status, body) {
  res.writeHead(status, { "content-type": "application/json" });
  res.end(JSON.stringify(body));
}

// The body that the other project's server on port 8000 answered during the audit.
const OBSERVED_FOREIGN = { status: "ok", framework: "autogen-agentchat", envApiKeyConfigured: false, defaultModel: "gpt-4o-mini", defaultMode: "demo" };

describe("probeEngine", () => {
  test("a port nobody listens on is free", async () => {
    const r = await probeEngine(await freePort());
    assert.equal(r.state, "free", JSON.stringify(r));
    assert.ok(r.addresses.every((a) => a.tcp === "refused"));
  });

  test("the real Offcut engine (Uvicorn) is recognised", async (t) => {
    const port = await freePort();
    const engine = spawn("python", ["-m", "uvicorn", "backend.main:app", "--port", String(port), "--log-level", "warning"], { cwd: ROOT, stdio: "ignore" });
    cleanups.push(async () => {
      if (process.platform === "win32") spawnSync("taskkill", ["/pid", String(engine.pid), "/T", "/F"], { stdio: "ignore" });
      else engine.kill("SIGKILL");
    });
    let r;
    for (let i = 0; i < 150; i += 1) {
      r = await probeEngine(port, { timeoutMs: 1000 });
      if (r.state !== "free") break;
      await sleep(200);
    }
    t.diagnostic(JSON.stringify(r.addresses));
    assert.equal(r.state, "offcut", JSON.stringify(r));
    assert.match(r.message, /the Offcut engine is running and will be reused/);
    const answered = r.addresses.find((a) => a.tcp === "listening");
    assert.deepEqual(JSON.parse(answered.body), { ...ENGINE_IDENTITY });
  });

  for (const [name, handler, expect] of [
    ["the program seen on port 8000 (200 with its own health body)", (req, res) => json(res, 200, OBSERVED_FOREIGN), /HTTP 200 .*autogen-agentchat/],
    ["a program without /api/health (404)", (req, res) => json(res, 404, { detail: "Not Found" }), /HTTP 404/],
    ["the identity with an extra field", (req, res) => json(res, 200, { ...ENGINE_IDENTITY, extra: 1 }), /HTTP 200/],
    ["the identity with an error status", (req, res) => json(res, 500, { ...ENGINE_IDENTITY }), /HTTP 500/],
    ["a body that is not JSON", (req, res) => { res.writeHead(200); res.end("ok"); }, /HTTP 200 "ok"/],
  ]) {
    test(`refused: ${name}`, async () => {
      const server = await serve(handler);
      const r = await probeEngine(server.address().port);
      assert.equal(r.state, "foreign", JSON.stringify(r));
      assert.match(r.message, /is used by a program that is not the Offcut engine/);
      assert.match(r.message, expect);
      assert.match(r.message, /has not stopped or changed it/);
    });
  }

  test("refused: a listener that never answers HTTP (within the timeout)", async () => {
    const sockets = [];
    const server = net.createServer((s) => sockets.push(s)).listen(0, "127.0.0.1");
    await new Promise((r) => server.once("listening", r));
    cleanups.push(() => new Promise((r) => { for (const s of sockets) s.destroy(); server.close(() => r()); }));
    const t0 = Date.now();
    const r = await probeEngine(server.address().port, { timeoutMs: 800 });
    assert.equal(r.state, "foreign", JSON.stringify(r));
    assert.match(r.message, /no HTTP answer within 800 ms/);
    assert.ok(Date.now() - t0 < 5_000);
  });

  test("refused: the Offcut identity on 127.0.0.1 but another program on ::1 of the same port", async (t) => {
    const v4 = await serve((req, res) => json(res, 200, { ...ENGINE_IDENTITY }));
    const port = v4.address().port;
    try {
      await serve((req, res) => json(res, 200, OBSERVED_FOREIGN), { host: "::1", port });
    } catch (err) {
      assert.fail(`could not listen on [::1]:${port} (${err.code}); this machine has no IPv6 loopback, so the case cannot be checked`);
    }
    const r = await probeEngine(port);
    t.diagnostic(JSON.stringify(r.addresses.map((a) => [a.host, a.tcp, a.offcut])));
    assert.equal(r.state, "foreign");
    assert.match(r.message, /::1: HTTP 200/);
  });
});

describe("scripts/e2e.mjs with another program on port 8000", () => {
  test("refuses before building, releases its lock, and leaves that program exactly as it was", async (t) => {
    const e2e = resolveDistDir(".next-e2e");
    assert.equal(readLock(e2e.lockPath).status, "absent", "an e2e run is in progress");
    let found = await probeEngine(ENGINE_PORT);
    assert.notEqual(found.state, "offcut", "the Offcut engine holds port 8000; stop it to run this test");
    let ownStandIn = false;
    if (found.state === "free") {
      await serve((req, res) => json(res, 200, OBSERVED_FOREIGN), { port: ENGINE_PORT });
      ownStandIn = true;
      found = await probeEngine(ENGINE_PORT);
    }
    assert.equal(found.state, "foreign");
    const listenerPids = ownStandIn ? [] : listeningPids(ENGINE_PORT);
    t.diagnostic(`${ownStandIn ? "stand-in started by the test" : `found already there: pid ${listenerPids.join(",")}`}; ${found.message}`);

    const beforeTree = snapshotTree(e2e.abs);
    const env = { ...process.env };
    for (const k of ["OFFCUT_BUILD_LOCK_NONCE", "OFFCUT_NEXT_DIST_DIR", "OFFCUT_E2E_BUILD_ID", "OFFCUT_E2E_DIAG_DIR"]) delete env[k];
    const r = spawnSync(process.execPath, [path.join(PROJECT_DIR, "scripts", "e2e.mjs")], { cwd: PROJECT_DIR, env, encoding: "utf8", timeout: 60_000 });
    assert.equal(r.status, 1, r.stdout + r.stderr);
    assert.match(r.stderr, /Port 8000 is used by a program that is not the Offcut engine/);
    assert.doesNotMatch(r.stdout + r.stderr, /Creating an optimized production build/);
    assert.equal(readLock(e2e.lockPath).status, "absent", "the e2e lock is released");
    assert.ok(diffTrees(beforeTree, snapshotTree(e2e.abs)).identical, ".next-e2e is unchanged: no build ran");
    const diag = r.stderr.match(/Diagnostics: (.+)/)[1].trim();
    const summary = JSON.parse((await import("node:fs")).readFileSync(path.join(diag, "summary.json"), "utf8"));
    assert.equal(summary.engine_before_build.state, "foreign");
    assert.equal(summary.build_exit, null);

    const afterwards = await probeEngine(ENGINE_PORT);
    assert.equal(afterwards.state, "foreign");
    assert.deepEqual(afterwards.addresses, found.addresses, "the program on port 8000 answers exactly as before");
    if (!ownStandIn) {
      assert.deepEqual(listeningPids(ENGINE_PORT), listenerPids, "the same process still owns port 8000");
      for (const pid of listenerPids) assert.equal(pidState(pid), "alive");
    }
  });
});

/** Pids listening on a local TCP port (Windows: Get-NetTCPConnection; elsewhere: lsof). */
function listeningPids(port) {
  const r = process.platform === "win32"
    ? spawnSync("powershell", ["-NoProfile", "-Command", `(Get-NetTCPConnection -State Listen -LocalPort ${port} -ErrorAction SilentlyContinue).OwningProcess`], { encoding: "utf8" })
    : spawnSync("lsof", ["-t", `-iTCP:${port}`, "-sTCP:LISTEN"], { encoding: "utf8" });
  return [...new Set(r.stdout.split(/\s+/).filter(Boolean).map(Number))].sort((a, b) => a - b);
}
