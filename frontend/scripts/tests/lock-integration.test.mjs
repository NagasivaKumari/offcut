/**
 * E3, E5 and E6 (W1d design section 8), against the real Next and Playwright installs. Slow (a few minutes);
 * run with `node --test --test-concurrency=1 scripts/tests/lock-integration.test.mjs` from frontend/.
 *
 * Preconditions: no `.next.lock` or `.next-e2e.lock`, and nothing listening on ports 3000, 3101 to 3103. The tests
 * refuse to run otherwise. Process trees are read from Win32_Process on Windows and `ps` elsewhere. E3 may run `next dev`, which writes development output into `.next`; run `pnpm build` again
 * afterwards if a production build in `.next` is needed.
 */
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";
import os from "node:os";
import { before, beforeEach, describe, test } from "node:test";
import { pathToFileURL } from "node:url";
import { EXIT_LOCK_BUSY, LOCK_MESSAGE, PROJECT_DIR, acquireLock, pidState, readLock, releaseLock, resolveDistDir } from "../build-lock.mjs";
import { diffTrees, snapshotTree } from "../tree-snapshot.mjs";

const isWin = process.platform === "win32";
const nextBin = path.join(PROJECT_DIR, "node_modules", "next", "dist", "bin", "next");
const playwrightCli = path.join(PROJECT_DIR, "node_modules", "@playwright", "test", "cli.js");
const main = resolveDistDir(".next");
const e2e = resolveDistDir(".next-e2e");

/** The environment of a user shell: no nonce, no e2e variables. */
function plainEnv(extra = {}) {
  const env = { ...process.env, NEXT_TELEMETRY_DISABLED: "1", ...extra };
  for (const key of ["OFFCUT_BUILD_LOCK_NONCE", "OFFCUT_E2E_BUILD_ID", "OFFCUT_E2E_DIAG_DIR"]) delete env[key];
  if (!("OFFCUT_NEXT_DIST_DIR" in extra)) delete env.OFFCUT_NEXT_DIST_DIR;
  return env;
}

function portInUse(port) {
  return new Promise((resolve) => {
    const s = net.connect({ port, host: "127.0.0.1" });
    s.once("connect", () => {
      s.destroy();
      resolve(true);
    });
    s.once("error", () => resolve(false));
  });
}

function killTree(pid) {
  if (isWin) spawnSync("taskkill", ["/pid", String(pid), "/T", "/F"], { stdio: "ignore" });
  else process.kill(-pid, "SIGKILL");
}

before(async () => {
  for (const d of [main, e2e]) {
    assert.equal(readLock(d.lockPath).status, "absent", `${d.lockPath} exists; stop the build or dev server first`);
  }
  assert.equal(await portInUse(3000), false, "port 3000 is in use; stop the server on it first");
});

describe("E6: a direct next call fails before writing", () => {
  const cases = [
    { name: "next build, default directory", args: ["build"], env: plainEnv(), expect: "the build directory .next is not locked." },
    {
      name: "next build, .next-e2e",
      args: ["build"],
      env: plainEnv({ OFFCUT_NEXT_DIST_DIR: ".next-e2e" }),
      expect: "the build directory .next-e2e is not locked.",
    },
    { name: "next build, lock held, wrong nonce", args: ["build"], env: plainEnv({ OFFCUT_BUILD_LOCK_NONCE: "0".repeat(32) }), hold: main, expect: "is locked by pid" },
    { name: "next dev", args: ["dev", "--port", "3000"], env: plainEnv(), expect: "the build directory .next is not locked." },
    { name: "next start", args: ["start", "--port", "3000"], env: plainEnv(), expect: "the build directory .next is not locked." },
    {
      name: "next start, .next-e2e",
      args: ["start", "--port", "3000"],
      env: plainEnv({ OFFCUT_NEXT_DIST_DIR: ".next-e2e" }),
      expect: "the build directory .next-e2e is not locked.",
    },
  ];
  for (const c of cases) {
    test(`${c.name}: exits non-zero with the lock message; .next and .next-e2e are unchanged`, (t) => {
      const beforeMain = snapshotTree(main.abs);
      const beforeE2e = snapshotTree(e2e.abs);
      const held = c.hold ? acquireLock({ lockPath: c.hold.lockPath, command: "E6 holder", distDir: c.hold.name }) : null;
      if (held) assert.equal(held.ok, true);
      let r;
      try {
        r = spawnSync(process.execPath, [nextBin, ...c.args], { cwd: PROJECT_DIR, env: c.env, encoding: "utf8", timeout: 90_000 });
      } finally {
        if (held) releaseLock(c.hold.lockPath, held.lock.nonce);
      }
      const output = `${r.stdout}\n${r.stderr}`;
      assert.equal(r.error, undefined, `did not exit: ${r.error?.message}`);
      assert.notEqual(r.status, 0, output);
      assert.ok(output.includes(LOCK_MESSAGE), output);
      assert.ok(output.includes(c.expect), output);
      const dMain = diffTrees(beforeMain, snapshotTree(main.abs));
      const dE2e = diffTrees(beforeE2e, snapshotTree(e2e.abs));
      t.diagnostic(`exit ${r.status}; .next ${beforeMain.exists ? `${Object.keys(beforeMain.entries).length} entries, BUILD_ID ${beforeMain.build_id}` : "absent"}; .next-e2e ${beforeE2e.exists ? `${Object.keys(beforeE2e.entries).length} entries, BUILD_ID ${beforeE2e.build_id}` : "absent"}`);
      assert.ok(dMain.identical, `.next changed: ${JSON.stringify(dMain)}`);
      assert.ok(dE2e.identical, `.next-e2e changed: ${JSON.stringify(dE2e)}`);
    });
  }
});

