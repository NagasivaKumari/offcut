/**
 * Build-directory lock for Next.js (W1d design section 7.3).
 *
 * One lock file per build directory: `<frontend>/.next.lock` and `<frontend>/.next-e2e.lock`.
 * The lock is created with `fs.openSync(path, "wx")`, which is atomic. There is no waiting, polling or
 * retry loop: a busy lock is reported and the caller exits with code 75.
 *
 * Limitations:
 * - A lock is recovered automatically only when it parses, names this host, and its pid is gone (`ESRCH`).
 *   An unparsable lock, a lock from another host, and a lock whose pid is alive (including a reused pid)
 *   are never recovered. They must be removed by hand once no build is running.
 * - Between `openSync(..., "wx")` and the write of the record, the file is briefly empty. A reader in that
 *   window sees an unparsable lock and refuses (it never recovers it), so the window can only cause a
 *   refusal, not a second holder.
 * - A recovered lock is renamed to `<lock>.stale-<utc>-<nonce prefix>` and kept. Recoveries are serialised by
 *   `<lock>.recovering` (see acquireLock). If a recovering process is killed while holding it, it stays, and
 *   later recoveries of that lock exit 75 until it is removed by hand. Normal acquisition does not look at it.
 * - If the lock file is replaced by hand between the re-check and the rename, the moved file is put back with
 *   `fs.linkSync`, which never overwrites; if that fails, the moved file is kept and named in the message.
 * - A process killed without running its handlers (for example `taskkill /F`) leaves its lock behind. That
 *   lock is stale and is recovered by the next acquirer.
 */
import { spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const EXIT_LOCK_BUSY = 75;
export const ALLOWED_DIST_DIRS = Object.freeze([".next", ".next-e2e"]);
export const LOCK_MESSAGE = "Run Next through pnpm build / dev / start / test:e2e";

/** The frontend directory, resolved once from this file's location. */
export const PROJECT_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

const NONCE_RE = /^[0-9a-f]{32}$/;

/**
 * Resolve an allowed build directory to absolute paths.
 * @param {string | undefined} name value of OFFCUT_NEXT_DIST_DIR, `.next` when undefined
 * @param {string} [projectDir]
 * @returns {{ name: string, abs: string, lockPath: string }}
 */
export function resolveDistDir(name, projectDir = PROJECT_DIR) {
  const chosen = name === undefined ? ".next" : name;
  if (!ALLOWED_DIST_DIRS.includes(chosen)) {
    throw new Error(
      `OFFCUT_NEXT_DIST_DIR must be one of ${ALLOWED_DIST_DIRS.join(", ")}; got ${JSON.stringify(chosen)}.`,
    );
  }
  const abs = path.resolve(projectDir, chosen);
  if (abs !== path.join(projectDir, chosen)) {
    throw new Error(`Build directory ${abs} is not ${path.join(projectDir, chosen)}.`);
  }
  return { name: chosen, abs, lockPath: `${abs}.lock` };
}

export function newNonce() {
  return randomBytes(16).toString("hex");
}

/**
 * Parse a lock record. Returns null for anything that is not a complete record.
 * @param {string} raw
 */
export function parseLock(raw) {
  let value;
  try {
    value = JSON.parse(raw);
  } catch {
    return null;
  }
  if (typeof value !== "object" || value === null || Array.isArray(value)) return null;
  const { pid, hostname, command, dist_dir, started_utc, nonce } = value;
  if (!Number.isInteger(pid) || pid <= 0) return null;
  if (typeof hostname !== "string" || hostname === "") return null;
  if (typeof command !== "string" || typeof dist_dir !== "string" || typeof started_utc !== "string") return null;
  if (typeof nonce !== "string" || !NONCE_RE.test(nonce)) return null;
  return { pid, hostname, command, dist_dir, started_utc, nonce };
}

/**
 * @param {string} lockPath
 * @returns {{ status: "absent" } | { status: "unparsable", raw: string } | { status: "ok", lock: ReturnType<typeof parseLock> & {} }}
 */
export function readLock(lockPath) {
  let raw;
  try {
    raw = fs.readFileSync(lockPath, "utf8");
  } catch (err) {
    if (err && err.code === "ENOENT") return { status: "absent" };
    throw err;
  }
  const lock = parseLock(raw);
  return lock ? { status: "ok", lock } : { status: "unparsable", raw };
}

/** `alive` unless `process.kill(pid, 0)` throws ESRCH. EPERM and anything else count as alive. */
export function pidState(pid) {
  try {
    process.kill(pid, 0);
    return "alive";
  } catch (err) {
    return err && err.code === "ESRCH" ? "dead" : "alive";
  }
}

function describeHolder(lock) {
  return `pid ${lock.pid} on ${lock.hostname} (${lock.command}, ${lock.dist_dir}, since ${lock.started_utc})`;
}

function removeByHand(lockPath) {
  return `Remove ${lockPath} by hand once no build is running. See frontend/README.md, "Removing a lock file by hand".`;
}

function utcStamp(date) {
  return date.toISOString().replace(/[:.]/g, "-");
}

function createLock(lockPath, record) {
  const fd = fs.openSync(lockPath, "wx");
  try {
    fs.writeSync(fd, JSON.stringify(record, null, 2) + "\n");
  } finally {
    fs.closeSync(fd);
  }
}

/**
 * Try to take the lock once.
 *
 * Recovery of a stale lock is serialised by `<lock>.recovering`, created with `wx`. Only its holder renames the
 * stale lock, and only after reading the lock again and finding the same nonce it judged stale. A live lock has a
 * live pid, and no process but its holder removes it, so it can never be the file that is renamed. A process that
 * finds `.recovering` present exits 75; that file is never removed by anyone but its creator.
 *
 * @param {object} opts
 * @param {string} opts.lockPath
 * @param {string} opts.command   what holds the lock, for messages
 * @param {string} opts.distDir   build directory name
 * @param {number} [opts.pid]
 * @param {string} [opts.hostname]
 * @param {() => Date} [opts.now]
 * @param {(pid: number) => "alive" | "dead"} [opts.pidState]
 * @param {{ beforeRecheck?: () => void, afterRecheck?: () => void, beforeRestore?: () => void, beforeRecreate?: () => void }} [opts.hooks]
 *   test seams only (scripts/tests/build-lock.test.mjs): each runs at the named point of a recovery, to reproduce
 *   another process, or a person, acting at that moment.
 * @returns {{ ok: true, lock: object, recoveredFrom?: string }
 *   | { ok: false, reason: "busy" | "unparsable" | "foreign_host" | "recovery_lost" | "recovery_busy", message: string, evidence?: string }}
 */
export function acquireLock(opts) {
  const {
    lockPath,
    command,
    distDir,
    pid = process.pid,
    hostname = os.hostname(),
    now = () => new Date(),
    pidState: stateOf = pidState,
    hooks = {},
  } = opts;
  const record = { pid, hostname, command, dist_dir: distDir, started_utc: now().toISOString(), nonce: newNonce() };

  try {
    createLock(lockPath, record);
    return { ok: true, lock: record };
  } catch (err) {
    if (!err || err.code !== "EEXIST") throw err;
  }

  const existing = readLock(lockPath);
  if (existing.status === "absent") {
    // Released between our attempt and the read. No retry loop: report busy.
    return { ok: false, reason: "busy", message: `${lockPath} was held a moment ago and has just been released. Run the command again.` };
  }
  if (existing.status === "unparsable") {
    return { ok: false, reason: "unparsable", message: `${lockPath} cannot be read as a lock record. ${removeByHand(lockPath)}` };
  }
  const held = existing.lock;
  if (held.hostname !== hostname) {
    return {
      ok: false,
      reason: "foreign_host",
      message: `${lockPath} is held by ${describeHolder(held)}, another host. ${removeByHand(lockPath)}`,
    };
  }
  if (stateOf(held.pid) !== "dead") {
    return { ok: false, reason: "busy", message: `${lockPath} is held by ${describeHolder(held)}.` };
  }
  return recoverStale(lockPath, held, record, now, hooks);
}

/** Stale: parses, this host, pid gone. Keep it under a unique name and try `wx` once more, under `.recovering`. */
function recoverStale(lockPath, held, record, now, hooks) {
  const guardPath = `${lockPath}.recovering`;
  try {
    createLock(guardPath, record);
  } catch (err) {
    if (err && err.code === "EEXIST") {
      return {
        ok: false,
        reason: "recovery_busy",
        message: `Another process is recovering the stale lock ${lockPath}. If no build is running, remove ${guardPath} by hand. See frontend/README.md, "Removing a lock file by hand".`,
      };
    }
    throw err;
  }
  try {
    hooks.beforeRecheck?.();
    const again = readLock(lockPath);
    if (again.status !== "ok" || again.lock.nonce !== held.nonce) {
      return { ok: false, reason: "recovery_lost", message: `${lockPath} changed while its recovery was starting. Run the command again.` };
    }
    hooks.afterRecheck?.();
    const stalePath = `${lockPath}.stale-${utcStamp(now())}-${record.nonce.slice(0, 8)}`;
    try {
      fs.renameSync(lockPath, stalePath);
    } catch (err) {
      if (err && err.code === "ENOENT") {
        return { ok: false, reason: "recovery_lost", message: `${lockPath} disappeared during its recovery. Run the command again.` };
      }
      throw err;
    }
    const moved = readLock(stalePath);
    if (moved.status !== "ok" || moved.lock.nonce !== held.nonce) {
      // Only possible if the file was replaced by hand between the re-check and the rename.
      // Put it back without overwriting anything; if that fails, keep it where it is and say so.
      hooks.beforeRestore?.();
      try {
        fs.linkSync(stalePath, lockPath);
      } catch (err) {
        return {
          ok: false,
          reason: "recovery_lost",
          message: `${lockPath} was replaced during its recovery and could not be put back (${err && err.code}). The replaced file is kept as ${stalePath}. ${removeByHand(lockPath)}`,
          evidence: stalePath,
        };
      }
      fs.unlinkSync(stalePath);
      return { ok: false, reason: "recovery_lost", message: `${lockPath} was replaced during its recovery; it was put back unchanged.` };
    }
    hooks.beforeRecreate?.();
    try {
      createLock(lockPath, record);
    } catch (err) {
      if (err && err.code === "EEXIST") {
        return { ok: false, reason: "recovery_lost", message: `Another process took ${lockPath} after the stale lock was recovered.` };
      }
      throw err;
    }
    return { ok: true, lock: record, recoveredFrom: stalePath };
  } finally {
    releaseLock(guardPath, record.nonce);
  }
}
/**
 * Force-stop a child process that has not exited yet, and on Windows its whole tree (`taskkill /T /F`, waited for).
 * Elsewhere only the child gets SIGKILL. Used before releasing a lock on a second signal, so the lock is not
 * released while Next still runs. Does nothing for a child that has exited, so a reused pid is never killed.
 * @param {import("node:child_process").ChildProcess | null} child
 */
export function forceStopChild(child) {
  if (child === null || child.pid === undefined || child.exitCode !== null || child.signalCode !== null) return;
  if (process.platform === "win32") spawnSync("taskkill", ["/pid", String(child.pid), "/T", "/F"], { stdio: "ignore" });
  else child.kill("SIGKILL");
}

/**
 * Remove the lock only if it is still ours. Never throws.
 * @returns {boolean} whether the file was removed
 */
export function releaseLock(lockPath, nonce) {
  try {
    const current = readLock(lockPath);
    if (current.status !== "ok" || current.lock.nonce !== nonce) return false;
    fs.unlinkSync(lockPath);
    return true;
  } catch {
    return false;
  }
}
