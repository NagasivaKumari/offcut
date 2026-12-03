#!/usr/bin/env node
/**
 * Starts the Offcut engine (Python, port 8000) and web app (Next.js, port 3000)
 * together. Works on Windows, macOS and Linux, needs no npm packages.
 *
 *   node scripts/dev.mjs          development servers (hot reload)
 *   node scripts/dev.mjs --prod   production build of the web app (run a build first)
 *
 * Set PYTHON to choose the interpreter, e.g. PYTHON=python3.12.
 * Ctrl+C stops both servers.
 */
import { spawn, spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const frontend = join(root, "frontend");
const isWin = process.platform === "win32";
const prod = process.argv.includes("--prod");
const python = process.env.PYTHON ?? (isWin ? "python" : "python3");
const nextBin = join(frontend, "node_modules", "next", "dist", "bin", "next");
// Next runs only through the build lock (frontend/scripts/next-locked.mjs); next.config.ts refuses a direct call.
const nextLocked = join(frontend, "scripts", "next-locked.mjs");

function fail(msg) {
  console.error(`\n[offcut] ${msg}\n`);
  process.exit(1);
}

if (!existsSync(nextBin)) {
  fail("Frontend dependencies are missing. Run:  cd frontend && pnpm install   (or npm install)");
}
const check = spawnSync(python, ["-c", "import shapely, starlette, pydantic, uvicorn"], { cwd: root });
if (check.error) fail(`Python was not found as "${python}". Install Python 3.12 or set PYTHON=<path>.`);
if (check.status !== 0) fail("Python packages are missing. Run:  pip install -r backend/requirements.txt");
if (prod && !existsSync(join(frontend, ".next", "BUILD_ID"))) {
  fail("No production build found. Run:  cd frontend && pnpm build   (or node scripts/next-locked.mjs build)");
}

const children = [];

function run(name, cmd, args, cwd) {
  const child = spawn(cmd, args, { cwd, env: { ...process.env, NEXT_TELEMETRY_DISABLED: "1" } });
  const prefix = (chunk) =>
    chunk.toString().split(/\r?\n/).filter(Boolean).map((l) => `[${name}] ${l}`).join("\n") + "\n";
  child.stdout.on("data", (d) => process.stdout.write(prefix(d)));
  child.stderr.on("data", (d) => process.stderr.write(prefix(d)));
  child.on("exit", (code) => {
    console.log(`[offcut] ${name} exited (${code ?? "signal"}). Stopping the other server.`);
    shutdown(code ?? 0);
  });
  children.push(child);
}

let stopping = false;
function shutdown(code = 0) {
  if (stopping) return;
  stopping = true;
  for (const c of children) {
    if (c.exitCode !== null || c.pid === undefined) continue;
    // Next.js spawns its own worker, so kill the whole process tree
    if (isWin) spawnSync("taskkill", ["/pid", String(c.pid), "/T", "/F"], { stdio: "ignore" });
    else c.kill("SIGTERM");
  }
  setTimeout(() => process.exit(code), 500);
}
process.on("SIGINT", () => shutdown(0));
process.on("SIGTERM", () => shutdown(0));

run("engine", python, ["-m", "uvicorn", "backend.main:app", "--port", "8000"], root);
run("web", process.execPath, [nextLocked, prod ? "start" : "dev", "-p", "3000"], frontend);

console.log("[offcut] Engine: http://localhost:8000/api/health");
console.log("[offcut] App:    http://localhost:3000   (Ctrl+C to stop)");
