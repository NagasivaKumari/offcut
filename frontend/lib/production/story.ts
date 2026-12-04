/**
 * What the Production Plan result says at a glance, and the history of the material it used. Pure functions.
 *
 * Nothing here is stored or invented: the facts come from the engine's allocation response, and the history comes from the
 * remnant records already saved by earlier plans (their lineage and the plan that made them). Plans themselves are not stored.
 *
 * Limits: the history follows `lineage.source_piece_id` links between saved remnants. If an earlier record is missing or
 * unreadable the history stops there and says so. Remnant shapes are derived from cut layouts, not measured.
 */
import type { AllocPiece, AllocProduct, AllocationResponse } from "../allocationApi";
import type { RemnantRecord } from "../storage/remnantTypes";
import type { PlanningPiece } from "./inventory";
import { utilization } from "./view";

export interface UsedMaterial {
  piece_id: string;
  label: string;
  kind: PlanningPiece["kind"];
  usable_mm2: number;
}

export interface ResultFacts {
  /** Stock pieces this plan cut. */
  used: UsedMaterial[];
  /** Stock pieces sent to the engine and not cut. */
  uncut: number;
  products: AllocProduct[];
  allocated: number;
  /** Leftover regions the plan keeps as stock: count and usable area (derived, not measured). */
  kept_count: number;
  kept_mm2: number;
  /** Leftover too small or too complex to keep. */
  dropped_mm2: number;
}

export function resultFacts(plan: AllocationResponse, sent: readonly PlanningPiece[]): ResultFacts {
  const u = utilization(plan);
  const used = u.roots.filter((r) => r.touched).map((r) => {
    const s = sent.find((p) => p.piece_id === r.root_id);
    return { piece_id: r.root_id, label: s?.label ?? r.name, kind: s?.kind ?? "scrap_piece", usable_mm2: r.usable_mm2 } as UsedMaterial;
  });
  return {
    used, uncut: u.roots.filter((r) => !r.touched).length, products: plan.products,
    allocated: plan.products.filter((p) => p.allocated).length,
    kept_count: plan.pieces.filter((p) => p.parent_id !== null && p.status === "available").length,
    kept_mm2: u.total.remnant_mm2, dropped_mm2: u.total.ineligible_mm2,
  };
}

export type TrailKind = "scrap" | "earlier_plan" | "remnant" | "this_plan" | "leftover";

export interface TrailStage {
  key: string;
  kind: TrailKind;
  title: string;
  detail: string;
  /** A scrap id, remnant id or plan id when the stage is one of those. */
  id?: string;
}

export interface Trail {
  /** The stock piece this trail is about. */
  piece_id: string;
  stages: TrailStage[];
  /** True when the history could not be followed to the original scrap because a record is missing. */
  broken: boolean;
}

const cm2 = (mm2: number) => `${(mm2 / 100).toFixed(1)} cm²`;
const MAX_DEPTH = 12;

/**
 * One trail per stock piece the plan cut: original scrap, each earlier plan and the remnant it left, this plan, and the remnants this plan leaves.
 * @param remnants every saved remnant record (to follow the history of a saved remnant used as stock)
 * @param leftovers the remnant records this plan would save, or has saved
 */
export function buildTrails(plan: AllocationResponse, sent: readonly PlanningPiece[], remnants: readonly RemnantRecord[], leftovers: readonly RemnantRecord[]): Trail[] {
  const byId = new Map(plan.pieces.map((p) => [p.id, p]));
  const rootOf = (p: AllocPiece): string => p.root_id;
  const trails: Trail[] = [];
  for (const used of resultFacts(plan, sent).used) {
    const piece = sent.find((p) => p.piece_id === used.piece_id);
    const stages: TrailStage[] = [];
    let broken = false;

    // earlier plans, newest first while walking back
    const back: RemnantRecord[] = [];
    if (piece?.kind === "remnant") {
      let rec = remnants.find((r) => r.id === piece.piece_id);
      if (!rec) broken = true;
      while (rec && back.length < MAX_DEPTH) {
        back.push(rec);
        const parentId: string = rec.lineage.source_piece_id;
        if (!parentId.startsWith("RMN-")) break;
        rec = remnants.find((r) => r.id === parentId);
        if (!rec) broken = true;
      }
    }
    const scrapId = back.length > 0 ? back[back.length - 1].lineage.root_scrap_id : piece?.root_scrap_id ?? used.piece_id;
    stages.push({
      key: `scrap:${scrapId}`, kind: "scrap", id: scrapId, title: "Original scrap",
      detail: piece?.kind === "scrap_piece" ? `${piece.label} · ${cm2(used.usable_mm2)} usable` : "the scrap this material descends from",
    });
    for (const rec of [...back].reverse()) {
      // the id is shown once, from `id`; title and detail do not repeat it
      stages.push({ key: `plan:${rec.plan.plan_id}:${rec.id}`, kind: "earlier_plan", id: rec.plan.plan_id, title: "Earlier plan",
        detail: `cut ${rec.plan.products.map((p) => p.label).join(", ")}` });
      stages.push({ key: `rmn:${rec.id}`, kind: "remnant", id: rec.id, title: "Saved remnant", detail: `${cm2(rec.usable_area_mm2)} usable · derived, not measured` });
    }
    const labels = [...new Set(plan.operations.filter((o) => { const p = byId.get(o.piece_id); return p && rootOf(p) === used.piece_id; })
      .map((o) => plan.products.find((x) => x.design_id === o.design_id)?.label ?? o.design_id))];
    stages.push({ key: "this", kind: "this_plan", title: "This plan", detail: `cuts ${labels.join(", ") || "nothing"}` });
    const mine = leftovers.filter((r) => r.lineage.source_piece_id === used.piece_id);
    stages.push({
      key: "leftover", kind: "leftover", title: mine.length ? "Remnant left" : "No remnant kept",
      detail: mine.length ? mine.map((r) => `${r.id} · ${cm2(r.usable_area_mm2)} usable`).join("; ") + " · derived, not measured" : "nothing left is large and simple enough to keep as stock",
    });
    trails.push({ piece_id: used.piece_id, stages, broken });
  }
  return trails;
}