describe("E5: playwright test run directly", () => {
  test("fails at web-server start with the lock message, and .next-e2e is unchanged", (t) => {
    const beforeE2e = snapshotTree(e2e.abs);
    const r = spawnSync(process.execPath, [playwrightCli, "test"], { cwd: PROJECT_DIR, env: plainEnv(), encoding: "utf8", timeout: 240_000 });
    const output = `${r.stdout}\n${r.stderr}`;
    assert.equal(r.error, undefined, `did not exit: ${r.error?.message}`);
    assert.notEqual(r.status, 0, output);
    assert.match(output, /config\.webServer/, output);
    assert.ok(output.includes(`${LOCK_MESSAGE}; the build directory .next-e2e is not locked.`), output);
    assert.doesNotMatch(output, /\d+ passed/, "no test may run");
    const d = diffTrees(beforeE2e, snapshotTree(e2e.abs));
    t.diagnostic(`exit ${r.status}; .next-e2e ${beforeE2e.exists ? `BUILD_ID ${beforeE2e.build_id}` : "absent"}`);
    assert.ok(d.identical, `.next-e2e changed: ${JSON.stringify(d)}`);
  });
});

describe("E3: pnpm build and pnpm dev at the same time", () => {
  function start(script) {
    const child = spawn("pnpm", [script], { cwd: PROJECT_DIR, env: plainEnv(), shell: true, stdio: ["ignore", "pipe", "pipe"], detached: !isWin });
    const state = { script, child, out: "", code: undefined };
    child.stdout.on("data", (d) => (state.out += d));
    child.stderr.on("data", (d) => (state.out += d));
    state.exited = new Promise((resolve) => child.on("exit", (code) => resolve((state.code = code))));
    return state;
  }

  for (const order of [["build", "dev"], ["dev", "build"]]) {
    test(`started ${order.join(" then ")}: one holds the lock and succeeds, the other exits 75 at once`, async (t) => {
      const runs = order.map(start);
      const first = await Promise.race(runs.map((r) => r.exited.then(() => r)));
      const loser = first;
      const winner = runs.find((r) => r !== loser);
      assert.equal(loser.code, EXIT_LOCK_BUSY, `${loser.script} exited ${loser.code} first:\n${loser.out}`);
      assert.match(loser.out, /\[next-locked\] .*\.next\.lock is held by pid \d+/);
      const held = readLock(main.lockPath);
      assert.equal(held.status, "ok", "the winner holds .next.lock");
      assert.match(held.lock.command, new RegExp(`^next-locked ${winner.script}\\b`));
      t.diagnostic(`winner: ${winner.script} (pid ${held.lock.pid}); loser: ${loser.script} exited ${loser.code}`);
      if (winner.script === "build") {
        const code = await winner.exited;
        assert.equal(code, 0, winner.out);
        assert.equal(readLock(main.lockPath).status, "absent", "the build released its lock");
      } else {
        await new Promise((resolve, reject) => {
          const check = () => {
            if (/Ready in/.test(winner.out)) resolve();
            else if (winner.code !== undefined) reject(new Error(`dev exited ${winner.code}:\n${winner.out}`));
          };
          winner.child.stdout.on("data", check);
          winner.child.on("exit", check);
          check();
        });
        assert.equal(await portInUse(3000), true, "next dev is serving");
        killTree(winner.child.pid);
        await winner.exited;
        // A forced kill skips the release. Remove the lock this test created once its pid is gone.
        const left = readLock(main.lockPath);
        if (left.status === "ok" && left.lock.nonce === held.lock.nonce) {
          assert.equal(pidState(left.lock.pid), "dead");
          fs.unlinkSync(main.lockPath);
        }
      }
    });
  }
});

