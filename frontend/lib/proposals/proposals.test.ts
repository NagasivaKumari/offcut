import { describe, expect, it } from "vitest";
import { isEvaluateResponse } from "../api";
import { BATCH_VERSION, parseBatch } from "../storage/proposalRepository";
import fixture from "../../test/fixtures/proposals-evaluate.json";
import { loadDemoScenario } from "./demo";
import { dataFacts, recordFacts } from "./facts";
import { MAX_PROPOSALS, parseProposalInput } from "./parseInput";

const response = fixture.response as unknown;

describe("parseProposalInput", () => {
  it("accepts a wrapped list, a bare list and a single object", () => {
    const one = { schema: "flat-sheet/1", name: "a" };
    expect(parseProposalInput(JSON.stringify({ proposals: [one, one] }))).toEqual({ ok: true, proposals: [one, one] });
    expect(parseProposalInput(JSON.stringify([one]))).toEqual({ ok: true, proposals: [one] });
    expect(parseProposalInput(JSON.stringify(one))).toEqual({ ok: true, proposals: [one] });
  });

  it("strips a markdown code fence", () => {
    const r = parseProposalInput('```json\n{"proposals":[{"name":"x"}]}\n```');
    expect(r).toEqual({ ok: true, proposals: [{ name: "x" }] });
  });

  it("explains empty, invalid, oversized and over-count input", () => {
    expect(parseProposalInput("   ")).toMatchObject({ ok: false, error: expect.stringContaining("Paste proposal JSON") });
    expect(parseProposalInput("{nope")).toMatchObject({ ok: false, error: expect.stringContaining("not valid JSON") });
    expect(parseProposalInput("42")).toMatchObject({ ok: false });
    expect(parseProposalInput("[]")).toMatchObject({ ok: false, error: expect.stringContaining("no proposals") });
    const many = JSON.stringify(Array.from({ length: MAX_PROPOSALS + 1 }, () => ({})));
    expect(parseProposalInput(many)).toMatchObject({ ok: false, error: expect.stringContaining(`${MAX_PROPOSALS + 1}`) });
    expect(parseProposalInput(JSON.stringify({ x: "y".repeat(210 * 1024) }))).toMatchObject({ ok: false, error: expect.stringContaining("larger") });
  });
});

describe("dataFacts", () => {
  it("shows numbers with units and flattens the overlap box", () => {
    expect(dataFacts({ slot: 1, proposed_mm: 3, required_mm: 4.2 })).toEqual([
      { label: "slot", value: "1" },
      { label: "Proposed", value: "3 mm" },
      { label: "Required", value: "4.2 mm" },
    ]);
    expect(dataFacts({ overlap_mm: { x: 4.01, y: 40, z: 4.01 } })).toEqual([{ label: "Overlap (mm)", value: "x 4.01, y 40, z 4.01" }]);
  });

  it("skips long text, lists and validation type codes", () => {
    expect(dataFacts({ type: "missing", pieces: ["A", "B"], note: "x".repeat(60), path: "name" })).toEqual([{ label: "path", value: "name" }]);
  });
});

describe("recordFacts", () => {
  it("shows measured and limit with the unit when the engine gives them", () => {
    expect(recordFacts({ measured: 3, limit: 4.2, unit: "mm", data: { proposed_mm: 3 } })).toEqual([
      { label: "Measured", value: "3 mm" }, { label: "Limit", value: "4.2 mm" },
    ]);
    expect(recordFacts({ measured: 2, limit: 1, unit: "groups", data: {} })).toEqual([
      { label: "Measured", value: "2 groups" }, { label: "Limit", value: "1 groups" },
    ]);
  });

  it("falls back to the detail numbers when nothing is measured", () => {
    expect(recordFacts({ measured: null, limit: null, unit: null, data: { overlap_mm: { x: 4.01, y: 40, z: 4.01 } } })).toEqual([
      { label: "Overlap (mm)", value: "x 4.01, y 40, z 4.01" },
    ]);
    expect(recordFacts({ measured: 5, limit: null, unit: null, data: {} })).toEqual([{ label: "Measured", value: "5" }]);
  });

  it("shows a collision's volume and where it is", () => {
    expect(recordFacts({ measured: 640, limit: 1, unit: "mm³", data: { overlap_mm: { x: 4, y: 40, z: 4 }, volume_mm3: 640 } })).toEqual([
      { label: "Measured", value: "640 mm³" }, { label: "Limit", value: "1 mm³" }, { label: "Overlap (mm)", value: "x 4, y 40, z 4" },
    ]);
  });
});

