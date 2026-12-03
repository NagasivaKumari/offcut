import { describe, expect, it } from "vitest";
import { REMOVED_STAGE, VERIFICATION_STAGES, isEvaluateResponse } from "../api";
import stagesFixture from "../../test/fixtures/proposals-evaluate-stages.json";
import v1Fixture from "../../test/fixtures/proposals-evaluate.json";

// Both fixtures are real engine output from the W1d milestone 4 backend. proposals-evaluate-stages.json covers the new
// combinations: all joints passing (joints_verified), one of two joints failing (layout_verified with C6 failed), an
// object-fit failure with joints passing (joints_verified with C8 failed), and no joints (layout_verified).
type Ver = { stage: string; label: string; verified: boolean; failed_checks: string[]; transitions: { to: string; passed: boolean }[] };
type Res = { name: string; status: string; failed_at: string | null; verification: Ver };
type Resp = { counts: { by_stage: Record<string, number>; verified: number }; results: Res[] };

const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v)) as T;
const live = (): Resp => clone(stagesFixture.response) as unknown as Resp;
const v1 = (): Resp => clone(v1Fixture.response) as unknown as Resp;

describe("verification stages in the client guard (W1d milestone 4)", () => {
  it("knows exactly the approved ladder and not the removed rung", () => {
    expect(VERIFICATION_STAGES).toEqual(["rejected", "compiled", "parts_fit_stock", "layout_verified", "joints_verified"]);
    expect(VERIFICATION_STAGES as readonly string[]).not.toContain(REMOVED_STAGE);
    expect(REMOVED_STAGE).toBe("assembly_checked");
  });

  it("accepts the real W1d output for every new combination", () => {
    const r = live();
    expect(isEvaluateResponse(r)).toBe(true);
    expect(r.results.map((x) => [x.verification.stage, x.status, x.verification.failed_checks])).toEqual([
      ["joints_verified", "verified", []],
      ["layout_verified", "verified", ["C6"]],
      ["joints_verified", "verified", ["C8"]],
      ["layout_verified", "verified", []],
    ]);
    expect(r.counts.by_stage).toEqual({ rejected: 0, compiled: 0, parts_fit_stock: 0, layout_verified: 2, joints_verified: 2 });
    expect(r.results[0].verification.label).toBe("Joints verified (each joint on its own)");
  });

  it("accepts every stage name a live response can carry", () => {
    const seen = new Set([...live().results, ...v1().results].map((x) => x.verification.stage));
    expect([...seen].sort()).toEqual(["compiled", "joints_verified", "layout_verified", "rejected"]);
    // parts_fit_stock: a rejected result that stopped there (no real fixture reaches it; the guard must still accept it)
    const t = v1();
    const rejected = t.results.find((x) => x.verification.stage === "compiled")!;
    rejected.verification.stage = "parts_fit_stock";
    expect(isEvaluateResponse(t)).toBe(true);
  });

  it("refuses assembly_checked wherever a live response names it", () => {
    const asStage = live();
    asStage.results[0].verification.stage = REMOVED_STAGE;
    expect(isEvaluateResponse(asStage)).toBe(false);
    const asCount = live();
    asCount.counts.by_stage[REMOVED_STAGE] = 0;                      // even a zero count: only stored rows may carry it
    expect(isEvaluateResponse(asCount)).toBe(false);
    const asTransition = live();
    asTransition.results[0].verification.transitions[3].to = REMOVED_STAGE;
    expect(isEvaluateResponse(asTransition)).toBe(false);
    const v1Live = v1();
    v1Live.counts.by_stage[REMOVED_STAGE] = 0;
    expect(isEvaluateResponse(v1Live)).toBe(false);
  });

  it("refuses a response without the joints_verified count", () => {
    const t = live();
    delete t.counts.by_stage.joints_verified;
    expect(isEvaluateResponse(t)).toBe(false);
  });

  it("requires the verified flag to follow the stage", () => {
    const t = live();
    t.results[0].verification.verified = false;                     // joints_verified is a verified stage
    expect(isEvaluateResponse(t)).toBe(false);
  });

  it("allows a failed C6 or C8 on a verified result, but never C6 on joints_verified and never a core check", () => {
    const c6OnTop = live();
    c6OnTop.results[0].verification.failed_checks = ["C6"];
    expect(isEvaluateResponse(c6OnTop)).toBe(false);
    for (const core of ["C1", "C2", "C3", "C4", "C5", "C7", "C9"]) {
      const t = live();
      t.results[3].verification.failed_checks = [core];
      expect(isEvaluateResponse(t)).toBe(false);
    }
    const c8 = live();
    c8.results[1].verification.failed_checks = ["C6", "C8"];          // layout_verified: both may have failed
    expect(isEvaluateResponse(c8)).toBe(true);
  });

  it("keeps the v1 response readable", () => {
    const r = v1();
    expect(isEvaluateResponse(r)).toBe(true);
    expect(r.results.every((x) => x.verification.stage !== "joints_verified")).toBe(true);
    expect(JSON.stringify(r)).not.toContain(REMOVED_STAGE);
  });
});
