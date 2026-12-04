/**
 * Production planning logic on a REAL engine response (test/fixtures/allocation-plan.json, written by
 * submission/capture/make_allocation_fixture.py from the actual allocation endpoint): geometry validation, the stock a plan
 * may use, what a plan would save, the refusals, and what is drawn and reported. Nothing is mocked.
 */
import { describe, expect, it } from "vitest";
import fixture from "@/test/fixtures/allocation-plan.json";
import { isAllocationResponse, type AllocationResponse } from "../allocationApi";
import type { MaterialPayload } from "../api";
import { remnantProblems, parseStoredCut, parseStoredRemnant, type CutRecord, type RemnantRecord } from "../storage/remnantTypes";
import type { ScrapRecord } from "../storage/scrapTypes";
import { decideCommit, type PlanDraft, type StorageSnapshot } from "./commit";
import { buildDraft, planIdFor } from "./draft";
import { partArea, pointInRing, regionArea, regionProblems, ringArea, ringProblem, type Pt } from "./geometry";
import { canonical, hash14 } from "./identity";
import { buildPlanningInventory, engineCategory, inventoryFingerprint, pieceId, type PlanningPiece } from "./inventory";
import { lineageForest, rootViews, slug, utilization } from "./view";

const RESPONSE = fixture.response as unknown as AllocationResponse;
const REQUEST_MATERIAL = fixture.request.materials[0] as MaterialPayload;
const NOW = "2026-12-03T18:00:00.000Z";

function deepFreeze<T>(o: T): T {
  if (o && typeof o === "object") {
    Object.freeze(o);
    for (const v of Object.values(o as Record<string, unknown>)) deepFreeze(v);
  }
  return o;
}
const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v)) as T;

function scrap(over: Partial<ScrapRecord> = {}): ScrapRecord {
  return {
    id: "SCR-DEMO01", name: "Moving-box corrugated", category: "corrugated_cardboard", material_type: "Single wall", length_mm: 420, width_mm: 297,
    thickness_mm: 4, quantity: 1, condition: "good", notes: "", description: "", used_quantity: 0, image: null, created_at: NOW, updated_at: NOW,
    origin: "user", ...over,
  };
}

/** The piece the engine was given in the fixture, as the planner sends it. */
const SENT: PlanningPiece = {
  piece_id: "SCR-DEMO01#1", kind: "scrap_piece", source_id: "SCR-DEMO01", root_scrap_id: "SCR-DEMO01", label: "Moving-box corrugated", measured: true,
  origin_in_root_mm: [0, 0], payload: REQUEST_MATERIAL,
};

function draftFromFixture(fingerprint = "fp-test"): ReturnType<typeof buildDraft> {
  return buildDraft({ plan: RESPONSE, sent: [SENT], fingerprint, planId: planIdFor(fingerprint, [SENT.piece_id], ["a", "b"], {}), createdAt: NOW });
}

// --- identity and geometry --------------------------------------------------------------------------------

describe("identity", () => {
  it("is deterministic, order-independent for object keys, and sensitive to content", () => {
    expect(canonical({ b: 1, a: [2, { d: 3, c: 4 }] })).toBe(canonical({ a: [2, { c: 4, d: 3 }], b: 1 }));
    expect(hash14({ a: 1 })).toBe(hash14({ a: 1 }));
    expect(hash14({ a: 1 })).not.toBe(hash14({ a: 2 }));
    expect(hash14({ a: 1 })).toMatch(/^[0-9a-f]{14}$/);
  });
});

