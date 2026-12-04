/**
 * What the Discover Designs page shows about one candidate, derived from the engine's own result for it (pure, no I/O).
 *
 * Nothing here is estimated by the page: parts come from the compiled geometry, the supplying piece of each part from the
 * validated placement, utilisation and leftover from the engine's sheets. A rejected candidate has no layout, so it has no facts
 * of this kind and `candidateFacts` returns null rather than inventing any.
 *
 * Leftover is the engine's `unused_regions`: usable material outside every part, its cutting clearance and the edge margin. It is
 * derived from the planned layout. It is not a measurement of what will physically remain.
 */
import type { ProposalFinding, ProposalResult } from "../api";
import { ringArea } from "../production/geometry";

export interface PartFact {
  part_id: string;
  label: string;
  quantity: number;
  width_mm: number;
  height_mm: number;
  solid_area_mm2: number;
}
/** Which physical piece supplies one placed part. `copy_number` is the n-th piece of a record with quantity above 1. */
export interface SupplyFact {
  instance_id: string;
  label: string;
  material_id: string;
  copy_number: number;
  sheet_index: number;
}
export interface SheetFact {
  sheet_index: number;
  material_id: string;
  copy_number: number;
  parts_placed: number;
  part_area_mm2: number;
  /** Part area over the real usable area of the piece (outline minus excluded regions), 0 to 1. */
  utilization: number;
  leftover_mm2: number;
}
export interface CandidateFacts {
  parts: PartFact[];
  supply: SupplyFact[];
  sheets: SheetFact[];
  total_part_area_mm2: number;
  leftover_mm2: number;
}

const ringsArea = (region: { exterior: [number, number][]; holes: [number, number][][] }): number =>
  ringArea(region.exterior) - region.holes.reduce((s, h) => s + ringArea(h), 0);

export function candidateFacts(r: ProposalResult): CandidateFacts | null {
  const placement = r.compatibility?.placement ?? null;
  if (r.status !== "verified" || !r.design || !placement) return null;
  const byPart = new Map<string, PartFact>();
  for (const g of r.design.geometry) {
    const hit = byPart.get(g.part_id);
    if (hit) hit.quantity += 1;
    else byPart.set(g.part_id, { part_id: g.part_id, label: g.label, quantity: 1, width_mm: g.bbox_width_mm, height_mm: g.bbox_height_mm, solid_area_mm2: g.solid_area_mm2 });
  }
  const sheetOf = new Map(placement.sheets.map((s) => [s.index, s]));
  const supply: SupplyFact[] = [];
  for (const p of placement.placed) {
    const s = sheetOf.get(p.sheet_index);
    if (s) supply.push({ instance_id: p.instance_id, label: p.label, material_id: s.material_id, copy_number: s.copy_number, sheet_index: s.index });
  }
  const sheets: SheetFact[] = placement.sheets
    .filter((s) => s.parts_placed > 0)
    .map((s) => ({
      sheet_index: s.index, material_id: s.material_id, copy_number: s.copy_number, parts_placed: s.parts_placed,
      part_area_mm2: s.part_area_mm2, utilization: s.utilization, leftover_mm2: s.unused_regions.reduce((a, g) => a + ringsArea(g), 0),
    }));
  return {
    parts: [...byPart.values()], supply, sheets,
    total_part_area_mm2: sheets.reduce((a, s) => a + s.part_area_mm2, 0),
    leftover_mm2: sheets.reduce((a, s) => a + s.leftover_mm2, 0),
  };
}

/** The errors that stopped a candidate, most important first (the engine lists them in the order it found them). */
export function whyRejected(r: ProposalResult, limit = 3): ProposalFinding[] {
  return r.findings.filter((f) => f.severity === "error").slice(0, limit);
}

/** What was not checked for this candidate, as short sentences from the engine's own records. */
export function notChecked(r: ProposalResult): string[] {
  const fromLadder = r.verification.checks_not_run.map((c) => `${c.name}: ${c.reason}`);
  const never = (r.not_checked ?? []).map((n) => `${n.item.replace(/_/g, " ")}: ${n.reason}`);
  return [...fromLadder, ...never];
}
