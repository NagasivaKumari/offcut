import { describe, expect, it } from "vitest";
import designs from "@/test/fixtures/designs.json";
import type { AssemblyPart } from "./api";
import { isDesignSummary } from "./api";
import { dimensionLines, project, solidFaces, toWorld, worldBounds } from "./assemblyView";

// Real response from GET /api/v2/designs
const design = designs.designs[0];
const assembly = design.assembly as AssemblyPart[];

describe("assembly from the engine", () => {
  it("passes the response guard and includes the finished size", () => {
    expect(isDesignSummary(design)).toBe(true);
    expect(design.assembled_size_mm).toEqual({ width: 71, depth: 80, height: 100 });
  });

  it("maps part coordinates onto the world axes given by the engine", () => {
    const b1 = assembly.find((a) => a.instance_id === "B1")!;
    // B1: u -> z (length), v -> y (height), thickness along x from 38 mm
    expect(toWorld(b1, [71, 12], b1.n_range[0])).toEqual([38, 12, 71]);
    const k1 = assembly.find((a) => a.instance_id === "K1")!;
    // K1: u -> z, v -> x, thickness along y from 48 mm
    expect(toWorld(k1, [10, 24], 52)).toEqual([24, 52, 10]);
  });

  it("extrudes each real outline into two caps and one side per edge", () => {
    for (const part of assembly) {
      expect(solidFaces(part)).toHaveLength(2 + part.outline.length);
    }
  });

  it("has world bounds equal to the engine's finished size", () => {
    const { lo, hi } = worldBounds(assembly);
    expect([hi[2] - lo[2], hi[0] - lo[0], hi[1] - lo[1]]).toEqual([71, 80, 100]);
  });
});

describe("project", () => {
  it("returns every face sorted far to near, with a label per part", () => {
    const view = project(assembly, 40);
    const total = assembly.reduce((n, p) => n + 2 + p.outline.length, 0);
    expect(view.faces).toHaveLength(total);
    for (let i = 1; i < view.faces.length; i++) expect(view.faces[i].depth).toBeGreaterThanOrEqual(view.faces[i - 1].depth);
    expect(view.labels.map((l) => l.partId).sort()).toEqual(["B1", "K1", "S1", "S2"]);
    expect(view.faces.every((f) => f.shade >= 0.55 && f.shade <= 1)).toBe(true);
  });

  it("puts the taller dimension vertical on screen when seen from the front", () => {
    const { bounds } = project(assembly, 0, 0);
    // Front view: screen width is the 80 mm depth (x), screen height the 100 mm height (y)
    expect(bounds.maxX - bounds.minX).toBeCloseTo(80, 6);
    expect(bounds.maxY - bounds.minY).toBeCloseTo(100, 6);
  });

  it.each([0, 40, 130, 220, 310])("keeps dimension lines outside the object at yaw %s", (yaw) => {
    const view = project(assembly, yaw);
    const lines = dimensionLines(view, 10);
    const height = lines.find((l) => l.axis === "height")!;
    const sx = view.box.project(height.from)[0];
    expect(sx).toBeLessThanOrEqual(view.bounds.minX + 1e-6);
    // Each line spans exactly the finished size along its axis
    const span = (l: (typeof lines)[number]) => Math.hypot(...l.to.map((v, i) => v - l.from[i]));
    expect(lines.map((l) => [l.axis, Math.round(span(l))])).toEqual([["width", 71], ["depth", 80], ["height", 100]]);
  });

  it("changes the picture when rotated", () => {
    const a = project(assembly, 0).bounds;
    const b = project(assembly, 90).bounds;
    expect(b.maxX - b.minX).toBeCloseTo(71, 6); // seen from the side: the 71 mm width
    expect(a.maxX - a.minX).not.toBeCloseTo(b.maxX - b.minX, 1);
  });
});
