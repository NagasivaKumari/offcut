/**
 * Geometry evidence for a proposal result: the real shape of each material the engine used, the parts it placed, and, when no layout
 * exists, the proposed parts and the candidate materials side by side at one scale.
 *
 * Pure functions. Material shapes come from the materials of the saved check (outline and excluded regions in the piece's own frame,
 * as sent to the engine). Placed parts come from the engine's placement. Nothing is simplified to a bounding box: a piece with no
 * outline is a rectangle because that is what it is.
 *
 * Limits: the engine's edge margin is measured from the material's boundary. It is drawn as an inset rectangle only for a rectangular
 * piece; for an irregular piece it is stated, not drawn, because no inset polygon is returned.
 */
import type { MaterialPayload, PlacedPart, Placement, Point } from "../api";
import { isNum, isRec, isStr, isRing } from "../guards";

export interface EvidenceSheet {
  index: number;
  material_id: string;
  name: string;
  copy_number: number;
  width_mm: number;
  height_mm: number;
  /** null: a rectangle, or the material record is missing (see `shape_known`). */
  outline: Point[] | null;
  excluded: Point[][];
  /** False when the saved check has no record of this material, so only its bounding size is known. */
  shape_known: boolean;
  rectangular: boolean;
  parts: PlacedPart[];
}

/** The sheets the engine used (at least one part placed), each joined to the real record of its material. */
export function evidenceSheets(placement: Placement, materials: readonly MaterialPayload[]): EvidenceSheet[] {
  return placement.sheets.filter((s) => s.parts_placed > 0).map((s) => {
    const m = materials.find((x) => x.id === s.material_id) ?? null;
    return {
      index: s.index, material_id: s.material_id, name: s.material_name, copy_number: s.copy_number,
      width_mm: s.width_mm, height_mm: s.height_mm,
      outline: m?.outline_mm ?? null, excluded: m?.damaged_mm ?? [], shape_known: m !== null,
      rectangular: m !== null && !m.outline_mm,
      parts: placement.placed.filter((p) => p.sheet_index === s.index),
    };
  });
}

export interface ProposedPart {
  id: string;
  label: string;
  quantity: number;
  /** The part's outline, in its own plane. A rectangle for flat-sheet/1. */
  ring: Point[];
  slots: number;
}

const rect = (w: number, h: number): Point[] => [[0, 0], [w, 0], [w, h], [0, h]];

/**
 * The parts of a proposal as submitted. Reads only what it can validate and skips the rest; returns [] for anything else.
 * flat-sheet/1 parts are rectangles (width_mm x height_mm); flat-sheet/2 parts carry their outline.
 */
export function proposedParts(proposal: unknown): ProposedPart[] {
  if (!isRec(proposal) || !Array.isArray(proposal.parts)) return [];
  const out: ProposedPart[] = [];
  for (const p of proposal.parts) {
    if (!isRec(p) || !isStr(p.id)) continue;
    const quantity = isNum(p.quantity) && p.quantity >= 1 ? Math.floor(p.quantity) : 1;
    const slots = Array.isArray(p.slots) ? p.slots.length : 0;
    const label = isStr(p.label) ? p.label : p.id;
    if (isRing(p.outline_mm) && p.outline_mm.length >= 3) out.push({ id: p.id, label, quantity, ring: p.outline_mm, slots });
    else if (isNum(p.width_mm) && isNum(p.height_mm) && p.width_mm > 0 && p.height_mm > 0) out.push({ id: p.id, label, quantity, ring: rect(p.width_mm, p.height_mm), slots });
  }
  return out;
}

export function ringBox(ring: readonly Point[]): { w: number; h: number } {
  const xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1]);
  return { w: Math.max(...xs) - Math.min(...xs), h: Math.max(...ys) - Math.min(...ys) };
}

/** The materials the engine named as usable and as excluded, joined to the saved records. Unknown ids are dropped, never guessed. */
export function consideredMaterials(usableIds: readonly string[], excludedIds: readonly string[], materials: readonly MaterialPayload[]): { usable: MaterialPayload[]; excluded: MaterialPayload[] } {
  const pick = (ids: readonly string[]) => ids.map((id) => materials.find((m) => m.id === id)).filter((m): m is MaterialPayload => m !== undefined);
  return { usable: pick(usableIds), excluded: pick(excludedIds) };
}

export interface ArrangeItem {
  key: string;
  kind: "material" | "part";
  label: string;
  caption: string;
  /** Outline and excluded regions, moved so the lower-left of the bounding box is (0, 0). Never a bounding box. */
  ring: Point[];
  holes: Point[][];
  w: number;
  h: number;
  /** Where the lower-left of this item sits on the shared canvas (mm, y up). */
  x: number;
  y: number;
}

export interface Arrangement {
  items: ArrangeItem[];
  width: number;
  height: number;
  omitted: { materials: number; parts: number };
}

const shift = (ring: readonly Point[], dx: number, dy: number): Point[] => ring.map(([x, y]) => [x - dx, y - dy] as Point);

/**
 * Candidate materials (row 1) and proposed parts (row 2) side by side at ONE scale. It is not a layout: nothing is placed.
 * It exists so that, when the engine found no layout, the user can see the real shape of the stock next to the real size of the parts.
 */
export function arrangeSideBySide(materials: readonly MaterialPayload[], parts: readonly ProposedPart[], limits = { materials: 4, parts: 8 }): Arrangement {
  const mats = materials.slice(0, limits.materials);
  const prts = parts.slice(0, limits.parts);
  type Raw = Omit<ArrangeItem, "x" | "y">;
  const raw = (kind: "material" | "part"): Raw[] => (kind === "material" ? mats.map((m) => {
    const ring: Point[] = m.outline_mm ?? rect(m.length_mm, m.width_mm);
    const xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1]);
    const dx = Math.min(...xs), dy = Math.min(...ys);
    return { key: `m:${m.id}`, kind, label: m.name, caption: `${m.name}, ${m.thickness_mm ?? "?"} mm`, ring: shift(ring, dx, dy), holes: (m.damaged_mm ?? []).map((h) => shift(h, dx, dy)), w: Math.max(...xs) - dx, h: Math.max(...ys) - dy };
  }) : prts.map((p) => {
    const xs = p.ring.map((q) => q[0]), ys = p.ring.map((q) => q[1]);
    const dx = Math.min(...xs), dy = Math.min(...ys);
    const w = Math.max(...xs) - dx, h = Math.max(...ys) - dy;
    return { key: `p:${p.id}`, kind, label: p.label, caption: `${p.id} ${Number(w.toFixed(1))} × ${Number(h.toFixed(1))} mm${p.quantity > 1 ? ` ×${p.quantity}` : ""}`, ring: shift(p.ring, dx, dy), holes: [], w, h };
  }));
  const rows = [raw("material"), raw("part")].filter((r) => r.length > 0);
  const all = rows.flat();
  const maxDim = Math.max(1, ...all.map((i) => Math.max(i.w, i.h)));
  const gap = Math.max(8, maxDim * 0.05);
  const cap = maxDim * 0.09;                                            // room under each row for the captions
  const items: ArrangeItem[] = [];
  let y = 0;
  let width = 0;
  for (const row of rows) {
    y += cap;
    let x = 0;
    for (const it of row) {
      items.push({ ...it, x, y });
      x += it.w + gap;
    }
    width = Math.max(width, x - gap);
    y += Math.max(...row.map((i) => i.h)) + gap;
  }
  return { items, width, height: Math.max(1, y - gap + 0), omitted: { materials: Math.max(0, materials.length - mats.length), parts: Math.max(0, parts.length - prts.length) } };
}