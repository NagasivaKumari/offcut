/**
 * Stage names in stored proposal batches saved before W1d milestone 4.
 *
 * Until then the ladder ended at `assembly_checked`, which no result could reach. Version 3 batches saved then carry
 * `counts.by_stage.assembly_checked: 0` and, on verified results, one failed transition to it. This reads such rows in
 * memory so they stay readable; the stored row is never changed. The full version 4 batch conversion (slot ids, stock
 * classes) is separate and not done here.
 *
 * Accepted legacy forms, and nothing else:
 *  - `counts.by_stage.assembly_checked === 0` without a `joints_verified` key: becomes `joints_verified: 0`.
 *  - a transition to `assembly_checked` with `passed: false`: dropped. The rung no longer exists and established nothing.
 * Refused (returns null): anything that claims `assembly_checked` was reached, that is a non-zero count, a passed
 * transition to it, a transition from it, or a result whose stage is `assembly_checked`.
 * A response with none of these (anything saved since milestone 4) is returned unchanged.
 */
import { REMOVED_STAGE } from "../api";
import { isRec } from "../guards";

type Json = Record<string, unknown>;

function readVerification(v: unknown): unknown | null {
  if (!isRec(v) || v.stage === REMOVED_STAGE || !Array.isArray(v.transitions)) return v;
  const kept: unknown[] = [];
  for (const t of v.transitions) {
    if (isRec(t) && t.from === REMOVED_STAGE) return null;
    if (isRec(t) && t.to === REMOVED_STAGE) {
      if (t.passed !== false) return null;
      continue;
    }
    kept.push(t);
  }
  return kept.length === v.transitions.length ? v : { ...v, transitions: kept };
}

function readResult(r: unknown): unknown | null {
  if (!isRec(r) || !("verification" in r)) return r;
  if (isRec(r.verification) && r.verification.stage === REMOVED_STAGE) return null;
  const v = readVerification(r.verification);
  if (v === null) return null;
  return v === r.verification ? r : { ...r, verification: v };
}

/** An evaluate response or a single result, as stored. Returns the readable form, or null when it must be refused. */
export function readStoredStages(response: unknown): unknown | null {
  if (!isRec(response)) return response;
  let out: Json = response;
  const counts = response.counts;
  if (isRec(counts) && isRec(counts.by_stage) && REMOVED_STAGE in counts.by_stage) {
    const { [REMOVED_STAGE]: removed, ...rest } = counts.by_stage;
    if (removed !== 0 || "joints_verified" in rest) return null;
    out = { ...out, counts: { ...counts, by_stage: { ...rest, joints_verified: 0 } } };
  }
  if (Array.isArray(response.results)) {
    const results: unknown[] = [];
    let changed = false;
    for (const r of response.results) {
      const read = readResult(r);
      if (read === null) return null;
      changed = changed || read !== r;
      results.push(read);
    }
    if (changed) out = { ...out, results };
  }
  if ("verification" in response) {
    const read = readResult(out);
    if (read === null) return null;
    out = read as Json;
  }
  return out;
}
