/**
 * When may a scrap be changed or deleted?
 *
 * A saved production plan records, by the scrap's id, which of its pieces were cut and which remnants descend from it. Changing the
 * material, the size, the thickness, the quantity, the shape or the grain of such a scrap would rewrite history: the remnants and cut
 * records would describe stock that no longer matches. Deleting it would orphan them. So a scrap with any lineage is LOCKED:
 *  - its name, material type, condition, description and notes can still be edited (they do not describe the stock);
 *  - everything that describes the stock is read-only;
 *  - it cannot be deleted.
 * If a saved record cannot be read, the lock applies too: an unreadable record could be the one that names this scrap.
 *
 * Pure function. The repository calls it inside the same transaction as the write, so a plan saved a moment ago cannot be missed.
 */
import type { CutRecord, RemnantRecord } from "./remnantTypes";
import type { ScrapInput, ScrapRecord } from "./scrapTypes";

export interface ScrapLock {
  locked: boolean;
  reason: string | null;
  cut_pieces: number;
  remnants: number;
}

export function scrapLock(scrapId: string, cuts: readonly CutRecord[], remnants: readonly RemnantRecord[], unreadable = 0): ScrapLock {
  const c = cuts.filter((x) => x.root_scrap_id === scrapId);
  const r = remnants.filter((x) => x.lineage.root_scrap_id === scrapId);
  const plans = [...new Set(c.map((x) => x.plan_id))];
  if (c.length || r.length) {
    return {
      locked: true, cut_pieces: c.length, remnants: r.length,
      reason: `${c.length} piece(s) of this scrap were cut in saved production plan(s) ${plans.slice(0, 3).join(", ")}${plans.length > 3 ? "…" : ""}, and ${r.length} saved remnant(s) descend from it. ` +
        "Its material, size, thickness, quantity, shape and grain are locked so that the plans and remnants stay true, and it cannot be deleted.",
    };
  }
  if (unreadable > 0) {
    return { locked: true, cut_pieces: 0, remnants: 0, reason: `${unreadable} saved plan record(s) could not be read, so Offcut cannot confirm that no piece of this scrap was cut. Its stock details are locked and it cannot be deleted until that is resolved.` };
  }
  return { locked: false, reason: null, cut_pieces: 0, remnants: 0 };
}

/** The fields that describe the stock itself. Editing any of them on a locked scrap is refused. */
export const STOCK_FIELDS = ["category", "length_mm", "width_mm", "thickness_mm", "quantity", "outline_mm", "holes_mm", "damage_mm", "flute_dir"] as const;

const canon = (v: unknown): string => JSON.stringify(v ?? null);
const norm = (rec: Partial<ScrapRecord> | ScrapInput, k: (typeof STOCK_FIELDS)[number]): string => {
  const v = (rec as Record<string, unknown>)[k];
  return canon(k === "holes_mm" || k === "damage_mm" ? v ?? [] : v ?? null);
};

/** Which stock-describing fields would this edit change? */
export function changedStockFields(existing: ScrapRecord, next: ScrapInput): string[] {
  return STOCK_FIELDS.filter((k) => norm(existing, k) !== norm(next, k));
}
