import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import type { MaterialPayload, ProposalResult, StockClasses, StockGroup } from "../api";
import storedV2 from "../../test/fixtures/proposals-evaluate-v2-v3-stored.json";
import currentV2 from "../../test/fixtures/proposals-evaluate-v2.json";
import { bindProposal, classMatches, convertV3Result, establishStoredStock, rebindStock, type LegacyConversion } from "./legacyBatch";
import { parseBatch } from "./proposalRepository";

// proposals-evaluate-v2-v3-stored.json is the byte-identical W1c capture: its stored proposals have "T" slots without
// ids, the form a version 3 batch written by W1c holds. Test-plan IDs (L2 ... L7) are from w1d-design.md section 8.
type Slot = Record<string, unknown>;
type Part = { id: string; slots?: Slot[] };
type Res = ProposalResult & { proposal: { parts: Part[] } & Record<string, unknown> };
const FIXTURE = resolve(__dirname, "../../test/fixtures/proposals-evaluate-v2-v3-stored.json");
const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v)) as T;
const stand = (): Res => clone(storedV2.response.results[0]) as unknown as Res;
const row = (response: unknown, version = 3) => ({
  version, saved_at: "2026-12-01T10:00:00.000Z", inventory: "demo", materials: storedV2.request.materials,
  settings: { clearance_mm: 3, edge_margin_mm: 5, rotations: [0, 90, 180, 270] }, compile_options: null, response,
});
function deepFreeze<T>(v: T): T {
  if (v !== null && typeof v === "object") {
    Object.values(v as Record<string, unknown>).forEach(deepFreeze);
    Object.freeze(v);
  }
  return v;
}
const codes = (c: LegacyConversion | null) => (c && c.status === "cannot_convert" ? c.rejections.map((x) => [x.code, x.path]) : []);
const CLASSES = currentV2.response.stock_groups as unknown as StockClasses;   // real W1d classes of the demo inventory

describe("L2: a stored W1c version 3 row is converted in memory", () => {
  it("the fixture really is the W1c form", () => {
    const slots = stand().proposal.parts.flatMap((p) => p.slots ?? []);
    expect(slots.length).toBe(4);
    expect(slots.every((s) => s.width === "T" && !("id" in s))).toBe(true);
  });

  it("removes the width and assigns ids in stored order, matching the conversion already applied to the request", () => {
    const b = parseBatch(row(clone(storedV2.response)));
    expect(b).not.toBeNull();
    expect(b!.version).toBe(3);
    const c = b!.legacy![0];
    expect(c.status).toBe("converted");
    if (c.status !== "converted") return;
    const parts = (c.proposal.parts as Part[]);
    for (const p of parts) for (const s of p.slots ?? []) expect("width" in s).toBe(false);
    expect(parts.map((p) => (p.slots ?? []).map((s) => s.id))).toEqual([["s1", "s2"], ["s1", "s2"], [], []]);
    // the milestone 1 fixture conversion of the same proposal gave the same slots (independent of this code)
    const reference = (currentV2.request.proposals[0] as { parts: Part[] }).parts;
    expect(parts.map((p) => p.slots ?? [])).toEqual(reference.map((p) => p.slots ?? []));
    expect(c.legacy_design_id).toBe(storedV2.response.results[0].design_id);
    expect(c.saved_thickness_mm).toBe(4);
  });

  it("leaves the stored row byte-for-byte unchanged", () => {
    const fileText = readFileSync(FIXTURE, "utf-8");
    const fromFile = JSON.parse(fileText) as { response: unknown };
    const stored = deepFreeze(row(JSON.parse(JSON.stringify(fromFile.response))));
    const before = JSON.stringify(stored);
    expect(parseBatch(stored)).not.toBeNull();                       // a write to the frozen row would throw
    expect(JSON.stringify(stored)).toBe(before);
    expect(JSON.stringify(stored.response)).toBe(JSON.stringify(fromFile.response));
    expect(JSON.stringify(stored.response)).toContain('"width":"T"');
  });

  it("a rejected stored result has no proposal and nothing to convert", () => {
    const b = parseBatch(row(clone(storedV2.response)))!;
    const rejected = storedV2.response.results.filter((r) => r.status === "rejected").map((r) => r.index);
    for (const i of rejected) expect(b.legacy![i]).toBeUndefined();
  });

  it("a version 3 row already written by W1d (it has an inventory revision) is not converted", () => {
    const b = parseBatch(row(clone(currentV2.response)));
    expect(b).not.toBeNull();
    expect(b!.legacy).toBeNull();
  });

  it("a version 4 row must be in the current form: the W1c form is refused there", () => {
    expect(parseBatch(row(clone(storedV2.response), 4))).toBeNull();
  });
});

