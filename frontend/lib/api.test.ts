import { describe, expect, it } from "vitest";
import compatible from "@/test/fixtures/compatible-300x200.json";
import partial from "@/test/fixtures/partial-140x140.json";
import needsInfo from "@/test/fixtures/needs-info.json";
import designs from "@/test/fixtures/designs.json";
import { isCompatibilityResult, isDesignSummary, isPlacement, placementStatus, type Placement } from "./api";

// Fixtures are real responses from POST /api/v2/compatibility and GET /api/v2/designs.

describe("response guards accept real engine output", () => {
  it.each([
    ["compatible", compatible],
    ["partially compatible", partial],
    ["needs information", needsInfo],
  ])("accepts the %s result", (_label, fixture) => {
    expect(isCompatibilityResult(fixture)).toBe(true);
  });

  it("accepts the design list", () => {
    expect(designs.designs.every(isDesignSummary)).toBe(true);
  });
});

describe("response guards reject malformed data", () => {
  const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v)) as T;

  it("rejects an unknown verdict", () => {
    expect(isCompatibilityResult({ ...compatible, verdict: "maybe" })).toBe(false);
  });

  it("rejects a placement whose outline is not a list of points", () => {
    const bad = clone(compatible);
    (bad.placement.placed[0] as { outline: unknown }).outline = [[1, 2, 3]];
    expect(isPlacement(bad.placement)).toBe(false);
  });

  it("rejects a placement without a validation report", () => {
    const bad = clone(compatible) as { placement: Record<string, unknown> };
    delete bad.placement.validation;
    expect(isPlacement(bad.placement)).toBe(false);
  });

  it("rejects a finding with an unknown severity", () => {
    const bad = clone(compatible);
    bad.findings[0].severity = "fatal";
    expect(isCompatibilityResult(bad)).toBe(false);
  });
});

describe("real engine geometry in the fixtures", () => {
  it("places S2 nested at 180 degrees next to S1 on a 300 x 200 mm sheet", () => {
    const s2 = compatible.placement.placed.find((p) => p.part_id === "S2");
    expect(s2?.rotation_deg).toBe(180);
    expect(s2?.x_mm).toBeLessThan(88); // a bounding-box placer would need x >= 88 mm
  });

  it("reports K1 as unplaced on a 140 x 140 mm sheet with validation passed", () => {
    expect(partial.verdict).toBe("partially_compatible");
    expect(partial.placement.unplaced).toEqual(["K1"]);
    expect(partial.placement.validation.passed).toBe(true);
  });
});

describe("placementStatus: an incomplete layout is never ready to cut", () => {
  const clone = (v: unknown) => JSON.parse(JSON.stringify(v)) as Placement;

  it("uses the engine's status", () => {
    expect(compatible.placement.status).toBe("complete");
    expect(partial.placement.status).toBe("incomplete");
    expect(placementStatus(clone(compatible.placement))).toBe("complete");
    expect(placementStatus(clone(partial.placement))).toBe("incomplete");
  });

  it("treats validation passed with unplaced parts as incomplete", () => {
    const p = clone(partial.placement);
    expect(p.validation.passed).toBe(true);
    expect(p.validation.all_parts_placed).toBe(false);
    expect(placementStatus(p)).toBe("incomplete");
  });

  it("derives the same status for layouts saved before the status field existed", () => {
    for (const [fixture, expected] of [[compatible.placement, "complete"], [partial.placement, "incomplete"]] as const) {
      const legacy = clone(fixture) as Placement & { validation: Record<string, unknown> };
      delete legacy.status;
      delete legacy.validation.all_parts_placed;
      delete legacy.validation.scope;
      expect(isPlacement(legacy)).toBe(true);
      expect(placementStatus(legacy)).toBe(expected);
    }
  });

  it("reports a failed validation as invalid", () => {
    const p = clone(compatible.placement);
    p.validation.passed = false;
    expect(placementStatus(p)).toBe("invalid");
  });

  it("rejects an unknown status value", () => {
    const p = clone(compatible.placement) as unknown as Record<string, unknown>;
    p.status = "ready";
    expect(isPlacement(p)).toBe(false);
  });
});
