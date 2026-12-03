/**
 * Plain polygon geometry for validating pieces of material and remnants before they are saved, and for measuring areas shown to
 * the user. Millimetres, y up (the engine's convention). Pure functions, no I/O.
 *
 * Tolerance is a DISTANCE: two things closer than EPS (1e-9 mm) are treated as touching. It does not scale with edge length.
 *
 * Limitations: rings are simple polygons (no self-contact) and holes are separate rings. Area of a region is outline minus the
 * holes, which is exact when the holes are disjoint and inside the outline. The validators check both, so a region that fails
 * either is refused rather than measured wrongly.
 */
export type Pt = [number, number];

export const COORD_MAX_MM = 2000;
/** The engine refuses a ring smaller than this (backend `_check_ring`). The client refuses it first, with a reason. */
export const MIN_RING_AREA_MM2 = 1;
const EPS = 1e-9;

/** Absolute area of a ring (shoelace). */
export function ringArea(r: readonly Pt[]): number {
  let s = 0;
  for (let i = 0; i < r.length; i++) {
    const [x1, y1] = r[i];
    const [x2, y2] = r[(i + 1) % r.length];
    s += x1 * y2 - x2 * y1;
  }
  return Math.abs(s) / 2;
}

export function ringBounds(r: readonly Pt[]): { minX: number; minY: number; maxX: number; maxY: number } {
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const [x, y] of r) {
    if (x < minX) minX = x;
    if (y < minY) minY = y;
    if (x > maxX) maxX = x;
    if (y > maxY) maxY = y;
  }
  return { minX, minY, maxX, maxY };
}

const cross = (a: Pt, b: Pt, c: Pt): number => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
const length = (a: Pt, b: Pt): number => Math.hypot(b[0] - a[0], b[1] - a[1]);
/** Signed distance of c from the line ab (0 when the line is degenerate). */
const lineDist = (a: Pt, b: Pt, c: Pt): number => {
  const l = length(a, b);
  return l < EPS ? Math.hypot(c[0] - a[0], c[1] - a[1]) : cross(a, b, c) / l;
};
const onSegment = (a: Pt, b: Pt, p: Pt): boolean =>
  Math.min(a[0], b[0]) - EPS <= p[0] && p[0] <= Math.max(a[0], b[0]) + EPS && Math.min(a[1], b[1]) - EPS <= p[1] && p[1] <= Math.max(a[1], b[1]) + EPS;

/** True if the closed segments ab and cd share any point. */
export function segmentsTouch(a: Pt, b: Pt, c: Pt, d: Pt): boolean {
  const d1 = lineDist(a, b, c), d2 = lineDist(a, b, d), d3 = lineDist(c, d, a), d4 = lineDist(c, d, b);
  if (((d1 > EPS && d2 < -EPS) || (d1 < -EPS && d2 > EPS)) && ((d3 > EPS && d4 < -EPS) || (d3 < -EPS && d4 > EPS))) return true;
  return (Math.abs(d1) <= EPS && onSegment(a, b, c)) || (Math.abs(d2) <= EPS && onSegment(a, b, d)) ||
    (Math.abs(d3) <= EPS && onSegment(c, d, a)) || (Math.abs(d4) <= EPS && onSegment(c, d, b));
}

/**
 * Why a ring is not a valid simple polygon, or null if it is one.
 * `range: false` skips the 0 to 2000 mm coordinate check, for a piece that has not been moved to its own frame yet.
 */
