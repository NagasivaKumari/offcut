/**
 * Validation of AI discovery responses, and the AI provenance a stored check may carry. Fixtures are shaped like the
 * engine's real responses (backend/tests/test_ai_api.py checks the engine side). Nothing here calls a provider.
 */
import { describe, expect, it } from "vitest";
import stored from "@/test/fixtures/proposals-evaluate-v2.json";
import { isAiPreview, isAiRecheck, isAiRunResponse } from "./aiApi";
import { isEvaluateResponse, type EvaluateResponse } from "./api";
import { parseBatch } from "./storage/proposalRepository";

const RUN_ID = "2026-12-04T11-00-00Z-0123456789ab";
const SHA = "a".repeat(64);
const imported = (stored as unknown as { response: EvaluateResponse }).response;
const aiProv = (mode: "live" | "recorded", runId = RUN_ID) => ({
  kind: "ai", claimed_origin: "", statement: "Proposed by m (google-gemini) in one real call on 2026-12-04 UTC.", mode, run_id: runId,
  provider: "google-gemini", model: "gemini-3.8-flash", prompt_version: "discover-v2", requested_utc: "2026-12-04T11:00:00Z",
  request_sha256: SHA, response_sha256: "b".repeat(64), usage: { tokens_in: 900, tokens_visible: 1500, tokens_thinking: 300 },
});
const withProv = (p: unknown) => ({ ...imported, provenance: p }) as unknown as EvaluateResponse;
const concept = { title: "Pen divider", intended_use: "split a pot", why_useful: "fits", utilization_note: "", remnants_note: "",
  assumptions: [], risks: ["slot fit untested"] };
const record = (over: Record<string, unknown> = {}) => ({
  outcome: "VERIFIED", started_utc: "2026-12-04T11:00:00Z", generated_by: { provider: "google-gemini", model: "gemini-3.8-flash" },
  rejection: null, concept,
  attempts: [{ provider: "google-gemini", model: "gemini-3.8-flash", status: "replied", latency_ms: 4200, finish_reason: "STOP",
    usage: { tokens_in: 900, tokens_visible: 1500, tokens_thinking: 300 } }], ...over,
});

describe("AI provenance in an evaluate response", () => {
  it("accepts the server's AI provenance and still accepts imported provenance", () => {
    expect(isEvaluateResponse(imported)).toBe(true);
    expect(isEvaluateResponse(withProv(aiProv("live")))).toBe(true);
    expect(isEvaluateResponse(withProv(aiProv("recorded")))).toBe(true);
  });

  it.each([
    ["an unknown kind", { ...aiProv("live"), kind: "gemini" }],
    ["a short request hash", { ...aiProv("live"), request_sha256: "abc" }],
    ["no usage", { ...aiProv("live"), usage: undefined }],
    ["an unsafe run id", { ...aiProv("live"), run_id: "../x" }],
    ["an invented mode", { ...aiProv("live"), mode: "generated" }],
  ])("refuses %s", (_n, p) => {
    expect(isEvaluateResponse(withProv(p))).toBe(false);
  });

  it("a stored check with AI provenance reads back, and a forged one does not", () => {
    const req = (stored as unknown as { request: { materials: unknown[]; compile_options: unknown } }).request;
    const row = (p: unknown) => ({ version: 4, saved_at: "2026-12-04T11:00:00.000Z", inventory: "scraps", materials: req.materials,
      settings: { clearance_mm: 3, edge_margin_mm: 5, rotations: [0, 90, 180, 270] }, compile_options: req.compile_options,
      response: withProv(p) });
    const ok = parseBatch(row(aiProv("live")));
    expect(ok?.response.provenance.kind).toBe("ai");
    expect(parseBatch(row({ ...aiProv("live"), kind: "ai-generated" }))).toBeNull();
  });
});