describe("geometry validation", () => {
  const square: Pt[] = [[0, 0], [10, 0], [10, 10], [0, 10]];
  it("accepts a simple polygon and measures it", () => {
    expect(ringProblem(square)).toBeNull();
    expect(ringArea(square)).toBe(100);
    expect(partArea(square, [[[2, 2], [4, 2], [4, 4], [2, 4]]])).toBe(96);
  });
  it.each([
    ["too few points", [[0, 0], [1, 1]] as Pt[], "fewer than 3"],
    ["a bow-tie (self-crossing)", [[0, 0], [10, 10], [10, 0], [0, 10]] as Pt[], "crosses or touches itself"],
    ["a repeated point", [[0, 0], [0, 0], [10, 0], [10, 10]] as Pt[], "repeats a point"],
    ["no area", [[0, 0], [5, 5], [10, 10]] as Pt[], "no area"],
    ["a point outside the range", [[0, 0], [3000, 0], [3000, 10]] as Pt[], "outside 0 to 2000"],
    ["a non-finite coordinate", [[0, 0], [Number.NaN, 0], [10, 10]] as Pt[], "not a number"],
  ])("refuses %s", (_name, ring, fragment) => {
    expect(ringProblem(ring)).toContain(fragment);
  });
  it("refuses a hole outside the piece, overlapping holes, an outline not in its own frame, and wrong bounds", () => {
    expect(regionProblems(10, 10, null, [[[20, 20], [30, 20], [30, 30], [20, 30]]]).join()).toContain("not inside the piece");
    expect(regionProblems(10, 10, null, [[[1, 1], [5, 1], [5, 5], [1, 5]], [[3, 3], [8, 3], [8, 8], [3, 8]]]).join()).toContain("overlap");
    expect(regionProblems(10, 10, [[1, 1], [11, 1], [11, 11], [1, 11]], []).join()).toContain("does not start at 0, 0");
    expect(regionProblems(12, 10, square, []).join()).toContain("bounding box");
    expect(regionProblems(10, 10, square, [])).toEqual([]);
  });
  it("tests points on the boundary as inside", () => {
    expect(pointInRing([0, 5], square)).toBe(true);
    expect(pointInRing([5, 5], square)).toBe(true);
    expect(pointInRing([11, 5], square)).toBe(false);
  });
});

// --- the real response -----------------------------------------------------------------------------------

