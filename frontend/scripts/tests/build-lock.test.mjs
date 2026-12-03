/**
 * E1 (W1d design section 8): the lock module. Run with `node --test scripts/tests/build-lock.test.mjs`.
 * Uses real files in a temporary directory and real processes; nothing is mocked except where a test injects
 * a pid state or a concurrent recovery, which is said in the test name.
 */
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, before, describe, test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import {
  EXIT_LOCK_BUSY,
  PROJECT_DIR,
  acquireLock,
  parseLock,
  readLock,
  releaseLock,
  resolveDistDir,
} from "../build-lock.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const moduleUrl = pathToFileURL(path.join(here, "..", "build-lock.mjs")).href;

let dir;
before(() => {
  dir = fs.mkdtempSync(path.join(os.tmpdir(), "offcut-lock-"));
});
after(() => {
  fs.rmSync(dir, { recursive: true, force: true });
});

function freshLock(name) {
  return path.join(dir, `${name}.lock`);
}

/** A pid that existed and has exited: spawnSync waits for the child and closes its handle. */
function deadPid() {
  const r = spawnSync(process.execPath, ["-e", "process.stdout.write(String(process.pid))"], { encoding: "utf8" });
  const pid = Number(r.stdout);
  assert.ok(Number.isInteger(pid) && pid > 0);
  assert.throws(() => process.kill(pid, 0), { code: "ESRCH" });
  return pid;
}

function writeRecord(lockPath, overrides) {
  const record = {
    pid: process.pid,
    hostname: os.hostname(),
    command: "test",
    dist_dir: ".next",
    started_utc: "2026-12-02T00:00:00.000Z",
    nonce: "0123456789abcdef0123456789abcdef",
    ...overrides,
  };
  fs.writeFileSync(lockPath, JSON.stringify(record), "utf8");
  return record;
}

function staleFiles(lockPath) {
  const base = path.basename(lockPath);
  return fs.readdirSync(path.dirname(lockPath)).filter((f) => f.startsWith(`${base}.stale-`));
}

describe("resolveDistDir", () => {
  test("accepts only .next and .next-e2e, inside the project directory", () => {
    assert.deepEqual(resolveDistDir(undefined, dir), { name: ".next", abs: path.join(dir, ".next"), lockPath: path.join(dir, ".next.lock") });
    assert.equal(resolveDistDir(".next-e2e", dir).lockPath, path.join(dir, ".next-e2e.lock"));
    for (const bad of ["", ".next2", "../.next", "out", path.join(dir, ".next"), ".next/", "./.next"]) {
      assert.throws(() => resolveDistDir(bad, dir), /OFFCUT_NEXT_DIST_DIR must be one of/, bad);
    }
  });
  test("the project directory is frontend/, from the module location", () => {
    assert.equal(PROJECT_DIR, path.resolve(here, "..", ".."));
    assert.ok(fs.existsSync(path.join(PROJECT_DIR, "next.config.ts")));
  });
});

describe("acquire and release", () => {
  test("acquire creates a complete record with a random nonce; release removes only our lock", () => {
    const lockPath = freshLock("acquire");
    const r = acquireLock({ lockPath, command: "build", distDir: ".next" });
    assert.equal(r.ok, true);
    const onDisk = readLock(lockPath);
    assert.equal(onDisk.status, "ok");
    assert.deepEqual(onDisk.lock, r.lock);
    assert.equal(r.lock.pid, process.pid);
    assert.equal(r.lock.hostname, os.hostname());
    assert.match(r.lock.nonce, /^[0-9a-f]{32}$/);
    assert.equal(releaseLock(lockPath, "f".repeat(32)), false, "a foreign nonce must not release");
    assert.ok(fs.existsSync(lockPath));
    assert.equal(releaseLock(lockPath, r.lock.nonce), true);
    assert.equal(fs.existsSync(lockPath), false);
    assert.equal(releaseLock(lockPath, r.lock.nonce), false, "releasing twice is a no-op");
  });

  test("two acquisitions give two different nonces", () => {
    const lockPath = freshLock("nonces");
    const a = acquireLock({ lockPath, command: "a", distDir: ".next" });
    releaseLock(lockPath, a.lock.nonce);
    const b = acquireLock({ lockPath, command: "b", distDir: ".next" });
    releaseLock(lockPath, b.lock.nonce);
    assert.notEqual(a.lock.nonce, b.lock.nonce);
  });
});