const inventory_report = {
  edge_margin_mm: 5, usable_pieces: 1, standing_note: "typed by the user", can_discover: true, blocked_reason: null, stock_class_ids: ["sc-b130f378fa26"],
  process: { kind: "flat parts cut from one sheet, modelled as a 2D knife cut", assumed: ["slot width = thickness + 0.2 mm"], not_modelled: ["strength, stiffness, load or stability"] },
  pieces: [{ id: "demo-L", category: "corrugated_cardboard", thickness_mm: 4, quantity: 1, shape: "outline", bbox_mm: [420, 297], outline_vertices: 6,
    excluded_regions: 2, flute_dir: "length", stock_class_id: "sc-b130f378fa26", usable: true, usable_area_mm2: 90300, placeable_area_mm2: 80000, measurement: { source: "user_entered", measured: null, note: "typed by the user" }, unknowns: [] }],
};
const conceptV3 = { ...concept, problem_solved: "pens roll around", why_this_scrap: "the long arm fits strips", inventory_pieces_used: ["demo-L"] };
const candidatesFor = (ev: EvaluateResponse) => ev.results.map((r, i) => ({ index: i, concept: conceptV3, duplicate_of: null, design_id: r.design_id, status: r.status }));
describe("AI discovery responses", () => {
  const preview = {
    prompt_version: "discover-v2", request_sha256: SHA, inventory_ids: ["demo-L"], stock_class_ids: ["sc-b130f378fa26"],
    estimated_tokens_in: 2361, user_prompt: "Inventory ...", route: [], max_attempts: null, approval_sha256: null,
    live: { allowed: false, blocked: ["Live AI discovery is off on this engine (OFFCUT_AI_APP_LIVE is not 1)."] },
    concepts_asked: 1, inventory_report,
  };

  it("a preview must give a reason whenever it is blocked, and none when it is allowed", () => {
    expect(isAiPreview(preview)).toBe(true);
    expect(isAiPreview({ ...preview, inventory_report: undefined })).toBe(false);          // the report is always sent
    expect(isAiPreview({ ...preview, inventory_report: { ...inventory_report, process: undefined } })).toBe(false);   // so is what the checker can and cannot judge
    expect(isAiPreview({ ...preview, inventory_report: { ...inventory_report, can_discover: false, blocked_reason: null } })).toBe(false);
    expect(isAiPreview({ ...preview, live: { allowed: false, blocked: [] } })).toBe(false);
    expect(isAiPreview({ ...preview, live: { allowed: true, blocked: ["x"] } })).toBe(false);
    expect(isAiPreview({ ...preview, approval_sha256: "0123" })).toBe(false);
  });

  it("a run with a proposal must carry the AI provenance of that same run", () => {
    expect(isAiRunResponse({ run_id: RUN_ID, record: record(), evaluation: withProv(aiProv("live")) })).toBe(true);
    expect(isAiRunResponse({ run_id: RUN_ID, record: record(), evaluation: withProv(aiProv("live", "2026-12-04T11-00-00Z-ffffffffffff")) })).toBe(false);
    expect(isAiRunResponse({ run_id: RUN_ID, record: record(), evaluation: imported })).toBe(false);
  });

  it("a failed run has no proposal and no evaluation, and an evaluation without a concept is refused", () => {
    const failed = record({ outcome: "FREE_TIER_UNAVAILABLE", generated_by: null, concept: null,
      rejection: { code: "FREE_TIER_UNAVAILABLE", message: "nothing paid was tried" },
      attempts: [{ provider: "google-gemini", model: "m", status: "failed", error_kind: "QUOTA", latency_ms: 300 }] });
    expect(isAiRunResponse({ run_id: RUN_ID, record: failed, evaluation: null })).toBe(true);
    expect(isAiRunResponse({ run_id: RUN_ID, record: failed, evaluation: withProv(aiProv("live")) })).toBe(false);
  });

  it("a multi-concept run needs one candidate per engine result, in order, with the same design id and status", () => {
    const ev = withProv(aiProv("live"));
    const many = record({ concept: null });
    const good = candidatesFor(ev);
    expect(ev.results.length).toBeGreaterThan(1);
    expect(isAiRunResponse({ run_id: RUN_ID, record: many, evaluation: ev, candidates: good })).toBe(true);
    expect(isAiRunResponse({ run_id: RUN_ID, record: many, evaluation: ev, candidates: good.slice(1) })).toBe(false);
    expect(isAiRunResponse({ run_id: RUN_ID, record: many, evaluation: ev, candidates: [...good].reverse() })).toBe(false);
    expect(isAiRunResponse({ run_id: RUN_ID, record: many, evaluation: ev, candidates: good.map((c, i) => (i === 0 ? { ...c, status: c.status === "verified" ? "rejected" : "verified" } : c)) })).toBe(false);
    expect(isAiRunResponse({ run_id: RUN_ID, record: many, evaluation: ev, candidates: good.map((c) => ({ ...c, concept: concept })) })).toBe(false);   // v3 texts are required
    expect(isAiRunResponse({ run_id: RUN_ID, record: many, evaluation: ev, candidates: good.map((c, i) => ({ ...c, duplicate_of: { of: i + 1, reason: "x" } })) })).toBe(false);
  });
  it("a run with no candidate has no evaluation, and no candidate may exist without one", () => {
    const none = record({ outcome: "NO_CANDIDATES", generated_by: { provider: "google-gemini", model: "m" }, concept: null,
      rejection: { code: "NO_CANDIDATES", message: "too small" } });
    expect(isAiRunResponse({ run_id: RUN_ID, record: none, evaluation: null, candidates: [] })).toBe(true);
    expect(isAiRunResponse({ run_id: RUN_ID, record: none, evaluation: null, candidates: candidatesFor(withProv(aiProv("live"))) })).toBe(false);
  });
  it("a re-check of a multi-concept recording has candidates and no single concept", () => {
    const ev = withProv(aiProv("recorded"));
    expect(isAiRecheck({ run_id: RUN_ID, concept: null, evaluation: ev, candidates: candidatesFor(ev) })).toBe(true);
    expect(isAiRecheck({ run_id: RUN_ID, concept: null, evaluation: ev })).toBe(false);
    expect(isAiRecheck({ run_id: RUN_ID, concept, evaluation: ev, candidates: candidatesFor(ev) })).toBe(false);
  });
  it("a re-check of a recording must be labelled as recorded", () => {
    expect(isAiRecheck({ run_id: RUN_ID, concept, evaluation: withProv(aiProv("recorded")) })).toBe(true);
    expect(isAiRecheck({ run_id: RUN_ID, concept, evaluation: withProv(aiProv("live")) })).toBe(false);
  });
});
