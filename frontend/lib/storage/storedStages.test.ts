import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { REMOVED_STAGE, isEvaluateResponse } from "../api";
import stored from "../../test/fixtures/proposals-evaluate-v3-stored.json";
import current from "../../test/fixtures/proposals-evaluate.json";
import { BATCH_VERSION, parseBatch } from "./proposalRepository";

// These rows are stored version 3 batches (written before W1d milestone 5). The current version is written as 4.
const _current: 4 = BATCH_VERSION;
import { readStoredStages } from "./storedStages";

// proposals-evaluate-v3-stored.json is the byte-identical engine capture from before W1d milestone 4, the form a stored
// version 3 batch holds: by_stage carries assembly_checked: 0 and each verified result a failed transition to it.
type Resp = { counts: { by_stage: Record<string, number> }; results: { verification: { stage: string; transitions: { from: string; to: string; passed: boolean }[] } }[] };
const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v)) as T;
const old = (): Resp => clone(stored.response) as unknown as Resp;
function deepFreeze<T>(v: T): T {
  if (v !== null && typeof v === "object") {
    Object.values(v as Record<string, unknown>).forEach(deepFreeze);
    Object.freeze(v);
  }
  return v;
}
const row = (response: unknown) => ({
  version: 3, saved_at: "2026-12-01T10:00:00.000Z", inventory: "demo", materials: stored.request.materials,
  settings: { clearance_mm: 3, edge_margin_mm: 5, rotations: [0, 90, 180, 270] }, compile_options: null, response,
});

describe("stored version 3 batches saved before the W1d ladder", () => {
  it("the stored fixture really is the old form", () => {
    const r = old();
    expect(r.counts.by_stage[REMOVED_STAGE]).toBe(0);
    expect(r.counts.by_stage.joints_verified).toBeUndefined();
    expect(r.results.some((x) => x.verification.transitions.some((t) => t.to === REMOVED_STAGE && !t.passed))).toBe(true);
    expect(isEvaluateResponse(r)).toBe(false);                      // the live guard alone refuses it
  });

  it("stay readable through parseBatch, with nothing about the removed rung left", () => {
    const b = parseBatch(row(old()));
    expect(b).not.toBeNull();
    expect(b!.response.counts.by_stage).toEqual({ rejected: 1, compiled: 2, parts_fit_stock: 0, layout_verified: 1, joints_verified: 0 });
    expect(JSON.stringify(b!.response)).not.toContain(REMOVED_STAGE);
    const verified = b!.response.results.find((x) => x.status === "verified")!;
    expect(verified.verification.stage).toBe("layout_verified");
    expect(verified.verification.transitions.map((t) => t.to)).toEqual(["compiled", "parts_fit_stock", "layout_verified"]);
    // every result and count is otherwise what was stored
    expect(b!.response.results.map((x) => [x.name, x.status, x.verification.stage]))
      .toEqual(old().results.map((x) => [(x as unknown as { name: string }).name, (x as unknown as { status: string }).status, x.verification.stage]));
  });

  it("do not modify the stored row", () => {
    const stored0 = row(old());
    const before = JSON.stringify(stored0);
    parseBatch(stored0);
    expect(JSON.stringify(stored0)).toBe(before);
  });

  it("refuse a row that claims the removed rung was reached", () => {
    const nonZero = old();
    nonZero.counts.by_stage[REMOVED_STAGE] = 1;
    expect(parseBatch(row(nonZero))).toBeNull();
    const passed = old();
    passed.results[0].verification.transitions.find((t) => t.to === REMOVED_STAGE)!.passed = true;
    expect(parseBatch(row(passed))).toBeNull();
    const asStage = old();
    asStage.results[0].verification.stage = REMOVED_STAGE;
    expect(parseBatch(row(asStage))).toBeNull();
    const both = old();
    both.counts.by_stage.joints_verified = 0;
    expect(parseBatch(row(both))).toBeNull();
    const from = old();
    from.results[0].verification.transitions.push({ from: REMOVED_STAGE, to: "joints_verified", passed: false });
    expect(readStoredStages(from)).toBeNull();
  });

  it("refuse missing or unexpected stage-count keys instead of repairing them", () => {
    const missing = old();
    delete missing.counts.by_stage.parts_fit_stock;                 // a v3 row without one of its counts
    expect(parseBatch(row(missing))).toBeNull();
    const noRung = old();
    delete noRung.counts.by_stage[REMOVED_STAGE];                   // neither the old nor the new top count
    expect(parseBatch(row(noRung))).toBeNull();
    for (const key of ["accepted", "makeable", "assembly_verified", "Joints_verified"]) {
      const extra = old();
      extra.counts.by_stage[key] = 0;
      expect(parseBatch(row(extra))).toBeNull();
    }
    const notNumber = old();
    (notNumber.counts.by_stage as Record<string, unknown>)[REMOVED_STAGE] = "0";   // not the number zero
    expect(parseBatch(row(notNumber))).toBeNull();
    const negative = old();
    negative.counts.by_stage[REMOVED_STAGE] = -0.5;
    expect(parseBatch(row(negative))).toBeNull();
    // the same rules for a row saved since milestone 4
    const nowExtra = clone(current.response) as unknown as Resp;
    nowExtra.counts.by_stage.accepted = 0;
    expect(parseBatch(row(nowExtra))).toBeNull();
    const nowMissing = clone(current.response) as unknown as Resp;
    delete nowMissing.counts.by_stage.joints_verified;
    expect(parseBatch(row(nowMissing))).toBeNull();
  });

  it("leave the stored row byte-for-byte unchanged: deep-frozen, and equal to the fixture file after parsing", () => {
    const fileText = readFileSync(resolve(__dirname, "../../test/fixtures/proposals-evaluate-v3-stored.json"), "utf-8");
    const fromFile = JSON.parse(fileText) as { response: unknown };
    const storedRow = deepFreeze(row(JSON.parse(JSON.stringify(fromFile.response))));   // what IndexedDB hands back
    const before = JSON.stringify(storedRow);
    const b = parseBatch(storedRow);                                // a write to a frozen object would throw here
    expect(b).not.toBeNull();
    expect(JSON.stringify(storedRow)).toBe(before);
    expect(JSON.stringify(storedRow.response)).toBe(JSON.stringify(fromFile.response));
    expect(JSON.stringify(storedRow.response)).toContain(`"${REMOVED_STAGE}":0`);   // still the old form in storage
    expect(JSON.stringify(b!.response)).not.toContain(REMOVED_STAGE);              // only the in-memory reading changed
  });

  it("leave a batch saved since milestone 4 unchanged", () => {
    const now = clone(current.response);
    expect(readStoredStages(now)).toBe(now);
    const b = parseBatch(row(now));
    expect(b).not.toBeNull();
    expect(b!.response).toEqual(current.response);
  });
});
