// @vitest-environment node
/**
 * E2 (W1d design section 8): next.config.ts refuses every writing phase without the lock's nonce, accepts the
 * correct nonce, and rejects any build directory other than `.next` and `.next-e2e`. Real lock files are written
 * to a temporary directory.
 */
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  PHASE_DEVELOPMENT_SERVER,
  PHASE_EXPORT,
  PHASE_INFO,
  PHASE_PRODUCTION_BUILD,
  PHASE_PRODUCTION_SERVER,
  PHASE_TEST,
} from "next/constants";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import nextConfig, { checkBuildLock, resolveDistDir } from "../next.config";
import { PROXY_TIMEOUT_MS } from "../lib/engineTimeouts";

const WRITING_PHASES = [PHASE_EXPORT, PHASE_PRODUCTION_BUILD, PHASE_PRODUCTION_SERVER, PHASE_DEVELOPMENT_SERVER, PHASE_TEST];
const NONCE = "0123456789abcdef0123456789abcdef";
const OTHER = "fedcba9876543210fedcba9876543210";
const MESSAGE = "Run Next through pnpm build / dev / start / test:e2e";

let dir = "";
beforeAll(() => {
  dir = mkdtempSync(path.join(os.tmpdir(), "offcut-config-"));
});
afterAll(() => {
  rmSync(dir, { recursive: true, force: true });
});

function writeLock(name: string, nonce: string): void {
  const record = { pid: 4242, hostname: "h", command: "next-locked build", dist_dir: name, started_utc: "2026-12-02T00:00:00.000Z", nonce };
  writeFileSync(path.join(dir, `${name}.lock`), JSON.stringify(record), "utf8");
}

function removeLock(name: string): void {
  rmSync(path.join(dir, `${name}.lock`), { force: true });
}

describe("checkBuildLock", () => {
  it.each(WRITING_PHASES)("%s: no lock file is refused as not locked", (phase) => {
    removeLock(".next");
    expect(() => checkBuildLock(phase, { OFFCUT_BUILD_LOCK_NONCE: NONCE }, dir)).toThrow(
      `${MESSAGE}; the build directory .next is not locked.`,
    );
  });

  it.each(WRITING_PHASES)("%s: a lock without a nonce in the environment is refused and names the holder", (phase) => {
    writeLock(".next", NONCE);
    expect(() => checkBuildLock(phase, {}, dir)).toThrow(
      `${MESSAGE}; the build directory .next is locked by pid 4242 (next-locked build) since 2026-12-02T00:00:00.000Z.`,
    );
  });

  it.each(WRITING_PHASES)("%s: a wrong nonce is refused", (phase) => {
    writeLock(".next", NONCE);
    expect(() => checkBuildLock(phase, { OFFCUT_BUILD_LOCK_NONCE: OTHER }, dir)).toThrow(/is locked by pid 4242/);
    expect(() => checkBuildLock(phase, { OFFCUT_BUILD_LOCK_NONCE: "" }, dir)).toThrow(/is locked by pid 4242/);
  });

  it.each(WRITING_PHASES)("%s: the correct nonce is accepted", (phase) => {
    writeLock(".next", NONCE);
    expect(checkBuildLock(phase, { OFFCUT_BUILD_LOCK_NONCE: NONCE }, dir)).toBe(".next");
  });

  it.each(WRITING_PHASES)("%s: an unreadable lock file is refused", (phase) => {
    writeFileSync(path.join(dir, ".next.lock"), "{not json", "utf8");
    expect(() => checkBuildLock(phase, { OFFCUT_BUILD_LOCK_NONCE: NONCE }, dir)).toThrow(/has an unreadable lock file/);
    writeFileSync(path.join(dir, ".next.lock"), JSON.stringify({ pid: 1, command: "x", started_utc: "t" }), "utf8");
    expect(() => checkBuildLock(phase, {}, dir)).toThrow(/has an unreadable lock file/);
  });

  it("each build directory is checked against its own lock", () => {
    writeLock(".next", NONCE);
    writeLock(".next-e2e", OTHER);
    const env = { OFFCUT_NEXT_DIST_DIR: ".next-e2e", OFFCUT_BUILD_LOCK_NONCE: NONCE };
    expect(() => checkBuildLock(PHASE_PRODUCTION_BUILD, env, dir)).toThrow(/build directory \.next-e2e is locked/);
    expect(checkBuildLock(PHASE_PRODUCTION_BUILD, { ...env, OFFCUT_BUILD_LOCK_NONCE: OTHER }, dir)).toBe(".next-e2e");
    removeLock(".next-e2e");
    expect(() => checkBuildLock(PHASE_PRODUCTION_SERVER, env, dir)).toThrow("the build directory .next-e2e is not locked.");
  });

  it("PHASE_INFO needs no lock", () => {
    removeLock(".next");
    expect(checkBuildLock(PHASE_INFO, {}, dir)).toBe(".next");
  });

  it.each(["", ".next2", "../.next", "out", ".next/", "./.next", "/tmp/.next", "C:\\x\\.next"])(
    "rejects the build directory %j in every phase, PHASE_INFO included",
    (value) => {
      writeLock(".next", NONCE);
      for (const phase of [...WRITING_PHASES, PHASE_INFO]) {
        expect(() => checkBuildLock(phase, { OFFCUT_NEXT_DIST_DIR: value, OFFCUT_BUILD_LOCK_NONCE: NONCE }, dir)).toThrow(
          /OFFCUT_NEXT_DIST_DIR must be one of \.next, \.next-e2e/,
        );
      }
    },
  );

  it("resolveDistDir defaults to .next", () => {
    expect(resolveDistDir(undefined)).toBe(".next");
    expect(resolveDistDir(".next-e2e")).toBe(".next-e2e");
  });
});

describe("proxy timeout", () => {
  it("sets experimental.proxyTimeout to the longest browser timeout (checked in PHASE_INFO; all phases share the base config)", () => {
    writeLock(".next", NONCE);
    vi.stubEnv("OFFCUT_NEXT_DIST_DIR", ".next");
    vi.stubEnv("OFFCUT_BUILD_LOCK_NONCE", "");
    try {
      expect(nextConfig(PHASE_INFO).experimental?.proxyTimeout).toBe(PROXY_TIMEOUT_MS);
      // 240 s since 2026-12-04: the AI discovery run (two provider calls of up to 90 s, then the verifier) is the longest
      expect(PROXY_TIMEOUT_MS).toBe(240_000);
    } finally {
      vi.unstubAllEnvs();
    }
  });
});

describe("the exported config function", () => {
  it("refuses a writing phase when this process holds no nonce, and sets distDir in PHASE_INFO", () => {
    vi.stubEnv("OFFCUT_BUILD_LOCK_NONCE", "");
    vi.stubEnv("OFFCUT_NEXT_DIST_DIR", ".next-e2e");
    try {
      expect(() => nextConfig(PHASE_PRODUCTION_BUILD)).toThrow(MESSAGE);
      expect(nextConfig(PHASE_INFO).distDir).toBe(".next-e2e");
    } finally {
      vi.unstubAllEnvs();
    }
  });
});
