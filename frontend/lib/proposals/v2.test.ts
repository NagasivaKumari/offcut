import { describe, expect, it } from "vitest";
import { isEvaluateResponse, isVerifyResponse } from "../api";
import fixture from "../../test/fixtures/proposals-evaluate-v2.json";

// Real engine output (W1d, regenerated in milestone 5): the phone stand written as flat-sheet/2, a colliding variant,
// one for an unknown stock group, and one with a hole (refused), evaluated against the demo inventory with the inventory
// revision its stock-class labels belong to; and a /verify of the verified one. The W1c capture it replaced is kept as
// proposals-evaluate-v2-v3-stored.json for the stored-batch tests.
const response: unknown = fixture.response;
const verify: unknown = fixture.verify;
const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v)) as T;

type R = { schema: string | null; compile_options: Record<string, unknown> | null; status: string; verification: { stage: string } };

describe("flat-sheet/2 results from the engine", () => {
  it("pass the guard and keep their meaning", () => {
    expect(isEvaluateResponse(response)).toBe(true);
    const r = fixture.response;
    // one class per category, thickness and process: the two 4 mm materials are two classes (W1d)
    expect(r.stock_groups.groups.map((g) => [g.group, g.category, g.thickness_mm, g.pieces])).toEqual([
      ["G1", "cardboard", 4, 2], ["G2", "corrugated_cardboard", 4, 1], ["G3", "plywood", 6, 1]]);
    expect(r.stock_groups.inventory_revision).toBe(fixture.request.compile_options.inventory_revision);
    expect(r.counts).toMatchObject({ proposed: 4, verified: 1, rejected: { schema: 1, compile: 2, material: 0 } });
    expect(r.results.map((x) => [x.schema, x.status, x.verification.stage])).toEqual([
      ["flat-sheet/2", "verified", "layout_verified"],
      ["flat-sheet/2", "rejected", "compiled"],
      ["flat-sheet/2", "rejected", "rejected"],
      ["flat-sheet/2", "rejected", "rejected"],
    ]);
    expect(r.results[0].compile_options).toMatchObject({ stock_group: "G1", stock_label: "G1", category: "cardboard", thickness_mm: 4,
                                                         min_feature_mm: 4, inventory_revision: fixture.request.compile_options.inventory_revision });
    expect(r.results[0].joints?.status).toBe("not_declared");
    expect(r.results[0].object_fit?.status).toBe("not_declared");
    expect(r.results[0].not_checked?.map((x) => x.item)).toEqual(["assembly_sequence", "structural"]);
    expect(r.results[0].compile_options?.min_feature_source).toMatch(/provisional/);
  });

  it("carry the hand-computed collision volume and the reasons for refusal", () => {
    const [, collide, unknown, holes] = fixture.response.results;
    const v = collide.findings.filter((f) => f.code === "ASSEMBLY_COLLISION").map((f) => f.measured);
    expect(v).toEqual([86.4, 86.4]);
    expect(unknown.findings[0].code).toBe("STOCK_GROUP_UNKNOWN");
    expect(unknown.findings[0].message).toMatch(/G1 = cardboard 4 mm, G2 = corrugated cardboard 4 mm, G3 = plywood 6 mm/);
    expect(holes.findings.some((f) => /interior holes are not supported yet/.test(f.message))).toBe(true);
  });

  it("accepts the live verification of the verified proposal", () => {
    expect(isVerifyResponse(verify)).toBe(true);
    expect(fixture.verify.design_id_matches).toBe(true);
    expect(fixture.verify.design_id).toBe(fixture.response.results[0].design_id);
  });

  it("refuses compile options on a flat-sheet/1 result and an unknown schema", () => {
    const t = clone(response) as { results: R[] };
    t.results[0].schema = "flat-sheet/1";                         // v1 never has compile options
    expect(isEvaluateResponse(t)).toBe(false);
    const t2 = clone(response) as { results: R[] };
    t2.results[0].schema = "flat-sheet/9";
    expect(isEvaluateResponse(t2)).toBe(false);
    const t3 = clone(response) as { results: R[] };
    t3.results[0].schema = null;                                  // a verified result always knows its schema
    expect(isEvaluateResponse(t3)).toBe(false);
  });

  it("refuses a response without stock groups or with a malformed group", () => {
    const t = clone(response) as { stock_groups?: unknown };
    delete t.stock_groups;
    expect(isEvaluateResponse(t)).toBe(false);
    const t2 = clone(response) as { stock_groups: { groups: { group: string }[] } };
    t2.stock_groups.groups[0].group = "H1";
    expect(isEvaluateResponse(t2)).toBe(false);
  });

  it("refuses a verify response that says the design ID does not match", () => {
    const t = clone(verify) as { design_id_matches: unknown };
    t.design_id_matches = false;                                  // the server answers a mismatch with 409, never with false
    expect(isVerifyResponse(t)).toBe(false);
  });
});
