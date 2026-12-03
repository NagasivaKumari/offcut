/**
 * Real scrap geometry through the storage layer: what is accepted, what is refused, what is read back, who may change a scrap that
 * saved plans refer to, and exactly what reaches the engine (the real outline and exclusions, never a bounding box).
 */
import { describe, expect, it } from "vitest";
import { toPayload, payloadsFor } from "../materials";
import { buildPlanningInventory, inventoryFingerprint } from "../production/inventory";
import { changedStockFields, scrapLock, STOCK_FIELDS } from "./scrapLock";
import type { CutRecord, RemnantRecord } from "./remnantTypes";
import {
  explainInvalidScrap, isIrregular, normaliseScrapInput, parseStoredScrap, scrapEngineGeometry, scrapUsableArea, validateScrapInput,
  type ScrapInput, type ScrapRecord,
} from "./scrapTypes";

type Pt = [number, number];
const L: Pt[] = [[0, 0], [200, 0], [200, 80], [80, 80], [80, 200], [0, 200]];
const HOLE: Pt[] = [[20, 20], [40, 20], [40, 40], [20, 40]];
const DAMAGE: Pt[] = [[160, 0], [200, 0], [200, 30], [160, 30]];
const NOW = "2026-12-04T09:00:00.000Z";

function input(over: Partial<ScrapInput> = {}): ScrapInput {
  return { name: "Box offcut", category: "corrugated_cardboard", material_type: "Single wall", length_mm: 100, width_mm: 60, thickness_mm: 4, quantity: 1, condition: "good", notes: "", ...over };
}
function record(over: Partial<ScrapRecord> = {}): ScrapRecord {
  return { ...input(), id: "SCR-ABC123", description: "", used_quantity: 0, image: null, created_at: NOW, updated_at: NOW, origin: "user", ...over } as ScrapRecord;
}
const lShaped = (): Pick<ScrapInput, "length_mm" | "width_mm" | "outline_mm" | "holes_mm" | "damage_mm" | "flute_dir"> => ({ length_mm: 200, width_mm: 200, outline_mm: L, holes_mm: [HOLE], damage_mm: [DAMAGE], flute_dir: "length" });

describe("a plain rectangle is exactly what it always was", () => {
  it("validates, normalises and reads back with no geometry keys at all", () => {
    expect(validateScrapInput(input())).toEqual({});
    const n = normaliseScrapInput(input({ outline_mm: null, holes_mm: [], damage_mm: [], flute_dir: null }));
    expect(Object.keys(n).sort()).toEqual(["category", "condition", "description", "length_mm", "material_type", "name", "notes", "quantity", "thickness_mm", "width_mm"]);
    const stored = record();
    expect(parseStoredScrap(JSON.parse(JSON.stringify(stored)))).toEqual(stored);
    expect(Object.keys(parseStoredScrap(JSON.parse(JSON.stringify(stored)))!)).not.toContain("outline_mm");
    expect(isIrregular(stored)).toBe(false);
    expect(toPayload(stored, 5)).toEqual({ id: "SCR-ABC123", name: "Box offcut", category: "corrugated_cardboard", length_mm: 100, width_mm: 60, thickness_mm: 4, quantity: 1 });
  });
});

describe("validating input with geometry", () => {
  it("accepts an L-shape with a hole, damage touching the edge and a flute direction", () => {
    expect(validateScrapInput(input({ ...lShaped(), length_mm: Number.NaN, width_mm: Number.NaN }))).toEqual({});
  });
  it("takes length and width from the outline, whatever was typed, and moves the outline into its own frame", () => {
    const n = normaliseScrapInput(input({ length_mm: 1, width_mm: 1, outline_mm: L.map(([x, y]) => [x + 100, y + 50] as Pt), holes_mm: [HOLE.map(([x, y]) => [x + 100, y + 50] as Pt)] }));
    expect([n.length_mm, n.width_mm]).toEqual([200, 200]);
    expect(n.outline_mm).toEqual(L);
    expect(n.holes_mm).toEqual([HOLE]);
  });
  it.each([
    ["a self-crossing outline", { outline_mm: [[0, 0], [100, 100], [100, 0], [0, 100]] as Pt[] }, "outline_mm", "crosses or touches itself"],
    ["a hole outside the piece", { holes_mm: [[[500, 500], [510, 500], [510, 510], [500, 510]] as Pt[]] }, "holes_mm", "not inside the piece"],
    ["a hole touching the edge", { holes_mm: [[[0, 10], [10, 10], [10, 20], [0, 20]] as Pt[]] }, "holes_mm", "touches the outline"],
    ["damage outside the piece", { damage_mm: [[[90, 50], [120, 50], [120, 70], [90, 70]] as Pt[]] }, "damage_mm", "not inside the piece"],
    ["overlapping regions", { holes_mm: [[[10, 10], [30, 10], [30, 30], [10, 30]] as Pt[]], damage_mm: [[[20, 20], [40, 20], [40, 40], [20, 40]] as Pt[]] }, "damage_mm", "overlap or touch"],
    ["a region of under 1 mm2", { holes_mm: [[[10, 10], [10.5, 10], [10.5, 11], [10, 11]] as Pt[]] }, "holes_mm", "under the 1 mm2 minimum"],
  ])("refuses %s, naming the field and the reason", (_n, over, field, fragment) => {
    const e = validateScrapInput(input(over)) as Record<string, string>;
    expect(Object.keys(e)).toEqual([field]);
    expect(e[field]).toContain(fragment);
  });
  it("refuses a malformed geometry list and an unknown flute direction", () => {
    expect(validateScrapInput({ ...input(), outline_mm: "L-shape" })).toEqual({ outline_mm: "Geometry must be a list of [x, y] points in millimetres." });
    expect(validateScrapInput({ ...input(), holes_mm: [[1, 2]] })).toEqual({ holes_mm: "Geometry must be a list of [x, y] points in millimetres." });
    expect(validateScrapInput({ ...input(), flute_dir: "diagonal" })).toEqual({ flute_dir: "Flute direction must be along the length, along the width, or unknown" });
  });
  it("still requires a real length and width when there is no outline", () => {
    expect(Object.keys(validateScrapInput(input({ length_mm: Number.NaN, holes_mm: [HOLE] })))).toEqual(["length_mm"]);
  });
});

