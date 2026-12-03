import { describe, expect, it } from "vitest";
import { parseLegacyScraps } from "./legacy";

describe("parseLegacyScraps", () => {
  it("returns nothing for null", () => {
    expect(parseLegacyScraps(null)).toEqual({ scraps: [], invalid: 0 });
  });

  it("parses valid entries", () => {
    const raw = JSON.stringify([{ width_mm: 300, height_mm: 200 }, { width_mm: 150, height_mm: 120 }]);
    expect(parseLegacyScraps(raw)).toEqual({
      scraps: [
        { width_mm: 300, height_mm: 200 },
        { width_mm: 150, height_mm: 120 },
      ],
      invalid: 0,
    });
  });

  it("drops and counts malformed entries", () => {
    const raw = JSON.stringify([{ width_mm: 300, height_mm: 200 }, { width_mm: -1, height_mm: 5 }, "x", { width_mm: "3", height_mm: 4 }]);
    const r = parseLegacyScraps(raw);
    expect(r.scraps).toHaveLength(1);
    expect(r.invalid).toBe(3);
  });

  it("does not throw on corrupt JSON or a non-array", () => {
    expect(parseLegacyScraps("{oops").scraps).toEqual([]);
    expect(parseLegacyScraps('{"a":1}').scraps).toEqual([]);
  });
});
