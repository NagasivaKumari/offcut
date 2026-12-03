/**
 * Who is listening on the engine port (W1d milestone 6 audit). The e2e run reuses a server on port 8000 only if it
 * is the Offcut engine, and refuses to run if another program owns the port. It never stops, restarts or changes
 * that program.
 *
 * Identity: `GET /api/health` must answer 200 with exactly `{"status":"ok","service":"offcut-api"}`
 * (backend/main.py, pinned by backend/tests/test_health_identity.py). Both 127.0.0.1 and ::1 are checked, because
 * the browser tests and Next reach the engine as `localhost`, which can resolve to either.
 *
 * Limitations:
 * - The identity names the program, not the checkout or its code version: an older Offcut engine passes.
 * - Anything else is treated as another program: a different body, an extra field, an error status, no HTTP answer
 *   within the timeout, or a connection that does not complete. This is fail-closed on purpose.
 * - The check is made at three moments (before the build, after it, and in Playwright's global setup); a program can
 *   still take the port between two of them.
 */
import http from "node:http";
import net from "node:net";

export const ENGINE_PORT = 8000;
export const ENGINE_IDENTITY = Object.freeze({ status: "ok", service: "offcut-api" });
const HOSTS = ["127.0.0.1", "::1"];
const BODY_LIMIT = 4096;

/** @returns {Promise<"refused" | "listening" | "unreachable">} */
function tcpState(host, port, timeoutMs) {
  return new Promise((resolve) => {
    const s = net.connect({ host, port });
    const done = (state) => {
      s.removeAllListeners();
      s.destroy();
      resolve(state);
    };
    s.setTimeout(timeoutMs, () => done("unreachable"));
    s.once("connect", () => done("listening"));
    s.once("error", (err) => done(err.code === "ECONNREFUSED" || err.code === "EADDRNOTAVAIL" || err.code === "EAFNOSUPPORT" ? "refused" : "unreachable"));
  });
}

/** @returns {Promise<{ status: number | null, body: string, error: string | null }>} */
function getHealth(host, port, timeoutMs) {
  return new Promise((resolve) => {
    const req = http.get({ host, port, path: "/api/health", agent: false, timeout: timeoutMs }, (res) => {
      let body = "";
      res.setEncoding("utf8");
      res.on("data", (d) => {
        if (body.length < BODY_LIMIT) body += d;
      });
      res.on("end", () => resolve({ status: res.statusCode ?? null, body: body.slice(0, BODY_LIMIT), error: null }));
      res.on("error", (e) => resolve({ status: res.statusCode ?? null, body, error: e.message }));
    });
    req.on("timeout", () => req.destroy(new Error(`no HTTP answer within ${timeoutMs} ms`)));
    req.on("error", (e) => resolve({ status: null, body: "", error: e.message }));
  });
}

function isIdentity(status, body) {
  if (status !== 200) return false;
  let value;
  try {
    value = JSON.parse(body);
  } catch {
    return false;
  }
  if (typeof value !== "object" || value === null || Array.isArray(value)) return false;
  const keys = Object.keys(value).sort();
  const want = Object.keys(ENGINE_IDENTITY).sort();
  return keys.length === want.length && keys.every((k, i) => k === want[i] && value[k] === ENGINE_IDENTITY[k]);
}

/**
 * @param {number} [port]
 * @param {{ timeoutMs?: number }} [opts]
 * @returns {Promise<{ state: "free" | "offcut" | "foreign", port: number, addresses: Array<{ host: string, tcp: string, status?: number | null, body?: string, error?: string | null, offcut?: boolean }>, message: string }>}
 */
export async function probeEngine(port = ENGINE_PORT, opts = {}) {
  const timeoutMs = opts.timeoutMs ?? 3000;
  const addresses = [];
  for (const host of HOSTS) {
    const tcp = await tcpState(host, port, timeoutMs);
    if (tcp !== "listening") {
      addresses.push({ host, tcp });
      continue;
    }
    const h = await getHealth(host, port, timeoutMs);
    addresses.push({ host, tcp, status: h.status, body: h.body.slice(0, 300), error: h.error, offcut: isIdentity(h.status, h.body) });
  }
  const listening = addresses.filter((a) => a.tcp === "listening");
  const foreign = [
    ...listening.filter((a) => !a.offcut),
    ...addresses.filter((a) => a.tcp === "unreachable"),
  ];
  if (foreign.length) {
    const what = foreign
      .map((a) => `${a.host}: ${a.tcp === "unreachable" ? "connection did not complete" : a.error ? a.error : `HTTP ${a.status} ${JSON.stringify(a.body ?? "").slice(0, 160)}`}`)
      .join("; ");
    return {
      state: "foreign",
      port,
      addresses,
      message:
        `Port ${port} is used by a program that is not the Offcut engine (${what}). ` +
        `The e2e run does not use it and has not stopped or changed it. Free port ${port}, then run again.`,
    };
  }
  if (listening.length) return { state: "offcut", port, addresses, message: `Port ${port}: the Offcut engine is running and will be reused.` };
  return { state: "free", port, addresses, message: `Port ${port} is free; Playwright starts the engine.` };
}
