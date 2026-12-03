/**
 * The geometry of one piece of scrap, as the user describes it: an outer outline (or a plain rectangle), holes and damage.
 * Pure functions. Validation, normalisation and the engine payload live here so that the form, the storage layer and the
 * production planner agree exactly and nothing is simplified on the way.
 *
 * Rules (each has a code and a message that says what to change):
 *  - The outline is a simple polygon of 3 to 200 points: no crossing or touching itself, no repeated point, area of at least 1 mm2.
 *  - A HOLE is fully inside the material and does not touch the outline. Material at the edge is entered as DAMAGE instead.
 *  - DAMAGE lies inside the material. It may touch or run along the outline. A damage region may not overlap or touch a
 *    hole or another damage region, and may not lie inside a hole (that material is already excluded).
 *  - Holes and damage together: at most 20 regions, each of 3 to 100 points and at least 1 mm2. These limits are the engine's own;
 *    a region the engine would refuse is refused here first, with the reason.
 *  - The piece fits in 2000 mm x 2000 mm and is at least 1 mm in each direction.
 *  - Coordinates carry at most 4 decimals (0.0001 mm, the engine's precision). More is refused, never rounded silently.
 *
 * Frame: the user may type points anywhere. The piece is moved so the lower-left of its outline's bounding box is (0, 0), holes and
 * damage move with it, and the result states the shift. Length and width of a piece with an outline are that bounding box.
 *
 * What the engine receives: the outline (not its bounding box) and every hole and damage region, as `damaged_mm`.
 * Limitation: the engine cannot tell a hole from damage (both are excluded material). The distinction is kept in the stored record
 * so the user can see and edit what they entered.
 */
import {
  COORD_MAX_MM, MIN_RING_AREA_MM2, boundariesTouch, pointInRing, rectRing, ringArea, ringBounds, ringProblem, ringWithin,
  ringsInteract, type Pt,
} from "../production/geometry";

export type { Pt };
export const MAX_OUTLINE_POINTS = 200;
export const MAX_REGION_POINTS = 100;
export const MAX_REGIONS = 20;
export const MAX_DECIMALS = 4;

// --- text to points --------------------------------------------------------------------------------------------

export type PointsParse = { ok: true; points: Pt[]; notes: string[] } | { ok: false; errors: string[] };

const NUMBER = /^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$/;

/**
 * "x, y" per line (a comma, a semicolon or spaces separate the two numbers; the decimal separator is a point).
 * Blank lines are ignored. A last point equal to the first is the closing point and is dropped, with a note.
 */
export function parsePoints(text: string): PointsParse {
  const errors: string[] = [];
  const points: Pt[] = [];
  text.split(/\r?\n/).forEach((raw, i) => {
    const line = raw.trim();
    if (line === "") return;
    const parts = line.split(/[\s,;]+/).filter((s) => s !== "");
    if (parts.length !== 2) { errors.push(`Line ${i + 1}: expected two numbers, x and y, got "${line.slice(0, 40)}"`); return; }
    for (const p of parts) {
      if (!NUMBER.test(p)) { errors.push(`Line ${i + 1}: "${p.slice(0, 20)}" is not a number (use a point for decimals)`); return; }
      if ((p.split(".")[1] ?? "").length > MAX_DECIMALS) { errors.push(`Line ${i + 1}: "${p}" has more than ${MAX_DECIMALS} decimals; 0.0001 mm is the precision kept`); return; }
    }
    points.push([Number(parts[0]), Number(parts[1])]);
  });
  if (errors.length) return { ok: false, errors };
  const notes: string[] = [];
  if (points.length >= 4 && points[0][0] === points[points.length - 1][0] && points[0][1] === points[points.length - 1][1]) {
    points.pop();
    notes.push("The last point repeated the first, so it was taken as the closing point and dropped.");
  }
  return { ok: true, points, notes };
}

/** One "x, y" per line: the inverse of parsePoints, used to show a stored shape for editing. */
export function formatPoints(ring: readonly Pt[]): string {
  return ring.map(([x, y]) => `${x}, ${y}`).join("\n");
}

// --- validation ------------------------------------------------------------------------------------------------

export type IssueCode =
  | "STOCK_SIZE" | "OUTLINE_INVALID" | "OUTLINE_SIZE" | "REGION_COUNT" | "REGION_INVALID" | "HOLE_OUTSIDE" | "HOLE_TOUCHES_OUTLINE"
  | "DAMAGE_OUTSIDE" | "REGIONS_OVERLAP" | "DAMAGE_INSIDE_HOLE" | "HOLE_INSIDE_DAMAGE" | "NO_USABLE_MATERIAL" | "NOT_IN_FRAME";

