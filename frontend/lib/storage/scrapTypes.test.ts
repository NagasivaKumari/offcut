import { describe, expect, it } from "vitest";
import {
  LIMITS,
  generateScrapId,
  normaliseScrapInput,
  parseStoredScrap,
  validateScrapInput,
  type ScrapInput,
  type ScrapRecord,
} from "./scrapTypes";

const valid: ScrapInput = {
  name: "Shoebox lid",
  category: "cardboard",
  material_type: "Single wall",
  length_mm: 300,
  width_mm: 250,
  thickness_mm: 4,
  quantity: 2,
  condition: "good",
  notes: "",
};

const stored: ScrapRecord = {
  ...valid,
  description: "",
  used_quantity: 0,
  id: "SCR-ABC234",
  image: null,
  created_at: "2025-01-01T00:00:00.000Z",
  updated_at: "2025-01-01T00:00:00.000Z",
  origin: "user",
};

describe("validateScrapInput", () => {
  it("accepts a valid scrap", () => {
    expect(validateScrapInput(valid)).toEqual({});
  });

  it("accepts boundary values", () => {
    const edge = { ...valid, length_mm: 1, width_mm: 2000, thickness_mm: 0.1, quantity: 999 };
    expect(validateScrapInput(edge)).toEqual({});
  });

  it.each([
    ["length_mm", 0],
    ["length_mm", -5],
    ["length_mm", 2000.01],
    ["length_mm", Number.NaN],
    ["width_mm", 0],
    ["width_mm", Number.POSITIVE_INFINITY],
    ["thickness_mm", 0],
    ["thickness_mm", 50.1],
    ["quantity", 0],
    ["quantity", 1.5],
    ["quantity", 1000],
  ] as const)("rejects %s = %s", (field, value) => {
    const errors = validateScrapInput({ ...valid, [field]: value });
    expect(errors[field]).toBeTruthy();
    expect(Object.keys(errors)).toEqual([field]);
  });

  it("rejects strings where numbers are required", () => {
    expect(validateScrapInput({ ...valid, length_mm: "300" }).length_mm).toBeTruthy();
  });

  it("requires a non-blank name and material type", () => {
    expect(validateScrapInput({ ...valid, name: "   " }).name).toBeTruthy();
    expect(validateScrapInput({ ...valid, material_type: "" }).material_type).toBeTruthy();
  });

  it("enforces text length limits", () => {
    expect(validateScrapInput({ ...valid, name: "x".repeat(LIMITS.NAME_MAX + 1) }).name).toBeTruthy();
    expect(validateScrapInput({ ...valid, notes: "x".repeat(LIMITS.NOTES_MAX + 1) }).notes).toBeTruthy();
  });

  it("rejects unknown category and condition", () => {
    expect(validateScrapInput({ ...valid, category: "steel" }).category).toBeTruthy();
    expect(validateScrapInput({ ...valid, condition: "mint" }).condition).toBeTruthy();
  });

  it("rejects non-objects without throwing", () => {
    expect(Object.keys(validateScrapInput(null)).length).toBeGreaterThan(0);
    expect(Object.keys(validateScrapInput("x")).length).toBeGreaterThan(0);
  });
});

describe("normaliseScrapInput", () => {
  it("trims text fields", () => {
    const n = normaliseScrapInput({ ...valid, name: "  A  ", material_type: " B ", notes: " C ", description: " D " });
    expect([n.name, n.material_type, n.notes, n.description]).toEqual(["A", "B", "C", "D"]);
  });

  it("defaults a missing description to an empty string", () => {
    expect(normaliseScrapInput(valid).description).toBe("");
  });
});

describe("parseStoredScrap", () => {
  it("round-trips a valid record", () => {
    expect(parseStoredScrap(stored)).toEqual(stored);
  });

  it("reads schema-1 rows without description or used_quantity using safe defaults", () => {
    const { description: _d, used_quantity: _u, ...v1 } = stored;
    expect(parseStoredScrap(v1)).toEqual({ ...stored, description: "", used_quantity: 0 });
  });

  it("keeps used_quantity and clamps it to the quantity", () => {
    expect(parseStoredScrap({ ...stored, used_quantity: 1 })?.used_quantity).toBe(1);
    expect(parseStoredScrap({ ...stored, used_quantity: 9 })?.used_quantity).toBe(2);
  });

  it("accepts records imported from the interim local store", () => {
    expect(parseStoredScrap({ ...stored, origin: "interim_migration" })).not.toBeNull();
  });

  it("allows null thickness (legacy migration) and image metadata", () => {
    const r = {
      ...stored,
      thickness_mm: null,
      origin: "legacy_migration",
      image: { mime: "image/png", size_bytes: 10, file_name: "a.png", updated_at: stored.created_at },
    };
    expect(parseStoredScrap(r)).not.toBeNull();
  });

  it.each([
    ["null", null],
    ["array", []],
    ["missing id", { ...stored, id: "" }],
    ["bad category", { ...stored, category: "steel" }],
    ["negative length", { ...stored, length_mm: -1 }],
    ["fractional quantity", { ...stored, quantity: 1.5 }],
    ["bad date", { ...stored, created_at: "not a date" }],
    ["bad image mime", { ...stored, image: { mime: "image/gif", size_bytes: 1, file_name: "a", updated_at: stored.created_at } }],
    ["string thickness", { ...stored, thickness_mm: "4" }],
    ["unknown origin", { ...stored, origin: "cloud" }],
    ["negative used quantity", { ...stored, used_quantity: -1 }],
    ["fractional used quantity", { ...stored, used_quantity: 0.5 }],
    ["non-string description", { ...stored, description: 3 }],
  ])("rejects malformed record: %s", (_label, raw) => {
    expect(parseStoredScrap(raw)).toBeNull();
  });
});

describe("generateScrapId", () => {
  it("has the SCR- prefix and no ambiguous characters", () => {
    for (let i = 0; i < 200; i++) {
      expect(generateScrapId()).toMatch(/^SCR-[2-9A-HJKMNP-Z]{6}$/);
    }
  });

  it("is deterministic for a fixed random source", () => {
    const fixed = (a: Uint8Array) => a.fill(0);
    expect(generateScrapId(fixed)).toBe("SCR-222222");
  });

  it("produces distinct IDs across many calls", () => {
    const ids = new Set(Array.from({ length: 500 }, () => generateScrapId()));
    expect(ids.size).toBe(500);
  });
});
