/**
 * What a candidate card shows is derived from the engine's own result. These tests use a stored real engine response (a verified
 * layout and three rejections) and recompute every number independently.
 */
import { describe, expect, it } from "vitest";
import stored from "@/test/fixtures/proposals-evaluate-v2.json";
import type { EvaluateResponse, ProposalResult } from "../api";
import { candidateFacts, notChecked, whyRejected } from "./candidateFacts";

const results = (stored as unknown as { response: EvaluateResponse }).response.results;
const verified = results[0];
const rejected = results[1];
const shoelace = (r: [number, number][]) => Math.abs(r.reduce((s, [x0, y0], i) => s + (x0 * r[(i + 1) % r.length][1] - r[(i + 1) % r.length][0] * y0), 0)) / 2;

describe("candidateFacts", () => {
  it("reads parts, supplying piece, utilisation and leftover from the engine's layout", () => {
    const f = candidateFacts(verified)!;
    const placement = verified.compatibility!.placement!;
    expect(f.supply).toHaveLength(placement.placed.length);
    expect(f.supply.every((s) => s.material_id === "demo-lids")).toBe(true);
    expect(f.parts.reduce((n, p) => n + p.quantity, 0)).toBe(verified.design!.geometry.length);
    const used = placement.sheets.filter((s) => s.parts_placed > 0);
    expect(f.sheets).toHaveLength(used.length);
    expect(f.sheets[0].utilization).toBe(used[0].utilization);
    const expectedLeftover = used.flatMap((s) => s.unused_regions).reduce((a, g) => a + shoelace(g.exterior) - g.holes.reduce((h, r) => h + shoelace(r), 0), 0);
    expect(f.leftover_mm2).toBeCloseTo(expectedLeftover, 6);
    expect(f.total_part_area_mm2).toBeCloseTo(used.reduce((a, s) => a + s.part_area_mm2, 0), 6);
  });
  it("groups identical parts by id and counts them", () => {
    const f = candidateFacts(verified)!;
    for (const p of f.parts) expect(p.quantity).toBe(verified.design!.geometry.filter((g) => g.part_id === p.part_id).length);
  });
  it("has no facts for a rejected candidate: it has no layout to describe", () => {
    expect(candidateFacts(rejected)).toBeNull();
    expect(candidateFacts({ ...verified, compatibility: null } as ProposalResult)).toBeNull();
    expect(candidateFacts({ ...verified, design: null } as ProposalResult)).toBeNull();
  });
  it("lists the engine's errors for a rejection, and never more than asked for", () => {
    const why = whyRejected(rejected);
    expect(why.length).toBeGreaterThan(0);
    expect(why.every((f) => f.severity === "error")).toBe(true);
    expect(whyRejected(rejected, 1)).toHaveLength(1);
    expect(whyRejected(verified)).toEqual([]);
  });
  it("reports what was not checked, from the engine's own records", () => {
    const n = notChecked(verified);
    expect(n.length).toBe(verified.verification.checks_not_run.length + (verified.not_checked ?? []).length);
    expect(n.every((t) => t.includes(":"))).toBe(true);
  });
});