describe("L3: ambiguous slot data is refused for the whole proposal, with the path", () => {
  const cases: [string, (s: Slot) => void, string][] = [
    ["4.2", (s) => { s.width = 4.2; }, "/parts/0/slots/0/width"],
    ['"t"', (s) => { s.width = "t"; }, "/parts/0/slots/0/width"],
    ['" T"', (s) => { s.width = " T"; }, "/parts/0/slots/0/width"],
    ['"2T"', (s) => { s.width = "2T"; }, "/parts/0/slots/0/width"],
    ["null", (s) => { s.width = null; }, "/parts/0/slots/0/width"],
    ["a missing width", (s) => { delete s.width; }, "/parts/0/slots/0/width"],
    ["an id with \"T\"", (s) => { s.id = "s1"; }, "/parts/0/slots/0/id"],
  ];
  it.each(cases)("refuses %s", (_label, change, path) => {
    const r = stand();
    change(r.proposal.parts[0].slots![0]);
    const c = convertV3Result(r);
    expect(c?.status).toBe("cannot_convert");
    expect(codes(c)).toContainEqual(["LEGACY_SLOT_AMBIGUOUS", path]);
  });
});

describe("L4: stock rebinding: thickness, category and process must all match (milestone 5 review)", () => {
  // The real W1c row: result 0 was compiled for stock group G1 = 4 mm, slot clearance 0.2 mm. Stored G1 was
  // demo-box (corrugated cardboard) + demo-lids (cardboard). The row records no process kind and no clearance basis.
  const stored = () => clone(storedV2.response) as unknown as { results: Res[]; stock_groups: { groups: StockGroup[] } };
  const materials = () => clone(storedV2.request.materials) as MaterialPayload[];
  type Live = StockClasses["groups"][number];
  const liveClasses = (edit: (g: Live[]) => void = () => undefined): StockClasses => {
    const c = clone(CLASSES);
    edit(c.groups);
    return c;
  };
  const establish = (r = stored(), m = materials()) => establishStoredStock(r.results[0], r.stock_groups.groups, m);
  /** A stored result that does record its process, as a W1d record would. */
  const withProcess = (kind = "knife", basis = "process_default") => {
    const r = stored();
    r.results[0].compile_options = { ...r.results[0].compile_options!, process: { kind, slot_clearance_total_mm: 0.2, slot_clearance_basis: basis },
                                     slot_clearance_basis: basis };
    return r;
  };
  /** The stored group narrowed to one material (so one category). */
  const onlyMaterial = (r: ReturnType<typeof stored>, id: string) => {
    r.stock_groups.groups.find((g) => g.group === "G1")!.material_ids = [id];
    return r;
  };

  it("reads what the W1c record establishes, and no more", () => {
    const e = establish();
    expect(e).toEqual({ ok: true, stock: { thickness_mm: 4, categories: ["cardboard", "corrugated_cardboard"], slot_clearance_total_mm: 0.2,
                                           process_kind: null, slot_clearance_basis: null, processEstablished: false } });
  });

  it("the predicate needs all three", () => {
    const e = establish();
    if (!e.ok) throw new Error(e.reason);
    const [g1, , g3] = CLASSES.groups;                                // G1 cardboard 4 mm, G3 plywood 6 mm
    expect(classMatches(g1, e.stock)).toBe(true);
    expect(classMatches({ ...g1, thickness_mm: 4.01 }, e.stock)).toBe(false);                      // thickness
    expect(classMatches({ ...g1, category: "plywood" }, e.stock)).toBe(false);                     // category
    expect(classMatches({ ...g1, process: { ...g1.process, slot_clearance_total_mm: 0.3 } }, e.stock)).toBe(false);   // clearance
    expect(classMatches(g3, e.stock)).toBe(false);
  });

  it("multiple valid classes: the real W1c row asks for a choice between the 4 mm card and the 4 mm corrugated board", () => {
    const b = rebindStock(establish(), CLASSES);
    expect(b.status).toBe("ambiguous");
    if (b.status !== "ambiguous") return;
    expect(b.reason).toBe("several_match");
    expect(b.candidates.map((c) => [c.group, c.category])).toEqual([["G1", "cardboard"], ["G2", "corrugated_cardboard"]]);
  });

  it("exactly one valid class with the process recorded: bound automatically", () => {
    const b = rebindStock(establish(onlyMaterial(withProcess(), "demo-box")), CLASSES);
    expect(b).toMatchObject({ status: "bound", label: "G2", category: "corrugated_cardboard" });
  });

  it("exactly one valid class but the process not recorded (W1c): not bound, the user confirms", () => {
    const b = rebindStock(establish(onlyMaterial(stored(), "demo-box")), CLASSES);
    expect(b.status).toBe("ambiguous");
    if (b.status !== "ambiguous") return;
    expect(b.reason).toBe("process_not_recorded");
    expect(b.candidates.map((c) => c.group)).toEqual(["G2"]);
  });

  it("adversarial (a): thickness matches, category differs: refused as out of date, never bound", () => {
    // the stored group was 4 mm corrugated board; the only 4 mm classes now are plywood
    const classes = liveClasses((g) => { g.splice(0, 2, { ...g[0], category: "plywood", stock_class_id: "sc-0000000000a1" }); });
    expect(rebindStock(establish(onlyMaterial(withProcess(), "demo-box")), classes).status).toBe("out_of_date");
    expect(rebindStock(establish(onlyMaterial(stored(), "demo-box")), classes).status).toBe("out_of_date");
  });

  it("adversarial (b): thickness and category match, process differs: refused as out of date, never bound", () => {
    const clearance = liveClasses((g) => g.forEach((c) => { c.process = { ...c.process, slot_clearance_total_mm: 0.3 }; }));
    expect(rebindStock(establish(onlyMaterial(withProcess(), "demo-box")), clearance).status).toBe("out_of_date");
    expect(rebindStock(establish(), clearance).status).toBe("out_of_date");                        // W1c row too
    const kind = liveClasses((g) => g.forEach((c) => { c.process = { ...c.process, kind: "laser" }; }));
    expect(rebindStock(establish(onlyMaterial(withProcess("knife"), "demo-box")), kind).status).toBe("out_of_date");
    const basis = liveClasses((g) => g.forEach((c) => { c.process = { ...c.process, slot_clearance_basis: "measured_test_fit" }; }));
    expect(rebindStock(establish(onlyMaterial(withProcess("knife", "process_default"), "demo-box")), basis).status).toBe("out_of_date");
  });

  it("no valid class: out of date", () => {
    const none = liveClasses((g) => g.splice(0, 2));                // only the 6 mm plywood is left
    expect(rebindStock(establish(), none).status).toBe("out_of_date");
  });

  const broken: [string, (r: ReturnType<typeof stored>, m: MaterialPayload[]) => void, RegExp][] = [
    ["the stored group is missing", (r) => { r.stock_groups.groups = r.stock_groups.groups.filter((g) => g.group !== "G1"); }, /not in the stored stock groups/],
    ["a group material is not in the stored materials", (_r, m) => { m.splice(m.findIndex((x) => x.id === "demo-lids"), 1); }, /not in the stored materials/],
    ["a material has no category", (_r, m) => { m[0].category = ""; }, /has no category/],
    ["a material is not the group's thickness", (_r, m) => { m.find((x) => x.id === "demo-box")!.thickness_mm = 5; }, /is not 4 mm thick/],
    ["the group's thickness differs from the result's", (r) => { r.stock_groups.groups[0].thickness_mm = 5; }, /compiled for 4 mm/],
    ["the group lists no materials", (r) => { r.stock_groups.groups[0].material_ids = []; }, /lists no materials/],
    ["the clearance is not recorded", (r) => { delete (r.results[0].compile_options as unknown as Record<string, unknown>).slot_clearance_mm; }, /slot clearance/],
    ["no compile options", (r) => { r.results[0].compile_options = null; }, /thickness it was compiled for/],
  ];
  it.each(broken)("missing or inconsistent metadata (%s): refused, no binding and no choice", (_label, change, reason) => {
    const r = stored();
    const m = materials();
    change(r, m);
    const e = establishStoredStock(r.results[0], r.stock_groups.groups, m);
    expect(e.ok).toBe(false);
    const b = rebindStock(e, CLASSES);
    expect(b.status).toBe("refused");
    if (b.status === "refused") expect(b.reason).toMatch(reason);
  });

  it("binds by stock class ID only", () => {
    expect(bindProposal({ stock_group: "G1" }, "sc-1a83e3fa3254")).toEqual({ stock_group: "sc-1a83e3fa3254" });
    expect(() => bindProposal({ stock_group: "G1" }, "G2")).toThrow();
  });
});

