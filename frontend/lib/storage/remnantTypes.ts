/**
 * Remnant records and the cut ledger (pure, no I/O).
 *
 * A remnant is leftover material that the allocation engine derived from a planned cut. It is saved as its own record,
 * with its parent chain, the operation that produced it, its real geometry and the material properties it inherits.
 * Its dimensions are DERIVED from the cut layout, never measured: `measurement.measured` is always false until a
 * future feature records a real measurement, and the UI says so wherever a remnant is shown.
 *
 * The cut ledger (`cuts`) records which planning piece (one physical scrap piece, or a saved remnant) a saved plan
 * consumed. Original scraps are never edited: a consumed scrap piece is only marked here, so it is not offered again
 * and its leftover is not counted twice.
 *
 * Both stores are additive (db.ts version 3). Records are immutable once written: nothing in this app updates or deletes them.
 * Everything read back from IndexedDB passes through the parsers below.
 */
import { regionArea, regionProblems, type Pt } from "../production/geometry";
import { REMNANT_ID_RE, PLAN_ID_RE } from "../production/identity";

/** Category names the engine accepts (backend Category). Remnants carry the engine's name, not the UI's. */
export const ENGINE_CATEGORIES = ["cardboard", "corrugated_cardboard", "plywood", "mdf", "acrylic", "foam_board", "plastic_sheet", "other"] as const;
export type EngineCategory = (typeof ENGINE_CATEGORIES)[number];

export const REMNANT_RECORD_VERSION = 1;
export const MAX_REMNANTS = 500;
export const MAX_CUTS = 2000;

export interface RemnantLineage {
  /** The planning piece the saved plan consumed: one physical scrap piece ("SCR-ABC123#1") or a saved remnant ("RMN-..."). */
  source_piece_id: string;
  /** The user's original scrap this descends from. */
  root_scrap_id: string;
  /** Engine piece ids from the source piece down to this remnant's parent, source first. Intermediate pieces are not saved. */
  chain: string[];
  /** The operation that produced this remnant (op1, op2, ...) and the operations along the chain, in order. */
  produced_by: string;
  operations: string[];
  origin_in_parent_mm: Pt;
  /** Offset of this remnant's frame inside the source piece's frame, and inside the original scrap's frame. */
  origin_in_source_mm: Pt;
  origin_in_root_mm: Pt;
}

export interface RemnantPlanRef {
  plan_id: string;
  created_at: string;
  /** What was planned: the products by name and design id. */
  products: { label: string; design_id: string }[];
  /** Fingerprint of the full available inventory the plan was made from. */
  inventory_fingerprint: string;
}

export interface RemnantRecord {
  record_version: typeof REMNANT_RECORD_VERSION;
  id: string;
  name: string;
  category: EngineCategory;
  thickness_mm: number;
  /** Grain: the direction the corrugation runs, inherited from the parent, in the remnant's own frame (a translation, never a rotation). */
  flute_dir: "length" | "width" | null;
  length_mm: number;
  width_mm: number;
  /** In the remnant's own frame. null = the full length x width rectangle. */
  outline_mm: Pt[] | null;
  /** Holes and excluded regions, in the remnant's own frame. */
  excluded_regions_mm: Pt[][];
  usable_area_mm2: number;
  lineage: RemnantLineage;
  plan: RemnantPlanRef;
  measurement: { source: "derived_from_cut_layout"; measured: false; note: string };
  saved_at: string;
}

export interface CutRecord {
  record_version: typeof REMNANT_RECORD_VERSION;
  /** The planning piece id this plan consumed. Key of the store: a piece can be consumed once. */
  piece_id: string;
  kind: "scrap_piece" | "remnant";
  /** The scrap record this piece belongs to (for a remnant, the original scrap it descends from). */
  root_scrap_id: string;
  plan_id: string;
  operation_ids: string[];
  products: string[];
  saved_at: string;
}