// ---------------------------------------------------------------------------------------------------------------
// Lifecycle: dev wins E3, release on child exit and on signals, forced kill, refusals. Real processes throughout.
// ---------------------------------------------------------------------------------------------------------------

const nextLocked = path.join(PROJECT_DIR, "scripts", "next-locked.mjs");
const e2eScript = path.join(PROJECT_DIR, "scripts", "e2e.mjs");
const preloadUrl = pathToFileURL(path.join(PROJECT_DIR, "scripts", "tests", "signal-preload.mjs")).href;

/**
 * [pid, parent pid, start time in ms] of every process on the machine.
 * Windows keeps a process's ParentProcessId after the parent exits, and reuses pids, so a pid match alone can make an
 * unrelated older process look like a child. A real child always starts after its parent; isChild checks that.
 */
function processTable() {
  const r = isWin
    ? spawnSync("powershell", ["-NoProfile", "-Command", "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId) $($_.ParentProcessId) $([DateTimeOffset]::new($_.CreationDate).ToUnixTimeMilliseconds())\" }"], { encoding: "utf8" })
    : spawnSync("ps", ["-A", "-o", "pid=,ppid=,etimes="], { encoding: "utf8" });
  const now = Date.now();
  return r.stdout
    .split(/\r?\n/)
    .map((l) => l.trim().split(/\s+/).map(Number))
    .filter((p) => p.length === 3 && p.every(Number.isFinite) && p[0] > 0)
    .map(([pid, ppid, t]) => [pid, ppid, isWin ? t : now - t * 1000]);
}

/** Whether `row` is a child of `parent` (same table): the pid matches and it started no earlier than the parent. */
function isChild(row, parent) {
  return row[1] === parent[0] && row[2] >= parent[2] - 1000;
}

/** The process and all its descendants, alive at the time of the call. */
function processTree(root) {
  const table = processTable();
  const byPid = new Map(table.map((row) => [row[0], row]));
  const tree = [root];
  for (let i = 0; i < tree.length; i += 1) {
    const parent = byPid.get(tree[i]);
    if (!parent) continue;
    for (const row of table) if (isChild(row, parent) && !tree.includes(row[0])) tree.push(row[0]);
  }
  // When the root started; a later orphan of the tree must have started after this (assertAllDead).
  tree.startedMs = byPid.get(root)?.[2] ?? Date.now();
  // Start time of each member, so assertAllDead can tell a member that survived from a new process with its pid.
  tree.starts = new Map(tree.map((pid) => [pid, byPid.get(pid)?.[2]]));
  return tree;
}

/** Direct children of a live process, with the same start-time check. */
function childrenOf(pid) {
  const table = processTable();
  const parent = table.find((row) => row[0] === pid);
  return parent ? table.filter((row) => isChild(row, parent)).map((row) => row[0]) : [];
}

function sideFiles(lockPath) {
  const base = path.basename(lockPath);
  return fs.readdirSync(path.dirname(lockPath)).filter((f) => f.startsWith(`${base}.`));
}

function collect(child) {
  const state = { child, out: "", code: undefined, signal: undefined };
  child.stdout?.on("data", (d) => (state.out += d));
  child.stderr?.on("data", (d) => (state.out += d));
  state.exited = new Promise((resolve) =>
    child.on("exit", (code, signal) => {
      state.code = code;
      state.signal = signal;
      resolve(code);
    }),
  );
  return state;
}

function untilOutput(state, re) {
  return new Promise((resolve, reject) => {
    const check = () => {
      if (re.test(state.out)) resolve();
      else if (state.code !== undefined) reject(new Error(`exited ${state.code} before ${re}:\n${state.out}`));
    };
    state.child.stdout.on("data", check);
    state.child.stderr.on("data", check);
    state.child.on("exit", check);
    check();
  });
}

