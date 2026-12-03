/**
 * Turns an allocation response into what would be saved: one cut record per piece of stock the plan consumes, and one
 * remnant record per leftover region that is still usable. Pure. Nothing is saved here.
 *
 * Only LEAF remnants are saved. A remnant that the same plan cuts again (Product A, then Product B from A's leftover) is an
 * intermediate: it is recorded in each saved remnant's `chain`, so the lineage is complete, but it is never offered as stock,
 * because it will not exist once the second cut is made.
 * Leaves the engine marked ineligible (too small, or too complex for the inventory) are reported, not saved.
 */
import type { AllocPiece, AllocationResponse } from "../allocationApi";
import { REMNANT_RECORD_VERSION, type CutRecord, type RemnantRecord } from "../storage/remnantTypes";
import { engineCategory, type PlanningPiece } from "./inventory";
import type { PlanDraft } from "./commit";
import type { Pt } from "./geometry";
import { hash14 } from "./identity";

export interface DraftResult {
  draft: PlanDraft;
  /** Leftover regions the engine kept in its ledger but that are not saved, with the engine's reason. */
  notSaved: { id: string; reason: string; usable_area_mm2: number }[];
  /** Problems that make the plan unsavable at all (nothing is returned in `draft.remnants` for these). */
  problems: string[];
}

const add = (a: Pt, b: Pt): Pt => [Math.round((a[0] + b[0]) * 1e4) / 1e4, Math.round((a[1] + b[1]) * 1e4) / 1e4];

export function planIdFor(fingerprint: string, includedPieceIds: readonly string[], designIds: readonly string[], settings: unknown): string {
  return `PLN-${hash14({ fingerprint, included: [...includedPieceIds].sort(), designs: designIds, settings })}`;
}

export function buildDraft(args: {
  plan: AllocationResponse;
  /** The pieces that were sent to the engine. */
  sent: readonly PlanningPiece[];
  fingerprint: string;
  planId: string;
  createdAt: string;
}): DraftResult {
  const { plan, sent, fingerprint, planId, createdAt } = args;
  const problems: string[] = [];
  const byId = new Map(plan.pieces.map((p) => [p.id, p]));
  const sentById = new Map(sent.map((p) => [p.piece_id, p]));
  const labelOf = (designId: string) => plan.products.find((p) => p.design_id === designId)?.label ?? designId;

  const rootOf = (p: AllocPiece): AllocPiece => {
    let cur = p;
    while (cur.parent_id !== null) cur = byId.get(cur.parent_id)!;
    return cur;
  };

  // cuts: one per piece of stock that an operation consumes (the roots the engine was given)
  const cuts: CutRecord[] = [];
  const roots = new Map<string, AllocPiece>();
  for (const op of plan.operations) {
    const root = rootOf(byId.get(op.piece_id)!);
    if (!roots.has(root.id)) roots.set(root.id, root);
  }
  for (const root of roots.values()) {
    const src = sentById.get(root.id);
    if (!src) { problems.push(`the engine cut ${root.id}, which was not part of the stock sent to it`); continue; }
    const ops = plan.operations.filter((o) => rootOf(byId.get(o.piece_id)!).id === root.id);
    cuts.push({
      record_version: REMNANT_RECORD_VERSION, piece_id: root.id, kind: src.kind, root_scrap_id: src.root_scrap_id, plan_id: planId,
      operation_ids: ops.map((o) => o.id), products: [...new Set(ops.map((o) => labelOf(o.design_id)))], saved_at: createdAt,
    });
  }

  const allocated = plan.products.filter((p) => p.allocated && p.design_id);
  const planRef = {
    plan_id: planId, created_at: createdAt, inventory_fingerprint: fingerprint,
    products: allocated.map((p) => ({ label: p.label, design_id: p.design_id as string })),
  };

  const remnants: RemnantRecord[] = [];
  const notSaved: DraftResult["notSaved"] = [];
  for (const leaf of plan.pieces) {
    if (leaf.parent_id === null || leaf.status === "consumed") continue;
    if (leaf.status === "ineligible") {
      notSaved.push({ id: leaf.id, reason: leaf.ineligible_reason ?? "not eligible", usable_area_mm2: leaf.usable_area_mm2 });
      continue;
    }
    const root = rootOf(leaf);
    const src = sentById.get(root.id);
    const cat = engineCategory(leaf.category);
    if (!src || !cat) { problems.push(`${leaf.id}: ${!src ? "its source piece was not sent to the engine" : `category ${leaf.category} is unknown`}`); continue; }
    const chain: string[] = [];
    const operations: string[] = [];
    for (let cur: AllocPiece | undefined = leaf; cur; cur = cur.parent_id === null ? undefined : byId.get(cur.parent_id)) {
      if (cur.parent_id !== null) operations.unshift(cur.produced_by ?? "?");
      if (cur.id !== leaf.id) chain.unshift(cur.id);
    }
    const originInRoot = add(src.origin_in_root_mm, leaf.origin_in_root_mm);
    const content = {
      root_scrap_id: src.root_scrap_id, source: root.id, chain, produced_by: leaf.produced_by, outline: leaf.outline_mm,
      excluded: leaf.excluded_regions_mm, origin: originInRoot, thickness: leaf.thickness_mm, category: cat, flute: leaf.flute_dir,
    };
    remnants.push({
      record_version: REMNANT_RECORD_VERSION,
      id: `RMN-${hash14(content)}`,
      // named from the ORIGINAL scrap id, never from the source remnant's name, so names do not nest across plans
      name: `Remnant of ${src.root_scrap_id} (${leaf.produced_by}, plan ${planId.slice(4, 10)})`,
      category: cat, thickness_mm: leaf.thickness_mm, flute_dir: leaf.flute_dir, length_mm: leaf.length_mm, width_mm: leaf.width_mm,
      outline_mm: leaf.outline_mm, excluded_regions_mm: leaf.excluded_regions_mm, usable_area_mm2: leaf.usable_area_mm2,
      lineage: {
        source_piece_id: root.id, root_scrap_id: src.root_scrap_id, chain, produced_by: leaf.produced_by ?? "op0", operations,
        origin_in_parent_mm: leaf.origin_in_parent_mm, origin_in_source_mm: leaf.origin_in_root_mm, origin_in_root_mm: originInRoot,
      },
      plan: planRef,
      measurement: { source: "derived_from_cut_layout", measured: false, note: leaf.measurement_source },
      saved_at: createdAt,
    });
  }
  return { draft: { plan_id: planId, fingerprint, remnants: problems.length ? [] : remnants, cuts: problems.length ? [] : cuts }, notSaved, problems };
}
