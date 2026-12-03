/**
 * Resource samples for e2e diagnostics (milestone 6, renderer-crash investigation). Every `intervalMs` it appends one
 * JSON line to `<diagDir>/resources.jsonl`: time, free and total memory, and the browser processes of this machine
 * (`chrome-headless-shell.exe` and `chrome.exe` on Windows; `chrome-headless-shell` and `chrome` elsewhere) with
 * their memory and accumulated CPU time.
 *
 * Limitations:
 * - A sample is a snapshot; a spike shorter than the interval can be missed.
 * - On Windows, memory is the working set and CPU time comes from `tasklist /v`, which is cheap enough to run every
 *   2 s. Elsewhere `ps -o pid,rss,time,comm` is used.
 * - It observes; it never stops or changes a process.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const NAMES = process.platform === "win32" ? ["chrome-headless-shell.exe", "chrome.exe"] : ["chrome-headless-shell", "chrome"];

function run(cmd, args) {
  return new Promise((resolve) => {
    const child = spawn(cmd, args, { stdio: ["ignore", "pipe", "ignore"], windowsHide: true });
    let out = "";
    child.stdout.on("data", (d) => (out += d));
    child.on("error", () => resolve(""));
    child.on("exit", () => resolve(out));
  });
}

function parseCsvLine(line) {
  const cells = [];
  const re = /"((?:[^"]|"")*)"/g;
  let m;
  while ((m = re.exec(line)) !== null) cells.push(m[1].replace(/""/g, '"'));
  return cells;
}

async function browserProcesses() {
  if (process.platform === "win32") {
    const rows = [];
    for (const name of NAMES) {
      const out = await run("tasklist", ["/v", "/fo", "csv", "/nh", "/fi", `IMAGENAME eq ${name}`]);
      for (const line of out.split(/\r?\n/)) {
        const c = parseCsvLine(line);
        // Image Name, PID, Session Name, Session#, Mem Usage, Status, User Name, CPU Time, Window Title
        if (c.length >= 8 && c[0].toLowerCase() === name) {
          rows.push({ name, pid: Number(c[1]), mem_kb: Number(c[4].replace(/[^\d]/g, "")), cpu_time: c[7] });
        }
      }
    }
    return rows;
  }
  const out = await run("ps", ["-A", "-o", "pid=,rss=,time=,comm="]);
  return out
    .split(/\n/)
    .map((l) => l.trim().split(/\s+/))
    .filter((c) => c.length >= 4 && NAMES.includes(path.basename(c[3])))
    .map((c) => ({ name: path.basename(c[3]), pid: Number(c[0]), mem_kb: Number(c[1]), cpu_time: c[2] }));
}

/** Starts sampling; returns a function that stops it and resolves when the last line is written. */
export function startResourceSampler(diagDir, intervalMs = 2000) {
  const file = fs.createWriteStream(path.join(diagDir, "resources.jsonl"), { encoding: "utf8" });
  let stopped = false;
  let pending = Promise.resolve();
  const sample = async () => {
    const procs = await browserProcesses();
    const line = {
      t: new Date().toISOString(),
      free_mb: Math.round(os.freemem() / 1048576),
      total_mb: Math.round(os.totalmem() / 1048576),
      browser_mem_mb: Math.round(procs.reduce((s, p) => s + (p.mem_kb || 0), 0) / 1024),
      processes: procs,
    };
    if (!stopped) file.write(JSON.stringify(line) + "\n");
  };
  const timer = setInterval(() => {
    pending = pending.then(sample, sample);
  }, intervalMs);
  pending = pending.then(sample, sample);
  return async () => {
    clearInterval(timer);
    await pending.catch(() => {});
    stopped = true;
    await new Promise((resolve) => file.end(resolve));
  };
}