async function httpStatus(url) {
  const res = await fetch(url, { signal: AbortSignal.timeout(180_000) });
  await res.arrayBuffer();
  return res.status;
}

/** Every recorded pid is gone, and no live process has a parent in the tree (an orphan spawned after the snapshot). */
function assertAllDead(pids, label) {
  // A member is still alive if its pid exists with the start time recorded in the snapshot. A pid that exists with
  // another start time was reused by a new process after the member exited. Without recorded start times, any
  // live pid counts as alive (stricter).
  const nowTable = new Map(processTable().map((row) => [row[0], row[2]]));
  const alive = pids.filter((pid) => {
    if (pidState(pid) !== "alive") return false;
    const was = pids.starts?.get(pid);
    const is = nowTable.get(pid);
    return was === undefined || is === undefined || Math.abs(is - was) <= 1000;
  });
  assert.deepEqual(alive, [], `${label}: processes still alive after exit: ${alive.join(", ")}`);
  const tree = new Set(pids);
  // A child spawned by the tree after the snapshot started after the tree's root; an older process that merely
  // carries a stale parent pid equal to a reused tree pid did not.
  const since = (pids.startedMs ?? 0) - 1000;
  const orphans = processTable().filter(([pid, ppid, t]) => tree.has(ppid) && !tree.has(pid) && t >= since).map(([pid]) => pid);
  assert.deepEqual(orphans, [], `${label}: live children of exited tree members: ${orphans.join(", ")}`);
}

describe("E3: dev wins", () => {
  test("pnpm dev holds .next.lock; pnpm build exits 75 and leaves the lock byte-identical; dev keeps serving; the lock is released when dev exits", async (t) => {
    const dev = collect(spawn("pnpm", ["dev"], { cwd: PROJECT_DIR, env: plainEnv(), shell: true, stdio: ["ignore", "pipe", "pipe"], detached: !isWin }));
    let wrapperTree = [];
    try {
      await untilOutput(dev, /Ready in/);
      const held = readLock(main.lockPath);
      assert.equal(held.status, "ok");
      assert.match(held.lock.command, /^next-locked dev\b/);
      const lockBytes = fs.readFileSync(main.lockPath);
      const filesBefore = sideFiles(main.lockPath);
      assert.equal(await httpStatus("http://localhost:3000/"), 200, "dev serves before the build attempt");

      const started = Date.now();
      const build = spawnSync("pnpm", ["build"], { cwd: PROJECT_DIR, env: plainEnv(), shell: true, encoding: "utf8", timeout: 60_000 });
      const elapsed = Date.now() - started;
      const buildOut = `${build.stdout}\n${build.stderr}`;
      assert.equal(build.status, EXIT_LOCK_BUSY, buildOut);
      assert.ok(buildOut.includes(`is held by pid ${held.lock.pid} on ${os.hostname()} (next-locked dev`), buildOut);
      assert.doesNotMatch(buildOut, /Creating an optimized production build/);
      assert.ok(fs.readFileSync(main.lockPath).equals(lockBytes), "the dev lock is byte-identical after the refused build");
      assert.deepEqual(sideFiles(main.lockPath), filesBefore, "the refused build created no side files");
      assert.equal(pidState(held.lock.pid), "alive");
      assert.equal(await httpStatus("http://localhost:3000/"), 200, "dev still serves after the refused build");
      assert.equal(await httpStatus("http://localhost:3000/scraps"), 200, "dev serves another route");
      t.diagnostic(`dev wrapper pid ${held.lock.pid}; refused build took ${elapsed} ms (pnpm start-up included)`);

      // Dev exits: end the Next process under the wrapper (not the wrapper). The wrapper must release and exit.
      wrapperTree = processTree(held.lock.pid);
      const nextChildren = childrenOf(held.lock.pid);
      assert.ok(nextChildren.length >= 1, "the wrapper has a Next child");
      for (const pid of nextChildren) killTree(pid);
      await dev.exited;
      assert.equal(readLock(main.lockPath).status, "absent", "the dev lock is released after dev exits");
      assert.deepEqual(sideFiles(main.lockPath), filesBefore);
      assertAllDead(wrapperTree, "dev");
      assert.equal(await portInUse(3000), false, "nothing listens on 3000 after dev exits");
      t.diagnostic(`wrapper tree ${wrapperTree.join(",")} all exited; pnpm exit ${dev.code}`);
    } finally {
      if (dev.code === undefined) killTree(dev.child.pid);
    }
  });
});

