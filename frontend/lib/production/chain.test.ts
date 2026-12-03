/**
 * The reuse chain on a REAL engine response (test/fixtures/allocation-plan.json). Nothing is mocked.
 * Geometry is checked by recomputing areas from the coordinates, and by reading the drawn path back.
 */
import { describe, expect, it } from "vitest";
import fixture from "@/test/fixtures/allocation-plan.json";
import type { AllocationResponse } from "../allocationApi";
import { chainSteps } from "./chain";
import { partArea } from "./geometry";
import { ringPath, utilization } from "./view";

const PLAN = fixture.response as unknown as AllocationResponse;

describe("chainSteps", () => {
  const steps = chainSteps(PLAN);

  it("has one step per cut piece, plus one per root that is not cut", () => {
    const cutPieces = PLAN.pieces.filter((p) => p.status === "consumed").length;
    const uncutRoots = PLAN.pieces.filter((p) => p.parent_id === null && p.status !== "consumed").length;
    expect(steps.length).toBe(cutPieces + uncutRoots);
    expect(steps.filter((s) => s.operation).length).toBe(PLAN.operations.length);
  });

  it("starts each chain at an original piece and numbers steps from 1", () => {
    for (const root of PLAN.pieces.filter((p) => p.parent_id === null)) {
      const own = steps.filter((s) => s.root_id === root.id);
      expect(own[0].piece.id).toBe(root.id);
      expect(own[0].origin).toBe("original");
      expect(own.map((s) => s.position)).toEqual(own.map((_, i) => i + 1));
    }
  });

  it("marks a piece sent as a saved remnant, and any derived piece as predicted", () => {
    const rootId = PLAN.pieces.find((p) => p.parent_id === null)!.id;
    expect(chainSteps(PLAN, new Set([rootId])).find((s) => s.piece.id === rootId)!.origin).toBe("saved_remnant");
    for (const s of steps.filter((x) => x.piece.parent_id !== null)) expect(s.origin).toBe("predicted_remnant");
  });

  it("draws the placed parts' real polygons, with the area the engine's placed coordinates give", () => {
    const total = steps.reduce((sum, s) => sum + (s.operation?.placed ?? []).reduce((t, pl) => t + partArea(pl.outline, pl.cutouts), 0), 0);
    expect(total).toBeGreaterThan(0);
    expect(total).toBeCloseTo(utilization(PLAN).total.parts_mm2, 3);
    const first = steps.find((s) => s.operation)!;
    const pl = first.operation!.placed[0];
    const [dx, dy] = first.piece.origin_in_root_mm;
    expect(first.parts[0].path).toContain(ringPath(pl.outline, dx, dy, first.height_mm));
    expect(first.parts.length).toBe(first.operation!.placed.length);
  });

  it("lists every direct child of a piece as an output, available ones with their usable area", () => {
    for (const s of steps) {
      const kids = PLAN.pieces.filter((p) => p.parent_id === s.piece.id);
      expect(s.outputs.map((o) => o.piece.id).sort()).toEqual(kids.map((k) => k.id).sort());
      for (const o of s.outputs) {
        expect(o.state).toBe(o.piece.status === "consumed" ? "next_cut" : o.piece.status === "ineligible" ? "ineligible" : "available");
        expect(o.path.startsWith("M")).toBe(true);
      }
    }
  });

  it("uses the root's frame for every step, so a chain is drawn at one scale", () => {
    for (const s of steps) {
      const root = PLAN.pieces.find((p) => p.id === s.root_id)!;
      expect(s.viewBox).toBe(`0 0 ${root.length_mm} ${root.width_mm}`);
    }
  });
});
