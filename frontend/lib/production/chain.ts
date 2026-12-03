/**
 * The reuse chain of a production plan, as a sequence of steps: original stock, the cut that consumes it, the remnant that cut leaves,
 * the next cut on that remnant, and so on. Pure functions over the allocation response.
 *
 * Every drawn shape is a polygon the engine returned, translated into the original piece's frame (the same frame PlanGeometry uses),
 * so a step is a true-scale view of the same material. Nothing is approximated by a bounding box and nothing is hand-drawn.
 * Remnant shapes are derived from the cut layout. They are not measured.
 *
 * Limits: one step per piece the plan cuts, plus one for a piece that is not cut. Pieces that are only leftover appear as outputs
 * of the step that produced them. This describes what this plan does. It says nothing about strength or assembly.
 */
import type { AllocOperation, AllocPiece, AllocationResponse } from "../allocationApi";
import type { Pt } from "./geometry";
import { piecePath, ringPath, type Shape } from "./view";

export type StepOrigin = "original" | "saved_remnant" | "predicted_remnant";

export interface StepOutput {
  piece: AllocPiece;
  path: string;
  title: string;
  /** "next_cut": this remnant is cut by a later step in the same plan. */
  state: "available" | "ineligible" | "next_cut";
}

export interface ChainStep {
  key: string;
  root_id: string;
  /** 1-based position of this step within its root's chain. */
  position: number;
  viewBox: string;
  width_mm: number;
  height_mm: number;
  piece: AllocPiece;
  origin: StepOrigin;
  operation: AllocOperation | null;
  /** Index among allocated products, matching PlanGeometry's colours. -1 when nothing is cut from this piece. */
  colour_index: number;
  product_label: string | null;
  /** The outline of the whole original piece, drawn faintly so every step sits in the same frame. */
  ghost: Shape;
  /** The piece this step starts from, with its own holes and damage cut out. */
  stock: Shape;
  /** Damage, holes and previously cut regions of this piece. */
  excluded: Shape[];
  parts: (Shape & { instance_id: string })[];
  outputs: StepOutput[];
}

const f = (n: number) => String(Math.round(n * 1e4) / 1e4);

/**
 * @param savedRemnantIds ids of planning pieces that were saved remnants when the plan was made (from the pieces sent to the engine).
 */
export function chainSteps(plan: AllocationResponse, savedRemnantIds: ReadonlySet<string> = new Set()): ChainStep[] {
  const allocated = plan.products.filter((p) => p.allocated);
  const colourOf = (designId: string) => Math.max(0, allocated.findIndex((p) => p.design_id === designId));
  const labelOf = (designId: string) => plan.products.find((p) => p.design_id === designId)?.label ?? designId;
  const childrenOf = (id: string) => plan.pieces.filter((p) => p.parent_id === id);
  const steps: ChainStep[] = [];

  for (const root of plan.pieces.filter((p) => p.parent_id === null)) {
    const H = root.width_mm;
    const outer: Pt[] = root.outline_mm ?? [[0, 0], [root.length_mm, 0], [root.length_mm, root.width_mm], [0, root.width_mm]];
    const ghost: Shape = { path: ringPath(outer, 0, 0, H), title: `${root.name}: original outline` };
    let position = 0;

    const visit = (piece: AllocPiece): void => {
      position += 1;
      const op = plan.operations.find((o) => o.piece_id === piece.id) ?? null;
      const [dx, dy] = piece.origin_in_root_mm;
      const pieceOuter: Pt[] = piece.outline_mm ?? [[0, 0], [piece.length_mm, 0], [piece.length_mm, piece.width_mm], [0, piece.width_mm]];
      const kids = childrenOf(piece.id);
      steps.push({
        key: `${root.id}:${piece.id}`, root_id: root.id, position, viewBox: `0 0 ${f(root.length_mm)} ${f(H)}`,
        width_mm: root.length_mm, height_mm: H, piece,
        origin: piece.parent_id !== null ? "predicted_remnant" : savedRemnantIds.has(piece.id) ? "saved_remnant" : "original",
        operation: op, colour_index: op ? colourOf(op.design_id) : -1, product_label: op ? labelOf(op.design_id) : null,
        ghost,
        stock: { path: ringPath(pieceOuter, dx, dy, H), title: `${piece.id}: the piece this step starts from` },
        excluded: piece.excluded_regions_mm.map((r, i) => ({ path: ringPath(r, dx, dy, H), title: `${piece.id}: excluded region ${i + 1} (damage, hole or earlier cut)` })),
        parts: (op?.placed ?? []).map((pl) => ({
          instance_id: pl.instance_id,
          path: [pl.outline, ...pl.cutouts].map((r) => ringPath(r, dx, dy, H)).join(""),
          title: `${pl.label} (${pl.instance_id}), cut by ${op?.id}`,
        })),
        outputs: kids.map((k) => ({
          piece: k, path: piecePath(k, H),
          state: k.status === "consumed" ? "next_cut" : k.status === "ineligible" ? "ineligible" : "available",
          title: k.status === "ineligible" ? `${k.id}: not kept as stock. ${k.ineligible_reason ?? ""}`
            : `${k.id}: remnant, ${f(k.usable_area_mm2)} mm2 usable (derived, not measured)`,
        })),
      });
      for (const k of kids) if (k.status === "consumed") visit(k);
    };
    visit(root);
  }
  return steps;
}
