/** Activity log of real user events in the `activity` store, newest first, capped at 200 entries. */

import { isNullableStr, isRec, isStr } from "../guards";
import { STORE_ACTIVITY, reqToPromise, toStorageError, txDone } from "./db";

export const ACTIVITY_MAX = 200;

export type ActivityType =
  | "scrap_added" | "scrap_updated" | "scrap_deleted" | "image_added" | "image_removed"
  | "design_selected" | "compatibility_checked" | "project_saved" | "project_deleted"
  | "fabrication_started" | "fabrication_confirmed" | "data_migrated";

const TYPES: readonly ActivityType[] = [
  "scrap_added", "scrap_updated", "scrap_deleted", "image_added", "image_removed", "design_selected",
  "compatibility_checked", "project_saved", "project_deleted", "fabrication_started", "fabrication_confirmed",
  "data_migrated",
];

export interface ActivityEvent { id: string; at: string; type: ActivityType; text: string; href: string | null }

export function parseActivity(v: unknown): ActivityEvent | null {
  return isRec(v) && isStr(v.id) && isStr(v.at) && TYPES.includes(v.type as ActivityType) && isStr(v.text) && isNullableStr(v.href)
    ? (v as unknown as ActivityEvent)
    : null;
}

export class IdbActivityRepository {
  constructor(private readonly db: IDBDatabase, private readonly now: () => Date = () => new Date()) {}

  async list(limit = ACTIVITY_MAX): Promise<ActivityEvent[]> {
    try {
      const tx = this.db.transaction(STORE_ACTIVITY, "readonly");
      const rows = await reqToPromise(tx.objectStore(STORE_ACTIVITY).index("at").getAll());
      return rows.map(parseActivity).filter((e): e is ActivityEvent => e !== null).reverse().slice(0, limit);
    } catch (e) {
      throw toStorageError(e);
    }
  }

  /** Appends an event and trims the oldest beyond the cap. Never throws: logging must not break a user action. */
  async log(type: ActivityType, text: string, href: string | null = null): Promise<void> {
    try {
      const tx = this.db.transaction(STORE_ACTIVITY, "readwrite");
      const store = tx.objectStore(STORE_ACTIVITY);
      const done = txDone(tx);
      store.add({ id: crypto.randomUUID(), at: this.now().toISOString(), type, text, href });
      const keys = await reqToPromise(store.index("at").getAllKeys());
      for (const key of keys.slice(0, Math.max(0, keys.length - ACTIVITY_MAX))) store.delete(key);
      await done;
    } catch {
      // Activity is informational; a failed write is not surfaced
    }
  }
}