describe("busy", () => {
  test("a lock held by a live pid on this host is busy and left untouched", () => {
    const lockPath = freshLock("busy");
    const held = writeRecord(lockPath, { pid: process.pid, command: "dev --port 3000" });
    const before = fs.readFileSync(lockPath, "utf8");
    const r = acquireLock({ lockPath, command: "build", distDir: ".next" });
    assert.equal(r.ok, false);
    assert.equal(r.reason, "busy");
    assert.match(r.message, new RegExp(`pid ${held.pid} on .* \\(dev --port 3000`));
    assert.equal(fs.readFileSync(lockPath, "utf8"), before);
    assert.deepEqual(staleFiles(lockPath), []);
  });

  test("a reused pid (alive, even if it is not the original holder) is busy, never recovered", () => {
    const lockPath = freshLock("reused");
    writeRecord(lockPath, { pid: process.ppid });
    const r = acquireLock({ lockPath, command: "build", distDir: ".next" });
    assert.equal(r.reason, "busy");
    assert.deepEqual(staleFiles(lockPath), []);
  });

  test("EPERM from process.kill counts as alive (injected pid state)", () => {
    const lockPath = freshLock("eperm");
    writeRecord(lockPath, { pid: 4 });
    const r = acquireLock({ lockPath, command: "build", distDir: ".next", pidState: () => "alive" });
    assert.equal(r.reason, "busy");
  });

  test("the CLI exits 75 at once, names the holder, and does not start Next", () => {
    const dist = resolveDistDir(".next-e2e");
    const mine = acquireLock({ lockPath: dist.lockPath, command: "E1 busy test", distDir: dist.name });
    assert.equal(mine.ok, true, `could not take ${dist.lockPath} for the test: ${mine.message ?? ""}`);
    try {
      const started = Date.now();
      const r = spawnSync(process.execPath, [path.join(PROJECT_DIR, "scripts", "next-locked.mjs"), "build"], {
        cwd: PROJECT_DIR,
        env: { ...process.env, OFFCUT_NEXT_DIST_DIR: ".next-e2e" },
        encoding: "utf8",
      });
      const elapsed = Date.now() - started;
      assert.equal(r.status, EXIT_LOCK_BUSY, r.stderr);
      assert.match(r.stderr, /is held by pid \d+ .*E1 busy test/);
      assert.doesNotMatch(r.stdout + r.stderr, /Creating an optimized production build/);
      assert.ok(elapsed < 10_000, `took ${elapsed} ms; busy must not wait`);
      assert.equal(readLock(dist.lockPath).lock.nonce, mine.lock.nonce, "the holder's lock is unchanged");
    } finally {
      releaseLock(dist.lockPath, mine.lock.nonce);
    }
  });
});

describe("stale", () => {
  test("a parsable lock from this host with a dead pid is renamed, kept, and reacquired", () => {
    const lockPath = freshLock("stale");
    const old = writeRecord(lockPath, { pid: deadPid(), command: "build (killed)" });
    const raw = fs.readFileSync(lockPath, "utf8");
    const r = acquireLock({ lockPath, command: "build", distDir: ".next" });
    assert.equal(r.ok, true, r.message);
    assert.notEqual(r.lock.nonce, old.nonce);
    assert.ok(r.recoveredFrom.startsWith(`${lockPath}.stale-`));
    assert.equal(fs.readFileSync(r.recoveredFrom, "utf8"), raw, "the stale lock is kept byte for byte");
    assert.equal(readLock(lockPath).lock.nonce, r.lock.nonce);
    assert.deepEqual(staleFiles(lockPath), [path.basename(r.recoveredFrom)]);
    releaseLock(lockPath, r.lock.nonce);
  });
});

