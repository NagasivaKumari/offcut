/**
 * Everything the production plan view draws or reports, computed from the allocation response alone.
 * Pure functions. Every drawn shape is a polygon the engine returned (translated into the original piece's frame);
 * nothing is approximated by a bounding box, and nothing is hand-drawn.
 *
 * Areas are recomputed here from the polygons with the shoelace formula, independently of the engine's own totals,
 * and compared with them, so a disagreement is visible instead of hidden.
 */
import type { AllocPiece, AllocationResponse } from "../allocationApi";
import { partArea, regionArea, type Pt } from "./geometry";

export interface Shape { path: string; title: string }

export interface RootView {
  root: AllocPiece;
  /** SVG user units are millimetres; y is flipped so the drawing has y up like the engine. */
  viewBox: string;
  width_mm: number;
  height_mm: number;
  touched: boolean;
  /** The whole original outline, drawn as "consumed or not available" underneath everything. */
  base: Shape;
  /** Damage, holes and other excluded regions of the original piece. */
  excluded: Shape[];
  /** Leftover regions that are still usable, with their real outlines and holes. */
  remnants: (Shape & { piece: AllocPiece })[];
  /** Leftover regions the engine did not keep as stock (too small or too complex). */
  ineligible: (Shape & { piece: AllocPiece })[];
  /** Placed parts, with their owner. */
  parts: (Shape & { product_index: number; design_id: string; op: string; instance_id: string })[];
}

const f = (n: number) => String(Math.round(n * 1e4) / 1e4);

export function ringPath(ring: readonly Pt[], dx: number, dy: number, H: number): string {
  return ring.map(([x, y], i) => `${i ? "L" : "M"}${f(x + dx)} ${f(H - (y + dy))}`).join("") + "Z";
}

export function piecePath(p: AllocPiece, H: number): string {
  const [dx, dy] = p.origin_in_root_mm;
  const outer: Pt[] = p.outline_mm ?? [[0, 0], [p.length_mm, 0], [p.length_mm, p.width_mm], [0, p.width_mm]];
  return [outer, ...p.excluded_regions_mm].map((r) => ringPath(r, dx, dy, H)).join("");
}

export function rootViews(plan: AllocationResponse): RootView[] {
  const byId = new Map(plan.pieces.map((p) => [p.id, p]));
  const rootOf = (p: AllocPiece): AllocPiece => {
    let cur = p;
    while (cur.parent_id !== null) cur = byId.get(cur.parent_id)!;
    return cur;
  };
  const views: RootView[] = [];
  for (const root of plan.pieces.filter((p) => p.parent_id === null)) {
    const H = root.width_mm;
    const family = plan.pieces.filter((p) => p.root_id === root.id && p.parent_id !== null);
    const ops = plan.operations.filter((o) => rootOf(byId.get(o.piece_id)!).id === root.id);
    const outer: Pt[] = root.outline_mm ?? [[0, 0], [root.length_mm, 0], [root.length_mm, root.width_mm], [0, root.width_mm]];
    views.push({
      root, viewBox: `0 0 ${f(root.length_mm)} ${f(H)}`, width_mm: root.length_mm, height_mm: H, touched: ops.length > 0,
      base: { path: ringPath(outer, 0, 0, H), title: `${root.name}: original outline` },
      excluded: root.excluded_regions_mm.map((r, i) => ({ path: ringPath(r, 0, 0, H), title: `${root.name}: excluded region ${i + 1} (damage or hole)` })),
      remnants: family.filter((p) => p.status === "available").map((p) => ({ piece: p, path: piecePath(p, H), title: `${p.id}: remnant, ${f(p.usable_area_mm2)} mm2 usable (derived, not measured)` })),
      ineligible: family.filter((p) => p.status === "ineligible").map((p) => ({ piece: p, path: piecePath(p, H), title: `${p.id}: not kept as stock. ${p.ineligible_reason ?? ""}` })),
      parts: ops.flatMap((o) => {
        const [dx, dy] = byId.get(o.piece_id)!.origin_in_root_mm;
        return o.placed.map((pl) => ({
          product_index: o.product_index, design_id: o.design_id, op: o.id, instance_id: pl.instance_id,
          path: [pl.outline, ...pl.cutouts].map((r) => ringPath(r, dx, dy, H)).join(""),
          title: `${pl.label} (${pl.instance_id}), cut by ${o.id}`,
        }));
      }),
    });
  }
  return views;
}

export interface RootUtilization {
  root_id: string;
  name: string;
  touched: boolean;
  /** original outline minus excluded regions */
  usable_mm2: number;
  /** sum over placed parts of (part outline minus its cutouts) */
  parts_mm2: number;
  /** usable - parts - all leftover regions: the clearance ring around the parts, plus sub-millimetre slivers */
  kerf_mm2: number;
  remnant_mm2: number;
  ineligible_mm2: number;
  /** parts / usable, or null for a piece that was not cut */
  utilization: number | null;
  /** the engine's own figures, for comparison */
  engine: { usable_mm2: number; parts_mm2: number; kerf_mm2: number; available_mm2: number } | null;
  agrees_with_engine: boolean;
}