describe("L6: slot identity", () => {
  it("maps old positions to new ids by stored order, and leaves the stored findings as they were", () => {
    const r = stand();
    r.proposal.parts[0].slots!.push({ ...r.proposal.parts[0].slots![1] });     // a third slot on S1
    r.findings = [{ code: "SLOT_BOUNDS", check: "C3", severity: "error", path: "/parts/0/slots/1/at_mm", message: "S1 slot 2: ...",
                    measured: 1, limit: 8, unit: "mm", part_id: "S1", data: { slot: 2 } }];
    const before = JSON.stringify(r.findings);
    const c = convertV3Result(r);
    expect(c?.status).toBe("converted");
    if (c?.status !== "converted") return;
    expect((c.proposal.parts as Part[])[0].slots!.map((s) => s.id)).toEqual(["s1", "s2", "s3"]);
    expect(c.slot_map.filter((m) => m.part_id === "S1")).toEqual([
      { part_id: "S1", from_path: "/parts/0/slots/0", to_id: "s1" },
      { part_id: "S1", from_path: "/parts/0/slots/1", to_id: "s2" },
      { part_id: "S1", from_path: "/parts/0/slots/2", to_id: "s3" }]);
    expect(JSON.stringify(r.findings)).toBe(before);                 // not re-keyed
  });
});