describe("never recovered automatically", () => {
  test("a lock from another host is refused and left in place", () => {
    const lockPath = freshLock("foreign");
    writeRecord(lockPath, { hostname: `not-${os.hostname()}`, pid: deadPid() });
    const before = fs.readFileSync(lockPath, "utf8");
    const r = acquireLock({ lockPath, command: "build", distDir: ".next" });
    assert.equal(r.ok, false);
    assert.equal(r.reason, "foreign_host");
    assert.match(r.message, /another host\. Remove .* by hand once no build is running\./);
    assert.equal(fs.readFileSync(lockPath, "utf8"), before);
    assert.deepEqual(staleFiles(lockPath), []);
  });

  for (const [name, content] of [
    ["empty", ""],
    ["not JSON", "{pid: 1"],
    ["array", "[]"],
    ["missing nonce", JSON.stringify({ pid: 1, hostname: os.hostname(), command: "x", dist_dir: ".next", started_utc: "t" })],
    ["pid zero", JSON.stringify({ pid: 0, hostname: os.hostname(), command: "x", dist_dir: ".next", started_utc: "t", nonce: "0".repeat(32) })],
    ["short nonce", JSON.stringify({ pid: 1, hostname: os.hostname(), command: "x", dist_dir: ".next", started_utc: "t", nonce: "abc" })],
  ]) {
    test(`an unparsable lock (${name}) is refused and left in place`, () => {
      const lockPath = freshLock(`bad-${name.replace(/\s/g, "-")}`);
      fs.writeFileSync(lockPath, content, "utf8");
      const r = acquireLock({ lockPath, command: "build", distDir: ".next" });
      assert.equal(r.ok, false);
      assert.equal(r.reason, "unparsable");
      assert.match(r.message, /cannot be read as a lock record\. Remove .* by hand/);
      assert.equal(fs.readFileSync(lockPath, "utf8"), content);
      assert.deepEqual(staleFiles(lockPath), []);
    });
  }

  test("parseLock accepts exactly the complete record", () => {
    const ok = { pid: 7, hostname: "h", command: "c", dist_dir: ".next", started_utc: "t", nonce: "a".repeat(32) };
    assert.deepEqual(parseLock(JSON.stringify(ok)), ok);
    assert.equal(parseLock(JSON.stringify({ ...ok, pid: 1.5 })), null);
    assert.equal(parseLock(JSON.stringify({ ...ok, hostname: "" })), null);
    assert.equal(parseLock(JSON.stringify({ ...ok, nonce: "A".repeat(32) })), null);
  });
});