describe("reading stored geometry back", () => {
  const good = record(lShaped());
  it("round-trips an L-shape with a hole, damage and grain without changing a coordinate", () => {
    const back = parseStoredScrap(JSON.parse(JSON.stringify(good)))!;
    expect(back).toEqual(good);
    expect(back.outline_mm).toEqual(L);
    expect(back.holes_mm).toEqual([HOLE]);
    expect(back.damage_mm).toEqual([DAMAGE]);
    expect(back.flute_dir).toBe("length");
    expect(isIrregular(back)).toBe(true);
  });
  it.each([
    ["a self-intersecting outline", { outline_mm: [[0, 0], [200, 200], [200, 0], [0, 200]] }],
    ["a hole outside the outline", { holes_mm: [[[300, 300], [310, 300], [310, 310]]] }],
    ["a hole that bridges the notch of the L", { holes_mm: [[[150, 40], [40, 40], [40, 150]]] }],
    ["damage inside a hole", { damage_mm: [[[25, 25], [35, 25], [35, 35], [25, 35]]] }],
    ["an outline that is not in its own frame", { outline_mm: L.map(([x, y]) => [x + 10, y + 10]) }],
    ["a length and width that are not the outline's box", { length_mm: 150 }],
    ["an outline with a zero-area ring", { outline_mm: [[0, 0], [100, 100], [200, 200]] }],
    ["a ring that is not a list of points", { holes_mm: [[["a", "b"]]] }],
    ["more than 20 regions", { holes_mm: Array.from({ length: 21 }, (_, i) => [[10 * i, 100], [10 * i + 2, 100], [10 * i + 2, 102]]) }],
    ["an unknown flute direction", { flute_dir: "sideways" }],
  ])("refuses %s, so the row is skipped and counted, never repaired", (_n, bad) => {
    const raw = { ...JSON.parse(JSON.stringify(good)), ...bad };
    expect(parseStoredScrap(raw)).toBeNull();
  });
  it("explains why a stored row was skipped", () => {
    const raw = { ...JSON.parse(JSON.stringify(good)), outline_mm: [[0, 0], [200, 200], [200, 0], [0, 200]] };
    expect(explainInvalidScrap(raw)).toMatch(/^SCR-ABC123: invalid stored geometry\. .*crosses or touches itself/);
    expect(explainInvalidScrap({ id: "SCR-X", holes_mm: "no" })).toMatch(/holes_mm is not a list of points/);
    expect(explainInvalidScrap(42)).toBe("not a record");
  });
  it("measures the usable area from the real shape, not from length x width", () => {
    expect(scrapUsableArea(good)).toBeCloseTo(25600 - 400 - 1200, 6);              // L, minus the 20 x 20 hole, minus the 40 x 30 damage
    expect(good.length_mm * good.width_mm).toBe(40000);
  });
});

