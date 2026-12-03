/**
 * One-time, non-destructive import of data written by an interim build that
 * kept scraps, projects and activity in localStorage (`offcut.scraps`,
 * `offcut.projects`, `offcut.activity`) and photos in an IndexedDB store
 * named `scrap-images`.
 *
 * - Everything, including the "done" flag, is written in ONE transaction, so
 *   a failure leaves no partial import and the next load retries.
 * - Source keys and the `scrap-images` store are never modified or deleted.
 * - Each record is converted, then re-validated with the current parsers;
 *   anything that does not convert cleanly is skipped and counted.
 * - Imported projects keep name, notes, design, scraps, settings and history.
 *   Their stored check is dropped (it used an older engine contract), so they
 *   reopen as "Material selected" and must be re-checked.
 */

import { isNum, isRec, isStr } from "../guards";
import { parseActivity, type ActivityEvent } from "./activityRepository";
import {
  STORE_ACTIVITY, STORE_IMAGES, STORE_INTERIM_IMAGES, STORE_META, STORE_PROJECTS, STORE_SCRAPS,
  reqToPromise, toStorageError, txDone,
} from "./db";
import { sniffImageMime } from "./imageValidation";
import { parseStoredProject, type ProjectRecord } from "./projectTypes";
import type { StoredImageRow } from "./scrapRepository";
import { generateScrapId, parseStoredScrap, type MaterialCategory, type MaterialCondition, type ScrapRecord } from "./scrapTypes";

export const INTERIM_FLAG_KEY = "interim_localstorage_v1_migrated";
export const INTERIM_KEYS = { scraps: "offcut.scraps", projects: "offcut.projects", activity: "offcut.activity" } as const;

const CATEGORY_MAP: Record<string, MaterialCategory> = {
  "Cardboard": "cardboard", "Corrugated cardboard": "corrugated_cardboard", "Plywood": "plywood", "MDF": "mdf",
  "Acrylic": "acrylic", "Foam board": "foam_board", "Plastic": "plastic", "Other": "other",
};
const CONDITION_MAP: Record<string, MaterialCondition> = { new: "new", good: "good", fair: "fair", poor: "damaged" };
const DESIGN_MAP: Record<string, string> = { phone_stand: "phone-stand" };

export interface InterimResult {
  status: "migrated" | "already_done" | "nothing_to_migrate";
  scraps: number;
  images: number;
  projects: number;
  activity: number;
  skipped: number;
}

/** Reads the `data` array of a `{version: 1, data: [...]}` envelope, or [] if absent or malformed. */
export function readEnvelope(raw: string | null): unknown[] {
  if (!raw) return [];
  try {
    const env: unknown = JSON.parse(raw);
    return isRec(env) && env.version === 1 && Array.isArray(env.data) ? env.data : [];
  } catch {
    return [];
  }
}

/** Converts one interim scrap into a current record, or null when it cannot be converted safely. */
export function convertInterimScrap(raw: unknown, newId: string): ScrapRecord | null {
  if (!isRec(raw) || !isStr(raw.createdAt) || !isStr(raw.updatedAt)) return null;
  const category = isStr(raw.category) ? CATEGORY_MAP[raw.category] : undefined;
  const condition = isStr(raw.condition) ? CONDITION_MAP[raw.condition] : undefined;
  if (!category || !condition) return null;
  const qty = raw.quantity;
  const used = isNum(raw.usedQuantity) ? raw.usedQuantity : 0;
  const materialType = isStr(raw.materialType) && raw.materialType.trim() ? raw.materialType.trim() : "Unspecified";
  const code = isStr(raw.code) ? raw.code : "";
  const notes = [isStr(raw.notes) ? raw.notes : "", code ? `Imported from an earlier Offcut version (was ${code}).` : ""]
    .filter(Boolean).join("\n");
  return parseStoredScrap({
    id: newId,
    name: isStr(raw.name) && raw.name.trim() ? raw.name.trim().slice(0, 80) : "Imported scrap",
    category,
    material_type: materialType.slice(0, 60),
    length_mm: raw.lengthMm,
    width_mm: raw.widthMm,
    thickness_mm: raw.thicknessMm === undefined ? null : raw.thicknessMm,
    quantity: qty,
    used_quantity: used,
    condition,
    notes: notes.slice(0, 1000),
    description: isStr(raw.description) ? raw.description.slice(0, 1000) : "",
    image: null,
    created_at: raw.createdAt,
    updated_at: raw.updatedAt,
    origin: "interim_migration",
  });
}

/** Converts one interim project; scrap IDs are remapped and the old-contract check is dropped. */
export function convertInterimProject(raw: unknown, idMap: Map<string, string>, importedAt: string): ProjectRecord | null {
  if (!isRec(raw) || !isRec(raw.settings) || !Array.isArray(raw.scrapIds) || !Array.isArray(raw.history)) return null;
  const designId = isStr(raw.designId) ? DESIGN_MAP[raw.designId] ?? raw.designId : "";
  const consumed = Array.isArray(raw.consumed) ? raw.consumed : [];
  return parseStoredProject({
    id: raw.id,
    name: raw.name,
    notes: raw.notes,
    design_id: designId,
    scrap_ids: raw.scrapIds.filter(isStr).map((id) => idMap.get(id)).filter(isStr),
    settings: raw.settings,
    check: null,
    fabrication_started_at: raw.fabricationStartedAt ?? null,
    completed_at: raw.completedAt ?? null,
    consumed: consumed
      .filter((u): u is Record<string, unknown> => isRec(u) && isStr(u.scrapId) && isNum(u.count))
      .map((u) => ({ scrap_id: idMap.get(u.scrapId as string) ?? (u.scrapId as string), count: u.count as number })),
    history: [...raw.history, { at: importedAt, text: "Imported from an earlier Offcut version; re-check the layout" }],
    created_at: raw.createdAt,
    updated_at: raw.updatedAt,
  });
}

