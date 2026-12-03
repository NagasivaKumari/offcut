/**
 * One-time, non-destructive migration of legacy localStorage scraps
 * (`offcut_scraps_v1`) into the IndexedDB inventory.
 *
 * - All migrated records and the "done" flag are written in ONE transaction,
 *   so a failure leaves no partial migration and the next load retries.
 * - The legacy key is never modified or deleted.
 * - Legacy data had no thickness, material or name. Those are not invented:
 *   thickness is null, category "other", material type "Unspecified",
 *   condition "unknown". The user completes them by editing the scrap.
 * - Axis mapping: legacy width_mm -> length_mm (x), legacy height_mm -> width_mm (y).
 */
import { STORE_META, STORE_SCRAPS, reqToPromise, toStorageError, txDone } from "./db";
import { LEGACY_STORAGE_KEY, parseLegacyScraps } from "./legacy";
import { LIMITS, generateScrapId, type ScrapRecord } from "./scrapTypes";

export const MIGRATION_FLAG_KEY = "legacy_localstorage_v1_migrated";

export interface MigrationResult {
  status: "migrated" | "already_done" | "nothing_to_migrate";
  migrated: number;
  /** Legacy entries not migrated because they were malformed or over the scrap limit. */
  skipped: number;
}

export async function migrateLegacyScraps(
  db: IDBDatabase,
  storage: Pick<Storage, "getItem"> | null = typeof localStorage === "undefined" ? null : localStorage,
  now: () => Date = () => new Date(),
  makeId: () => string = () => generateScrapId(),
): Promise<MigrationResult> {
  try {
    let raw: string | null = null;
    try {
      raw = storage ? storage.getItem(LEGACY_STORAGE_KEY) : null;
    } catch {
      raw = null; // localStorage blocked: treat as no legacy data
    }
    const { scraps: legacy, invalid } = parseLegacyScraps(raw);

    const tx = db.transaction([STORE_META, STORE_SCRAPS], "readwrite");
    const meta = tx.objectStore(STORE_META);
    const store = tx.objectStore(STORE_SCRAPS);
    const done = txDone(tx);

    if ((await reqToPromise(meta.get(MIGRATION_FLAG_KEY))) !== undefined) {
      return { status: "already_done", migrated: 0, skipped: 0 };
    }

    const existing = await reqToPromise(store.count());
    const room = Math.max(0, LIMITS.MAX_SCRAPS - existing);
    const toMigrate = legacy.slice(0, room);
    const ts = now().toISOString();
    const usedIds = new Set<string>();

    for (let i = 0; i < toMigrate.length; i++) {
      const l = toMigrate[i];
      let id = makeId();
      while (usedIds.has(id) || (await reqToPromise(store.getKey(id))) !== undefined) id = makeId();
      usedIds.add(id);
      const record: ScrapRecord = {
        id,
        name: `Imported scrap ${i + 1}`,
        category: "other",
        material_type: "Unspecified",
        length_mm: l.width_mm,
        width_mm: l.height_mm,
        thickness_mm: null,
        quantity: 1,
        condition: "unknown",
        notes: "Imported from the earlier width/height-only list. Add the material and thickness.",
        description: "",
        used_quantity: 0,
        image: null,
        created_at: ts,
        updated_at: ts,
        origin: "legacy_migration",
      };
      store.add(record);
    }

    const skipped = invalid + (legacy.length - toMigrate.length);
    meta.put({ key: MIGRATION_FLAG_KEY, at: ts, migrated: toMigrate.length, skipped });
    await done;
    return {
      status: toMigrate.length > 0 ? "migrated" : "nothing_to_migrate",
      migrated: toMigrate.length,
      skipped,
    };
  } catch (e) {
    throw toStorageError(e);
  }
}
