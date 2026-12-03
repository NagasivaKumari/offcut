/**
 * The scrap geometry rules against an INDEPENDENT oracle: test/fixtures/geometry-corpus.json is produced by
 * submission/capture/geometry_oracle.py from Shapely predicates (is_valid, covers, intersects, area), a different implementation
 * of the same specification. 253 cases: hand-built boundary cases with areas worked out by hand, and seeded random cases.
 * The TypeScript validator must agree on every verdict, on which part of the description is wrong, and on the usable area.
 */
import { describe, expect, it } from "vitest";
import corpus from "@/test/fixtures/geometry-corpus.json";
import { EMPTY_GEOMETRY, evaluateGeometryForm, geometryInput, geometryFormFromScrap, type GeometryForm } from "./formGeometry";
import { formatPoints, parsePoints, validateScrapGeometry, type GeometryIssue, type Pt } from "./scrapGeometry";

interface Case {
  name: string; length_mm: number; width_mm: number; outline: Pt[] | null; holes: Pt[][]; damage: Pt[][]; hand_area_mm2: number | null;
  expected: { valid: boolean; tags: string[]; usable_area_mm2?: number; shift?: Pt; length_mm?: number; width_mm?: number };
}
const CASES = (corpus as unknown as { cases: Case[] }).cases;

/** The oracle's vocabulary for what is wrong, from the validator's issues. */
function tagsOf(issues: GeometryIssue[]): string[] {
  const out = new Set<string>();
  for (const i of issues) {
    switch (i.code) {
      case "OUTLINE_INVALID": case "OUTLINE_SIZE": out.add("outline"); break;
      case "REGION_COUNT": out.add("count"); break;
      case "REGION_INVALID": out.add(`${i.part}${i.index}:invalid`); break;
      case "HOLE_OUTSIDE": case "HOLE_TOUCHES_OUTLINE": out.add(`hole${i.index}:position`); break;
      case "DAMAGE_OUTSIDE": out.add(`damage${i.index}:position`); break;
      case "REGIONS_OVERLAP": case "DAMAGE_INSIDE_HOLE": case "HOLE_INSIDE_DAMAGE": out.add("overlap"); break;
      default: out.add(i.code);
    }
  }
  return [...out].sort();
}

describe("agreement with the independent Shapely oracle", () => {
  it("has a corpus that is large and covers both verdicts", () => {
    expect(CASES.length).toBeGreaterThanOrEqual(250);
    expect(CASES.filter((c) => c.expected.valid).length).toBeGreaterThan(80);
    expect(CASES.filter((c) => !c.expected.valid).length).toBeGreaterThan(80);
    expect(CASES.filter((c) => c.hand_area_mm2 !== null).length).toBeGreaterThanOrEqual(14);
  });

  it.each(CASES.map((c) => [c.name, c] as const))("%s", (_name, c) => {
    const res = validateScrapGeometry({ length_mm: c.length_mm, width_mm: c.width_mm, outline: c.outline, holes: c.holes, damage: c.damage });
    expect({ valid: res.issues.length === 0, tags: tagsOf(res.issues) }).toEqual({ valid: c.expected.valid, tags: c.expected.tags });
    if (c.expected.valid) {
      const s = res.shape!;
      expect(s.usable_area_mm2).toBeCloseTo(c.expected.usable_area_mm2!, 4);
      expect(s.length_mm).toBeCloseTo(c.expected.length_mm!, 4);
      expect(s.width_mm).toBeCloseTo(c.expected.width_mm!, 4);
      expect(s.shift[0]).toBeCloseTo(c.expected.shift![0], 6);
      expect(s.shift[1]).toBeCloseTo(c.expected.shift![1], 6);
      if (c.hand_area_mm2 !== null) expect(s.usable_area_mm2).toBeCloseTo(c.hand_area_mm2, 6);        // the arithmetic done by hand
      if (c.outline) expect(Math.min(...s.outline!.map((p) => p[0])) === 0 && Math.min(...s.outline!.map((p) => p[1])) === 0).toBe(true);
    } else {
      expect(res.shape).toBeNull();
    }
  });
});

