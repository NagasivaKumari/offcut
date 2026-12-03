/**
 * Scrap inventory repository backed by IndexedDB.
 *
 * Guarantees:
 * - Each scrap is an independent record with its own ID; records are never merged.
 * - A scrap and its image row are always written or deleted in one transaction,
 *   so deleting a scrap cannot leave an orphaned image.
 * - Rows read from the database are validated; malformed rows are counted in
 *   `invalid_count` and never returned.
 * - Reading or opening a scrap never changes it. Quantity and usage change only
 *   through `update`, which the caller invokes on explicit user action.
 */
import {
  STORE_CUTS,
  STORE_IMAGES,
  STORE_REMNANTS,
  STORE_SCRAPS,
  StorageError,
  reqToPromise,
  toStorageError,
  txDone,
} from "./db";
import { validateImageFile } from "./imageValidation";
import { parseStoredCut, parseStoredRemnant } from "./remnantTypes";
import { changedStockFields, scrapLock, type ScrapLock } from "./scrapLock";
import {
  LIMITS,
  explainInvalidScrap,
  generateScrapId,
  normaliseScrapInput,
  parseStoredScrap,
  validateScrapInput,
  type ImageMime,
  type ScrapInput,
  type ScrapRecord,
} from "./scrapTypes";

export interface StoredImageRow {
  scrap_id: string;
  mime: ImageMime;
  bytes: ArrayBuffer;
}

export interface ListResult {
  scraps: ScrapRecord[];
  /** Rows present in the database that failed validation and were skipped. */
  invalid_count: number;
  /** One short reason per skipped row, for example invalid stored geometry. */
  invalid_reasons?: string[];
}

export interface ScrapRepository {
  list(): Promise<ListResult>;
  get(id: string): Promise<ScrapRecord | null>;
  create(input: ScrapInput): Promise<ScrapRecord>;
  update(id: string, input: ScrapInput): Promise<ScrapRecord>;
  delete(id: string): Promise<void>;
  getImage(id: string): Promise<Blob | null>;
  setImage(id: string, file: File): Promise<ScrapRecord>;
  removeImage(id: string): Promise<ScrapRecord>;
  /** Records pieces as physically consumed. Call only after explicit user confirmation. */
  consume(usage: { scrap_id: string; count: number }[]): Promise<void>;
}

function assertValid(input: ScrapInput): ScrapInput {
  const errors = validateScrapInput(input);
  if (Object.keys(errors).length > 0) {
    throw new StorageError("validation", "Some fields are invalid.", errors as Record<string, string>);
  }
  return normaliseScrapInput(input);
}

export class IdbScrapRepository implements ScrapRepository {
  constructor(
    private readonly db: IDBDatabase,
    private readonly now: () => Date = () => new Date(),
    private readonly makeId: () => string = () => generateScrapId(),
  ) {}

  async list(): Promise<ListResult> {
    try {
      const tx = this.db.transaction(STORE_SCRAPS, "readonly");
      const rows = await reqToPromise(tx.objectStore(STORE_SCRAPS).getAll());
      const scraps: ScrapRecord[] = [];
      const reasons: string[] = [];
      for (const row of rows) {
        const parsed = parseStoredScrap(row);
        if (parsed) scraps.push(parsed);
        else reasons.push(explainInvalidScrap(row));
      }
      return { scraps, invalid_count: reasons.length, invalid_reasons: reasons };
    } catch (e) {
      throw toStorageError(e);
    }
  }

  async get(id: string): Promise<ScrapRecord | null> {
    try {
      const tx = this.db.transaction(STORE_SCRAPS, "readonly");
      const row = await reqToPromise(tx.objectStore(STORE_SCRAPS).get(id));
      return row === undefined ? null : parseStoredScrap(row);
    } catch (e) {
      throw toStorageError(e);
    }
  }