describe("L7: unexpected or inconsistent records are refused, with nothing converted", () => {
  const finding = (path: string | null, part_id: string | null, data: Record<string, unknown> = {}) =>
    ({ code: "SLOT_BOUNDS", check: "C3", severity: "error" as const, path, message: "stored", measured: null, limit: null, unit: null, part_id, data });
  const cases: [string, (r: Res) => void, [string, string]][] = [
    ["joints", (r) => { r.proposal.joints = []; }, ["LEGACY_RECORD_UNEXPECTED", "/joints"]],
    ["functional_checks", (r) => { r.proposal.functional_checks = []; }, ["LEGACY_RECORD_UNEXPECTED", "/functional_checks"]],
    ["a slot id", (r) => { r.proposal.parts[1].slots![0].id = "s1"; }, ["LEGACY_RECORD_UNEXPECTED", "/parts/1/slots/0/id"]],
    ["a finding at slot 3 of a two-slot part", (r) => { r.findings = [finding("/parts/0/slots/3/at_mm", "S1")]; }, ["LEGACY_RECORD_INCONSISTENT", "/findings/0"]],
    ["data.slot 4 on a two-slot part", (r) => { r.findings = [finding("/parts/0/slots/1", "S1", { slot: 4 })]; }, ["LEGACY_RECORD_INCONSISTENT", "/findings/0"]],
    ["part index 9 of 4", (r) => { r.findings = [finding("/parts/9/outline_mm", null)]; }, ["LEGACY_RECORD_INCONSISTENT", "/findings/0"]],
    ["a part_id that does not match", (r) => { r.findings = [finding("/parts/0/slots/0", "S2")]; }, ["LEGACY_RECORD_INCONSISTENT", "/findings/0"]],
    ["9 slots on one part", (r) => { r.proposal.parts[0].slots = Array.from({ length: 9 }, (_, i) => ({ edge: "v_min", at_mm: 10 + i, width: "T", depth_mm: 12 })); },
     ["LEGACY_SLOT_COUNT", "/parts/0/slots"]],
  ];
  it.each(cases)("refuses %s", (_label, change, expected) => {
    const r = stand();
    change(r);
    const c = convertV3Result(r);
    expect(c?.status).toBe("cannot_convert");
    expect(codes(c)).toContainEqual(expected);
  });

  it("in one batch, refuses the invalid proposal and converts the valid one exactly as on its own, without touching either stored record", () => {
    // two verified W1c results in one stored row: index 0 as captured, index 7 a copy with a malformed "T" slot
    const response = clone(storedV2.response) as unknown as { results: Res[] };
    const bad = clone(response.results[0]);
    bad.index = 7;
    bad.name = "Phone stand, bad slot";
    bad.design_id = "imported:00000000000000aa";
    bad.proposal.parts[1].slots![0].width = " T";
    response.results.push(bad);
    const stored = deepFreeze(row(response));
    const before = JSON.stringify(stored);
    const b = parseBatch(stored);
    expect(b).not.toBeNull();
    expect(b!.legacy![7].status).toBe("cannot_convert");
    expect(codes(b!.legacy![7])).toEqual([["LEGACY_SLOT_AMBIGUOUS", "/parts/1/slots/0/width"]]);
    const alone = parseBatch(row(clone(storedV2.response)))!.legacy![0];
    expect(b!.legacy![0]).toEqual(alone);                           // the valid one is unaffected by its neighbour
    expect(b!.legacy![0].status).toBe("converted");
    expect(JSON.stringify(stored)).toBe(before);                    // neither stored record was touched
    expect(b!.response.results.find((r) => r.index === 7)!.design_id).toBe("imported:00000000000000aa");
  });

  it("keeps the stored design ID and findings apart from the converted proposal", () => {
    const b = parseBatch(row(clone(storedV2.response)))!;
    const c = b.legacy![0];
    if (c.status !== "converted") throw new Error("expected a conversion");
    const savedResult = b.response.results[0];
    expect(c.legacy_design_id).toBe(savedResult.design_id);         // the old ID is kept as it was
    expect(savedResult.findings.map((f) => f.code)).toEqual(["THICKNESS_TOO_THICK", "CATEGORY_UNTESTED"]);   // as stored
    expect("findings" in c.proposal).toBe(false);                   // the converted proposal carries no stored findings
    expect(JSON.stringify(c.proposal)).not.toContain(String(savedResult.design_id));
  });

  it("keeps the stored row byte-identical when a record is refused", () => {
    const response = clone(storedV2.response) as unknown as { results: Res[] };
    response.results[0].proposal.joints = [];
    const stored = deepFreeze(row(response));
    const before = JSON.stringify(stored);
    const b = parseBatch(stored);
    expect(b?.legacy?.[0].status).toBe("cannot_convert");
    expect(JSON.stringify(stored)).toBe(before);
  });
});