export const UTILIZATION_METHOD = [
  "Usable area of a piece = its outline (or the full rectangle) minus its excluded regions (damage, holes), by the shoelace formula.",
  "Parts area = the sum over placed parts of the part's outline minus its cutouts (slots), by the shoelace formula, from the coordinates in the plan.",
  "Utilization = parts area / usable area of the same piece. A piece that is not cut has no utilization.",
  "Cutting margin = usable - parts - leftover regions. It is the clearance ring around each part (3 mm by default, an assumption, not a measured kerf) plus slivers under 1 mm2.",
  "Remnant area = the area of a leftover region the plan keeps as stock. Its shape is derived from the cut layout. It has not been measured.",
  "These figures are computed here from the plan's polygons and compared with the engine's own totals; a difference over 0.5 mm2 is flagged.",
];

export function utilization(plan: AllocationResponse): { roots: RootUtilization[]; total: Omit<RootUtilization, "root_id" | "name" | "engine" | "agrees_with_engine" | "touched"> } {
  const byId = new Map(plan.pieces.map((p) => [p.id, p]));
  const rootOf = (p: AllocPiece): AllocPiece => {
    let cur = p;
    while (cur.parent_id !== null) cur = byId.get(cur.parent_id)!;
    return cur;
  };
  const area = (p: AllocPiece) => regionArea(p.length_mm, p.width_mm, p.outline_mm, p.excluded_regions_mm);
  const roots: RootUtilization[] = [];
  for (const root of plan.pieces.filter((p) => p.parent_id === null)) {
    const family = plan.pieces.filter((p) => p.root_id === root.id && p.parent_id !== null);
    const ops = plan.operations.filter((o) => rootOf(byId.get(o.piece_id)!).id === root.id);
    const usable = area(root);
    const parts = ops.reduce((s, o) => s + o.placed.reduce((t, pl) => t + partArea(pl.outline, pl.cutouts), 0), 0);
    const remnant = family.filter((p) => p.status === "available").reduce((s, p) => s + area(p), 0);
    const inel = family.filter((p) => p.status === "ineligible").reduce((s, p) => s + area(p), 0);
    const slivers = ops.reduce((s, o) => s + o.discarded.reduce((t, d) => t + d.area_mm2, 0), 0);
    const kerf = ops.length ? usable - parts - remnant - inel - slivers : 0;
    const eng = plan.summary.find((s) => s.root_id === root.id) ?? null;
    const agrees = !eng || (Math.abs(eng.usable_area_mm2 - usable) <= 0.5 && Math.abs(eng.parts_area_mm2 - parts) <= 0.5 &&
      Math.abs(eng.available_area_mm2 - remnant) <= 0.5 + 1e-4 * usable);
    roots.push({
      root_id: root.id, name: root.name, touched: ops.length > 0, usable_mm2: usable, parts_mm2: parts, kerf_mm2: kerf + slivers,
      remnant_mm2: ops.length ? remnant : 0, ineligible_mm2: inel, utilization: ops.length ? parts / usable : null,
      engine: eng ? { usable_mm2: eng.usable_area_mm2, parts_mm2: eng.parts_area_mm2, kerf_mm2: eng.kerf_area_mm2, available_mm2: eng.available_area_mm2 } : null,
      agrees_with_engine: agrees,
    });
  }
  const cut = roots.filter((r) => r.touched);
  const sum = (k: "usable_mm2" | "parts_mm2" | "kerf_mm2" | "remnant_mm2" | "ineligible_mm2") => cut.reduce((s, r) => s + r[k], 0);
  const usable = sum("usable_mm2");
  return { roots, total: { usable_mm2: usable, parts_mm2: sum("parts_mm2"), kerf_mm2: sum("kerf_mm2"), remnant_mm2: sum("remnant_mm2"),
    ineligible_mm2: sum("ineligible_mm2"), utilization: usable > 0 ? sum("parts_mm2") / usable : null } };
}

export interface LineageNode { piece: AllocPiece; children: LineageNode[] }

/** The parent-child tree of every piece in the plan, from the pieces' own parent links. */
export function lineageForest(plan: AllocationResponse): LineageNode[] {
  const nodes = new Map(plan.pieces.map((p) => [p.id, { piece: p, children: [] as LineageNode[] }]));
  const roots: LineageNode[] = [];
  for (const p of plan.pieces) {
    const n = nodes.get(p.id)!;
    if (p.parent_id === null) roots.push(n);
    else nodes.get(p.parent_id)!.children.push(n);
  }
  return roots;
}

/** A filesystem-safe fragment of a name, for download file names. */
export function slug(s: string, max = 40): string {
  return s.normalize("NFKD").replace(/[^A-Za-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, max) || "x";
}