const isRec = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const isStr = (v: unknown): v is string => typeof v === "string";
const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const isPt = (v: unknown): v is Pt => Array.isArray(v) && v.length === 2 && isNum(v[0]) && isNum(v[1]);
const isRing = (v: unknown): v is Pt[] => Array.isArray(v) && v.every(isPt);
const isIso = (v: unknown): v is string => isStr(v) && v.length > 0 && !Number.isNaN(Date.parse(v));
const isStrList = (v: unknown, max = 50): v is string[] => Array.isArray(v) && v.length <= max && v.every((s) => isStr(s) && s.length > 0 && s.length <= 80);
const PIECE_ID_RE = /^[A-Za-z0-9_.#/-]{1,64}$/;

function parseLineage(v: unknown): RemnantLineage | null {
  if (!isRec(v)) return null;
  if (!isStr(v.source_piece_id) || !PIECE_ID_RE.test(v.source_piece_id) || !isStr(v.root_scrap_id) || v.root_scrap_id.length === 0) return null;
  if (!isStrList(v.chain, 10) || v.chain.length === 0 || v.chain[0] !== v.source_piece_id) return null;
  if (!isStr(v.produced_by) || !/^op[0-9]{1,3}$/.test(v.produced_by) || !isStrList(v.operations, 10) || v.operations.length === 0) return null;
  if (v.operations[v.operations.length - 1] !== v.produced_by) return null;
  if (!isPt(v.origin_in_parent_mm) || !isPt(v.origin_in_source_mm) || !isPt(v.origin_in_root_mm)) return null;
  return {
    source_piece_id: v.source_piece_id, root_scrap_id: v.root_scrap_id, chain: v.chain, produced_by: v.produced_by,
    operations: v.operations, origin_in_parent_mm: v.origin_in_parent_mm, origin_in_source_mm: v.origin_in_source_mm,
    origin_in_root_mm: v.origin_in_root_mm,
  };
}

function parsePlanRef(v: unknown): RemnantPlanRef | null {
  if (!isRec(v) || !isStr(v.plan_id) || !PLAN_ID_RE.test(v.plan_id) || !isIso(v.created_at) || !isStr(v.inventory_fingerprint)) return null;
  if (!Array.isArray(v.products) || v.products.length === 0 || v.products.length > 4) return null;
  const products: { label: string; design_id: string }[] = [];
  for (const p of v.products) {
    if (!isRec(p) || !isStr(p.label) || !isStr(p.design_id)) return null;
    products.push({ label: p.label, design_id: p.design_id });
  }
  return { plan_id: v.plan_id, created_at: v.created_at, products, inventory_fingerprint: v.inventory_fingerprint };
}

/** What is wrong with a remnant, in words. Empty = valid. Used before saving and when reading back. */
export function remnantProblems(r: RemnantRecord): string[] {
  const out: string[] = [];
  if (!REMNANT_ID_RE.test(r.id)) out.push("id is not a remnant id");
  if (!(r.thickness_mm >= 0.1 && r.thickness_mm <= 50)) out.push("thickness must be 0.1 to 50 mm");
  out.push(...regionProblems(r.length_mm, r.width_mm, r.outline_mm, r.excluded_regions_mm));
  if (!out.length) {
    const area = regionArea(r.length_mm, r.width_mm, r.outline_mm, r.excluded_regions_mm);
    if (area < 1) out.push("the piece has no usable area");
    else if (Math.abs(area - r.usable_area_mm2) > 0.5 + 1e-4 * area) {
      out.push(`the recorded usable area ${r.usable_area_mm2.toFixed(1)} mm2 does not match the geometry (${area.toFixed(1)} mm2)`);
    }
  }
  if (r.lineage.chain[0] !== r.lineage.source_piece_id) out.push("the lineage does not start at its source piece");
  if (r.lineage.chain.includes(r.id)) out.push("a remnant cannot be its own ancestor");
  if (r.measurement.measured !== false) out.push("a derived remnant cannot be marked as measured");
  return out;
}

/** A validated record, or null. Unknown record versions and anything malformed read as absent. */
export function parseStoredRemnant(raw: unknown): RemnantRecord | null {
  if (!isRec(raw) || raw.record_version !== REMNANT_RECORD_VERSION) return null;
  if (!isStr(raw.id) || !isStr(raw.name) || raw.name.length === 0 || raw.name.length > 120) return null;
  if (!(ENGINE_CATEGORIES as readonly string[]).includes(raw.category as string)) return null;
  if (!isNum(raw.thickness_mm) || !isNum(raw.length_mm) || !isNum(raw.width_mm) || !isNum(raw.usable_area_mm2)) return null;
  if (raw.flute_dir !== null && raw.flute_dir !== "length" && raw.flute_dir !== "width") return null;
  if (raw.outline_mm !== null && !(isRing(raw.outline_mm))) return null;
  if (!Array.isArray(raw.excluded_regions_mm) || !raw.excluded_regions_mm.every(isRing)) return null;
  const lineage = parseLineage(raw.lineage);
  const plan = parsePlanRef(raw.plan);
  if (!lineage || !plan || !isIso(raw.saved_at)) return null;
  if (!isRec(raw.measurement) || raw.measurement.source !== "derived_from_cut_layout" || raw.measurement.measured !== false || !isStr(raw.measurement.note)) return null;
  const rec: RemnantRecord = {
    record_version: REMNANT_RECORD_VERSION, id: raw.id, name: raw.name, category: raw.category as EngineCategory, thickness_mm: raw.thickness_mm,
    flute_dir: raw.flute_dir, length_mm: raw.length_mm, width_mm: raw.width_mm, outline_mm: raw.outline_mm as Pt[] | null,
    excluded_regions_mm: raw.excluded_regions_mm as Pt[][], usable_area_mm2: raw.usable_area_mm2, lineage, plan,
    measurement: { source: "derived_from_cut_layout", measured: false, note: raw.measurement.note }, saved_at: raw.saved_at,
  };
  return remnantProblems(rec).length === 0 ? rec : null;
}

export function parseStoredCut(raw: unknown): CutRecord | null {
  if (!isRec(raw) || raw.record_version !== REMNANT_RECORD_VERSION) return null;
  if (!isStr(raw.piece_id) || !PIECE_ID_RE.test(raw.piece_id) || (raw.kind !== "scrap_piece" && raw.kind !== "remnant")) return null;
  if (!isStr(raw.root_scrap_id) || raw.root_scrap_id.length === 0 || !isStr(raw.plan_id) || !PLAN_ID_RE.test(raw.plan_id)) return null;
  if (!isStrList(raw.operation_ids, 20) || raw.operation_ids.length === 0 || !isStrList(raw.products, 4) || !isIso(raw.saved_at)) return null;
  return { record_version: REMNANT_RECORD_VERSION, piece_id: raw.piece_id, kind: raw.kind, root_scrap_id: raw.root_scrap_id, plan_id: raw.plan_id,
    operation_ids: raw.operation_ids, products: raw.products, saved_at: raw.saved_at };
}