describe("the adversarial cases, named", () => {
  const find = (name: string) => CASES.find((c) => c.name === name)!;
  const run = (c: Case) => validateScrapGeometry({ length_mm: c.length_mm, width_mm: c.width_mm, outline: c.outline, holes: c.holes, damage: c.damage });
  const codes = (c: Case) => run(c).issues.map((i) => i.code);

  it("L-shaped and U-shaped stock are valid with the hand-computed areas", () => {
    expect(run(find("L-shaped stock")).shape!.usable_area_mm2).toBe(25600);
    expect(run(find("U-shaped stock")).shape!.usable_area_mm2).toBe(20800);
  });
  it("a hole 0.5 mm from the boundary is valid; touching it at a point or along it is refused with the way out", () => {
    expect(run(find("hole 0.5 mm from the boundary")).shape!.usable_area_mm2).toBeCloseTo(9810, 6);
    expect(codes(find("hole touching the boundary at a point"))).toEqual(["HOLE_TOUCHES_OUTLINE"]);
    expect(codes(find("hole sharing a stretch of the boundary"))).toEqual(["HOLE_TOUCHES_OUTLINE"]);
    expect(run(find("hole touching the boundary at a point")).issues[0].message).toMatch(/enter it as damage/);
  });
  it("damage may touch or run along the edge, but not stick out of it", () => {
    expect(run(find("damage touching an edge")).shape!.usable_area_mm2).toBe(9600);
    expect(run(find("damage running along an edge")).shape!.usable_area_mm2).toBe(9400);
    expect(codes(find("damage sticking out of the piece"))).toEqual(["DAMAGE_OUTSIDE"]);
  });
  it("damage inside a hole is refused with its own explanation", () => {
    const r = run(find("damage inside a hole"));
    expect(r.issues.map((i) => i.code)).toEqual(["DAMAGE_INSIDE_HOLE"]);
    expect(r.issues[0].message).toMatch(/already excluded/);
    expect(codes(find("hole inside damage"))).toEqual(["HOLE_INSIDE_DAMAGE"]);
  });
  it("regions that touch or overlap are refused", () => {
    expect(codes(find("damage touching a hole"))).toEqual(["REGIONS_OVERLAP"]);
    expect(codes(find("two damage regions touching"))).toEqual(["REGIONS_OVERLAP"]);
    expect(run(find("two damage regions apart")).shape!.usable_area_mm2).toBe(9200);
  });
  it("a region whose every vertex is inside a concave outline but whose edge crosses the notch is refused", () => {
    // the vertices (150,40), (40,40), (40,150) are all inside the L, but the edge between the first and the last is not
    expect(codes(find("hole bridging the notch of an L (all vertices inside, an edge outside)"))).toEqual(["HOLE_OUTSIDE"]);
    expect(codes(find("damage bridging the notch of an L"))).toEqual(["DAMAGE_OUTSIDE"]);
  });
  it("self-intersecting, self-touching, collinear and repeated-point outlines are refused with advice", () => {
    expect(codes(find("bow-tie outline"))).toEqual(["OUTLINE_INVALID"]);
    expect(run(find("bow-tie outline")).issues[0].message).toMatch(/crosses or touches itself/);
    expect(run(find("bow-tie outline")).issues[0].message).toMatch(/Reorder the points/);
    expect(codes(find("outline touching itself at a vertex"))).toEqual(["OUTLINE_INVALID"]);
    expect(run(find("collinear outline (no area)")).issues[0].message).toMatch(/no area/);
    expect(run(find("outline with a repeated point")).issues[0].message).toMatch(/repeats a point/);
  });
  it("tiny regions: 1.5 mm2 and exactly 1 mm2 are valid, 0.9 mm2 is refused because the engine would refuse it", () => {
    expect(run(find("tiny valid hole, 1.5 mm2")).shape!.usable_area_mm2).toBeCloseTo(9998.5, 6);
    expect(run(find("tiny damage region, exactly 1 mm2")).shape!.usable_area_mm2).toBeCloseTo(9999, 6);
    const bad = run(find("tiny hole under the engine's 1 mm2"));
    expect(bad.issues.map((i) => i.code)).toEqual(["REGION_INVALID"]);
    expect(bad.issues[0].message).toMatch(/under the 1 mm2 minimum the engine accepts/);
  });
  it("a narrow neck is valid geometry (whether anything fits through it is the placer's business)", () => {
    expect(run(find("narrow neck, 2 mm wide")).shape!.usable_area_mm2).toBe(12160);
  });
  it("20 regions are allowed, 21 are not", () => {
    expect(run(find("20 regions is allowed")).issues).toEqual([]);
    expect(codes(find("21 tiny regions"))).toEqual(["REGION_COUNT"]);
  });
  it("an outline typed away from the origin is moved, and says by how much", () => {
    const r = run(find("L-shape moved away from the origin")).shape!;
    expect(r.shift).toEqual([100, 50]);
    expect(r.length_mm).toBe(200);
    expect(r.width_mm).toBe(200);
  });
  it("holes and damage move with the outline", () => {
    const r = validateScrapGeometry({ length_mm: 0, width_mm: 0, outline: [[100, 50], [300, 50], [300, 150], [100, 150]], holes: [[[120, 70], [140, 70], [140, 90], [120, 90]]], damage: [[[280, 130], [300, 130], [300, 150], [280, 150]]] });
    expect(r.issues).toEqual([]);
    expect(r.shape!.outline).toEqual([[0, 0], [200, 0], [200, 100], [0, 100]]);
    expect(r.shape!.holes).toEqual([[[20, 20], [40, 20], [40, 40], [20, 40]]]);
    expect(r.shape!.damage).toEqual([[[180, 80], [200, 80], [200, 100], [180, 100]]]);
  });
  it("refuses a piece larger than the engine's 2000 mm and a piece that leaves no usable material", () => {
    expect(validateScrapGeometry({ length_mm: 0, width_mm: 0, outline: [[0, 0], [2500, 0], [2500, 100], [0, 100]], holes: [], damage: [] }).issues[0].code).toBe("OUTLINE_SIZE");
    const full = validateScrapGeometry({ length_mm: 10, width_mm: 10, outline: null, holes: [], damage: [[[0, 0], [10, 0], [10, 10], [0, 10]]] });
    expect(full.issues.map((i) => i.code)).toEqual(["NO_USABLE_MATERIAL"]);
  });
  it("limits an outline to 200 points and a region to 100, as the engine does", () => {
    const ring = (n: number, r: number): Pt[] => Array.from({ length: n }, (_, i) => [Math.round((500 + r * Math.cos((2 * Math.PI * i) / n)) * 1e4) / 1e4, Math.round((500 + r * Math.sin((2 * Math.PI * i) / n)) * 1e4) / 1e4] as Pt);
    expect(validateScrapGeometry({ length_mm: 0, width_mm: 0, outline: ring(200, 400), holes: [], damage: [] }).issues).toEqual([]);
    expect(validateScrapGeometry({ length_mm: 0, width_mm: 0, outline: ring(201, 400), holes: [], damage: [] }).issues[0].message).toMatch(/more than 200 points/);
    expect(validateScrapGeometry({ length_mm: 1000, width_mm: 1000, outline: null, holes: [ring(100, 50)], damage: [] }).issues).toEqual([]);
    expect(validateScrapGeometry({ length_mm: 1000, width_mm: 1000, outline: null, holes: [ring(101, 50)], damage: [] }).issues[0].message).toMatch(/more than 100 points/);
  });
});

