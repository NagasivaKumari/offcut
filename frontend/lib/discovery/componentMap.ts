/**
 * Product → component → source piece → placement → verification, derived only from the engine's validated placement (pure).
 *
 * Every row is one placed part instance and the piece the engine put it on. The page never assigns a part to a piece itself.
 * A piece's kind comes from its id: a saved remnant is "RMN-…", one physical piece of a scrap is "SCR-XXXXXX#n". Anything else
 * (a demo inventory, an older saved check) is reported as "material" with no root. A remnant's original scrap is read from its
 * saved lineage when the caller has it; without it the root is null, never guessed.
 *
 * Leftover is the engine's `unused_regions` for each piece: predicted from the planned layout, never measured.
 */
import type { MaterialPayload, Placement, ValidationCheck } from "../api";
import { ringArea } from "../production/geometry";
import type { RemnantRecord } from "../storage/remnantTypes";

export type SourceKind = "scrap_piece" | "remnant" | "material";

export interface ComponentRow {
  instance_id: string;
  part_id: string;
  label: string;
  source_id: string;
  source_kind: SourceKind;
  root_scrap_id: string | null;
  sheet_index: number;
  x_mm: number;
  y_mm: number;
  rotation_deg: number;
}

export interface SourceUse {
  material_id: string;
  copy_number: number;
  kind: SourceKind;
  root_scrap_id: string | null;
  parts: number;
  part_area_mm2: number;
  leftover_mm2: number;
  leftover_regions: number;
}

export interface ComponentMap {
  rows: ComponentRow[];
  used: SourceUse[];
  /** Pieces in the check that received no part. */
  unused: { id: string; kind: SourceKind; root_scrap_id: string | null }[];
  checks: ValidationCheck[];
  passed: boolean;
}

const SCRAP_PIECE = /^(SCR-[A-Z0-9]{6})#\d+$/;

export function sourceKind(id: string): SourceKind {
  return id.startsWith("RMN-") ? "remnant" : SCRAP_PIECE.test(id) ? "scrap_piece" : "material";
}

function rootOf(id: string, remnants: readonly RemnantRecord[]): string | null {
  const m = SCRAP_PIECE.exec(id);
  if (m) return m[1];
  return remnants.find((r) => r.id === id)?.lineage.root_scrap_id ?? null;
}

const regionArea = (g: { exterior: [number, number][]; holes: [number, number][][] }) =>
  ringArea(g.exterior) - g.holes.reduce((s, h) => s + ringArea(h), 0);

export function componentMap(placement: Placement, materials: readonly MaterialPayload[], remnants: readonly RemnantRecord[] = []): ComponentMap {
  const sheetOf = new Map(placement.sheets.map((s) => [s.index, s]));
  const rows: ComponentRow[] = [];
  for (const p of placement.placed) {
    const s = sheetOf.get(p.sheet_index);
    if (!s) continue;                             // the validator reports a bad sheet index; a row is never invented for it
    rows.push({
      instance_id: p.instance_id, part_id: p.part_id, label: p.label, source_id: s.material_id, source_kind: sourceKind(s.material_id),
      root_scrap_id: rootOf(s.material_id, remnants), sheet_index: s.index, x_mm: p.x_mm, y_mm: p.y_mm, rotation_deg: p.rotation_deg,
    });
  }
  const used: SourceUse[] = placement.sheets.filter((s) => s.parts_placed > 0).map((s) => ({
    material_id: s.material_id, copy_number: s.copy_number, kind: sourceKind(s.material_id), root_scrap_id: rootOf(s.material_id, remnants),
    parts: s.parts_placed, part_area_mm2: s.part_area_mm2,
    leftover_mm2: s.unused_regions.reduce((a, g) => a + regionArea(g), 0), leftover_regions: s.unused_regions.length,
  }));
  const usedIds = new Set(used.map((u) => u.material_id));
  const unused = materials.filter((m) => !usedIds.has(m.id)).map((m) => ({ id: m.id, kind: sourceKind(m.id), root_scrap_id: rootOf(m.id, remnants) }));
  return { rows, used, unused, checks: placement.validation.checks, passed: placement.validation.passed };
}
