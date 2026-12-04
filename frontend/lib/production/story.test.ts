/**
 * The result facts and the material history on a REAL engine response (test/fixtures/allocation-plan.json) and the real draft the
 * planner builds from it. The only edit is renaming the root piece's id, so a saved remnant can be the stock; geometry is untouched.
 */
import { describe, expect, it } from "vitest";
import fixture from "@/test/fixtures/allocation-plan.json";
import type { AllocationResponse } from "../allocationApi";
import type { MaterialPayload } from "../api";
import type { RemnantRecord } from "../storage/remnantTypes";
import { buildDraft, planIdFor } from "./draft";
import type { PlanningPiece } from "./inventory";
import { buildTrails, resultFacts } from "./story";
import { utilization } from "./view";

const PLAN = fixture.response as unknown as AllocationResponse;
const NOW = "2026-12-03T18:00:00.000Z";
const SENT: PlanningPiece = {
  piece_id: "SCR-DEMO01#1", kind: "scrap_piece", source_id: "SCR-DEMO01", root_scrap_id: "SCR-DEMO01", label: "Moving-box corrugated", measured: true,
  origin_in_root_mm: [0, 0], payload: fixture.request.materials[0] as MaterialPayload,
};
const draft = buildDraft({ plan: PLAN, sent: [SENT], fingerprint: "fp", planId: planIdFor("fp", [SENT.piece_id], ["a"], {}), createdAt: NOW });
const LEFT = draft.draft.remnants;

describe("resultFacts", () => {
  const facts = resultFacts(PLAN, [SENT]);
  it("names the stock that was cut, with its usable area recomputed from the polygons", () => {
    expect(facts.used).toHaveLength(1);
    expect(facts.used[0].piece_id).toBe("SCR-DEMO01#1");
    expect(facts.used[0].label).toBe("Moving-box corrugated");
    expect(facts.used[0].usable_mm2).toBeCloseTo(utilization(PLAN).roots[0].usable_mm2, 6);
  });
  it("counts allocated products and the remnants the plan keeps", () => {
    expect(facts.allocated).toBe(PLAN.products.filter((p) => p.allocated).length);
    expect(facts.kept_count).toBe(PLAN.pieces.filter((p) => p.parent_id !== null && p.status === "available").length);
    expect(facts.kept_count).toBeGreaterThan(0);
    expect(facts.kept_mm2).toBeCloseTo(utilization(PLAN).total.remnant_mm2, 6);
  });
});

describe("buildTrails", () => {
  it("for original scrap: scrap, this plan, the remnants it leaves (the ids the draft would save)", () => {
    const [t] = buildTrails(PLAN, [SENT], [], LEFT);
    expect(t.stages.map((s) => s.kind)).toEqual(["scrap", "this_plan", "leftover"]);
    expect(t.broken).toBe(false);
    expect(t.stages[0].id).toBe("SCR-DEMO01");
    for (const r of LEFT) expect(t.stages[2].detail).toContain(r.id);
  });

  it("says plainly when nothing is kept", () => {
    const [t] = buildTrails(PLAN, [SENT], [], []);
    expect(t.stages[t.stages.length - 1].title).toBe("No remnant kept");
  });

  // a saved remnant RMN-B, itself cut from saved remnant RMN-A, itself cut from the scrap
  const renamed = JSON.parse(JSON.stringify(PLAN).replaceAll("SCR-DEMO01#1", "RMN-B")) as AllocationResponse;
  const recA: RemnantRecord = { ...LEFT[0], id: "RMN-A", plan: { ...LEFT[0].plan, plan_id: "PLN-aaaaaaaaaaaaaa", products: [{ label: "Pen divider", design_id: "d1" }] },
    lineage: { ...LEFT[0].lineage, source_piece_id: "SCR-DEMO01#1", root_scrap_id: "SCR-DEMO01", chain: ["SCR-DEMO01#1"] } };
  const recB: RemnantRecord = { ...LEFT[0], id: "RMN-B", plan: { ...LEFT[0].plan, plan_id: "PLN-bbbbbbbbbbbbbb", products: [{ label: "Phone stand", design_id: "d2" }] },
    lineage: { ...LEFT[0].lineage, source_piece_id: "RMN-A", root_scrap_id: "SCR-DEMO01", chain: ["RMN-A"] } };
  const sentB: PlanningPiece = { ...SENT, piece_id: "RMN-B", kind: "remnant", source_id: "RMN-B", measured: false, label: "Remnant of SCR-DEMO01" };

  it("follows a remnant of a remnant back to the scrap, oldest plan first", () => {
    const [t] = buildTrails(renamed, [sentB], [recA, recB], []);
    expect(t.stages.map((s) => s.kind)).toEqual(["scrap", "earlier_plan", "remnant", "earlier_plan", "remnant", "this_plan", "leftover"]);
    expect(t.stages.map((s) => s.id)).toEqual(["SCR-DEMO01", "PLN-aaaaaaaaaaaaaa", "RMN-A", "PLN-bbbbbbbbbbbbbb", "RMN-B", undefined, undefined]);
    expect(t.stages[1].detail).toContain("Pen divider");
    expect(t.stages[3].detail).toContain("Phone stand");
    expect(t.broken).toBe(false);
  });

  it("names each earlier plan and saved remnant once: the id is in `id`, never repeated in the title or detail", () => {
    const [t] = buildTrails(renamed, [sentB], [recA, recB], []);
    for (const s of t.stages.filter((x) => x.id)) {
      expect(`${s.title} ${s.detail}`).not.toContain(s.id);
    }
    expect(t.stages[1].title).toBe("Earlier plan");
    expect(t.stages[2].detail).toContain(`${(recA.usable_area_mm2 / 100).toFixed(1)} cm² usable`);
  });

  it("marks the history as broken when an earlier record is missing, instead of inventing it", () => {
    const [t] = buildTrails(renamed, [sentB], [recB], []);
    expect(t.broken).toBe(true);
    expect(t.stages.map((s) => s.id)).not.toContain("RMN-A");
  });
});