describe("evaluate response guard (real engine output)", () => {
  it("accepts the captured response and keeps its meaning", () => {
    expect(isEvaluateResponse(response)).toBe(true);
    const r = fixture.response;
    expect(r.provenance.kind).toBe("imported");
    expect(r.counts).toMatchObject({ proposed: 4, compiled: 3, verified: 1, rejected: { schema: 0, compile: 2, material: 1 } });
    expect(r.counts.by_stage).toEqual({ rejected: 1, compiled: 2, parts_fit_stock: 0, layout_verified: 1, joints_verified: 0 });
    const verified = r.results.filter((x) => x.status === "verified");
    expect(verified).toHaveLength(1);
    expect(verified[0].verification.label).toBe("Layout verified");
    expect(verified[0].source).toBe("imported");
    expect(verified[0].design?.source).toBe("imported");
    expect(verified[0].design?.assembled_size_mm).toEqual({ width: 120, depth: 120, height: 50 });
    expect(JSON.stringify(r)).not.toMatch(/"accepted"|Accepted/);
  });

  it("carries check, path, measured and limit on a compiler rejection", () => {
    const r = fixture.response.results.find((x) => x.name.startsWith("Tight-slot"))!;
    const f = r.findings.find((x) => x.code === "SLOT_WIDTH")!;
    expect(f).toMatchObject({ check: "C3", path: "/parts/0/slots/0/width_mm", measured: 3, unit: "mm" });
    expect(f.limit).toBeCloseTo(4.2);
    expect(r.verification.stage).toBe("rejected");
    expect(r.verification.failed_checks).toEqual(["C3"]);
  });

  it("rejects any provenance kind other than imported", () => {
    for (const kind of ["gemini", "ai", "builtin", ""]) {
      const tampered = JSON.parse(JSON.stringify(response)) as { provenance: { kind: string } };
      tampered.provenance.kind = kind;
      expect(isEvaluateResponse(tampered)).toBe(false);
    }
  });

  type Tampered = {
    counts: { verified?: number; by_stage: Record<string, number> };
    results: {
      status: string; source: string; failed_at: string | null; design: unknown;
      compatibility: { placement: unknown };
      verification: { stage: string; verified: boolean; failed_checks: string[] };
      findings: Record<string, unknown>[];
    }[];
  };
  const clone = () => JSON.parse(JSON.stringify(response)) as Tampered;
  const verifiedOf = (t: Tampered) => t.results.find((x) => x.status === "verified")!;

  it("rejects a verified result that lacks its placement or design", () => {
    const t = clone();
    verifiedOf(t).compatibility.placement = null;
    expect(isEvaluateResponse(t)).toBe(false);
    const t2 = clone();
    verifiedOf(t2).design = null;
    expect(isEvaluateResponse(t2)).toBe(false);
  });

  it("refuses a response that claims the unreachable assembly_checked stage", () => {
    const t = clone();
    verifiedOf(t).verification.stage = "assembly_checked";
    expect(isEvaluateResponse(t)).toBe(false);
    const t2 = clone();
    t2.counts.by_stage.assembly_checked = 1;
    expect(isEvaluateResponse(t2)).toBe(false);
  });

  it("refuses a status that disagrees with the stage", () => {
    const t = clone();
    verifiedOf(t).verification.stage = "compiled";                  // status says verified, stage says compiled
    expect(isEvaluateResponse(t)).toBe(false);
    const t2 = clone();
    verifiedOf(t2).verification.failed_checks = ["C4"];             // verified with a failed check
    expect(isEvaluateResponse(t2)).toBe(false);
    const t3 = clone();
    const rej = t3.results.find((x) => x.status === "rejected")!;
    rej.failed_at = null;                                           // rejected without saying where
    expect(isEvaluateResponse(t3)).toBe(false);
    const t4 = clone();
    t4.results.find((x) => x.status === "rejected")!.verification.verified = true;
    expect(isEvaluateResponse(t4)).toBe(false);
  });

  it("refuses a source other than imported, on a result or on its design", () => {
    for (const source of ["gemini", "builtin", "ai"]) {
      const t = clone();
      t.results[0].source = source;
      expect(isEvaluateResponse(t)).toBe(false);
    }
    const t = clone();
    (verifiedOf(t).design as { source: string }).source = "gemini";
    expect(isEvaluateResponse(t)).toBe(false);
  });

  it("refuses a finding without its record fields", () => {
    const t = clone();
    delete t.results[2].findings[0].check;
    expect(isEvaluateResponse(t)).toBe(false);
  });

  it("rejects missing counts and unknown stages", () => {
    const t = clone();
    delete t.counts.verified;
    expect(isEvaluateResponse(t)).toBe(false);
    const t2 = clone();
    t2.results[0].verification.stage = "magic";
    expect(isEvaluateResponse(t2)).toBe(false);
    expect(isEvaluateResponse(null)).toBe(false);
  });
});

