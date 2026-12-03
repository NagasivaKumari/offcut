import { describe, expect, it } from "vitest";
import { MAX_SHEETS_TOTAL, payloadsFor, toPayload } from "./materials";
import { MATERIAL_CATEGORIES } from "./storage/scrapTypes";
import { ENGINE_CATEGORIES } from "./storage/remnantTypes";
import type { ScrapRecord } from "./storage/scrapTypes";

const scrap = (id: string, quantity: number, used = 0, thickness: number | null = 4): ScrapRecord => ({
  id, name: `Piece ${id}`, category: "cardboard", material_type: "Single wall", length_mm: 300, width_mm: 200,
  thickness_mm: thickness, quantity, used_quantity: used, condition: "good", notes: "", description: "", image: null,
  created_at: "2026-01-01T00:00:00.000Z", updated_at: "2026-01-01T00:00:00.000Z", origin: "user",
});

describe("payloadsFor", () => {
  it("keeps selection order and sends only available pieces", () => {
    const list = [scrap("A", 3, 1), scrap("B", 1, 1), scrap("C", 1)];
    const out = payloadsFor(["C", "B", "A"], list, 4);
    expect(out.map((p) => [p.id, p.quantity])).toEqual([["C", 1], ["A", 2]]);
  });

  it("never sends more copies than the design has parts", () => {
    expect(payloadsFor(["A"], [scrap("A", 999)], 4)[0].quantity).toBe(4);
  });

  it("passes unknown thickness through as null for the engine to report", () => {
    expect(payloadsFor(["A"], [scrap("A", 1, 0, null)], 4)[0].thickness_mm).toBeNull();
  });

  it("stays within the backend total sheet limit", () => {
    const list = Array.from({ length: 30 }, (_, i) => scrap(`S${i}`, 999));
    const total = payloadsFor(list.map((s) => s.id), list, 4).reduce((n, p) => n + p.quantity, 0);
    expect(total).toBe(MAX_SHEETS_TOTAL);
  });
});
describe("toPayload category", () => {
  const withCategory = (category: string): ScrapRecord => ({ ...scrap("A", 1), category: category as ScrapRecord["category"] });
  it("sends the UI category plastic as the engine's plastic_sheet", () => {
    expect(toPayload(withCategory("plastic"), 1).category).toBe("plastic_sheet");
    expect(payloadsFor(["A"], [withCategory("plastic")], 1)[0].category).toBe("plastic_sheet");
  });
  it("sends every other existing category unchanged", () => {
    for (const c of MATERIAL_CATEGORIES.filter((x) => x !== "plastic")) expect(toPayload(withCategory(c), 1).category).toBe(c);
  });
  it("sends only names the engine knows, for every category the form offers", () => {
    for (const c of MATERIAL_CATEGORIES) expect(ENGINE_CATEGORIES as readonly string[]).toContain(toPayload(withCategory(c), 1).category);
  });
  it("passes an unknown category through so the engine reports it", () => {
    expect(toPayload(withCategory("granite"), 1).category).toBe("granite");
  });
});