/** Default layout settings for new checks, stored under one key in the `meta` store. */

import type { PlanSettings } from "../api";
import { isNum, isNumArr, isRec } from "../guards";
import { STORE_META, reqToPromise, toStorageError, txDone } from "./db";

const PREF_KEY = "preferences";

export const ROTATIONS = [0, 90, 180, 270] as const;

export const DEFAULT_SETTINGS: PlanSettings = { clearance_mm: 3, edge_margin_mm: 5, rotations: [...ROTATIONS] };

/** Mirrors backend PlanSettings limits (backend/offcut/models.py). */
export function validateSettings(s: PlanSettings): string | undefined {
  if (!(s.clearance_mm >= 0 && s.clearance_mm <= 50)) return "Clearance must be between 0 and 50 mm.";
  if (!(s.edge_margin_mm >= 0 && s.edge_margin_mm <= 100)) return "Edge margin must be between 0 and 100 mm.";
  if (!s.rotations.length) return "Allow at least one rotation.";
  if (s.rotations.some((r) => !(ROTATIONS as readonly number[]).includes(r))) return "Rotations must be 0, 90, 180 or 270 degrees.";
  return undefined;
}

export function parseSettings(v: unknown): PlanSettings | null {
  if (!isRec(v) || !isNum(v.clearance_mm) || !isNum(v.edge_margin_mm) || !isNumArr(v.rotations)) return null;
  const s: PlanSettings = { clearance_mm: v.clearance_mm, edge_margin_mm: v.edge_margin_mm, rotations: v.rotations };
  return validateSettings(s) ? null : s;
}

export class IdbPreferences {
  constructor(private readonly db: IDBDatabase) {}

  async get(): Promise<PlanSettings> {
    try {
      const tx = this.db.transaction(STORE_META, "readonly");
      const row: unknown = await reqToPromise(tx.objectStore(STORE_META).get(PREF_KEY));
      return (isRec(row) && parseSettings(row.value)) || DEFAULT_SETTINGS;
    } catch (e) {
      throw toStorageError(e);
    }
  }

  async set(s: PlanSettings): Promise<void> {
    const err = validateSettings(s);
    if (err) throw new Error(err);
    try {
      const tx = this.db.transaction(STORE_META, "readwrite");
      tx.objectStore(STORE_META).put({ key: PREF_KEY, value: s });
      await txDone(tx);
    } catch (e) {
      throw toStorageError(e);
    }
  }
}