  async create(input: ScrapInput): Promise<ScrapRecord> {
    const clean = assertValid(input);
    try {
      const tx = this.db.transaction(STORE_SCRAPS, "readwrite");
      const store = tx.objectStore(STORE_SCRAPS);
      const done = txDone(tx);
      const count = await reqToPromise(store.count());
      if (count >= LIMITS.MAX_SCRAPS) {
        tx.abort();
        await done.catch(() => undefined);
        throw new StorageError("limit", `You can store at most ${LIMITS.MAX_SCRAPS} scraps. Delete some to add more.`);
      }
      let id = this.makeId();
      for (let attempt = 0; (await reqToPromise(store.getKey(id))) !== undefined; attempt++) {
        if (attempt >= 20) throw new StorageError("unknown", "Could not allocate a unique scrap ID.");
        id = this.makeId();
      }
      const ts = this.now().toISOString();
      const record: ScrapRecord = {
        ...clean,
        description: clean.description ?? "",
        used_quantity: 0,
        id,
        image: null,
        created_at: ts,
        updated_at: ts,
        origin: "user",
      };
      store.add(record);
      await done;
      return record;
    } catch (e) {
      throw toStorageError(e);
    }
  }

  async update(id: string, input: ScrapInput): Promise<ScrapRecord> {
    const clean = assertValid(input);
    try {
      const tx = this.db.transaction([STORE_SCRAPS, STORE_CUTS, STORE_REMNANTS], "readwrite");
      const store = tx.objectStore(STORE_SCRAPS);
      const done = txDone(tx);
      const existing = parseStoredScrap(await reqToPromise(store.get(id)));
      if (!existing) {
        tx.abort();
        await done.catch(() => undefined);
        throw new StorageError("not_found", `Scrap ${id} was not found.`);
      }
      // A scrap that saved plans or remnants refer to may only change what does not describe the stock (name, notes, ...).
      const lock = await this.lockIn(tx, id);
      const changed = lock.locked ? changedStockFields(existing, clean) : [];
      if (changed.length > 0) {
        tx.abort();
        await done.catch(() => undefined);
        throw new StorageError("locked", `${lock.reason} Not changed: ${changed.join(", ")}.`);
      }
      // geometry keys are replaced, not merged: removing a shape from the form must remove it from the record
      const { outline_mm: _o, holes_mm: _h, damage_mm: _d, flute_dir: _f, ...kept } = existing;
      void _o; void _h; void _d; void _f;
      const next: ScrapRecord = {
        ...kept,
        ...clean,
        description: clean.description ?? existing.description,
        used_quantity: Math.min(existing.used_quantity, clean.quantity),
        updated_at: this.now().toISOString(),
      };
      store.put(next);
      await done;
      return next;
    } catch (e) {
      throw toStorageError(e);
    }
  }

  /** Whether saved plans or remnants refer to this scrap. Read in the caller's transaction, so the answer is current at the moment of the write. */
  private async lockIn(tx: IDBTransaction, id: string): Promise<ScrapLock> {
    const cutsRaw = (await reqToPromise(tx.objectStore(STORE_CUTS).getAll())) as unknown[];
    const remRaw = (await reqToPromise(tx.objectStore(STORE_REMNANTS).getAll())) as unknown[];
    const cuts = cutsRaw.map(parseStoredCut);
    const rems = remRaw.map(parseStoredRemnant);
    const unreadable = cuts.filter((c) => c === null).length + rems.filter((r) => r === null).length;
    return scrapLock(id, cuts.filter((c) => c !== null), rems.filter((r) => r !== null), unreadable);
  }

  /** Why this scrap is locked, or null. For the interface; the repository enforces it again inside every write. */
  async lock(id: string): Promise<ScrapLock> {
    try {
      const tx = this.db.transaction([STORE_CUTS, STORE_REMNANTS], "readonly");
      const lock = await this.lockIn(tx, id);
      await txDone(tx);
      return lock;
    } catch (e) {
      throw toStorageError(e);
    }
  }