export interface GeometryIssue {
  code: IssueCode;
  /** Which part of the description it is about. */
  part: "stock" | "outline" | "hole" | "damage";
  /** 1-based number of the hole or damage region, or null. */
  index: number | null;
  message: string;
}

export interface ScrapGeometryInput {
  /** Used only when there is no outline. */
  length_mm: number;
  width_mm: number;
  outline: readonly Pt[] | null;
  holes: readonly (readonly Pt[])[];
  damage: readonly (readonly Pt[])[];
}

export interface ScrapShape {
  length_mm: number;
  width_mm: number;
  /** In the piece's own frame. null = the full length x width rectangle. */
  outline: Pt[] | null;
  holes: Pt[][];
  damage: Pt[][];
  /** What was subtracted from every typed coordinate. [0, 0] when nothing moved. */
  shift: Pt;
  /** Outline minus holes minus damage, mm2. */
  usable_area_mm2: number;
}

export interface GeometryResult {
  issues: GeometryIssue[];
  /** Present only when there are no issues. */
  shape: ScrapShape | null;
}

const r4 = (v: number) => Math.round(v * 1e4) / 1e4;
const move = (ring: readonly Pt[], dx: number, dy: number): Pt[] => ring.map(([x, y]) => [r4(x - dx), r4(y - dy)]);
const name = (kind: "hole" | "damage", i: number) => (kind === "hole" ? `Hole ${i + 1}` : `Damage region ${i + 1}`);