export function ringProblem(r: readonly Pt[], label = "ring", opts: { range?: boolean; maxPoints?: number; minArea?: number } = {}): string | null {
  const { range = true, maxPoints = 200, minArea = MIN_RING_AREA_MM2 } = opts;
  if (r.length < 3) return `${label} has fewer than 3 points`;
  if (r.length > maxPoints) return `${label} has more than ${maxPoints} points`;
  for (const [x, y] of r) {
    if (!Number.isFinite(x) || !Number.isFinite(y)) return `${label} has a point that is not a number`;
    if (range && (x < -EPS || y < -EPS || x > COORD_MAX_MM + EPS || y > COORD_MAX_MM + EPS)) return `${label} has a point outside 0 to ${COORD_MAX_MM} mm`;
  }
  for (let i = 0; i < r.length; i++) {
    const n = r[(i + 1) % r.length];
    if (Math.abs(r[i][0] - n[0]) <= EPS && Math.abs(r[i][1] - n[1]) <= EPS) return `${label} repeats a point`;
  }
  const n = r.length;
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      const adjacent = j === i + 1 || (i === 0 && j === n - 1);
      if (adjacent) continue;                                   // neighbours share an endpoint by construction
      if (segmentsTouch(r[i], r[(i + 1) % n], r[j], r[(j + 1) % n])) return `${label} crosses or touches itself`;
    }
  }
  const area = ringArea(r);
  if (area <= 1e-9) return `${label} has no area`;
  // two neighbouring edges that fold back on each other (a spike of zero width) also make the ring invalid
  for (let i = 0; i < n; i++) {
    const a = r[i], b = r[(i + 1) % n], c = r[(i + 2) % n];
    if (Math.abs(lineDist(a, b, c)) <= EPS && (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) < 0) return `${label} folds back on itself`;
  }
  if (area < minArea) return `${label} has an area of ${area.toFixed(3)} mm2, under the ${minArea} mm2 minimum the engine accepts`;
  return null;
}

/** Point in polygon; points on the boundary count as inside. */
export function pointInRing(p: Pt, r: readonly Pt[]): boolean {
  let inside = false;
  for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
    const a = r[i], b = r[j];
    if (Math.abs(lineDist(a, b, p)) <= EPS && onSegment(a, b, p)) return true;
    if ((a[1] > p[1]) !== (b[1] > p[1]) && p[0] < ((b[0] - a[0]) * (p[1] - a[1])) / (b[1] - a[1]) + a[0]) inside = !inside;
  }
  return inside;
}

export function rectRing(length: number, width: number): Pt[] {
  return [[0, 0], [length, 0], [length, width], [0, width]];
}

/** Do two simple rings overlap in area or touch? */
export function ringsInteract(a: readonly Pt[], b: readonly Pt[]): boolean {
  for (let i = 0; i < a.length; i++) {
    for (let j = 0; j < b.length; j++) {
      if (segmentsTouch(a[i], a[(i + 1) % a.length], b[j], b[(j + 1) % b.length])) return true;
    }
  }
  return pointInRing(a[0], b) || pointInRing(b[0], a);
}

/** Does any edge of `a` touch any edge of `b`? (Boundary contact, ignoring containment.) */
export function boundariesTouch(a: readonly Pt[], b: readonly Pt[]): boolean {
  for (let i = 0; i < a.length; i++) {
    for (let j = 0; j < b.length; j++) {
      if (segmentsTouch(a[i], a[(i + 1) % a.length], b[j], b[(j + 1) % b.length])) return true;
    }
  }
  return false;
}

/** Parameters t in [0, 1] along segment pq where it meets segment uv (a crossing, a touch, or the ends of a shared stretch). */
function meetParams(p: Pt, q: Pt, u: Pt, v: Pt): number[] {
  const r: Pt = [q[0] - p[0], q[1] - p[1]];
  const s: Pt = [v[0] - u[0], v[1] - u[1]];
  const rr = r[0] * r[0] + r[1] * r[1];
  const denom = r[0] * s[1] - r[1] * s[0];
  const qp: Pt = [u[0] - p[0], u[1] - p[1]];
  if (Math.abs(denom) > 1e-12) {
    const t = (qp[0] * s[1] - qp[1] * s[0]) / denom;
    const k = (qp[0] * r[1] - qp[1] * r[0]) / denom;
    const slackT = EPS / Math.sqrt(rr), slackK = EPS / Math.hypot(s[0], s[1]);
    return t >= -slackT && t <= 1 + slackT && k >= -slackK && k <= 1 + slackK ? [Math.min(1, Math.max(0, t))] : [];
  }
  if (Math.abs(lineDist(p, q, u)) > EPS) return [];             // parallel and apart
  return [u, v].map((w) => ((w[0] - p[0]) * r[0] + (w[1] - p[1]) * r[1]) / rr).filter((t) => t > 0 && t < 1);
}

