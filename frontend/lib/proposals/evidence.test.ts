/**
 * Geometry evidence on REAL engine output for an irregular scrap (test/fixtures/proposals-evidence.json). Geometry is judged by a
 * point-in-polygon written here, independent of the code under test: every placed part must lie inside the real outline and
 * outside every hole and damaged region, in the frame the engine used.
 */
import { describe, expect, it } from "vitest";
import evidence from "@/test/fixtures/proposals-evidence.json";
import type { EvaluateResponse, MaterialPayload, Point, ProposalResult } from "../api";
import { arrangeSideBySide, consideredMaterials, evidenceSheets, proposedParts, ringBox } from "./evidence";

const L = evidence.cases.l_scrap;
const response = L.response as unknown as EvaluateResponse;
const materials = L.request.materials as unknown as MaterialPayload[];
const U = evidence.cases.u_scrap;

const inRing = (p: Point, ring: readonly Point[]): boolean => {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    const onEdge = Math.abs((xj - xi) * (p[1] - yi) - (yj - yi) * (p[0] - xi)) < 1e-6 && p[0] >= Math.min(xi, xj) - 1e-9 && p[0] <= Math.max(xi, xj) + 1e-9 && p[1] >= Math.min(yi, yj) - 1e-9 && p[1] <= Math.max(yi, yj) + 1e-9;
    if (onEdge) return true;
    if ((yi > p[1]) !== (yj > p[1]) && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
};
const strictlyIn = (p: Point, ring: readonly Point[]) => inRing(p, ring) && !ring.some((q, i) => {
  const r = ring[(i + 1) % ring.length];
  return Math.abs((r[0] - q[0]) * (p[1] - q[1]) - (r[1] - q[1]) * (p[0] - q[0])) < 1e-6 && p[0] >= Math.min(q[0], r[0]) - 1e-9 && p[0] <= Math.max(q[0], r[0]) + 1e-9 && p[1] >= Math.min(q[1], r[1]) - 1e-9 && p[1] <= Math.max(q[1], r[1]) + 1e-9;
});

describe("evidenceSheets", () => {
  const stand = response.results[8] as ProposalResult;
  const sheets = evidenceSheets(stand.compatibility!.placement!, materials);

  it("joins each used sheet to the real record of its material, outline and damage included", () => {
    expect(sheets).toHaveLength(1);
    const s = sheets[0];
    expect(s.material_id).toBe("scrap-L");
    expect(s.shape_known).toBe(true);
    expect(s.rectangular).toBe(false);
    expect(s.outline).toEqual(materials[0].outline_mm);                  // the L, not its 420 x 297 bounding box
    expect(s.outline).toHaveLength(6);
    expect(s.excluded).toEqual(materials[0].damaged_mm);                 // the hole and the damaged corner
    expect(s.width_mm).toBe(420);
    expect(s.height_mm).toBe(297);
  });

  it("every placed part vertex lies inside the real outline and no part overlaps a hole or damage", () => {
    for (const r of response.results) {
      const placement = r.compatibility?.placement;
      if (!placement) continue;
      for (const s of evidenceSheets(placement, materials)) {
        const ring = s.outline ?? [[0, 0], [s.width_mm, 0], [s.width_mm, s.height_mm], [0, s.height_mm]];
        expect(s.parts.length).toBeGreaterThan(0);
        for (const part of s.parts) {
          for (const v of part.outline) {
            expect(inRing(v as Point, ring), `${r.name}: ${part.instance_id} vertex ${v} inside ${s.material_id}`).toBe(true);
            for (const ex of s.excluded) expect(strictlyIn(v as Point, ex), `${r.name}: ${part.instance_id} vertex ${v} not inside an excluded region`).toBe(false);
          }
        }
      }
    }
  });

  it("the L's reflex corner is not covered by any part: a bounding box would have hidden that", () => {
    const l = materials[0].outline_mm as Point[];
    const reflex: Point = [200, 150];
    expect(l).toContainEqual(reflex);
    for (const r of response.results) {
      const placement = r.compatibility?.placement;
      if (!placement) continue;
      for (const s of evidenceSheets(placement, materials)) {
        for (const part of s.parts) {
          const b = { x0: Math.min(...part.outline.map((p) => p[0])), x1: Math.max(...part.outline.map((p) => p[0])), y0: Math.min(...part.outline.map((p) => p[1])), y1: Math.max(...part.outline.map((p) => p[1])) };
          if (s.material_id !== "scrap-L") continue;
          const covers = reflex[0] > b.x0 && reflex[0] < b.x1 && reflex[1] > b.y0 && reflex[1] < b.y1;
          expect(covers, `${r.name}: ${part.instance_id} must not cover the reflex corner`).toBe(false);
        }
      }
    }
  });

  it("a sheet whose material record is missing is reported as shape unknown, never drawn as if known", () => {
    const s = evidenceSheets(stand.compatibility!.placement!, []);
    expect(s[0].shape_known).toBe(false);
    expect(s[0].outline).toBeNull();
    expect(s[0].excluded).toEqual([]);
  });

  it("a plain rectangle is rectangular because it has no outline", () => {
    const riser = response.results[2] as ProposalResult;                 // on the plywood offcut
    const s = evidenceSheets(riser.compatibility!.placement!, materials)[0];
    expect(s.material_id).toBe("demo-ply");
    expect(s.rectangular).toBe(true);
    expect(s.outline).toBeNull();
  });
});

describe("considered materials and proposed parts", () => {
  it("names the usable and excluded materials the engine reported, joined to their shapes", () => {
    const r = response.results[0] as ProposalResult;
    const c = consideredMaterials(r.compatibility!.usable_material_ids, r.compatibility!.excluded_material_ids, materials);
    expect(c.usable.map((m) => m.id)).toEqual(["scrap-L", "demo-lids"]);
    expect(c.excluded.map((m) => m.id)).toEqual(["demo-ply"]);
    expect(consideredMaterials(["nope"], [], materials).usable).toEqual([]);
  });

  it("reads the parts of a flat-sheet/1 proposal as rectangles and of a flat-sheet/2 proposal by its outline", () => {
    const planter = L.request.proposals.find((p) => (p as { name: string }).name === "Long planter cross (480 mm)");
    const parts = proposedParts(planter);
    expect(parts.map((p) => p.id)).toEqual(["PANEL_A", "PANEL_B"]);
    expect(ringBox(parts[0].ring)).toEqual({ w: 480, h: 40 });
    expect(parts[0].slots).toBe(1);
    const stand = L.request.proposals.find((p) => (p as { name: string }).name === "Cardboard phone stand");
    const sp = proposedParts(stand);
    expect(sp.map((p) => p.id)).toEqual(["S1", "S2", "B1", "K1"]);
    expect(ringBox(sp[0].ring)).toEqual({ w: 80, h: 100 });
  });

  it("returns nothing for data it cannot read", () => {
    expect(proposedParts(null)).toEqual([]);
    expect(proposedParts({ parts: "x" })).toEqual([]);
    expect(proposedParts({ parts: [{ id: 3 }, { id: "A", width_mm: -1, height_mm: 5 }] })).toEqual([]);
  });

  it("the rejected layout case: the U-shaped scrap is the usable material and nothing was placed", () => {
    const r = (U.response as unknown as EvaluateResponse).results[0];
    expect(r.compatibility!.placement).toBeNull();
    expect(r.compatibility!.usable_material_ids).toEqual(["scrap-U"]);
    const u = consideredMaterials(r.compatibility!.usable_material_ids, [], U.request.materials as unknown as MaterialPayload[]).usable[0];
    expect(u.outline_mm).toHaveLength(8);                                // the U, not a 200 x 200 square
  });
});

describe("arrangeSideBySide", () => {
  const planter = proposedParts(L.request.proposals.find((p) => (p as { name: string }).name === "Long planter cross (480 mm)"));
  const arr = arrangeSideBySide(materials.slice(0, 2), planter);

  it("keeps the real shape of each material: the L stays an L with its hole and damage", () => {
    const l = arr.items.find((i) => i.key === "m:scrap-L")!;
    expect(l.ring).toHaveLength(6);
    expect(l.holes).toHaveLength(2);
    expect(l.w).toBe(420);
    expect(l.h).toBe(297);
  });

  it("shows the 480 mm part wider than every candidate material: the reason it cannot fit is visible at one scale", () => {
    const part = arr.items.find((i) => i.kind === "part")!;
    const widest = Math.max(...arr.items.filter((i) => i.kind === "material").map((i) => i.w));
    expect(part.w).toBe(480);
    expect(part.w).toBeGreaterThan(widest);
  });

  it("no two items overlap, and all lie inside the canvas", () => {
    for (const a of arr.items) {
      expect(a.x).toBeGreaterThanOrEqual(0);
      expect(a.y).toBeGreaterThanOrEqual(0);
      expect(a.x + a.w).toBeLessThanOrEqual(arr.width + 1e-6);
      expect(a.y + a.h).toBeLessThanOrEqual(arr.height + 1e-6);
      for (const b of arr.items) {
        if (a === b) continue;
        const apart = a.x + a.w <= b.x + 1e-9 || b.x + b.w <= a.x + 1e-9 || a.y + a.h <= b.y + 1e-9 || b.y + b.h <= a.y + 1e-9;
        expect(apart, `${a.key} and ${b.key} must not overlap`).toBe(true);
      }
    }
  });

  it("says how many it left out instead of silently dropping them", () => {
    const many = arrangeSideBySide(materials, planter, { materials: 1, parts: 1 });
    expect(many.items).toHaveLength(2);
    expect(many.omitted).toEqual({ materials: 2, parts: 1 });
  });
});