describe("reading the points a user types", () => {
  it("reads x, y per line with commas, semicolons or spaces, and ignores blank lines", () => {
    expect(parsePoints("0, 0\n\n 10 ; 0 \n10  5.5\r\n-3,4")).toEqual({ ok: true, points: [[0, 0], [10, 0], [10, 5.5], [-3, 4]], notes: [] });
  });
  it("drops a closing point equal to the first, and says so", () => {
    const r = parsePoints("0,0\n10,0\n10,10\n0,0");
    expect(r).toMatchObject({ ok: true, points: [[0, 0], [10, 0], [10, 10]] });
    expect((r as { notes: string[] }).notes[0]).toMatch(/closing point/);
  });
  it.each([
    ["1, 2, 3", "Line 1: expected two numbers"],
    ["abc, 2", "is not a number"],
    ["1,5, 2", "expected two numbers"],                              // a decimal comma is ambiguous, so it is refused
    ["1.23456, 2", "more than 4 decimals"],
    ["0, 0\n1e3, 5", "is not a number"],
    ["5", "expected two numbers"],
  ])("refuses %j with a line number", (text, fragment) => {
    const r = parsePoints(text);
    expect(r.ok).toBe(false);
    expect((r as { errors: string[] }).errors.join()).toContain(fragment);
  });
  it("round-trips a ring through formatPoints", () => {
    const ring: Pt[] = [[0, 0], [12.5, 0], [12.5, 7.25]];
    expect(parsePoints(formatPoints(ring))).toMatchObject({ ok: true, points: ring });
  });
});

