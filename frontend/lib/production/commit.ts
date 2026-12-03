/**
 * The decision to save a plan's remnants, as a pure function of what is in storage right now and what the plan says.
 * The repository runs it inside one read-write transaction, so a refusal here means nothing was written.
 *
 * Refusals, most specific first: invalid (a remnant fails validation or its lineage is incoherent), duplicate (the same
 * remnant or the same plan was already saved), consumed (a piece this plan cuts was already cut), stale (the stock is not
 * what the plan was made from), limit. Original scraps are an input only: the decision has no way to change them.
 */
import { buildPlanningInventory, inventoryFingerprint } from "./inventory";
import { remnantProblems, MAX_CUTS, MAX_REMNANTS, type CutRecord, type RemnantRecord } from "../storage/remnantTypes";
import type { ScrapRecord } from "../storage/scrapTypes";

export interface PlanDraft {
  plan_id: string;
  /** Fingerprint of the full available stock the plan was made from. */
  fingerprint: string;
  remnants: RemnantRecord[];
  cuts: CutRecord[];
}

export interface StorageSnapshot {
  scraps: readonly ScrapRecord[];
  remnants: readonly RemnantRecord[];
  cuts: readonly CutRecord[];
}

export type RefusalCode = "empty" | "invalid" | "duplicate" | "consumed" | "stale" | "limit";
export type CommitDecision = { ok: true } | { ok: false; code: RefusalCode; message: string; details: string[] };

const refuse = (code: RefusalCode, message: string, details: string[] = []): CommitDecision => ({ ok: false, code, message, details });

export function decideCommit(snap: StorageSnapshot, draft: PlanDraft): CommitDecision {
  if (draft.cuts.length === 0) return refuse("empty", "Nothing is cut in this plan, so there is nothing to save.");

  const problems: string[] = [];
  const scrapIds = new Set(snap.scraps.map((s) => s.id));
  const cutIds = new Set(draft.cuts.map((c) => c.piece_id));
  const remnantIds = new Set(draft.remnants.map((r) => r.id));
  if (cutIds.size !== draft.cuts.length) problems.push("a piece is cut twice in this plan");
  if (remnantIds.size !== draft.remnants.length) problems.push("two remnants have the same id");
  for (const c of draft.cuts) {
    if (c.plan_id !== draft.plan_id) problems.push(`cut ${c.piece_id} belongs to another plan`);
    if (!scrapIds.has(c.root_scrap_id)) problems.push(`cut ${c.piece_id} names scrap ${c.root_scrap_id}, which is not in the inventory`);
  }
  for (const r of draft.remnants) {
    for (const p of remnantProblems(r)) problems.push(`${r.id}: ${p}`);
    if (r.plan.plan_id !== draft.plan_id) problems.push(`${r.id}: belongs to another plan`);
    if (!scrapIds.has(r.lineage.root_scrap_id)) problems.push(`${r.id}: its original scrap ${r.lineage.root_scrap_id} is not in the inventory`);
    if (!cutIds.has(r.lineage.source_piece_id)) problems.push(`${r.id}: its source piece ${r.lineage.source_piece_id} is not cut by this plan`);
    // a remnant must never be saved together with one of its own ancestors: that would count the same material twice
    for (const other of remnantIds) if (other !== r.id && r.lineage.chain.includes(other)) problems.push(`${r.id}: ${other} is its ancestor and is saved too`);
  }
  if (problems.length) return refuse("invalid", "This plan cannot be saved: a record failed validation.", problems);

  const have = new Set(snap.remnants.map((r) => r.id));
  const dupes = draft.remnants.filter((r) => have.has(r.id)).map((r) => r.id);
  if (dupes.length || snap.cuts.some((c) => c.plan_id === draft.plan_id)) {
    return refuse("duplicate", "This plan was already saved. Nothing was added.", dupes);
  }
  const already = draft.cuts.filter((c) => snap.cuts.some((x) => x.piece_id === c.piece_id)).map((c) => c.piece_id);
  if (already.length) return refuse("consumed", "A piece this plan cuts has already been cut in a saved plan. Plan again from the current stock.", already);

  const now = inventoryFingerprint(buildPlanningInventory(snap.scraps, snap.remnants, snap.cuts).pieces);
  if (now !== draft.fingerprint) {
    return refuse("stale", "The inventory changed since this plan was made (another tab, an edit or another saved plan). Nothing was saved. Plan again from the current stock.");
  }
  if (snap.remnants.length + draft.remnants.length > MAX_REMNANTS || snap.cuts.length + draft.cuts.length > MAX_CUTS) {
    return refuse("limit", `Browser storage keeps at most ${MAX_REMNANTS} remnants and ${MAX_CUTS} cut records.`);
  }
  return { ok: true };
}