export function validateScrapGeometry(input: ScrapGeometryInput): GeometryResult {
  const issues: GeometryIssue[] = [];
  const add = (code: IssueCode, part: GeometryIssue["part"], index: number | null, message: string) => issues.push({ code, part, index, message });

  // the piece
  let shift: Pt = [0, 0];
  let outline: Pt[] | null = null;
  let length = input.length_mm;
  let width = input.width_mm;
  if (input.outline) {
    const p = ringProblem(input.outline, "The outline", { range: false, maxPoints: MAX_OUTLINE_POINTS });
    if (p) {
      add("OUTLINE_INVALID", "outline", null, `${p}. ${p.includes("crosses") ? "Reorder the points so that going from one to the next draws the edge without crossing another edge." : p.includes("no area") || p.includes("under the") ? "Check that the points are not in a straight line and are millimetres, not centimetres." : "Fix the points and try again."}`);
    } else {
      const b = ringBounds(input.outline);
      length = r4(b.maxX - b.minX);
      width = r4(b.maxY - b.minY);
      if (length < 1 || width < 1 || length > COORD_MAX_MM || width > COORD_MAX_MM) {
        add("OUTLINE_SIZE", "outline", null, `The outline is ${length} x ${width} mm. A piece must be 1 to ${COORD_MAX_MM} mm in each direction.`);
      } else {
        shift = [b.minX, b.minY];
        outline = move(input.outline, b.minX, b.minY);
      }
    }
  } else if (!(Number.isFinite(length) && Number.isFinite(width) && length >= 1 && width >= 1 && length <= COORD_MAX_MM && width <= COORD_MAX_MM)) {
    add("STOCK_SIZE", "stock", null, `Length and width must be 1 to ${COORD_MAX_MM} mm.`);
  }

  // counts
  const total = input.holes.length + input.damage.length;
  if (total > MAX_REGIONS) add("REGION_COUNT", "stock", null, `${total} holes and damage regions are too many: the engine takes at most ${MAX_REGIONS} excluded regions per piece. Merge neighbouring ones into a single region.`);

  const base: Pt[] | null = issues.some((i) => i.part === "outline" || i.part === "stock") ? null : (outline ?? rectRing(length, width));
  const rings: { kind: "hole" | "damage"; i: number; ring: Pt[] | null }[] = [];
  const checkRing = (kind: "hole" | "damage", i: number, raw: readonly Pt[]) => {
    const p = ringProblem(raw, name(kind, i), { range: false, maxPoints: MAX_REGION_POINTS });
    if (p) { add("REGION_INVALID", kind, i + 1, `${p}.`); rings.push({ kind, i, ring: null }); return; }
    rings.push({ kind, i, ring: move(raw, shift[0], shift[1]) });
  };
  input.holes.forEach((h, i) => checkRing("hole", i, h));
  input.damage.forEach((d, i) => checkRing("damage", i, d));

  if (base) {
    for (const r of rings) {
      if (!r.ring) continue;
      if (!ringWithin(r.ring, base)) {
        add(r.kind === "hole" ? "HOLE_OUTSIDE" : "DAMAGE_OUTSIDE", r.kind, r.i + 1,
          `${name(r.kind, r.i)} is not inside the piece: part of it lies outside the outline. ${r.kind === "hole" ? "A hole must be fully inside the material." : "Damage must stay inside the material; trim it to the outline."}`);
      } else if (r.kind === "hole" && boundariesTouch(r.ring, base)) {
        add("HOLE_TOUCHES_OUTLINE", "hole", r.i + 1, `${name("hole", r.i)} touches the outline. A hole must be fully inside the material. To exclude material at the edge, enter it as damage instead, or move the hole inwards.`);
      }
    }
  }
  // pairs of excluded regions
  for (let a = 0; a < rings.length; a++) {
    for (let b = a + 1; b < rings.length; b++) {
      const A = rings[a], B = rings[b];
      if (!A.ring || !B.ring || !ringsInteract(A.ring, B.ring)) continue;
      const [first, second] = [A, B];
      if (second.kind === "damage" && first.kind === "hole" && ringWithin(second.ring!, first.ring!)) { add("DAMAGE_INSIDE_HOLE", "damage", second.i + 1, `${name("damage", second.i)} is inside ${name("hole", first.i)}. That material is already excluded; remove the damage region.`); continue; }
      if (first.kind === "hole" && second.kind === "damage" && ringWithin(first.ring!, second.ring!)) { add("HOLE_INSIDE_DAMAGE", "hole", first.i + 1, `${name("hole", first.i)} is inside ${name("damage", second.i)}. Remove the hole or shrink the damage region so that they do not overlap.`); continue; }
      add("REGIONS_OVERLAP", second.kind, second.i + 1, `${name(first.kind, first.i)} and ${name(second.kind, second.i)} overlap or touch. Merge them into one region, or move them apart.`);
    }
  }

  if (issues.length) return { issues, shape: null };
  const holes = rings.filter((r) => r.kind === "hole").map((r) => r.ring as Pt[]);
  const damage = rings.filter((r) => r.kind === "damage").map((r) => r.ring as Pt[]);
  const usable = (outline ? ringArea(outline) : length * width) - [...holes, ...damage].reduce((s, g) => s + ringArea(g), 0);
  if (usable < MIN_RING_AREA_MM2) {
    return { issues: [{ code: "NO_USABLE_MATERIAL", part: "stock", index: null, message: `Nothing usable is left after the holes and damage (${usable.toFixed(2)} mm2).` }], shape: null };
  }
  return { issues, shape: { length_mm: length, width_mm: width, outline, holes, damage, shift, usable_area_mm2: usable } };
}

/**
 * Is a stored record's geometry valid AND already in the piece's own frame (so that reading it back changes nothing)?
 * Returns the problems; empty = valid. A stored record that was moved or edited by hand is refused rather than "fixed".
 */
export function storedGeometryProblems(input: ScrapGeometryInput): string[] {
  const res = validateScrapGeometry(input);
  if (res.issues.length) return res.issues.map((i) => i.message);
  const s = res.shape!;
  const out: string[] = [];
  if (Math.abs(s.shift[0]) > 1e-6 || Math.abs(s.shift[1]) > 1e-6) out.push("The stored outline is not in the piece's own frame (its lower-left is not 0, 0).");
  if (input.outline && (Math.abs(s.length_mm - input.length_mm) > 1e-3 || Math.abs(s.width_mm - input.width_mm) > 1e-3)) out.push("The stored length and width are not the outline's bounding box.");
  return out;
}

/** The engine's view: the outline itself and every hole and damage region as excluded material. Nothing is simplified. */
export function enginePayloadGeometry(s: { outline_mm: Pt[] | null; holes_mm: Pt[][]; damage_mm: Pt[][]; flute_dir: "length" | "width" | null }) {
  const excluded = [...s.holes_mm, ...s.damage_mm];
  return {
    ...(s.outline_mm ? { outline_mm: s.outline_mm } : {}),
    ...(excluded.length ? { damaged_mm: excluded } : {}),
    ...(s.flute_dir ? { flute_dir: s.flute_dir } : {}),
  };
}

export { pointInRing };
