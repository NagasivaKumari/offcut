import type { NextConfig } from "next";
import { PHASE_INFO } from "next/constants";
import { readFileSync } from "node:fs";
import path from "node:path";
import { PROXY_TIMEOUT_MS } from "./lib/engineTimeouts";

/**
 * Build lock guard (W1d design 7.2). Every phase except PHASE_INFO requires OFFCUT_BUILD_LOCK_NONCE to equal the
 * nonce in `<distDir>.lock`, which scripts/next-locked.mjs and scripts/e2e.mjs create. A direct `next build`,
 * `next dev` or `next start` therefore fails while loading this file.
 *
 * Limitations (residual bypasses): editing this file, copying a nonce into the environment by hand, or running
 * Next where it cannot find this file. The lock format is owned by scripts/build-lock.mjs.
 */
export const ALLOWED_DIST_DIRS = [".next", ".next-e2e"] as const;
export type DistDir = (typeof ALLOWED_DIST_DIRS)[number];
const LOCK_MESSAGE = "Run Next through pnpm build / dev / start / test:e2e";

function isDistDir(value: string): value is DistDir {
  return (ALLOWED_DIST_DIRS as readonly string[]).includes(value);
}

export function resolveDistDir(value: string | undefined): DistDir {
  const chosen = value ?? ".next";
  if (!isDistDir(chosen)) {
    throw new Error(`OFFCUT_NEXT_DIST_DIR must be one of ${ALLOWED_DIST_DIRS.join(", ")}; got ${JSON.stringify(chosen)}.`);
  }
  return chosen;
}

interface LockHolder {
  pid: number;
  command: string;
  started_utc: string;
  nonce: string;
}

function readHolder(lockPath: string): LockHolder | "absent" | "unreadable" {
  let raw: string;
  try {
    raw = readFileSync(lockPath, "utf8");
  } catch (err) {
    return (err as NodeJS.ErrnoException).code === "ENOENT" ? "absent" : "unreadable";
  }
  let value: unknown;
  try {
    value = JSON.parse(raw);
  } catch {
    return "unreadable";
  }
  if (typeof value !== "object" || value === null) return "unreadable";
  const { pid, command, started_utc, nonce } = value as Record<string, unknown>;
  if (typeof pid !== "number" || typeof command !== "string" || typeof started_utc !== "string") return "unreadable";
  if (typeof nonce !== "string" || nonce === "") return "unreadable";
  return { pid, command, started_utc, nonce };
}

export type LockEnv = Readonly<Record<string, string | undefined>>;

/** Returns the build directory for this phase, or throws if the lock does not belong to this process tree. */
export function checkBuildLock(phase: string, env: LockEnv, projectDir: string): DistDir {
  const distDir = resolveDistDir(env.OFFCUT_NEXT_DIST_DIR);
  if (phase === PHASE_INFO) return distDir;
  const lockPath = path.join(projectDir, `${distDir}.lock`);
  const holder = readHolder(lockPath);
  if (holder === "absent") {
    throw new Error(`${LOCK_MESSAGE}; the build directory ${distDir} is not locked.`);
  }
  if (holder === "unreadable") {
    throw new Error(`${LOCK_MESSAGE}; the build directory ${distDir} has an unreadable lock file ${lockPath}.`);
  }
  if (env.OFFCUT_BUILD_LOCK_NONCE !== holder.nonce) {
    throw new Error(
      `${LOCK_MESSAGE}; the build directory ${distDir} is locked by pid ${holder.pid} (${holder.command}) since ${holder.started_utc}.`,
    );
  }
  return distDir;
}

const baseConfig: NextConfig = {
  // The /api/* rewrite waits as long as the longest browser timeout (lib/engineTimeouts.ts), not Next's 30 s default.
  experimental: { proxyTimeout: PROXY_TIMEOUT_MS },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${process.env.OFFCUT_API_URL ?? "http://localhost:8000"}/api/:path*`,
      },
    ];
  },
  async redirects() {
    // Routes from the first single-page prototype
    return [
      { source: "/template", destination: "/designs/phone-stand", permanent: false },
      { source: "/assembly", destination: "/designs/phone-stand#assembly", permanent: false },
      { source: "/downloads", destination: "/fabrication", permanent: false },
      { source: "/materials", destination: "/scraps", permanent: false },
      { source: "/dashboard", destination: "/", permanent: false },
    ];
  },
};

// Next compiles this file to CommonJS with its filename in the project directory, so __dirname is that directory.
export default function nextConfig(phase: string): NextConfig {
  return { ...baseConfig, distDir: checkBuildLock(phase, process.env, __dirname) };
}