/**
 * Is every point of `inner` inside `outer` or on its boundary? Exact for simple polygons, concave ones included:
 * every vertex must be inside or on the boundary, and every edge, cut at each point where it meets the outer boundary,
 * must have each piece inside or on the boundary (tested at the piece's midpoint). A bounding-box or vertex-only test would
 * accept a region that bridges a concavity.
 */
export function ringWithin(inner: readonly Pt[], outer: readonly Pt[]): boolean {
  if (!inner.every((p) => pointInRing(p, outer))) return false;
  for (let i = 0; i < inner.length; i++) {
    const a = inner[i], b = inner[(i + 1) % inner.length];
    const ts = new Set<number>([0, 1]);
    for (let j = 0; j < outer.length; j++) for (const t of meetParams(a, b, outer[j], outer[(j + 1) % outer.length])) ts.add(t);
    const sorted = [...ts].sort((x, y) => x - y);
    for (let k = 0; k + 1 < sorted.length; k++) {
      if (sorted[k + 1] - sorted[k] < 1e-12) continue;
      const m = (sorted[k] + sorted[k + 1]) / 2;
      if (!pointInRing([a[0] + (b[0] - a[0]) * m, a[1] + (b[1] - a[1]) * m], outer)) return false;
    }
  }
  return true;
}

/** Area of the material: the outline (or the full rectangle) minus the excluded rings. Exact for disjoint holes inside the outline. */
export function regionArea(length: number, width: number, outline: readonly Pt[] | null, excluded: readonly (readonly Pt[])[]): number {
  const base = outline ? ringArea(outline) : length * width;
  return base - excluded.reduce((s, h) => s + ringArea(h), 0);
}

/** Area of a placed part: its outline minus its cutouts. */
export function partArea(outline: readonly Pt[], cutouts: readonly (readonly Pt[])[]): number {
  return ringArea(outline) - cutouts.reduce((s, c) => s + ringArea(c), 0);
}

/** Everything wrong with a stored or about-to-be-stored piece of material's geometry. Empty = valid. */
export function regionProblems(length: number, width: number, outline: readonly Pt[] | null, excluded: readonly (readonly Pt[])[]): string[] {
  const out: string[] = [];
  if (!(length >= 1 && length <= COORD_MAX_MM && width >= 1 && width <= COORD_MAX_MM)) out.push("length and width must be 1 to 2000 mm");
  const base: readonly Pt[] = outline ?? rectRing(length, width);
  if (outline) {
    const p = ringProblem(outline, "outline");
    if (p) out.push(p);
    else {
      const b = ringBounds(outline);
      if (Math.abs(b.minX) > 1e-3 || Math.abs(b.minY) > 1e-3) out.push("outline does not start at 0, 0 (it must be in the piece's own frame)");
      if (Math.abs(b.maxX - length) > 1e-3 || Math.abs(b.maxY - width) > 1e-3) out.push("length and width are not the outline's bounding box");
    }
  }
  if (excluded.length > 20) out.push("more than 20 excluded regions");
  const ringOk: boolean[] = [];
  excluded.forEach((h, i) => {
    const p = ringProblem(h, `excluded region ${i + 1}`, { maxPoints: 100 });
    ringOk.push(!p);
    if (p) { out.push(p); return; }
    if (!out.length && !ringWithin(h, base)) out.push(`excluded region ${i + 1} is not inside the piece`);
  });
  if (!out.length) {
    for (let i = 0; i < excluded.length; i++) {
      for (let j = i + 1; j < excluded.length; j++) {
        if (ringsInteract(excluded[i], excluded[j])) out.push(`excluded regions ${i + 1} and ${j + 1} overlap or touch, so the usable area cannot be measured`);
      }
    }
  }
  return out;
}
