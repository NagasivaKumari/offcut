/**
 * IndexedDB access for Offcut's browser-only persistence. This is the single
 * authoritative store for all user data.
 *
 * Database "offcut":
 *   version 1
 *     scraps    keyPath "id"        ScrapRecord (includes image metadata, no bytes)
 *     images    keyPath "scrap_id"  StoredImageRow (image bytes as ArrayBuffer)
 *     meta      keyPath "key"       bookkeeping: migration flags, preferences
 *   version 2 (adds, never removes)
 *     projects  keyPath "id"        ProjectRecord
 *     activity  keyPath "id"        ActivityEvent, index "at"
 *   version 3 (adds, never removes)
 *     remnants  keyPath "id"        RemnantRecord: leftover material derived from a saved production plan, with its lineage
 *     cuts      keyPath "piece_id"  CutRecord: a piece of stock (a scrap piece or a saved remnant) that a saved plan consumed
 *               Neither store is ever edited or deleted by the app. Scraps are never modified by saving a plan.
 *
 * Upgrades only create missing stores. No store or record is ever deleted by
 * an upgrade, so opening an older or partially created database is safe.
 * Schema-1 scrap rows are read with defaults for the fields added later.
 *
 * Data is specific to this browser profile and origin. It is lost if the user
 * clears site data. There is no sync and no server copy.
 */

export const DB_NAME = "offcut";
export const DB_VERSION = 3;
export const STORE_SCRAPS = "scraps";
export const STORE_IMAGES = "images";
export const STORE_META = "meta";
export const STORE_PROJECTS = "projects";
export const STORE_ACTIVITY = "activity";
export const STORE_REMNANTS = "remnants";
export const STORE_CUTS = "cuts";
/** Written only by an interim build that kept photos in a separate store. Read once, never deleted. */
export const STORE_INTERIM_IMAGES = "scrap-images";

export type StorageErrorCode =
  | "unavailable"
  | "quota"
  | "not_found"
  | "validation"
  | "limit"
  | "invalid_image"
  | "locked"
  | "unknown";

export class StorageError extends Error {
  readonly code: StorageErrorCode;
  readonly fieldErrors?: Record<string, string>;
  constructor(code: StorageErrorCode, message: string, fieldErrors?: Record<string, string>) {
    super(message);
    this.name = "StorageError";
    this.code = code;
    this.fieldErrors = fieldErrors;
  }
}

/** Converts any thrown value into a StorageError with a user-presentable message. */
export function toStorageError(e: unknown): StorageError {
  if (e instanceof StorageError) return e;
  const name = typeof e === "object" && e !== null && "name" in e ? String((e as { name: unknown }).name) : "";
  if (name === "QuotaExceededError") {
    return new StorageError("quota", "Browser storage is full. Delete some scraps or images and try again.");
  }
  return new StorageError("unknown", "Browser storage failed unexpectedly. Reload the page and try again.");
}

export function reqToPromise<T>(req: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

/** Resolves when the transaction has committed; rejects if it aborts. */
export function txDone(tx: IDBTransaction): Promise<void> {
  const p = new Promise<void>((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onabort = () => reject(tx.error ?? new DOMException("Transaction aborted", "AbortError"));
    tx.onerror = () => reject(tx.error);
  });
  // Callers may throw before awaiting `p`; this prevents an unhandled-rejection
  // report while still letting a later `await p` observe the rejection.
  p.catch(() => undefined);
  return p;
}

/**
 * Opens (and if necessary creates) the database.
 * `factory` is injectable so tests can supply their own IDBFactory.
 */
export function openOffcutDb(factory: IDBFactory | undefined = globalThis.indexedDB): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    if (!factory) {
      reject(new StorageError("unavailable", "This browser does not support IndexedDB, so scraps cannot be saved."));
      return;
    }
    let req: IDBOpenDBRequest;
    try {
      req = factory.open(DB_NAME, DB_VERSION);
    } catch {
      reject(new StorageError("unavailable", "Browser storage is unavailable (private mode or blocked by settings)."));
      return;
    }
    req.onupgradeneeded = () => {
      const db = req.result;
      const has = (name: string) => db.objectStoreNames.contains(name);
      if (!has(STORE_SCRAPS)) db.createObjectStore(STORE_SCRAPS, { keyPath: "id" });
      if (!has(STORE_IMAGES)) db.createObjectStore(STORE_IMAGES, { keyPath: "scrap_id" });
      if (!has(STORE_META)) db.createObjectStore(STORE_META, { keyPath: "key" });
      if (!has(STORE_PROJECTS)) db.createObjectStore(STORE_PROJECTS, { keyPath: "id" });
      if (!has(STORE_ACTIVITY)) db.createObjectStore(STORE_ACTIVITY, { keyPath: "id" }).createIndex("at", "at");
      if (!has(STORE_REMNANTS)) db.createObjectStore(STORE_REMNANTS, { keyPath: "id" });
      if (!has(STORE_CUTS)) db.createObjectStore(STORE_CUTS, { keyPath: "piece_id" });
    };
    req.onsuccess = () => {
      const db = req.result;
      // Another tab opening a newer version asks us to close; reload to pick it up.
      db.onversionchange = () => db.close();
      resolve(db);
    };
    req.onerror = () =>
      reject(new StorageError("unavailable", "Browser storage could not be opened. Check that site data is allowed."));
    req.onblocked = () =>
      reject(new StorageError("unavailable", "Browser storage is blocked by another open Offcut tab. Close it and retry."));
  });
}
