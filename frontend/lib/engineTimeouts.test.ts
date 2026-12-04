/**
 * Request timeouts and failure behaviour of the engine client (lib/api.ts), and their relation to the proxy
 * timeout in next.config.ts. fetch is replaced by a function that waits for the abort signal, which is how a
 * browser fetch behaves when the server does not answer; nothing else is mocked.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, getDesigns, getIdeas, type PlanSettings } from "./api";
import { ENGINE_TIMEOUT_MS, PROXY_TIMEOUT_MS } from "./engineTimeouts";

const SETTINGS: PlanSettings = { edge_margin_mm: 5, clearance_mm: 2, rotations: [0, 90, 180, 270] };

/** A fetch that never answers, and rejects with AbortError when its signal aborts. */
function hangingFetch(): ReturnType<typeof vi.fn> {
  return vi.fn((_url: string, init?: RequestInit) => new Promise<Response>((_resolve, reject) => {
    init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
  }));
}

async function settle<T>(p: Promise<T>): Promise<{ ok: true; value: T } | { ok: false; error: unknown }> {
  return p.then((value) => ({ ok: true as const, value }), (error: unknown) => ({ ok: false as const, error }));
}

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("timeouts", () => {
  it("the proxy timeout is the longest browser timeout and is finite", () => {
    // aiRun added 2026-12-04: one AI discovery run is at most two provider calls of 90 s each, then the verifier
    expect(ENGINE_TIMEOUT_MS).toEqual({ default: 30_000, ideas: 90_000, proposals: 120_000, aiRun: 240_000 });
    expect(PROXY_TIMEOUT_MS).toBe(240_000);
    expect(Number.isFinite(PROXY_TIMEOUT_MS)).toBe(true);
    for (const ms of Object.values(ENGINE_TIMEOUT_MS)) expect(ms).toBeLessThanOrEqual(PROXY_TIMEOUT_MS);
  });

  it("an ideas request waits 90 s, then fails with a timeout message, not an unreachable one", async () => {
    const fetchMock = hangingFetch();
    vi.stubGlobal("fetch", fetchMock);
    const result = settle(getIdeas([], SETTINGS));
    await vi.advanceTimersByTimeAsync(ENGINE_TIMEOUT_MS.ideas - 1);
    expect((fetchMock.mock.calls[0][1] as RequestInit).signal?.aborted).toBe(false);
    await vi.advanceTimersByTimeAsync(1);
    const r = await result;
    expect(r.ok).toBe(false);
    if (r.ok) return;
    expect(r.error).toBeInstanceOf(ApiError);
    expect((r.error as ApiError).message).toBe("The Offcut engine did not answer within 90 s. Try again.");
    expect((r.error as ApiError).status).toBe(0);
    expect((r.error as ApiError).code).toBeNull();
  });

  it("a request without its own timeout fails after 30 s", async () => {
    vi.stubGlobal("fetch", hangingFetch());
    const result = settle(getDesigns());
    await vi.advanceTimersByTimeAsync(ENGINE_TIMEOUT_MS.default);
    const r = await result;
    expect(r.ok).toBe(false);
    if (!r.ok) expect((r.error as ApiError).message).toBe("The Offcut engine did not answer within 30 s. Try again.");
  });
});

describe("failures", () => {
  it("a network failure says the engine is not reachable", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))));
    const r = await settle(getIdeas([], SETTINGS));
    expect(r.ok).toBe(false);
    if (!r.ok) {
      expect((r.error as ApiError).message).toBe(
        "The Offcut engine is not reachable. Check that the backend is running on port 8000.",
      );
      expect((r.error as ApiError).status).toBe(0);
    }
  });

  it("the proxy's plain-text 500 (what Next sends when proxying fails) is an engine problem with status 500", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response("Internal Server Error", { status: 500 }))));
    const r = await settle(getIdeas([], SETTINGS));
    expect(r.ok).toBe(false);
    if (!r.ok) {
      expect((r.error as ApiError).message).toBe("The Offcut engine had a problem. Try again.");
      expect((r.error as ApiError).status).toBe(500);
    }
  });
});