  async delete(id: string): Promise<void> {
    try {
      const tx = this.db.transaction([STORE_SCRAPS, STORE_IMAGES, STORE_CUTS, STORE_REMNANTS], "readwrite");
      const done = txDone(tx);
      const lock = await this.lockIn(tx, id);
      if (lock.locked) {
        tx.abort();
        await done.catch(() => undefined);
        throw new StorageError("locked", `This scrap cannot be deleted. ${lock.reason}`);
      }
      tx.objectStore(STORE_SCRAPS).delete(id);
      tx.objectStore(STORE_IMAGES).delete(id);
      await done;
    } catch (e) {
      throw toStorageError(e);
    }
  }

  async getImage(id: string): Promise<Blob | null> {
    try {
      const tx = this.db.transaction(STORE_IMAGES, "readonly");
      const row = (await reqToPromise(tx.objectStore(STORE_IMAGES).get(id))) as StoredImageRow | undefined;
      if (!row || !(row.bytes instanceof ArrayBuffer)) return null;
      return new Blob([row.bytes], { type: row.mime });
    } catch (e) {
      throw toStorageError(e);
    }
  }

  async setImage(id: string, file: File): Promise<ScrapRecord> {
    // Validate and read fully before opening the transaction: an IndexedDB
    // transaction auto-commits if awaited work leaves the IDB event loop.
    const check = await validateImageFile(file);
    if (!check.ok) throw new StorageError("invalid_image", check.message);
    let bytes: ArrayBuffer;
    try {
      bytes = await file.arrayBuffer();
    } catch {
      throw new StorageError("invalid_image", "The file could not be read.");
    }
    try {
      const tx = this.db.transaction([STORE_SCRAPS, STORE_IMAGES], "readwrite");
      const scraps = tx.objectStore(STORE_SCRAPS);
      const done = txDone(tx);
      const existing = parseStoredScrap(await reqToPromise(scraps.get(id)));
      if (!existing) {
        tx.abort();
        await done.catch(() => undefined);
        throw new StorageError("not_found", `Scrap ${id} was not found.`);
      }
      const ts = this.now().toISOString();
      const next: ScrapRecord = {
        ...existing,
        image: { mime: check.mime, size_bytes: bytes.byteLength, file_name: file.name, updated_at: ts },
        updated_at: ts,
      };
      const row: StoredImageRow = { scrap_id: id, mime: check.mime, bytes };
      tx.objectStore(STORE_IMAGES).put(row);
      scraps.put(next);
      await done;
      return next;
    } catch (e) {
      throw toStorageError(e);
    }
  }

  async consume(usage: { scrap_id: string; count: number }[]): Promise<void> {
    try {
      const tx = this.db.transaction(STORE_SCRAPS, "readwrite");
      const store = tx.objectStore(STORE_SCRAPS);
      const done = txDone(tx);
      const ts = this.now().toISOString();
      for (const { scrap_id, count } of usage) {
        if (!Number.isInteger(count) || count <= 0) continue;
        const existing = parseStoredScrap(await reqToPromise(store.get(scrap_id)));
        if (!existing) continue; // deleted since the layout was made: nothing to consume
        store.put({
          ...existing,
          used_quantity: Math.min(existing.quantity, existing.used_quantity + count),
          updated_at: ts,
        });
      }
      await done;
    } catch (e) {
      throw toStorageError(e);
    }
  }

  async removeImage(id: string): Promise<ScrapRecord> {
    try {
      const tx = this.db.transaction([STORE_SCRAPS, STORE_IMAGES], "readwrite");
      const scraps = tx.objectStore(STORE_SCRAPS);
      const done = txDone(tx);
      const existing = parseStoredScrap(await reqToPromise(scraps.get(id)));
      if (!existing) {
        tx.abort();
        await done.catch(() => undefined);
        throw new StorageError("not_found", `Scrap ${id} was not found.`);
      }
      const next: ScrapRecord = { ...existing, image: null, updated_at: this.now().toISOString() };
      tx.objectStore(STORE_IMAGES).delete(id);
      scraps.put(next);
      await done;
      return next;
    } catch (e) {
      throw toStorageError(e);
    }
  }
}
