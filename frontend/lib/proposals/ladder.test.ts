/**
 * The verification ladder on REAL engine responses (test/fixtures/proposals-evidence.json, written by
 * submission/capture/make_proposal_evidence_fixture.py, and the older evaluate fixtures). Nothing is mocked.
 * Also guards the mirrored stage and check names against backend/offcut/stages.py.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import evidence from "@/test/fixtures/proposals-evidence.json";
import v2 from "@/test/fixtures/proposals-evaluate-v2.json";
import stages from "@/test/fixtures/proposals-evaluate-stages.json";
import { isEvaluateResponse, VERIFICATION_STAGES, type EvaluateResponse, type ProposalResult } from "../api";
import { buildLadder, CHECK_NAMES, RUNG_LABELS, RUNGS } from "./ladder";

const L = (evidence.cases.l_scrap.response as unknown) as EvaluateResponse;
const U = (evidence.cases.u_scrap.response as unknown) as EvaluateResponse;
const byName = (r: EvaluateResponse, name: string) => r.results.find((x) => x.name === name) as ProposalResult;
const states = (r: ProposalResult) => buildLadder(r).steps.map((s) => `${s.id}:${s.state}`).join(" ");

describe("the fixture is genuine engine output the client accepts", () => {
  it("passes the same guard as a live response", () => {
    expect(isEvaluateResponse(L)).toBe(true);
    expect(isEvaluateResponse(U)).toBe(true);
    expect(isEvaluateResponse(v2.response)).toBe(true);
  });
  it("is refused when the engine's answer is incomplete", () => {
    const noCounts = { ...L } as Record<string, unknown>;
    delete noCounts.counts;
    expect(isEvaluateResponse(noCounts)).toBe(false);
    const noVerification = JSON.parse(JSON.stringify(L)) as { results: Record<string, unknown>[] };
    delete noVerification.results[0].verification;
    expect(isEvaluateResponse(noVerification)).toBe(false);
    const oldStage = JSON.parse(JSON.stringify(L)) as { results: { verification: { stage: string } }[] };
    oldStage.results[0].verification.stage = "assembly_checked";
    expect(isEvaluateResponse(oldStage)).toBe(false);
    expect(isEvaluateResponse(null)).toBe(false);
    expect(isEvaluateResponse({})).toBe(false);
  });
});

describe("buildLadder", () => {
  it("joints verified: every rung reached, nothing stopped", () => {
    const l = buildLadder(L.results[7]);                                 // the flat-sheet/2 divider, which declares a cross-lap joint
    expect(L.results[7].verification.stage).toBe("joints_verified");
    expect(l.stopped_at).toBeNull();
    expect(l.steps.map((s) => s.state)).toEqual(["input", "reached", "reached", "reached", "reached"]);
    expect(l.headline).toContain("Joints verified (each joint on its own)");
  });

  it("layout verified without joints: stops at the joints rung and says why, in the engine's words", () => {
    const r = L.results[8];                                              // the phone stand declares no joints
    expect(r.verification.stage).toBe("layout_verified");
    const l = buildLadder(r);
    expect(states(r)).toBe("proposed:input compiled:reached parts_fit_stock:reached layout_verified:reached joints_verified:not_reached");   // verified, no joint declared: nothing failed
    expect(l.stopped_at).toBe("joints_verified");
    expect(l.steps[4].detail).toContain("C6 Joint engagement");
    expect(l.steps[4].detail).toContain("C6 Joint engagement: not run");
    expect(l.steps[4].detail).not.toContain("Joints verified");            // an unreached rung is never named as verified
  });

  it("a rejected proposal: nothing reached, the first rung is where it stopped, with the failed check named", () => {
    const r = byName(L, "Tight-slot cross (deliberately infeasible)");
    expect(r.verification.stage).toBe("rejected");
    const l = buildLadder(r);
    expect(states(r)).toBe("proposed:input compiled:stopped parts_fit_stock:not_reached layout_verified:not_reached joints_verified:not_reached");
    expect(l.headline).toBe('Not verified. It stopped before "Compiled".');
    expect(l.steps[1].detail).toContain("C3 Slots: did not pass");
  });

  it("geometry compilation failure after compile: compiled, then stopped before 'Parts fit stock'", () => {
    const r = byName(L, "Unslotted cross (deliberately infeasible)");
    expect(r.verification.stage).toBe("compiled");
    expect(r.failed_at).toBe("compile");
    const l = buildLadder(r);
    expect(l.stopped_at).toBe("parts_fit_stock");
    expect(l.steps[1].state).toBe("reached");
    expect(l.steps[2].state).toBe("stopped");
  });

  it("stock incompatibility: compiled, and the stop names the check that failed on the material", () => {
    const r = byName(L, "Bookend cross (3 mm board)");
    expect(r.failed_at).toBe("material");
    const l = buildLadder(r);
    expect(l.stopped_at).toBe("parts_fit_stock");
    expect(l.steps[2].detail).toContain("C4 Fit to stock sizes: did not pass");
  });

  it("layout failure on a U-shaped scrap: compiled, C9 did not pass", () => {
    const r = U.results[0];
    expect(r.verification.failed_checks).toContain("C9");
    const l = buildLadder(r);
    expect(l.stopped_at).toBe("parts_fit_stock");
    expect(l.steps[2].detail).toContain("C9 Cut layout and independent validation: did not pass");
  });

  it("a schema failure from the older fixture stops before compiled", () => {
    const r = v2.response.results[3] as unknown as ProposalResult;
    expect(r.failed_at).toBe("schema");
    expect(buildLadder(r).stopped_at).toBe("compiled");
  });

  it("a failed C6 or C8 never lowers the rung: the stage stays, only the joint rung stops", () => {
    const grid = (stages.response.results as unknown as ProposalResult[]).find((x) => x.verification.failed_checks.includes("C6"))!;
    expect(grid.status).toBe("verified");
    expect(grid.verification.stage).toBe("layout_verified");
    const l = buildLadder(grid);
    expect(l.steps[3].state).toBe("reached");
    expect(l.steps[4].state).toBe("stopped");
    expect(l.steps[4].detail).toContain("C6 Joint engagement: did not pass");
  });

  it("a verified proposal is never shown as stopped unless a check its next rung needs actually failed", () => {
    for (const r of [...L.results, ...U.results, ...(stages.response.results as unknown as ProposalResult[])]) {
      const l = buildLadder(r);
      const stopped = l.steps.filter((s) => s.state === "stopped");
      if (r.status === "verified" && !r.verification.failed_checks.includes("C6")) expect(stopped, r.name).toHaveLength(0);
      if (r.status === "rejected") expect(stopped, r.name).toHaveLength(1);
    }
  });

  it("every ladder has the input step first, then exactly the four backend rungs in order", () => {
    for (const r of [...L.results, ...U.results]) {
      const l = buildLadder(r);
      expect(l.steps.map((s) => s.id)).toEqual(["proposed", ...RUNGS]);
      expect(l.steps[0].state).toBe("input");
      expect(l.steps.filter((s) => s.state === "stopped").length).toBeLessThanOrEqual(1);
    }
  });
});

describe("names mirrored from the backend", () => {
  const src = readFileSync(path.resolve(process.cwd(), "..", "backend", "offcut", "stages.py"), "utf-8");
  const dict = (name: string): Record<string, string> => {
    const body = new RegExp(`${name}: Dict\\[str, str\\] = \\{([\\s\\S]*?)\\n\\}`).exec(src)?.[1] ?? "";
    const out: Record<string, string> = {};
    for (const m of body.matchAll(/"?([A-Za-z0-9_]+)"?\s*:\s*(?:\(\s*)?"([^"]+)"/g)) out[m[1]] = m[2];
    return out;
  };
  it("check names match stages.py", () => {
    const backend = dict("CHECK_NAMES");
    expect(Object.keys(backend)).toHaveLength(9);
    expect(CHECK_NAMES).toEqual(backend);
  });
  it("stage labels match stages.py and cover every stage the client accepts", () => {
    const labels = dict("LABELS");
    const backend: Record<string, string> = {};
    for (const [k, v] of Object.entries(labels)) backend[k.toLowerCase()] = v;
    expect(RUNG_LABELS).toEqual({
      rejected: backend.rejected ?? labels.REJECTED, compiled: labels.COMPILED, parts_fit_stock: labels.PARTS_FIT_STOCK,
      layout_verified: labels.LAYOUT_VERIFIED, joints_verified: labels.JOINTS_VERIFIED,
    });
    expect(Object.keys(RUNG_LABELS).sort()).toEqual([...VERIFICATION_STAGES].sort());
  });
});