describe("lifecycle: release on signals (handlers run via signal-preload.mjs) and on forced kill", () => {
  for (const [signal, expected, port] of [["SIGINT", 130, 3101], ["SIGTERM", 143, 3102]]) {
    test(`${signal}: the wrapper stops the whole Next tree, releases the lock, and exits ${expected}`, async (t) => {
      assert.equal(await portInUse(port), false);
      const w = collect(spawn(process.execPath, ["--import", preloadUrl, nextLocked, "dev", "--port", String(port)], {
        cwd: PROJECT_DIR,
        env: plainEnv(),
        stdio: ["ignore", "pipe", "pipe", "ipc"],
      }));
      try {
        await untilOutput(w, /Ready in/);
        assert.equal(readLock(main.lockPath).lock.pid, w.child.pid);
        assert.equal(await httpStatus(`http://localhost:${port}/`), 200);
        const tree = processTree(w.child.pid);
        assert.ok(tree.length >= 2, `tree ${tree}`);
        w.child.send(signal);
        await w.exited;
        assert.equal(w.code, expected, w.out);
        assert.equal(readLock(main.lockPath).status, "absent", "lock released");
        assertAllDead(tree, signal);
        assert.equal(await portInUse(port), false, `nothing listens on ${port}`);
        t.diagnostic(`tree ${tree.join(",")} all exited; exit ${w.code}`);
      } finally {
        if (w.code === undefined) killTree(w.child.pid);
      }
    });
  }

  test("two SIGTERMs back to back: the tree is stopped before the release, the lock is released, exit 143", async (t) => {
    const port = 3101;
    assert.equal(await portInUse(port), false);
    const w = collect(spawn(process.execPath, ["--import", preloadUrl, nextLocked, "dev", "--port", String(port)], {
      cwd: PROJECT_DIR,
      env: plainEnv(),
      stdio: ["ignore", "pipe", "pipe", "ipc"],
    }));
    try {
      await untilOutput(w, /Ready in/);
      const tree = processTree(w.child.pid);
      w.child.send("SIGTERM");
      w.child.send("SIGTERM");
      await w.exited;
      assert.equal(w.code, 143, w.out);
      assert.equal(readLock(main.lockPath).status, "absent");
      assertAllDead(tree, "double SIGTERM");
      assert.equal(await portInUse(port), false);
      t.diagnostic(`tree ${tree.join(",")} all exited; which signal path ran is not observable from outside`);
    } finally {
      if (w.code === undefined) killTree(w.child.pid);
    }
  });

  test("SIGTERM during the worker phase of a build (after compiling) stops every build process and releases the lock", async (t) => {
    const w = collect(spawn(process.execPath, ["--import", preloadUrl, nextLocked, "build"], {
      cwd: PROJECT_DIR,
      env: plainEnv({ OFFCUT_NEXT_DIST_DIR: ".next-e2e" }),
      stdio: ["ignore", "pipe", "pipe", "ipc"],
    }));
    try {
      await untilOutput(w, /Compiled successfully|Linting and checking validity of types/);
      const tree = processTree(w.child.pid);
      w.child.send("SIGTERM");
      await w.exited;
      assert.equal(w.code, 143, w.out);
      assert.equal(readLock(e2e.lockPath).status, "absent");
      assertAllDead(tree, "build workers");
      t.diagnostic(`tree of ${tree.length} processes (${tree.join(",")}) all exited. .next-e2e is left partly built; the next e2e run rebuilds it.`);
    } finally {
      if (w.code === undefined) killTree(w.child.pid);
    }
  });

  test("a forced kill of the wrapper tree leaves a stale lock, which the next acquirer recovers and keeps", async (t) => {
    const port = 3103;
    assert.equal(await portInUse(port), false);
    // Stale locks kept by earlier recoveries are evidence and stay; this test must only add none of its own.
    const sideBefore = sideFiles(main.lockPath);
    const w = collect(spawn(process.execPath, [nextLocked, "dev", "--port", String(port)], { cwd: PROJECT_DIR, env: plainEnv(), stdio: ["ignore", "pipe", "pipe"] }));
    await untilOutput(w, /Ready in/);
    const tree = processTree(w.child.pid);
    const bytes = fs.readFileSync(main.lockPath, "utf8");
    killTree(w.child.pid);
    await w.exited;
    assertAllDead(tree, "forced kill");
    const left = readLock(main.lockPath);
    assert.equal(left.status, "ok", "a forced kill skips the release; the lock is left");
    assert.equal(pidState(left.lock.pid), "dead");
    const r = acquireLock({ lockPath: main.lockPath, command: "lifecycle recovery", distDir: main.name });
    assert.equal(r.ok, true, r.message);
    assert.equal(fs.readFileSync(r.recoveredFrom, "utf8"), bytes, "the stale lock is kept byte for byte");
    assert.equal(releaseLock(main.lockPath, r.lock.nonce), true);
    fs.unlinkSync(r.recoveredFrom); // created by this test
    assert.deepEqual(sideFiles(main.lockPath), sideBefore, "no side file of this test is left");
    t.diagnostic(`tree ${tree.join(",")} killed; stale lock kept as ${path.basename(r.recoveredFrom)}, then removed by the test`);
  });
});

