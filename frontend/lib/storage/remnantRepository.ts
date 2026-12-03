/**
 * Saved remnants and the cut ledger, in the `remnants` and `cuts` stores (db.ts version 3).
 *
 * Saving a plan is ONE read-write transaction: it re-reads the scraps, the remnants and the cuts, asks `decideCommit`
 * (lib/production/commit.ts) whether the plan may be saved against what is stored right now, and only then adds the rows.
 * Two tabs cannot both save the same plan or cut the same piece, because IndexedDB runs overlapping read-write transactions
 * one after the other and the second one then sees the first one's rows.
 *
 * The scraps store is read, never written. Records are added, never edited or deleted. Every row read back is parsed;
 * a row that does not parse is counted and, when saving, makes the save refuse (an unreadable cut record could hide
 * a piece that was already cut).
 */
import { decideCommit, type PlanDraft, type RefusalCode } from "../production/commit";
import { STORE_CUTS, STORE_REMNANTS, STORE_SCRAPS, reqToPromise, StorageError, toStorageError, txDone } from "./db";
import { parseStoredCut, parseStoredRemnant, type CutRecord, type RemnantRecord } from "./remnantTypes";
import { parseStoredScrap, type ScrapRecord } from "./scrapTypes";

export interface RemnantList {
  remnants: RemnantRecord[];
  cuts: CutRecord[];
  /** Rows that did not parse. They are ignored for display and make saving refuse. */
  unreadable: number;
}

export type CommitResult =
  | { ok: true; saved_remnants: number; saved_cuts: number }
  | { ok: false; code: RefusalCode; message: string; details: string[] };

async function readAll<T>(store: IDBObjectStore, parse: (raw: unknown) => T | null): Promise<{ rows: T[]; unreadable: number }> {
  const raw = (await reqToPromise(store.getAll())) as unknown[];
  const rows: T[] = [];
  let unreadable = 0;
  for (const r of raw) {
    const p = parse(r);
    if (p) rows.push(p);
    else unreadable++;
  }
  return { rows, unreadable };
}

export class IdbRemnantRepository {
  constructor(private readonly db: IDBDatabase) {}

  async list(): Promise<RemnantList> {
    try {
      const tx = this.db.transaction([STORE_REMNANTS, STORE_CUTS], "readonly");
      const [rem, cut] = await Promise.all([readAll(tx.objectStore(STORE_REMNANTS), parseStoredRemnant), readAll(tx.objectStore(STORE_CUTS), parseStoredCut)]);
      await txDone(tx);
      const byTime = <T extends { saved_at: string }>(a: T, b: T) => a.saved_at.localeCompare(b.saved_at);
      return { remnants: rem.rows.sort(byTime), cuts: cut.rows.sort(byTime), unreadable: rem.unreadable + cut.unreadable };
    } catch (e) {
      throw toStorageError(e);
    }
  }

  async commitPlan(draft: PlanDraft): Promise<CommitResult> {
    let tx: IDBTransaction;
    try {
      tx = this.db.transaction([STORE_SCRAPS, STORE_REMNANTS, STORE_CUTS], "readwrite");
    } catch (e) {
      throw toStorageError(e);
    }
    const done = txDone(tx);
    try {
      const [scraps, rem, cut] = await Promise.all([
        readAll<ScrapRecord>(tx.objectStore(STORE_SCRAPS), parseStoredScrap),
        readAll(tx.objectStore(STORE_REMNANTS), parseStoredRemnant),
        readAll(tx.objectStore(STORE_CUTS), parseStoredCut),
      ]);
      if (rem.unreadable + cut.unreadable > 0) {
        tx.abort();
        await done.catch(() => undefined);
        return { ok: false, code: "invalid", message: "A saved remnant or cut record could not be read, so Offcut cannot be sure nothing would be counted twice. Nothing was saved.",
          details: [`${rem.unreadable + cut.unreadable} unreadable record(s)`] };
      }
      const decision = decideCommit({ scraps: scraps.rows, remnants: rem.rows, cuts: cut.rows }, draft);
      if (!decision.ok) {
        tx.abort();
        await done.catch(() => undefined);
        return decision;
      }
      const remnants = tx.objectStore(STORE_REMNANTS);
      const cuts = tx.objectStore(STORE_CUTS);
      for (const r of draft.remnants) remnants.add(r);          // add, not put: an existing id is an error, never an overwrite
      for (const c of draft.cuts) cuts.add(c);
      await done;
      return { ok: true, saved_remnants: draft.remnants.length, saved_cuts: draft.cuts.length };
    } catch (e) {
      if (typeof e === "object" && e !== null && "name" in e && (e as { name: string }).name === "ConstraintError") {
        return { ok: false, code: "duplicate", message: "A record with the same id already exists. Nothing was saved.", details: [] };
      }
      try { tx.abort(); } catch { /* already finished */ }
      await done.catch(() => undefined);
      if (e instanceof StorageError) throw e;
      throw toStorageError(e);
    }
  }
}