describe("recovery interleavings (hooks reproduce another process or a person acting at that point)", () => {
  const guardOf = (lockPath) => `${lockPath}.recovering`;
  const bytes = (p) => fs.readFileSync(p, "utf8");

  test("a second recoverer arriving while the first holds .recovering exits 75 (recovery_busy); the first wins", () => {
    const lockPath = freshLock("ilv-busy");
    const stale = writeRecord(lockPath, { pid: deadPid() });
    let inner;
    const outer = acquireLock({
      lockPath,
      command: "first",
      distDir: ".next",
      hooks: { beforeRecheck: () => (inner = acquireLock({ lockPath, command: "second", distDir: ".next" })) },
    });
    assert.equal(inner.ok, false);
    assert.equal(inner.reason, "recovery_busy");
    assert.match(inner.message, /Another process is recovering the stale lock .* remove .*\.recovering by hand/);
    assert.equal(outer.ok, true, outer.message);
    assert.equal(readLock(lockPath).lock.nonce, outer.lock.nonce);
    assert.deepEqual(staleFiles(lockPath).map((f) => readLock(path.join(dir, f)).lock.nonce), [stale.nonce]);
    assert.equal(fs.existsSync(guardOf(lockPath)), false, ".recovering is removed");
    releaseLock(lockPath, outer.lock.nonce);
  });

  test("the old defect: B judged the lock stale, A then recovered it fully; B re-checks, finds A's live lock, exits 75 and leaves it byte-identical", () => {
    const lockPath = freshLock("ilv-three");
    const stale = writeRecord(lockPath, { pid: deadPid() });
    let a;
    let aBytes;
    const b = acquireLock({
      lockPath,
      command: "B",
      distDir: ".next",
      // B's liveness check of the stale pid: A recovers completely at this moment.
      pidState: () => {
        a = acquireLock({ lockPath, command: "A", distDir: ".next" });
        aBytes = bytes(lockPath);
        return "dead";
      },
    });
    assert.equal(a.ok, true, a.message);
    assert.equal(b.ok, false);
    assert.equal(b.reason, "recovery_lost");
    // The re-check must stop B before any rename. The linkSync fallback would also restore A's lock, but only after
    // moving it, so the message names the path that ran.
    assert.match(b.message, /changed while its recovery was starting/, b.message);
    assert.equal(bytes(lockPath), aBytes, "A's live lock is untouched");
    // A third process now finds A's lock live: busy, nothing moved.
    const c = acquireLock({ lockPath, command: "C", distDir: ".next" });
    assert.equal(c.reason, "busy");
    assert.equal(bytes(lockPath), aBytes);
    assert.deepEqual(staleFiles(lockPath).map((f) => readLock(path.join(dir, f)).lock.nonce), [stale.nonce]);
    assert.equal(fs.existsSync(guardOf(lockPath)), false);
    releaseLock(lockPath, a.lock.nonce);
  });

  test("the stale lock removed by hand before the re-check: exit 75, nothing renamed or created", () => {
    const lockPath = freshLock("ilv-gone");
    writeRecord(lockPath, { pid: deadPid() });
    const r = acquireLock({ lockPath, command: "x", distDir: ".next", hooks: { beforeRecheck: () => fs.unlinkSync(lockPath) } });
    assert.equal(r.reason, "recovery_lost");
    assert.match(r.message, /changed while its recovery was starting/, "stopped by the re-check, not by a failed rename");
    assert.equal(fs.existsSync(lockPath), false);
    assert.deepEqual(staleFiles(lockPath), []);
    assert.equal(fs.existsSync(guardOf(lockPath)), false);
  });

  test("a normal acquirer takes the lock between our rename and our re-create: it keeps it, we exit 75", () => {
    const lockPath = freshLock("ilv-recreate");
    const stale = writeRecord(lockPath, { pid: deadPid() });
    let c;
    const r = acquireLock({
      lockPath,
      command: "recoverer",
      distDir: ".next",
      hooks: { beforeRecreate: () => (c = acquireLock({ lockPath, command: "newcomer", distDir: ".next" })) },
    });
    assert.equal(c.ok, true);
    assert.equal(c.recoveredFrom, undefined, "the newcomer used plain wx");
    assert.equal(r.reason, "recovery_lost");
    assert.equal(readLock(lockPath).lock.nonce, c.lock.nonce);
    assert.deepEqual(staleFiles(lockPath).map((f) => readLock(path.join(dir, f)).lock.nonce), [stale.nonce]);
    assert.equal(fs.existsSync(guardOf(lockPath)), false);
    releaseLock(lockPath, c.lock.nonce);
  });

  test("the lock replaced by hand between re-check and rename is put back unchanged with linkSync", () => {
    const lockPath = freshLock("ilv-restore");
    writeRecord(lockPath, { pid: deadPid() });
    let replacement;
    const r = acquireLock({
      lockPath,
      command: "x",
      distDir: ".next",
      hooks: {
        afterRecheck: () => {
          fs.unlinkSync(lockPath);
          writeRecord(lockPath, { pid: process.pid, nonce: "a".repeat(32), command: "replacement" });
          replacement = bytes(lockPath);
        },
      },
    });
    assert.equal(r.reason, "recovery_lost");
    assert.match(r.message, /was replaced during its recovery; it was put back unchanged/);
    assert.equal(bytes(lockPath), replacement);
    assert.deepEqual(staleFiles(lockPath), [], "the moved file was linked back and its other name removed");
    assert.equal(fs.existsSync(guardOf(lockPath)), false);
  });

  test("linkSync restoration fails (another lock appeared): the moved file is kept and named, the newcomer is untouched", () => {
    const lockPath = freshLock("ilv-restore-fail");
    writeRecord(lockPath, { pid: deadPid() });
    let replacement;
    let newcomer;
    const r = acquireLock({
      lockPath,
      command: "x",
      distDir: ".next",
      hooks: {
        afterRecheck: () => {
          fs.unlinkSync(lockPath);
          writeRecord(lockPath, { pid: process.pid, nonce: "a".repeat(32), command: "replacement" });
          replacement = bytes(lockPath);
        },
        beforeRestore: () => {
          writeRecord(lockPath, { pid: process.pid, nonce: "b".repeat(32), command: "newcomer" });
          newcomer = bytes(lockPath);
        },
      },
    });
    assert.equal(r.ok, false);
    assert.equal(r.reason, "recovery_lost");
    assert.match(r.message, /could not be put back \(EEXIST\)\. The replaced file is kept as .*\.stale-/);
    assert.ok(r.message.includes(r.evidence));
    assert.equal(bytes(r.evidence), replacement, "the moved file is kept byte for byte");
    assert.equal(bytes(lockPath), newcomer, "the lock that appeared is untouched");
    assert.equal(fs.existsSync(guardOf(lockPath)), false);
  });

  test("an orphaned .recovering (its creator was killed) blocks recovery with 75 and is never removed automatically", () => {
    const lockPath = freshLock("ilv-orphan");
    const staleBytes = JSON.stringify(writeRecord(lockPath, { pid: deadPid() }));
    fs.writeFileSync(guardOf(lockPath), JSON.stringify({ pid: deadPid(), hostname: os.hostname(), command: "killed", dist_dir: ".next", started_utc: "t", nonce: "c".repeat(32) }), "utf8");
    const guardBytes = bytes(guardOf(lockPath));
    for (let i = 0; i < 2; i += 1) {
      const r = acquireLock({ lockPath, command: "x", distDir: ".next" });
      assert.equal(r.reason, "recovery_busy");
    }
    assert.equal(bytes(guardOf(lockPath)), guardBytes);
    assert.equal(bytes(lockPath), staleBytes);
    assert.deepEqual(staleFiles(lockPath), []);
    fs.unlinkSync(guardOf(lockPath)); // created by this test
  });

  test("an unexpected error during recovery propagates and still removes .recovering", () => {
    const lockPath = freshLock("ilv-throw");
    writeRecord(lockPath, { pid: deadPid() });
    assert.throws(
      () => acquireLock({ lockPath, command: "x", distDir: ".next", hooks: { afterRecheck: () => { throw new Error("disk gone"); } } }),
      /disk gone/,
    );
    assert.equal(fs.existsSync(guardOf(lockPath)), false);
    assert.equal(readLock(lockPath).status, "ok", "the stale lock is still there, not renamed");
    assert.deepEqual(staleFiles(lockPath), []);
  });
});

