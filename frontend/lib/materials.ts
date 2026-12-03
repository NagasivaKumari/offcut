/** Converts inventory records into engine payloads. */

import type { MaterialPayload } from "./api";
import { engineCategory } from "./production/inventory";
import { availableQuantity, scrapEngineGeometry, type ScrapRecord } from "./storage/scrapTypes";

/** Backend limits (backend/offcut/models.py): quantity <= 100 per material, <= 50 sheets in total. */
export const MAX_QTY_PER_MATERIAL = 100;
export const MAX_SHEETS_TOTAL = 50;

export function toPayload(s: ScrapRecord, maxCopies: number): MaterialPayload {
  return {
    id: s.id,
    name: s.name,
    // the engine names the plastic category plastic_sheet; an unknown name is passed on so the engine reports it
    category: engineCategory(s.category) ?? s.category,
    length_mm: s.length_mm,
    width_mm: s.width_mm,
    thickness_mm: s.thickness_mm,
    quantity: Math.min(availableQuantity(s), maxCopies, MAX_QTY_PER_MATERIAL),
    // the real outline and every hole and damage region, never a bounding-box stand-in (absent for a plain rectangle)
    ...scrapEngineGeometry(s),
  };
}

/**
 * Payloads for the given IDs, in the given order, skipping missing or used-up
 * scraps. `maxCopies` is the number of parts in the design: more identical
 * copies of one scrap can never be used. The total is kept within the
 * backend's sheet limit.
 */
export function payloadsFor(ids: string[], scraps: ScrapRecord[], maxCopies: number): MaterialPayload[] {
  const out: MaterialPayload[] = [];
  let total = 0;
  for (const id of ids) {
    const s = scraps.find((x) => x.id === id);
    if (!s || availableQuantity(s) === 0) continue;
    const p = toPayload(s, Math.max(1, maxCopies));
    const qty = Math.min(p.quantity, MAX_SHEETS_TOTAL - total);
    if (qty <= 0) break;
    out.push({ ...p, quantity: qty });
    total += qty;
  }
  return out;
}