describe("the form's evaluation", () => {
  const L: Pt[] = [[0, 0], [200, 0], [200, 80], [80, 80], [80, 200], [0, 200]];
  const form = (over: Partial<GeometryForm>): GeometryForm => ({ mode: "outline", outlineText: formatPoints(L), regions: [], flute: "", ...over });

  it("a valid L-shape gives its shape, area and the engine input with the bounding box derived from the outline", () => {
    const ev = evaluateGeometryForm(form({ flute: "length" }), "", "");
    expect(ev.invalid).toBe(false);
    expect(ev.shape!.usable_area_mm2).toBe(25600);
    expect(geometryInput(form({ flute: "length" }), ev)).toEqual({ outline_mm: L, length_mm: 200, width_mm: 200, flute_dir: "length" });
  });
  it("keeps holes and damage separate in the record, in the order typed", () => {
    const f = form({ regions: [
      { key: "a", kind: "damage", text: "10, 10\n30, 10\n30, 30\n10, 30" },
      { key: "b", kind: "hole", text: "40, 10\n60, 10\n60, 30\n40, 30" },
    ] });
    const ev = evaluateGeometryForm(f, "", "");
    expect(ev.invalid).toBe(false);
    const g = geometryInput(f, ev);
    expect(g.holes_mm).toEqual([[[40, 10], [60, 10], [60, 30], [40, 30]]]);
    expect(g.damage_mm).toEqual([[[10, 10], [30, 10], [30, 30], [10, 30]]]);
  });
  it("a rectangle with a hole needs length and width and yields no outline", () => {
    const f: GeometryForm = { mode: "rectangle", outlineText: "", regions: [{ key: "a", kind: "hole", text: "10, 10\n20, 10\n20, 20\n10, 20" }], flute: "" };
    expect(evaluateGeometryForm(f, "", "").invalid).toBe(true);
    const ev = evaluateGeometryForm(f, "100", "50");
    expect(ev.invalid).toBe(false);
    expect(geometryInput(f, ev)).toEqual({ holes_mm: [[[10, 10], [20, 10], [20, 20], [10, 20]]] });
  });
  it("maps each rejection to the region it concerns and draws what was typed, marked as bad", () => {
    const f = form({ regions: [
      { key: "ok", kind: "hole", text: "10, 10\n20, 10\n20, 20\n10, 20" },
      { key: "bad", kind: "hole", text: "150, 40\n40, 40\n40, 150" },
    ] });
    const ev = evaluateGeometryForm(f, "", "");
    expect(ev.invalid).toBe(true);
    expect(ev.issuesByRegion.bad?.[0]).toMatch(/Hole 2 is not inside the piece/);
    expect(ev.issuesByRegion.ok).toBeUndefined();
    expect(ev.drawing.regions.map((r) => [r.key, r.bad])).toEqual([["ok", false], ["bad", true]]);
    expect(ev.shape).toBeNull();
  });
  it("reports unreadable lines before any rule, per field", () => {
    const ev = evaluateGeometryForm(form({ outlineText: "0, 0\n10, x\n5, 5", regions: [{ key: "r", kind: "damage", text: "" }] }), "", "");
    expect(ev.parseErrors.outline[0]).toMatch(/Line 2/);
    expect(ev.parseErrors.regions.r[0]).toMatch(/Enter the points of damage 1/);
    expect(ev.invalid).toBe(true);
  });
  it("shows no geometry message at all on an untouched rectangle form, whatever length and width hold", () => {
    for (const [l, w] of [["", ""], ["abc", ""], ["100", "50"]]) {
      const ev = evaluateGeometryForm(EMPTY_GEOMETRY, l, w);
      expect([ev.invalid, ev.issues, ev.described]).toEqual([false, [], false]);
    }
  });
  it("round-trips a stored shape back into the form", () => {
    const f = geometryFormFromScrap({ outline_mm: L, holes_mm: [[[10, 10], [20, 10], [20, 20], [10, 20]]], damage_mm: [], flute_dir: "width" });
    expect(f.mode).toBe("outline");
    expect(f.flute).toBe("width");
    expect(f.regions).toHaveLength(1);
    expect(evaluateGeometryForm(f, "", "").shape!.outline).toEqual(L);
  });
});
