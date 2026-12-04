/**
 * Measurement provenance on the client: a saved remnant is sent to the engine as "derived_from_cut_layout", a scrap the user
 * entered is sent without the field (the engine reads that as user-entered, so its requests are unchanged), and the report is
 * shown only if it never calls anything measured. The remnant is a real one, derived from a stored engine allocation response.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import fixture from "@/test/fixtures/allocation-plan.json";
import InventoryReportPanel from "@/components/designs/InventoryReportPanel";
import type { AllocationResponse } from "../allocationApi";
import { isInventoryReport, type InventoryReport } from "../aiApi";
import type { MaterialPayload } from "../api";
import { buildDraft, planIdFor } from "../production/draft";
import { buildPlanningInventory, type PlanningPiece } from "../production/inventory";
import type { ScrapRecord } from "../storage/scrapTypes";

const NOW = "2026-12-03T18:00:00.000Z";
const SCRAP: ScrapRecord = {
  id: "SCR-DEMO01", name: "Moving-box corrugated", category: "corrugated_cardboard", material_type: "Single wall", length_mm: 420, width_mm: 297,
  thickness_mm: 4, quantity: 1, condition: "good", notes: "", description: "", used_quantity: 0, image: null, created_at: NOW, updated_at: NOW, origin: "user",
};
const SENT: PlanningPiece = {
  piece_id: "SCR-DEMO01#1", kind: "scrap_piece", source_id: "SCR-DEMO01", root_scrap_id: "SCR-DEMO01", label: "Moving-box corrugated", measured: true,
  origin_in_root_mm: [0, 0], payload: fixture.request.materials[0] as MaterialPayload,
};
const draft = buildDraft({ plan: fixture.response as unknown as AllocationResponse, sent: [SENT], fingerprint: "fp", planId: planIdFor("fp", [SENT.piece_id], ["a"], {}), createdAt: NOW });
if (draft.draft.remnants.length === 0) throw new Error("the fixture plan must produce remnants");
const REMNANT = draft.draft.remnants[0];

const piece = (source: "user_entered" | "derived_from_cut_layout", id: string) => ({
  id, category: "corrugated_cardboard", thickness_mm: 4, quantity: 1, shape: "rectangle", bbox_mm: [100, 80], outline_vertices: 4, excluded_regions: 0,
  flute_dir: null, stock_class_id: "sc-b130f378fa26", usable: true, usable_area_mm2: 8000, placeable_area_mm2: 6300,
  measurement: source === "user_entered" ? { source, measured: null, note: "typed by the user" } : { source, measured: false, note: "derived from a saved cut layout, not physically measured" },
  unknowns: [],
});
const report = (pieces: unknown[]): InventoryReport => ({
  edge_margin_mm: 5, usable_pieces: pieces.length, standing_note: "n", can_discover: true, blocked_reason: null, stock_class_ids: ["sc-b130f378fa26"],
  process: { kind: "k", assumed: [], not_modelled: [] }, pieces,
}) as unknown as InventoryReport;

describe("measurement provenance", () => {
  it("sends a saved remnant as derived from a cut layout and a typed scrap without the field", () => {
    const { pieces } = buildPlanningInventory([SCRAP], [REMNANT], []);
    const rem = pieces.find((p) => p.kind === "remnant")!;
    const scr = pieces.find((p) => p.kind === "scrap_piece")!;
    expect(rem.measured).toBe(false);
    expect(rem.payload.measurement_source).toBe("derived_from_cut_layout");
    expect(scr.payload.measurement_source).toBeUndefined();
    expect("measurement_source" in scr.payload).toBe(false);          // a typed scrap's request is exactly what it was before
  });
  it("accepts a report only when no piece is called measured", () => {
    expect(isInventoryReport(report([piece("user_entered", "a"), piece("derived_from_cut_layout", "b")]))).toBe(true);
    const claimed = { ...piece("derived_from_cut_layout", "b"), measurement: { source: "derived_from_cut_layout", measured: true, note: "x" } };
    expect(isInventoryReport(report([claimed]))).toBe(false);
    const typedAsMeasured = { ...piece("user_entered", "a"), measurement: { source: "user_entered", measured: true, note: "x" } };
    expect(isInventoryReport(report([typedAsMeasured]))).toBe(false);
    const missing = { ...piece("user_entered", "a"), measurement: undefined };
    expect(isInventoryReport(report([missing]))).toBe(false);
  });
  it("shows each piece's source in the report table", () => {
    render(<InventoryReportPanel report={report([piece("user_entered", "SCR-A#1"), piece("derived_from_cut_layout", "RMN-1")])} />);
    const cells = screen.getAllByTestId("report-measurement");
    expect(cells.map((c) => [c.getAttribute("data-source"), c.textContent])).toEqual([
      ["user_entered", "Typed by you"],
      ["derived_from_cut_layout", "Derived from a cut layout, not measured"],
    ]);
  });
});