async function readInterimImages(db: IDBDatabase, ids: string[]): Promise<Map<string, Blob>> {
  const out = new Map<string, Blob>();
  if (!db.objectStoreNames.contains(STORE_INTERIM_IMAGES) || ids.length === 0) return out;
  const tx = db.transaction(STORE_INTERIM_IMAGES, "readonly");
  const store = tx.objectStore(STORE_INTERIM_IMAGES);
  for (const id of ids) {
    const v: unknown = await reqToPromise(store.get(id));
    if (v instanceof Blob) out.set(id, v);
  }
  return out;
}

export async function migrateInterimData(
  db: IDBDatabase,
  storage: Pick<Storage, "getItem"> | null = typeof localStorage === "undefined" ? null : localStorage,
  now: () => Date = () => new Date(),
  makeId: () => string = () => generateScrapId(),
): Promise<InterimResult> {
  const none: InterimResult = { status: "nothing_to_migrate", scraps: 0, images: 0, projects: 0, activity: 0, skipped: 0 };
  try {
    {
      const tx = db.transaction(STORE_META, "readonly");
      if ((await reqToPromise(tx.objectStore(STORE_META).get(INTERIM_FLAG_KEY))) !== undefined) {
        return { ...none, status: "already_done" };
      }
    }
    const read = (key: string) => {
      try {
        return storage ? storage.getItem(key) : null;
      } catch {
        return null;
      }
    };
    const rawScraps = readEnvelope(read(INTERIM_KEYS.scraps));
    const rawProjects = readEnvelope(read(INTERIM_KEYS.projects));
    const rawActivity = readEnvelope(read(INTERIM_KEYS.activity));
    if (!rawScraps.length && !rawProjects.length && !rawActivity.length) return none;

    const ts = now().toISOString();
    const idMap = new Map<string, string>();
    const scraps: ScrapRecord[] = [];
    let skipped = 0;
    for (const raw of rawScraps) {
      let id = makeId();
      while ([...idMap.values()].includes(id)) id = makeId();
      const rec = convertInterimScrap(raw, id);
      if (!rec || !isRec(raw) || !isStr(raw.id)) {
        skipped++;
        continue;
      }
      idMap.set(raw.id, rec.id);
      scraps.push(rec);
    }

    // Read photo bytes before opening the write transaction (it would auto-commit on await)
    const blobs = await readInterimImages(db, [...idMap.keys()]);
    const images: StoredImageRow[] = [];
    for (const [oldId, blob] of blobs) {
      const bytes = await blob.arrayBuffer();
      const mime = sniffImageMime(new Uint8Array(bytes.slice(0, 12)));
      const newId = idMap.get(oldId);
      const rec = scraps.find((s) => s.id === newId);
      if (!mime || !rec) {
        skipped++;
        continue;
      }
      images.push({ scrap_id: rec.id, mime, bytes });
      rec.image = { mime, size_bytes: bytes.byteLength, file_name: "imported-photo", updated_at: ts };
    }

    const projects = rawProjects.map((p) => convertInterimProject(p, idMap, ts));
    skipped += projects.filter((p) => p === null).length;
    const activity = rawActivity.map(parseActivity).filter((e): e is ActivityEvent => e !== null);
    skipped += rawActivity.length - activity.length;

    const tx = db.transaction([STORE_META, STORE_SCRAPS, STORE_IMAGES, STORE_PROJECTS, STORE_ACTIVITY], "readwrite");
    const done = txDone(tx);
    const meta = tx.objectStore(STORE_META);
    if ((await reqToPromise(meta.get(INTERIM_FLAG_KEY))) !== undefined) {
      tx.abort();
      await done.catch(() => undefined);
      return { ...none, status: "already_done" };
    }
    for (const s of scraps) tx.objectStore(STORE_SCRAPS).put(s);
    for (const i of images) tx.objectStore(STORE_IMAGES).put(i);
    const projectStore = tx.objectStore(STORE_PROJECTS);
    let projectCount = 0;
    for (const p of projects) {
      if (!p) continue;
      // Never overwrite a project that already exists in the database
      if ((await reqToPromise(projectStore.getKey(p.id))) === undefined) {
        projectStore.add(p);
        projectCount++;
      } else skipped++;
    }
    const activityStore = tx.objectStore(STORE_ACTIVITY);
    let activityCount = 0;
    for (const a of activity) {
      if ((await reqToPromise(activityStore.getKey(a.id))) === undefined) {
        activityStore.add(a);
        activityCount++;
      }
    }
    meta.put({ key: INTERIM_FLAG_KEY, at: ts, scraps: scraps.length, images: images.length, projects: projectCount, skipped });
    await done;
    return { status: "migrated", scraps: scraps.length, images: images.length, projects: projectCount, activity: activityCount, skipped };
  } catch (e) {
    throw toStorageError(e);
  }
}
