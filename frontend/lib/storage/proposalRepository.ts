/**
 * The most recent proposal evaluation, kept in the `meta` store under one key so the
 * detail page can reopen an accepted proposal. No new object store, so no schema upgrade.
 * Every read is validated; anything that does not parse is treated as absent.
 */

import { isEvaluateResponse, type CompileOptions, type EvaluateResponse, type MaterialPayload, type PlanSettings } from "../api";
import { isArrOf, isNullableNum, isNum, isRec, isStr } from "../guards";
import { STORE_META, reqToPromise, toStorageError, txDone } from "./db";
import { convertV3Results, type LegacyConversion } from "./legacyBatch";
import { readStoredStages } from "./storedStages";
import { parseSettings } from "./preferences";

const BATCH_KEY = "proposal_batch";
/**
 * 4 (W1d): the compile options record the inventory revision the stock-class labels were read from.
 * 3: results name their schema (flat-sheet/1 or /2) and the compile options used; the response carries stock groups.
 *    Still read, in memory only and never rewritten: stage names before W1d milestone 4 (storedStages.ts) and, for rows
 *    written by W1c, flat-sheet/2 proposals with "T" slots (legacyBatch.ts).
 * 2: results carry stages, records and design sources. 1: the earlier "accepted" format.
 * Rows of version 1 and 2 read as absent and are replaced by the next check. Nothing is deleted.
 */
export const BATCH_VERSION = 4;
export const READABLE_VERSIONS = [3, 4] as const;

export type InventorySource = "scraps" | "demo";

/** What is written. Only version 4 is ever written. */
export interface SavedBatch {
  version: typeof BATCH_VERSION;
  saved_at: string;
  inventory: InventorySource;
  /** The exact materials the engine was given, so a reopened proposal is checked against the same inventory. */
  materials: MaterialPayload[];
  settings: PlanSettings;
  /** The options the check was run with. Resent unchanged for layout and cutting sheets, or the design ID will not match. */
  compile_options: CompileOptions | null;
  response: EvaluateResponse;
}

/** What is read: a saved batch of either readable version, with the in-memory reading of a version 3 row. */
export interface ProposalBatch extends Omit<SavedBatch, "version"> {
  version: (typeof READABLE_VERSIONS)[number];
  /**
   * Version 3 rows written by W1c only: how each flat-sheet/2 proposal reads under W1d, by result index. Never stored.
   * Null for version 4 rows and for version 3 rows already written by W1d (they carry an inventory revision).
   */
  legacy: Record<number, LegacyConversion> | null;
}

const isMaterial = (v: unknown): v is MaterialPayload =>
  isRec(v) && isStr(v.id) && isStr(v.name) && isStr(v.category) && isNum(v.length_mm) && isNum(v.width_mm) &&
  isNullableNum(v.thickness_mm) && isNum(v.quantity);

const isMinFeature = (x: unknown) => x === null || (isNum(x) && x >= 0.5 && x <= 20);

function parseCompileOptions(opts: unknown, version: 3 | 4): CompileOptions | null | undefined {
  if (opts === null) return null;
  if (!isRec(opts) || !isMinFeature(opts.min_feature_mm)) return undefined;
  if (version === 3) {
    // a version 3 row was written before revisions existed; any other key means it was not written by this app
    return Object.keys(opts).every((k) => k === "min_feature_mm") ? { min_feature_mm: opts.min_feature_mm as number | null } : undefined;
  }
  const rev = opts.inventory_revision;
  if (!(rev === null || rev === undefined || (isStr(rev) && /^inv-[0-9a-f]{12}$/.test(rev)))) return undefined;
  if (!Object.keys(opts).every((k) => k === "min_feature_mm" || k === "inventory_revision")) return undefined;
  return { min_feature_mm: opts.min_feature_mm as number | null, inventory_revision: (rev ?? null) as string | null };
}

export function parseBatch(v: unknown): ProposalBatch | null {
  if (!isRec(v) || (v.version !== 3 && v.version !== 4) || !isStr(v.saved_at)) return null;
  const version = v.version;
  if (v.inventory !== "scraps" && v.inventory !== "demo") return null;
  if (!isArrOf(v.materials, isMaterial) || v.materials.length === 0) return null;
  const settings = parseSettings(v.settings);
  // Version 3 rows saved before W1d milestone 4 name the removed assembly_checked rung; read them in memory.
  // Version 4 rows were written since milestone 5 and must already be in the current form.
  const response = version === 3 ? readStoredStages(v.response) : v.response;
  if (!settings || !isEvaluateResponse(response)) return null;
  const compile_options = parseCompileOptions(v.compile_options, version);
  if (compile_options === undefined) return null;
  // W1c never wrote an inventory revision; a version 3 row with one was written by W1d and needs no slot conversion
  const legacy = version === 3 && response.stock_groups.inventory_revision === undefined ? convertV3Results(response.results) : null;
  return { version, saved_at: v.saved_at, inventory: v.inventory, materials: v.materials, settings, compile_options, response, legacy };
}

export class IdbProposalRepository {
  constructor(private readonly db: IDBDatabase) {}

  async get(): Promise<ProposalBatch | null> {
    try {
      const tx = this.db.transaction(STORE_META, "readonly");
      const row: unknown = await reqToPromise(tx.objectStore(STORE_META).get(BATCH_KEY));
      return isRec(row) ? parseBatch(row.value) : null;
    } catch (e) {
      throw toStorageError(e);
    }
  }

  /** Writes a version 4 batch. Nothing read in memory (the reading of an older row) is ever written. */
  async set(batch: SavedBatch): Promise<void> {
    if (batch.version !== BATCH_VERSION) throw new Error("Only the current batch version is written.");
    const { version, saved_at, inventory, materials, settings, compile_options, response } = batch;
    try {
      const tx = this.db.transaction(STORE_META, "readwrite");
      tx.objectStore(STORE_META).put({ key: BATCH_KEY, value: { version, saved_at, inventory, materials, settings, compile_options, response } });
      await txDone(tx);
    } catch (e) {
      throw toStorageError(e);
    }
  }
}
