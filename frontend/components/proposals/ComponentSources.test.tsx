/**
 * Product → component → source piece → placement → verification, on a REAL engine response
 * (test/fixtures/proposals-evaluate-multi-piece.json, written by submission/capture/make_multi_piece_fixture.py): the sample divider
 * with panel A bound to an original scrap piece and panel B to a saved L-shaped remnant with an excluded region. Nothing is mocked.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import fixture from "@/test/fixtures/proposals-evaluate-multi-piece.json";
import type { EvaluateResponse, MaterialPayload } from "@/lib/api";
import { componentMap, sourceKind } from "@/lib/discovery/componentMap";
import type { RemnantRecord } from "@/lib/storage/remnantTypes";
import ComponentSources from "./ComponentSources";

const response = fixture.response as unknown as EvaluateResponse;
const materials = fixture.request.materials as unknown as MaterialPayload[];
const result = response.results[0];
const placement = result.compatibility!.placement!;
// only the lineage is read from a saved remnant here
const REMNANTS = [{ id: "RMN-0000000000000a", lineage: { root_scrap_id: "SCR-CCCCCC" } }] as unknown as RemnantRecord[];

describe("componentMap", () => {
  it("names the piece each component was placed on by the engine, with its kind and original scrap", () => {
    const m = componentMap(placement, materials, REMNANTS);
    expect(m.rows.map((r) => [r.instance_id, r.source_id, r.source_kind, r.root_scrap_id])).toEqual([
      ["PANEL_A", "SCR-AAAAAA#1", "scrap_piece", "SCR-AAAAAA"],
      ["PANEL_B", "RMN-0000000000000a", "remnant", "SCR-CCCCCC"],
    ]);
    const a = m.rows[0];
    expect([a.x_mm, a.y_mm, a.rotation_deg]).toEqual([5, 5, 0]);                       // the margin corner of the 140 x 70 piece
    // panel B (120 x 50) can only lie in the 200 x 70 foot of the L, at least 5 mm from every edge
    const b = placement.placed.find((p) => p.instance_id === "PANEL_B")!;
    const ys = b.outline.map((p) => p[1]);
    expect(Math.min(...ys)).toBeGreaterThanOrEqual(5 - 1e-6);
    expect(Math.max(...ys)).toBeLessThanOrEqual(65 + 1e-6);
  });
  it("lists the unused piece, and each used piece's predicted leftover from the engine's regions", () => {
    const m = componentMap(placement, materials, REMNANTS);
    expect(m.unused).toEqual([{ id: "SCR-BBBBBB#1", kind: "scrap_piece", root_scrap_id: "SCR-BBBBBB" }]);
    const onA = m.used.find((u) => u.material_id === "SCR-AAAAAA#1")!;
    expect(onA.parts).toBe(1);
    expect(onA.part_area_mm2).toBeCloseTo(120 * 50 - 4.2 * 25, 2);                    // 5895 mm²
    // the usable area inside the 5 mm margin is 130 x 60 = 7800 mm²; the leftover is part of what the panel does not cover
    expect(onA.leftover_mm2).toBeGreaterThan(0);
    expect(onA.leftover_mm2).toBeLessThanOrEqual(7800 - 5895 + 1e-6);
  });
  it("carries the validator's own checks, including that each part is on a declared source piece", () => {
    const m = componentMap(placement, materials, REMNANTS);
    expect(m.passed).toBe(true);
    expect(m.checks.find((c) => c.id === "SOURCE_MATCH")).toMatchObject({ passed: true });
  });
  it("never guesses a remnant's original scrap", () => {
    expect(componentMap(placement, materials, []).rows[1].root_scrap_id).toBeNull();
    expect(sourceKind("demo-L")).toBe("material");
  });
});

describe("ComponentSources", () => {
  it("shows each component with its source piece, placement and the product's stage, and the unused piece", () => {
    render(<ComponentSources product={result.name} stageLabel={result.verification.label} verified placement={placement} materials={materials} remnants={REMNANTS} />);
    const rows = screen.getAllByTestId("component-row");
    expect(rows.map((r) => r.getAttribute("data-source"))).toEqual(["SCR-AAAAAA#1", "RMN-0000000000000a"]);
    expect(rows[0]).toHaveTextContent("Original scrap");
    expect(rows[0]).toHaveTextContent("x 5.0, y 5.0 mm, 0°");
    expect(rows[1]).toHaveTextContent("Saved remnant (derived from a cut layout, not measured) · from SCR-CCCCCC");
    expect(screen.getByTestId("component-product")).toHaveTextContent(`${result.name} ${result.verification.label}`);
    expect(screen.getByTestId("component-product")).toHaveTextContent("components have no stage of their own");
    expect(screen.getByTestId("component-checks")).toHaveTextContent("Each part is on one of its declared source pieces (passed)");
    expect(screen.getByTestId("component-unused")).toHaveTextContent("SCR-BBBBBB#1");
    expect(screen.getByTestId("component-used")).toHaveTextContent(/not measured/);
  });
});
