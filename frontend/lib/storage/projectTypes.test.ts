import { describe, expect, it } from "vitest";
import compatible from "@/test/fixtures/compatible-300x200.json";
import partial from "@/test/fixtures/partial-140x140.json";
import type { CompatibilityResult, MaterialPayload } from "../api";
import {
  deriveStatus, isFabricable, layoutUsage, parseStoredProject, staleReasons, validateProjectName, type ProjectRecord,
} from "./projectTypes";

const material: MaterialPayload = {
  id: "SCR-AAAAAA", name: "Shoebox lid", category: "cardboard", length_mm: 300, width_mm: 200, thickness_mm: 4, quantity: 1,
};

const base: ProjectRecord = {
  id: "p1", name: "Desk stand", notes: "", design_id: "phone-stand", scrap_ids: ["SCR-AAAAAA"],
  settings: { clearance_mm: 3, edge_margin_mm: 5, rotations: [0, 90, 180, 270] },
  check: null, fabrication_started_at: null, completed_at: null, consumed: [],
  history: [{ at: "2026-01-01T00:00:00.000Z", text: "Project created" }],
  created_at: "2026-01-01T00:00:00.000Z", updated_at: "2026-01-01T00:00:00.000Z",
};

const withCheck = (result: unknown): ProjectRecord => ({
  ...base, check: { at: base.created_at, materials: [material], result: result as CompatibilityResult },
});

describe("deriveStatus", () => {
  it("follows the data, not a stored flag", () => {
    expect(deriveStatus({ ...base, design_id: "", scrap_ids: [] })).toBe("draft");
    expect(deriveStatus(base)).toBe("material_selected");
    expect(deriveStatus(withCheck(partial))).toBe("checked");
    expect(deriveStatus(withCheck(compatible))).toBe("ready");
    expect(deriveStatus({ ...withCheck(compatible), fabrication_started_at: base.created_at })).toBe("in_progress");
    expect(deriveStatus({ ...withCheck(compatible), completed_at: base.created_at })).toBe("completed");
  });

  it("does not treat a partial layout as ready for fabrication", () => {
    expect(isFabricable(withCheck(partial).check)).toBe(false);
    expect(isFabricable(withCheck(compatible).check)).toBe(true);
  });
});

describe("staleReasons", () => {
  const scrap = { id: "SCR-AAAAAA", name: "Shoebox lid", length_mm: 300, width_mm: 200, thickness_mm: 4, category: "cardboard" as const };

  it("is empty when the inventory matches the check", () => {
    expect(staleReasons(withCheck(compatible), [scrap])).toEqual([]);
  });

  it("reports deleted and edited scraps", () => {
    expect(staleReasons(withCheck(compatible), [])[0]).toMatch(/deleted/);
    expect(staleReasons(withCheck(compatible), [{ ...scrap, width_mm: 150 }])[0]).toMatch(/edited/);
    expect(staleReasons(withCheck(compatible), [{ ...scrap, thickness_mm: 3 }])[0]).toMatch(/edited/);
  });
});

describe("layoutUsage", () => {
  it("counts the physical pieces the layout actually uses", () => {
    expect(layoutUsage(withCheck(compatible).check)).toEqual([{ scrap_id: "SCR-AAAAAA", count: 1 }]);
    expect(layoutUsage(null)).toEqual([]);
  });
});

describe("parseStoredProject", () => {
  it("round-trips a project with a real stored check", () => {
    const p = withCheck(compatible);
    expect(parseStoredProject(JSON.parse(JSON.stringify(p)))).toEqual(p);
  });

  it.each([
    ["null", null],
    ["missing id", { ...base, id: "" }],
    ["bad settings", { ...base, settings: { clearance_mm: "3" } }],
    ["bad history", { ...base, history: [{ at: 1 }] }],
    ["corrupt check", { ...base, check: { at: "x", materials: [material], result: { verdict: "maybe" } } }],
  ])("rejects %s", (_l, raw) => {
    expect(parseStoredProject(raw)).toBeNull();
  });
});

describe("validateProjectName", () => {
  it("requires 1 to 80 characters after trimming", () => {
    expect(validateProjectName("  ")).toBeTruthy();
    expect(validateProjectName("x".repeat(81))).toBeTruthy();
    expect(validateProjectName(" Desk stand ")).toBeUndefined();
  });
});