describe("lifecycle: refusals and failures leave no lock behind", () => {
  // Stale locks kept by earlier recoveries are evidence and stay; each test must only add no side file of its own.
  let e2eSideBefore = [];
  beforeEach(() => {
    e2eSideBefore = sideFiles(e2e.lockPath);
  });

  test("an invalid OFFCUT_NEXT_DIST_DIR exits 2 and creates no lock", () => {
    const before = [...sideFiles(main.lockPath), ...sideFiles(e2e.lockPath)];
    const r = spawnSync(process.execPath, [nextLocked, "build"], { cwd: PROJECT_DIR, env: plainEnv({ OFFCUT_NEXT_DIST_DIR: "out" }), encoding: "utf8" });
    assert.equal(r.status, 2, r.stderr);
    assert.match(r.stderr, /OFFCUT_NEXT_DIST_DIR must be one of/);
    assert.equal(readLock(main.lockPath).status, "absent");
    assert.equal(readLock(e2e.lockPath).status, "absent");
    assert.deepEqual([...sideFiles(main.lockPath), ...sideFiles(e2e.lockPath)], before);
  });

  for (const [name, content] of [
    ["malformed", "{ not a lock"],
    ["foreign host", JSON.stringify({ pid: 1, hostname: `not-${os.hostname()}`, command: "x", dist_dir: ".next-e2e", started_utc: "t", nonce: "1".repeat(32) })],
  ]) {
    test(`a ${name} lock: next-locked exits 75 and leaves it byte-identical, with no side files`, () => {
      fs.writeFileSync(e2e.lockPath, content, "utf8");
      try {
        const r = spawnSync(process.execPath, [nextLocked, "build"], { cwd: PROJECT_DIR, env: plainEnv({ OFFCUT_NEXT_DIST_DIR: ".next-e2e" }), encoding: "utf8" });
        assert.equal(r.status, EXIT_LOCK_BUSY, r.stderr);
        assert.match(r.stderr, /by hand once no build is running/);
        assert.equal(fs.readFileSync(e2e.lockPath, "utf8"), content);
        assert.deepEqual(sideFiles(e2e.lockPath), e2eSideBefore, "this test left no side file");
      } finally {
        fs.unlinkSync(e2e.lockPath); // created by this test
      }
    });
  }

  test("Next failing on its own (unknown option) releases the lock and passes the exit code on", () => {
    const beforeE2e = snapshotTree(e2e.abs);
    const r = spawnSync(process.execPath, [nextLocked, "build", "--no-such-option"], { cwd: PROJECT_DIR, env: plainEnv({ OFFCUT_NEXT_DIST_DIR: ".next-e2e" }), encoding: "utf8", timeout: 60_000 });
    assert.notEqual(r.status, 0, r.stdout + r.stderr);
    assert.notEqual(r.status, EXIT_LOCK_BUSY);
    assert.match(r.stdout + r.stderr, /unknown option/i);
    assert.equal(readLock(e2e.lockPath).status, "absent");
    assert.deepEqual(sideFiles(e2e.lockPath), e2eSideBefore, "this test left no side file");
    assert.ok(diffTrees(beforeE2e, snapshotTree(e2e.abs)).identical);
  });

  test("e2e.mjs with port 3000 in use exits 1 before building and releases its lock", async () => {
    const server = net.createServer().listen(3000);
    await new Promise((resolve) => server.once("listening", resolve));
    try {
      const beforeE2e = snapshotTree(e2e.abs);
      const r = spawnSync(process.execPath, [e2eScript], { cwd: PROJECT_DIR, env: plainEnv(), encoding: "utf8", timeout: 60_000 });
      assert.equal(r.status, 1, r.stderr);
      assert.match(r.stderr, /Port 3000 is in use/);
      assert.equal(readLock(e2e.lockPath).status, "absent");
      assert.deepEqual(sideFiles(e2e.lockPath), e2eSideBefore, "this test left no side file");
      assert.ok(diffTrees(beforeE2e, snapshotTree(e2e.abs)).identical, "no build ran");
      const diag = r.stderr.match(/Diagnostics: (.+)/)[1].trim();
      const summary = JSON.parse(fs.readFileSync(path.join(diag, "summary.json"), "utf8"));
      assert.equal(summary.port_free_before_build, false);
      assert.equal(summary.build_exit, null);
      assert.equal(summary.result, "failed");
    } finally {
      await new Promise((resolve) => server.close(resolve));
    }
  });

  test("e2e.mjs while .next-e2e.lock is held exits 75 and leaves the holder's lock byte-identical", () => {
    const mine = acquireLock({ lockPath: e2e.lockPath, command: "lifecycle holder", distDir: e2e.name });
    assert.equal(mine.ok, true);
    try {
      const bytes = fs.readFileSync(e2e.lockPath);
      const r = spawnSync(process.execPath, [e2eScript], { cwd: PROJECT_DIR, env: plainEnv(), encoding: "utf8", timeout: 60_000 });
      assert.equal(r.status, EXIT_LOCK_BUSY, r.stderr);
      assert.match(r.stderr, /lifecycle holder/);
      assert.ok(fs.readFileSync(e2e.lockPath).equals(bytes));
      assert.deepEqual(sideFiles(e2e.lockPath), e2eSideBefore, "this test left no side file");
    } finally {
      assert.equal(releaseLock(e2e.lockPath, mine.lock.nonce), true);
    }
  });

  test("e2e.mjs on SIGTERM while Playwright runs stops Playwright and its web servers, frees the ports and releases its lock", async (t) => {
    const w = collect(spawn(process.execPath, ["--import", preloadUrl, e2eScript, "e2e/workflow.spec.ts"], { cwd: PROJECT_DIR, env: plainEnv(), stdio: ["ignore", "pipe", "pipe", "ipc"] }));
    try {
      await untilOutput(w, /Running \d+ tests? using/);
      assert.equal(await portInUse(3000), true, "the web server is up");
      const tree = processTree(w.child.pid);
      w.child.send("SIGTERM");
      await w.exited;
      assert.equal(w.code, 143, w.out);
      assert.equal(readLock(e2e.lockPath).status, "absent");
      assertAllDead(tree, "e2e playwright");
      assert.equal(await portInUse(3000), false, "nothing listens on 3000");
      assert.equal(await portInUse(8000), false, "nothing listens on 8000");
      t.diagnostic(`tree ${tree.join(",")} all exited; exit ${w.code}`);
    } finally {
      if (w.code === undefined) killTree(w.child.pid);
    }
  });

  test("e2e.mjs on SIGTERM during the build stops the build tree and releases its lock", async (t) => {
    const w = collect(spawn(process.execPath, ["--import", preloadUrl, e2eScript], { cwd: PROJECT_DIR, env: plainEnv(), stdio: ["ignore", "pipe", "pipe", "ipc"] }));
    try {
      await untilOutput(w, /Creating an optimized production build/);
      const tree = processTree(w.child.pid);
      assert.equal(readLock(e2e.lockPath).lock.pid, w.child.pid);
      w.child.send("SIGTERM");
      await w.exited;
      assert.equal(w.code, 143, w.out);
      assert.equal(readLock(e2e.lockPath).status, "absent");
      assertAllDead(tree, "e2e build");
      t.diagnostic(`tree ${tree.join(",")} all exited; exit ${w.code}. .next-e2e is left partly built; the next run rebuilds it.`);
    } finally {
      if (w.code === undefined) killTree(w.child.pid);
    }
  });
});