describe("release ownership", () => {
  test("release removes nothing that is not ours: another nonce, an unparsable file, an absent file", () => {
    const lockPath = freshLock("release");
    const other = writeRecord(lockPath, { nonce: "d".repeat(32) });
    const before = fs.readFileSync(lockPath, "utf8");
    assert.equal(releaseLock(lockPath, "e".repeat(32)), false);
    assert.equal(fs.readFileSync(lockPath, "utf8"), before);
    fs.writeFileSync(lockPath, "garbage", "utf8");
    assert.equal(releaseLock(lockPath, other.nonce), false);
    assert.equal(fs.readFileSync(lockPath, "utf8"), "garbage");
    fs.unlinkSync(lockPath);
    assert.equal(releaseLock(lockPath, other.nonce), false);
    assert.equal(fs.existsSync(lockPath), false);
  });
});

describe("real processes recovering at once", () => {
  const worker = `
    import { acquireLock, EXIT_LOCK_BUSY } from ${JSON.stringify(moduleUrl)};
    const [lockPath, startAt] = process.argv.slice(1);
    while (Date.now() < Number(startAt)) {}
    const r = acquireLock({ lockPath, command: "race", distDir: ".next" });
    process.stdout.write(JSON.stringify(r.ok ? { ok: true, nonce: r.lock.nonce } : { ok: false, reason: r.reason }) + "\\n");
    // Stay alive (so a winner's pid stays live) until the test closes stdin.
    process.stdin.resume();
    process.stdin.on("end", () => process.exit(r.ok ? 0 : EXIT_LOCK_BUSY));
  `;
  const start = (lockPath, startAt) => {
    const child = spawn(process.execPath, ["--input-type=module", "-e", worker, lockPath, String(startAt)], {
      stdio: ["pipe", "pipe", "pipe"],
    });
    let out = "";
    let err = "";
    const reported = new Promise((resolve) => {
      child.stdout.on("data", (d) => { out += d; if (out.includes("\n")) resolve(); });
      child.on("exit", resolve); // a crashed worker must fail the round, not hang it
    });
    child.stderr.on("data", (d) => (err += d));
    const exited = new Promise((resolve) => child.on("exit", (code) => resolve({ code, out, err })));
    return { child, reported, exited };
  };

  for (const [processes, rounds] of [[2, 15], [3, 10]]) {
    test(`${processes} processes, ${rounds} rounds: exactly one wins each round, the others exit 75, the stale lock is kept once, no .recovering is left`, async (t) => {
      const tally = {};
      for (let round = 0; round < rounds; round += 1) {
        const lockPath = freshLock(`race-${processes}-${round}`);
        const stale = writeRecord(lockPath, { pid: deadPid() });
        const startAt = Date.now() + 400;
        const workers = Array.from({ length: processes }, () => start(lockPath, startAt));
        await Promise.all(workers.map((w) => w.reported));
        const heldWhileAlive = readLock(lockPath);
        for (const w of workers) w.child.stdin.end();
        const results = await Promise.all(workers.map((w) => w.exited));
        for (const r of results) assert.ok(r.code === 0 || r.code === EXIT_LOCK_BUSY, `round ${round}: ${r.code} ${r.err}`);
        const winners = results.filter((r) => r.code === 0);
        assert.equal(winners.length, 1, `round ${round}: ${JSON.stringify(results)}`);
        for (const r of results.filter((x) => x.code === EXIT_LOCK_BUSY)) {
          const reason = JSON.parse(r.out).reason;
          assert.ok(["recovery_lost", "recovery_busy", "busy"].includes(reason), `round ${round}: ${reason}`);
          tally[reason] = (tally[reason] ?? 0) + 1;
        }
        assert.equal(heldWhileAlive.lock.nonce, JSON.parse(winners[0].out).nonce, `round ${round}: the winner holds the lock`);
        const kept = staleFiles(lockPath).map((f) => readLock(path.join(dir, f)).lock.nonce);
        assert.deepEqual(kept, [stale.nonce], `round ${round}: exactly the stale lock is kept`);
        assert.equal(fs.existsSync(`${lockPath}.recovering`), false, `round ${round}: no .recovering left`);
      }
      t.diagnostic(`loser reasons: ${JSON.stringify(tally)}`);
    });
  }
});