describe("what reaches the engine", () => {
  const s = record(lShaped());
  it("is the real outline, every hole then every damage region, and the grain, with the bounding box only as length and width", () => {
    const p = toPayload(s, 3);
    expect(p).toMatchObject({ id: "SCR-ABC123", category: "corrugated_cardboard", length_mm: 200, width_mm: 200, thickness_mm: 4, quantity: 1, flute_dir: "length" });
    expect(p.outline_mm).toEqual(L);
    expect(p.damaged_mm).toEqual([HOLE, DAMAGE]);
    expect(scrapEngineGeometry(s)).toEqual({ outline_mm: L, damaged_mm: [HOLE, DAMAGE], flute_dir: "length" });
  });
  it("is sent by the checker path (payloadsFor) as well as by the planner", () => {
    expect(payloadsFor(["SCR-ABC123"], [s], 2)[0].outline_mm).toEqual(L);
    const { pieces } = buildPlanningInventory([s], [], []);
    expect(pieces[0].payload.outline_mm).toEqual(L);
    expect(pieces[0].payload.damaged_mm).toEqual([HOLE, DAMAGE]);
    expect(pieces[0].payload.flute_dir).toBe("length");
  });
  it("a rectangle with only a hole sends the hole and no outline", () => {
    const r = record({ holes_mm: [[[10, 10], [20, 10], [20, 20], [10, 20]]] });
    const p = toPayload(r, 1);
    expect(p).not.toHaveProperty("outline_mm");
    expect(p.damaged_mm).toEqual([[[10, 10], [20, 10], [20, 20], [10, 20]]]);
  });
  it("makes two pieces with the same bounding box but different shapes different stock", () => {
    const rect = record({ id: "SCR-SAME00", length_mm: 200, width_mm: 200 });
    const ell = record({ id: "SCR-SAME00", ...lShaped(), holes_mm: [], damage_mm: [], flute_dir: null });
    const fp = (x: ScrapRecord) => inventoryFingerprint(buildPlanningInventory([x], [], []).pieces);
    expect(fp(rect)).not.toBe(fp(ell));
    expect(fp(ell)).not.toBe(fp(record({ id: "SCR-SAME00", ...lShaped(), holes_mm: [], damage_mm: [], flute_dir: "width" })));       // grain is part of the stock
    expect(fp(ell)).toBe(fp(ell));
  });
});

describe("who may change a scrap that saved plans refer to", () => {
  const cut: CutRecord = { record_version: 1, piece_id: "SCR-ABC123#1", kind: "scrap_piece", root_scrap_id: "SCR-ABC123", plan_id: "PLN-00000000000001", operation_ids: ["op1"], products: ["A"], saved_at: NOW };
  const remnant = { lineage: { root_scrap_id: "SCR-ABC123" } } as unknown as RemnantRecord;

  it("leaves a scrap with no lineage free, and locks one that a cut or a remnant names", () => {
    expect(scrapLock("SCR-ABC123", [], [])).toMatchObject({ locked: false, reason: null });
    expect(scrapLock("SCR-ABC123", [cut], [])).toMatchObject({ locked: true, cut_pieces: 1, remnants: 0 });
    expect(scrapLock("SCR-ABC123", [], [remnant])).toMatchObject({ locked: true, cut_pieces: 0, remnants: 1 });
    expect(scrapLock("SCR-ABC123", [cut], [remnant]).reason).toMatch(/PLN-00000000000001/);
  });
  it("does not lock a different scrap", () => {
    expect(scrapLock("SCR-OTHER0", [cut], [remnant]).locked).toBe(false);
  });
  it("locks when a saved record could not be read, because it could be the one that names this scrap", () => {
    const l = scrapLock("SCR-ABC123", [], [], 2);
    expect(l.locked).toBe(true);
    expect(l.reason).toMatch(/could not be read/);
  });
  it("lists exactly the stock fields that an edit changes, and lets the labels through", () => {
    const base = record(lShaped());
    expect(changedStockFields(base, normaliseScrapInput({ ...input(), ...lShaped(), name: "Renamed", notes: "n", material_type: "Other", condition: "fair" }))).toEqual([]);
    expect(changedStockFields(base, normaliseScrapInput({ ...input(), ...lShaped(), thickness_mm: 5 }))).toEqual(["thickness_mm"]);
    expect(changedStockFields(base, normaliseScrapInput({ ...input(), ...lShaped(), quantity: 2, flute_dir: "width" })).sort()).toEqual(["flute_dir", "quantity"]);
    expect(changedStockFields(base, normaliseScrapInput({ ...input(), ...lShaped(), holes_mm: [] }))).toEqual(["holes_mm"]);
    expect(changedStockFields(base, normaliseScrapInput({ ...input(), category: "plywood", ...lShaped() }))).toEqual(["category"]);
    expect(STOCK_FIELDS).toContain("outline_mm");
  });
  it("sees removing a shape as a change of stock", () => {
    const base = record(lShaped());
    expect(changedStockFields(base, normaliseScrapInput(input({ length_mm: 200, width_mm: 200 }))).sort()).toEqual(["damage_mm", "flute_dir", "holes_mm", "outline_mm"]);
  });
});