describe("the allocation response", () => {
  it("is accepted by the guard, and the guard refuses damaged copies", () => {
    expect(isAllocationResponse(RESPONSE)).toBe(true);
    const noCheck = clone(RESPONSE) as unknown as Record<string, unknown>;
    delete noCheck.check;
    expect(isAllocationResponse(noCheck)).toBe(false);
    const orphan = clone(RESPONSE);
    orphan.pieces[1].parent_id = "NO-SUCH-PIECE";
    expect(isAllocationResponse(orphan)).toBe(false);
    const noSheet = clone(RESPONSE);
    delete noSheet.products[0].sheet_request;
    expect(isAllocationResponse(noSheet)).toBe(false);
    const badOp = clone(RESPONSE);
    badOp.operations[0].piece_id = "ghost";
    expect(isAllocationResponse(badOp)).toBe(false);
    const badRing = clone(RESPONSE);
    (badRing.pieces[0] as unknown as { excluded_regions_mm: unknown }).excluded_regions_mm = [[[1, "x"]]];
    expect(isAllocationResponse(badRing)).toBe(false);
    expect(isAllocationResponse(null)).toBe(false);
    expect(isAllocationResponse({})).toBe(false);
  });

  it("is a real plan: both products on one sheet, the second on a remnant of the first, and the independent check passed", () => {
    expect(RESPONSE.check.passed).toBe(true);
    expect(RESPONSE.products.map((p) => p.allocated)).toEqual([true, true]);
    expect(RESPONSE.operations.map((o) => o.piece_id)).toEqual(["SCR-DEMO01#1", expect.stringMatching(/^SCR-DEMO01#1\/op1\./)]);
    expect(RESPONSE.search.orders_evaluated).toBe(2);
  });
});

// --- the stock a plan may use --------------------------------------------------------------------------------

describe("planning inventory", () => {
  it("expands a scrap into stable physical pieces and never edits the scrap", () => {
    const s = deepFreeze(scrap({ quantity: 3 }));
    const { pieces, skipped } = buildPlanningInventory([s], [], []);
    expect(pieces.map((p) => p.piece_id)).toEqual(["SCR-DEMO01#1", "SCR-DEMO01#2", "SCR-DEMO01#3"]);
    expect(pieces.every((p) => p.payload.quantity === 1 && p.measured && p.kind === "scrap_piece")).toBe(true);
    expect(skipped).toEqual([]);
  });

  it("leaves out a piece that a saved plan cut, and keeps the other pieces of the same scrap with the same ids", () => {
    const cut: CutRecord = { record_version: 1, piece_id: "SCR-DEMO01#2", kind: "scrap_piece", root_scrap_id: "SCR-DEMO01", plan_id: "PLN-00000000000001", operation_ids: ["op1"], products: ["A"], saved_at: NOW };
    const { pieces } = buildPlanningInventory([scrap({ quantity: 3 })], [], [cut]);
    expect(pieces.map((p) => p.piece_id)).toEqual(["SCR-DEMO01#1", "SCR-DEMO01#3"]);
  });

  it("skips what the engine cannot use, and says why; maps plastic to the engine's name", () => {
    const { pieces, skipped } = buildPlanningInventory([scrap({ id: "SCR-NOTHICK", thickness_mm: null }), scrap({ id: "SCR-PLASTIC", category: "plastic" }), scrap({ id: "SCR-USED", used_quantity: 1 })], [], []);
    expect(skipped).toEqual([{ id: "SCR-NOTHICK", reason: "thickness has not been measured" }]);
    expect(pieces.map((p) => p.piece_id)).toEqual(["SCR-PLASTIC#1"]);
    expect(pieces[0].payload.category).toBe("plastic_sheet");
    expect(engineCategory("plastic")).toBe("plastic_sheet");
    expect(engineCategory("granite")).toBeNull();
  });

  it("has a fingerprint that ignores order and changes with any piece or any dimension", () => {
    const a = buildPlanningInventory([scrap({ id: "SCR-A" }), scrap({ id: "SCR-B", length_mm: 300 })], [], []).pieces;
    const fp = inventoryFingerprint(a);
    expect(inventoryFingerprint([...a].reverse())).toBe(fp);
    expect(inventoryFingerprint(buildPlanningInventory([scrap({ id: "SCR-A" }), scrap({ id: "SCR-B", length_mm: 301 })], [], []).pieces)).not.toBe(fp);
    expect(inventoryFingerprint(buildPlanningInventory([scrap({ id: "SCR-A" })], [], []).pieces)).not.toBe(fp);
  });
});

// --- what a plan would save ------------------------------------------------------------------------------

describe("the draft of a plan", () => {
  const { draft, notSaved, problems } = draftFromFixture();

  it("has no problems and consumes exactly the one scrap piece the engine cut", () => {
    expect(problems).toEqual([]);
    expect(draft.cuts).toHaveLength(1);
    expect(draft.cuts[0]).toMatchObject({ piece_id: "SCR-DEMO01#1", kind: "scrap_piece", root_scrap_id: "SCR-DEMO01", operation_ids: ["op1", "op2"] });
    expect(draft.cuts[0].products.sort()).toEqual(RESPONSE.products.map((p) => p.label).sort());
  });

  it("saves only the leaf remnants, each valid by its own geometry, with the inherited properties and the full lineage", () => {
    const leaves = RESPONSE.pieces.filter((p) => p.parent_id !== null && p.status === "available");
    expect(draft.remnants.map((r) => r.lineage.produced_by).sort()).toEqual(leaves.map((l) => l.produced_by).sort());
    expect(draft.remnants.length).toBeGreaterThan(0);
    for (const r of draft.remnants) {
      expect(remnantProblems(r)).toEqual([]);
      expect(r.category).toBe("corrugated_cardboard");
      expect(r.thickness_mm).toBe(4);
      expect(r.flute_dir).toBe("length");
      expect(r.measurement).toMatchObject({ source: "derived_from_cut_layout", measured: false });
      expect(r.lineage.source_piece_id).toBe("SCR-DEMO01#1");
      expect(r.lineage.chain[0]).toBe("SCR-DEMO01#1");
      expect(r.lineage.root_scrap_id).toBe("SCR-DEMO01");
      expect(r.lineage.operations.at(-1)).toBe(r.lineage.produced_by);
      expect(r.id).toMatch(/^RMN-[0-9a-f]{14}$/);
      // its real area equals what the engine reported, and the damaged region of the original is not part of it
      expect(regionArea(r.length_mm, r.width_mm, r.outline_mm, r.excluded_regions_mm)).toBeCloseTo(r.usable_area_mm2, 0);
    }
    const intermediate = RESPONSE.pieces.find((p) => p.status === "consumed" && p.parent_id !== null)!;
    expect(draft.remnants.some((r) => r.id.includes(intermediate.id))).toBe(false);
    const second = draft.remnants.find((r) => r.lineage.chain.length === 2)!;
    expect(second.lineage.chain).toEqual(["SCR-DEMO01#1", intermediate.id]);
    expect(second.lineage.operations).toEqual(["op1", "op2"]);
  });

  it("derives each remnant's place in the original scrap by adding the offsets along its chain", () => {
    for (const r of draft.remnants) {
      const leaf = RESPONSE.pieces.find((p) => p.produced_by === r.lineage.produced_by && p.parent_id !== null && p.status === "available")!;
      expect(r.lineage.origin_in_root_mm).toEqual(leaf.origin_in_root_mm);               // the source is a whole scrap piece: offset (0, 0)
      expect(r.lineage.origin_in_source_mm).toEqual(leaf.origin_in_root_mm);
    }
  });

  it("gives the same ids when built twice, so saving the same remnants again is recognisable as a duplicate", () => {
    const again = draftFromFixture().draft;
    expect(again.remnants.map((r) => r.id)).toEqual(draft.remnants.map((r) => r.id));
    expect(new Set(draft.remnants.map((r) => r.id)).size).toBe(draft.remnants.length);
  });

  it("round-trips through the storage parsers unchanged, and the parsers refuse tampered rows", () => {
    for (const r of draft.remnants) expect(parseStoredRemnant(JSON.parse(JSON.stringify(r)))).toEqual(r);
    expect(parseStoredCut(JSON.parse(JSON.stringify(draft.cuts[0])))).toEqual(draft.cuts[0]);
    const r = clone(draft.remnants[0]);
    expect(parseStoredRemnant({ ...r, record_version: 2 })).toBeNull();
    expect(parseStoredRemnant({ ...r, category: "granite" })).toBeNull();
    expect(parseStoredRemnant({ ...r, usable_area_mm2: r.usable_area_mm2 + 100 })).toBeNull();
    expect(parseStoredRemnant({ ...r, measurement: { ...r.measurement, measured: true } })).toBeNull();
    expect(parseStoredRemnant({ ...r, lineage: { ...r.lineage, chain: ["somewhere-else"] } })).toBeNull();
    expect(parseStoredRemnant({ ...r, excluded_regions_mm: [[[0, 0], [10, 10], [10, 0], [0, 10]]] })).toBeNull();
    expect(parseStoredRemnant("not a record")).toBeNull();
    expect(parseStoredCut({ ...draft.cuts[0], kind: "other" })).toBeNull();
  });

  it("does not save a leftover the engine kept out of stock, and reports it", () => {
    const tiny = clone(RESPONSE);
    const leaf = tiny.pieces.find((p) => p.status === "available" && p.parent_id !== null)!;
    leaf.status = "ineligible";
    leaf.ineligible_reason = "area 100 mm2 is under the 2500 mm2 minimum";
    const r = buildDraft({ plan: tiny, sent: [SENT], fingerprint: "fp", planId: planIdFor("fp", ["x"], [], {}), createdAt: NOW });
    expect(r.notSaved).toEqual([{ id: leaf.id, reason: "area 100 mm2 is under the 2500 mm2 minimum", usable_area_mm2: leaf.usable_area_mm2 }]);
    expect(r.draft.remnants.some((x) => x.lineage.produced_by === leaf.produced_by)).toBe(false);
    expect(notSaved).toEqual([]);
  });

  it("refuses to draft a plan that cut stock it was never given", () => {
    const r = buildDraft({ plan: RESPONSE, sent: [], fingerprint: "fp", planId: planIdFor("fp", [], [], {}), createdAt: NOW });
    expect(r.problems.join()).toContain("not part of the stock sent to it");
    expect(r.draft.remnants).toEqual([]);
    expect(r.draft.cuts).toEqual([]);
  });
});

// --- saving: every refusal -------------------------------------------------------------------------------

describe("the decision to save", () => {
  function fresh(): { snap: StorageSnapshot; draft: PlanDraft } {
    const scraps = [scrap()];
    const fp = inventoryFingerprint(buildPlanningInventory(scraps, [], []).pieces);
    const { draft } = draftFromFixture(fp);
    return { snap: { scraps, remnants: [], cuts: [] }, draft };
  }
  const apply = (snap: StorageSnapshot, d: PlanDraft): StorageSnapshot => ({ scraps: snap.scraps, remnants: [...snap.remnants, ...d.remnants], cuts: [...snap.cuts, ...d.cuts] });

  it("accepts a plan against the stock it was made from, without touching a frozen copy of the inventory", () => {
    const { snap, draft } = fresh();
    expect(decideCommit(deepFreeze(snap), deepFreeze(draft))).toEqual({ ok: true });
  });

  it("refuses the same plan a second time as a duplicate, and adds nothing", () => {
    const { snap, draft } = fresh();
    const after = apply(snap, draft);
    const again = decideCommit(after, draft);
    expect(again).toMatchObject({ ok: false, code: "duplicate" });
  });

  it("refuses a different plan that cuts a piece already cut", () => {
    const { snap, draft } = fresh();
    const other: PlanDraft = { ...draft, plan_id: "PLN-ffffffffffffff", remnants: [], cuts: draft.cuts.map((c) => ({ ...c, plan_id: "PLN-ffffffffffffff" })) };
    expect(decideCommit(apply(snap, draft), other)).toMatchObject({ ok: false, code: "consumed" });
  });

  it("refuses a plan made from stock that has changed since (stale), in every way the stock can change", () => {
    const { snap, draft } = fresh();
    const stale = (s: StorageSnapshot) => decideCommit(s, draft);
    expect(stale({ ...snap, scraps: [...snap.scraps, scrap({ id: "SCR-NEW000" })] })).toMatchObject({ ok: false, code: "stale" });
    expect(stale({ ...snap, scraps: [scrap({ length_mm: 421 })] })).toMatchObject({ ok: false, code: "stale" });
    expect(stale({ ...snap, scraps: [scrap({ thickness_mm: 4.5 })] })).toMatchObject({ ok: false, code: "stale" });
    expect(stale({ ...snap, scraps: [scrap({ quantity: 2 })] })).toMatchObject({ ok: false, code: "stale" });
    expect(stale({ ...snap, scraps: [] })).toMatchObject({ ok: false, code: "invalid" });                    // the original scrap is gone
  });

  it("refuses an empty plan", () => {
    const { snap, draft } = fresh();
    expect(decideCommit(snap, { ...draft, remnants: [], cuts: [] })).toMatchObject({ ok: false, code: "empty" });
  });

  describe("invalid records", () => {
    const refusals = (mutate: (d: PlanDraft) => void) => {
      const { snap, draft } = fresh();
      const d = clone(draft);
      mutate(d);
      return decideCommit(snap, d);
    };
    it("a self-crossing outline", () => {
      const r = refusals((d) => { d.remnants[0].outline_mm = [[0, 0], [100, 100], [100, 0], [0, 100]]; d.remnants[0].length_mm = 100; d.remnants[0].width_mm = 100; });
      expect(r).toMatchObject({ ok: false, code: "invalid" });
      expect((r as { details: string[] }).details.join()).toContain("crosses or touches itself");
    });
    it("a hole outside the piece", () => {
      const r = refusals((d) => { d.remnants[0].excluded_regions_mm = [[[5000, 5000], [5010, 5000], [5010, 5010]]]; });
      expect(r).toMatchObject({ ok: false, code: "invalid" });
    });
    it("a recorded area that does not match the geometry", () => {
      const r = refusals((d) => { d.remnants[0].usable_area_mm2 += 5000; });
      expect((r as { details: string[] }).details.join()).toContain("does not match the geometry");
    });
    it("a remnant marked as measured", () => {
      const r = refusals((d) => { (d.remnants[0].measurement as { measured: boolean }).measured = true; });
      expect(r).toMatchObject({ ok: false, code: "invalid" });
    });
    it("a remnant whose source piece this plan does not cut", () => {
      const r = refusals((d) => { d.remnants[0].lineage.source_piece_id = "SCR-OTHER#1"; d.remnants[0].lineage.chain[0] = "SCR-OTHER#1"; });
      expect((r as { details: string[] }).details.join()).toContain("is not cut by this plan");
    });
    it("a remnant saved together with its own ancestor, which would count the same material twice", () => {
      const r = refusals((d) => {
        const extra = clone(d.remnants[0]);                      // a second saved remnant that lists the first as its ancestor
        extra.id = "RMN-00000000000001";
        extra.lineage.chain = [...extra.lineage.chain, d.remnants[0].id];
        d.remnants.push(extra);
      });
      expect((r as { details: string[] }).details.join()).toContain("is its ancestor and is saved too");
    });
    it("a cut that names an original scrap that does not exist", () => {
      const r = refusals((d) => { d.cuts[0].root_scrap_id = "SCR-GHOST0"; });
      expect(r).toMatchObject({ ok: false, code: "invalid" });
    });
    it("a record that belongs to another plan", () => {
      const r = refusals((d) => { d.remnants[0].plan.plan_id = "PLN-aaaaaaaaaaaaaa"; });
      expect((r as { details: string[] }).details.join()).toContain("belongs to another plan");
    });
  });
});

// --- successive reuse, pure part ---------------------------------------------------------------------------

describe("a saved remnant becomes stock", () => {
  it("is offered with exactly the geometry, thickness, category and grain it was saved with, and the cut scrap is not offered", () => {
    const scraps = [scrap()];
    const fp = inventoryFingerprint(buildPlanningInventory(scraps, [], []).pieces);
    const { draft } = draftFromFixture(fp);
    const { pieces } = buildPlanningInventory(scraps, draft.remnants, draft.cuts);
    expect(pieces.some((p) => p.piece_id === "SCR-DEMO01#1")).toBe(false);
    expect(pieces.map((p) => p.piece_id).sort()).toEqual(draft.remnants.map((r) => r.id).sort());
    for (const p of pieces) {
      const r = draft.remnants.find((x) => x.id === p.piece_id)!;
      expect(p.kind).toBe("remnant");
      expect(p.measured).toBe(false);
      expect(p.root_scrap_id).toBe("SCR-DEMO01");
      expect(p.origin_in_root_mm).toEqual(r.lineage.origin_in_root_mm);
      expect(p.payload).toMatchObject({ id: r.id, category: r.category, thickness_mm: r.thickness_mm, length_mm: r.length_mm, width_mm: r.width_mm, quantity: 1, flute_dir: "length" });
      expect(p.payload.outline_mm ?? null).toEqual(r.outline_mm);
      expect(p.payload.damaged_mm ?? []).toEqual(r.excluded_regions_mm);
    }
  });

  it("is not offered again once a later plan cut it, and the original scrap is never offered again either", () => {
    const scraps = [scrap()];
    const { draft } = draftFromFixture(inventoryFingerprint(buildPlanningInventory(scraps, [], []).pieces));
    const target = draft.remnants[0];
    const cut: CutRecord = { record_version: 1, piece_id: target.id, kind: "remnant", root_scrap_id: "SCR-DEMO01", plan_id: "PLN-bbbbbbbbbbbbbb", operation_ids: ["op1"], products: ["B"], saved_at: NOW };
    const { pieces } = buildPlanningInventory(scraps, draft.remnants, [...draft.cuts, cut]);
    expect(pieces.map((p) => p.piece_id)).not.toContain(target.id);
    expect(pieces.map((p) => p.piece_id)).not.toContain("SCR-DEMO01#1");
  });

  it("cutting the remnant again (the same piece discovery offers) records it as the source and keeps the original scrap as the root", () => {
    const scraps = [scrap()];
    const first = draftFromFixture(inventoryFingerprint(buildPlanningInventory(scraps, [], []).pieces)).draft;
    const stock = buildPlanningInventory(scraps, first.remnants, first.cuts).pieces;
    const target = stock.find((p) => p.kind === "remnant")!;
    // the engine's response for the next plan, with the saved remnant as the piece it was given
    const next = JSON.parse(JSON.stringify(RESPONSE).replaceAll("SCR-DEMO01#1", target.piece_id)) as AllocationResponse;
    const fp = inventoryFingerprint(stock);
    const { draft, problems } = buildDraft({ plan: next, sent: [target], fingerprint: fp, planId: planIdFor(fp, [target.piece_id], ["b"], {}), createdAt: NOW });
    expect(problems).toEqual([]);
    expect(draft.cuts).toEqual([expect.objectContaining({ piece_id: target.piece_id, kind: "remnant", root_scrap_id: "SCR-DEMO01" })]);
    expect(draft.remnants.length).toBeGreaterThan(0);
    for (const r of draft.remnants) {
      expect(r.lineage.source_piece_id).toBe(target.piece_id);
      expect(r.lineage.chain[0]).toBe(target.piece_id);
      expect(r.lineage.root_scrap_id).toBe("SCR-DEMO01");
      expect(r.measurement.measured).toBe(false);
      expect(first.remnants.map((x) => x.id)).not.toContain(r.id);
    }
    // and the store would accept it on top of the first plan
    expect(decideCommit({ scraps, remnants: first.remnants, cuts: first.cuts }, draft)).toEqual({ ok: true });
  });

  it("chains the offsets: a remnant cut from a saved remnant is placed in the ORIGINAL scrap's frame", () => {
    const scraps = [scrap()];
    const { draft } = draftFromFixture(inventoryFingerprint(buildPlanningInventory(scraps, [], []).pieces));
    const parent = clone(draft.remnants[0]);
    parent.lineage.origin_in_root_mm = [120, 40];                          // as if this remnant sat 120, 40 inside the original
    const savedParent = buildPlanningInventory(scraps, [parent], []).pieces.find((p) => p.piece_id === parent.id)!;
    const child = RESPONSE.pieces.find((p) => p.parent_id !== null && p.status === "available")!;
    const sent = { ...savedParent, piece_id: "SCR-DEMO01#1" };              // reuse the fixture's response as if this remnant had been the source
    const r = buildDraft({ plan: RESPONSE, sent: [sent], fingerprint: "fp", planId: planIdFor("fp", ["x"], [], {}), createdAt: NOW });
    const made = r.draft.remnants.find((x) => x.lineage.produced_by === child.produced_by)!;
    expect(made.lineage.origin_in_root_mm).toEqual([child.origin_in_root_mm[0] + 120, child.origin_in_root_mm[1] + 40]);
    expect(made.lineage.origin_in_source_mm).toEqual(child.origin_in_root_mm);
    expect(made.lineage.root_scrap_id).toBe("SCR-DEMO01");
    expect(made.lineage.source_piece_id).toBe("SCR-DEMO01#1");
  });
});

// --- what is drawn and reported -----------------------------------------------------------------------------

describe("the plan view", () => {
  const views = rootViews(RESPONSE);
  const util = utilization(RESPONSE);

  it("draws the original piece with its real damaged region, every part with its owner, and the remnants with real outlines", () => {
    expect(views).toHaveLength(1);
    const v = views[0];
    expect(v.touched).toBe(true);
    expect(v.excluded).toHaveLength(1);
    expect(v.parts).toHaveLength(6);
    expect(new Set(v.parts.map((p) => p.design_id)).size).toBe(2);
    expect(v.remnants.length).toBeGreaterThan(0);
    // a remnant is drawn from its outline and holes, never from a rectangle: its path has the rings of the engine's polygon
    const leaf = v.remnants[0];
    const rings = (leaf.piece.outline_mm ? 1 : 1) + leaf.piece.excluded_regions_mm.length;
    expect((leaf.path.match(/M/g) ?? []).length).toBe(rings);
    const verts = (leaf.piece.outline_mm?.length ?? 4) + leaf.piece.excluded_regions_mm.reduce((s, h) => s + h.length, 0);
    expect((leaf.path.match(/[ML]/g) ?? []).length).toBe(verts);
    expect(v.viewBox).toBe("0 0 420 297");
  });

  it("puts every part inside the original piece's drawing area, with the y axis flipped for the screen", () => {
    const v = views[0];
    for (const p of v.parts) {
      const nums = [...p.path.matchAll(/[ML]([-0-9.]+) ([-0-9.]+)/g)].map((m) => [Number(m[1]), Number(m[2])]);
      expect(nums.length).toBeGreaterThanOrEqual(4);
      for (const [x, y] of nums) {
        expect(x).toBeGreaterThanOrEqual(0);
        expect(x).toBeLessThanOrEqual(420);
        expect(y).toBeGreaterThanOrEqual(0);
        expect(y).toBeLessThanOrEqual(297);
      }
    }
  });

  it("reports areas recomputed from the polygons, and they agree with the engine's own totals", () => {
    expect(util.roots).toHaveLength(1);
    const r = util.roots[0];
    expect(r.usable_mm2).toBeCloseTo(420 * 297 - 40 * 40, 3);                       // the 40 x 40 damaged region is excluded
    const divider = 2 * (120 * 50 - 4.2 * 25);
    expect(r.parts_mm2).toBeGreaterThan(divider);
    expect(r.agrees_with_engine).toBe(true);
    expect(r.parts_mm2 + r.kerf_mm2 + r.remnant_mm2 + r.ineligible_mm2).toBeCloseTo(r.usable_mm2, 1);
    expect(r.utilization).toBeCloseTo(r.parts_mm2 / r.usable_mm2, 10);
    expect(util.total.parts_mm2).toBeCloseTo(r.parts_mm2, 6);
  });

  it("reports an uncut piece as unused, with no utilization", () => {
    const two = clone(RESPONSE);
    const spare = clone(two.pieces[0]);
    spare.id = "SCR-SPARE#1"; spare.root_id = "SCR-SPARE#1"; spare.excluded_regions_mm = [];
    two.pieces.push(spare);
    const u = utilization(two);
    const s = u.roots.find((r) => r.root_id === "SCR-SPARE#1")!;
    expect(s).toMatchObject({ touched: false, utilization: null, parts_mm2: 0, remnant_mm2: 0 });
    expect(u.total.usable_mm2).toBeCloseTo(u.roots.find((r) => r.touched)!.usable_mm2, 6);   // untouched stock is not counted in the plan's utilization
  });

  it("flags a disagreement with the engine instead of hiding it", () => {
    const off = clone(RESPONSE);
    off.summary[0].parts_area_mm2 += 50;
    expect(utilization(off).roots[0].agrees_with_engine).toBe(false);
  });

  it("builds the parent-child tree from the pieces' own links", () => {
    const [root] = lineageForest(RESPONSE);
    expect(root.piece.id).toBe("SCR-DEMO01#1");
    expect(root.children).toHaveLength(1);
    expect(root.children[0].piece.status).toBe("consumed");
    expect(root.children[0].children.length).toBeGreaterThan(0);
    expect(root.children[0].children[0].piece.parent_id).toBe(root.children[0].piece.id);
  });

  it("makes file-name fragments safe", () => {
    expect(slug("Pen and brush cross divider")).toBe("Pen-and-brush-cross-divider");
    expect(slug("../../etc/passwd")).toBe("etc-passwd");
    expect(slug("***")).toBe("x");
    expect(slug("a".repeat(100))).toHaveLength(40);
  });
});

describe("pieceId", () => {
  it("is stable", () => expect(pieceId("SCR-AAAAAA", 2)).toBe("SCR-AAAAAA#2"));
});

// keeps the unused-import linter honest and documents what the pure layer does not do
describe("what is not in this layer", () => {
  it("has no storage access: the draft and the decision are plain data in, plain data out", () => {
    const plain = decideCommit({ scraps: [], remnants: [], cuts: [] }, { plan_id: "PLN-00000000000000", fingerprint: "x", remnants: [], cuts: [] });
    expect(plain).toMatchObject({ ok: false, code: "empty" });
    const r: RemnantRecord | null = parseStoredRemnant(undefined);
    expect(r).toBeNull();
  });
});