describe("parseBatch", () => {
  const good = {
    version: BATCH_VERSION, saved_at: "2026-11-30T10:00:00.000Z", inventory: "demo",
    materials: fixture.request.materials, settings: { clearance_mm: 3, edge_margin_mm: 5, rotations: [0, 90, 180, 270] },
    compile_options: null, response,
  };

  it("keeps the compile options a check was run with, and refuses bad ones", () => {
    // version 4 (W1d): the options also record the inventory revision the labels were read from (null when none was sent)
    expect(parseBatch({ ...good, compile_options: { min_feature_mm: 3 } })?.compile_options).toEqual({ min_feature_mm: 3, inventory_revision: null });
    expect(parseBatch({ ...good, compile_options: { min_feature_mm: null } })?.compile_options).toEqual({ min_feature_mm: null, inventory_revision: null });
    expect(parseBatch({ ...good, compile_options: { min_feature_mm: null, inventory_revision: "inv-0123456789ab" } })?.compile_options)
      .toEqual({ min_feature_mm: null, inventory_revision: "inv-0123456789ab" });
    expect(parseBatch({ ...good, compile_options: { min_feature_mm: null, inventory_revision: "G1" } })).toBeNull();
    expect(parseBatch({ ...good, compile_options: { min_feature_mm: null, extra: 1 } })).toBeNull();
    // a version 3 row was written before revisions existed: only min_feature_mm, and a revision there is refused
    expect(parseBatch({ ...good, version: 3, compile_options: { min_feature_mm: 3 } })?.compile_options).toEqual({ min_feature_mm: 3 });
    expect(parseBatch({ ...good, version: 3, compile_options: { min_feature_mm: 3, inventory_revision: "inv-0123456789ab" } })).toBeNull();
    expect(parseBatch({ ...good, compile_options: { min_feature_mm: 0.1 } })).toBeNull();
    const { compile_options: _omit, ...withoutField } = good;
    expect(parseBatch(withoutField)).toBeNull();                     // a version 3 row must say which options were used
  });

  it("round-trips a valid batch", () => {
    const b = parseBatch(good);
    expect(b?.inventory).toBe("demo");
    expect(b?.response.counts.verified).toBe(1);
    expect(b?.materials).toHaveLength(3);
  });

  it("treats anything malformed as absent", () => {
    expect(parseBatch(null)).toBeNull();
    expect(parseBatch({ ...good, version: 1 })).toBeNull();          // the earlier "accepted" format
    expect(parseBatch({ ...good, version: 2 })).toBeNull();          // before schema and compile options were recorded
    expect(parseBatch({ ...good, version: 5 })).toBeNull();          // not written by this app
    expect(parseBatch({ ...good, inventory: "cloud" })).toBeNull();
    expect(parseBatch({ ...good, materials: [] })).toBeNull();
    expect(parseBatch({ ...good, settings: { clearance_mm: -1, edge_margin_mm: 5, rotations: [0] } })).toBeNull();
    expect(parseBatch({ ...good, response: { provenance: { kind: "gemini" } } })).toBeNull();
  });
});

describe("demo scenario", () => {
  const demo = loadDemoScenario();

  it("is labelled as sample data written during development, never as output of the app or of a provider", () => {
    expect(demo.originNote).toMatch(/written during Offcut development with the Kiro coding assistant/i);
    expect(demo.originNote).toMatch(/no AI service is called from the app/i);
    expect(demo.note).toMatch(/not produced by Offcut/i);
    expect(JSON.stringify(demo).toLowerCase()).not.toContain("gemini");
  });

  it("marks the infeasible samples in their names and in the list", () => {
    expect(demo.deliberatelyInfeasible).toHaveLength(2);
    const names = (demo.proposals as { name: string }[]).map((p) => p.name);
    for (const n of demo.deliberatelyInfeasible) expect(names).toContain(n);
    expect(demo.proposals.length).toBeLessThanOrEqual(MAX_PROPOSALS);
  });

  it("rejects a malformed scenario", () => {
    expect(() => loadDemoScenario({ note: "x" })).toThrow(/malformed/);
  });
});
