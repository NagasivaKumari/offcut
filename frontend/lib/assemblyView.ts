/**
 * Turns a design's assembly (flat parts plus placements from the engine) into
 * shaded faces for a 3-D view of the finished object. Pure functions; no I/O.
 *
 * World axes (mm): x = depth (rear to front), y = height (up), z = width.
 * Each part is its real cut outline extruded through the material thickness.
 * Faces are drawn far-to-near (painter's algorithm), which is exact for
 * separate parts and approximate where a rail passes through a slot.
 */

import type { AssemblyPart, Axis, Point } from "./api";

export type Vec3 = [number, number, number];

export interface Face {
  partId: string;
  points: Point[];      // screen coordinates
  depth: number;        // larger = nearer to the viewer
  shade: number;        // 0..1 light intensity
  kind: "cap" | "side";
}

export interface ProjectedView {
  faces: Face[];
  labels: { partId: string; at: Point }[];
  bounds: { minX: number; minY: number; maxX: number; maxY: number };
  /** World bounding box and projections, for dimension lines. */
  box: { lo: Vec3; hi: Vec3; project: (p: Vec3) => Point; depth: (p: Vec3) => number };
}

/**
 * Dimension lines on the outside of the bounding box, chosen for the current
 * view: width and depth along the bottom edges nearest the viewer, height on
 * the vertical edge furthest left on screen.
 */
export function dimensionLines(view: ProjectedView, offset: number): { axis: "width" | "depth" | "height"; from: Vec3; to: Vec3 }[] {
  const { lo, hi, project: p2, depth } = view.box;
  const y0 = lo[1];
  // Bottom edge running along z (width): pick the x side nearer the viewer
  const xNear = depth([hi[0], y0, (lo[2] + hi[2]) / 2]) >= depth([lo[0], y0, (lo[2] + hi[2]) / 2]) ? 1 : 0;
  const xw = xNear ? hi[0] + offset : lo[0] - offset;
  // Bottom edge running along x (depth): pick the z side nearer the viewer
  const zNear = depth([(lo[0] + hi[0]) / 2, y0, hi[2]]) >= depth([(lo[0] + hi[0]) / 2, y0, lo[2]]) ? 1 : 0;
  const zd = zNear ? hi[2] + offset : lo[2] - offset;
  // Vertical edge furthest left on screen, pushed outward on both axes
  const corners: Vec3[] = [[lo[0], y0, lo[2]], [lo[0], y0, hi[2]], [hi[0], y0, lo[2]], [hi[0], y0, hi[2]]];
  const left = corners.reduce((a, b) => (p2(b)[0] < p2(a)[0] ? b : a));
  const hx = left[0] === lo[0] ? lo[0] - offset : hi[0] + offset;
  const hz = left[2] === lo[2] ? lo[2] - offset : hi[2] + offset;
  return [
    { axis: "width", from: [xw, y0, lo[2]], to: [xw, y0, hi[2]] },
    { axis: "depth", from: [lo[0], y0, zd], to: [hi[0], y0, zd] },
    { axis: "height", from: [hx, lo[1], hz], to: [hx, hi[1], hz] },
  ];
}

const AXIS_INDEX: Record<Axis, 0 | 1 | 2> = { x: 0, y: 1, z: 2 };

/** World point for part coordinate (u, v) at thickness position n. */
export function toWorld(part: AssemblyPart, [u, v]: Point, n: number): Vec3 {
  const p: Vec3 = [0, 0, 0];
  p[AXIS_INDEX[part.u_axis]] = u + part.offset[0];
  p[AXIS_INDEX[part.v_axis]] = v + part.offset[1];
  p[AXIS_INDEX[part.n_axis]] = n;
  return p;
}

/** Extrudes each outline into 3-D polygons: two caps plus one quad per edge. */
export function solidFaces(part: AssemblyPart): Vec3[][] {
  const [n0, n1] = part.n_range;
  const ring = part.outline;
  const back = ring.map((p) => toWorld(part, p, n0));
  const front = ring.map((p) => toWorld(part, p, n1));
  const faces: Vec3[][] = [back, front];
  for (let i = 0; i < ring.length; i++) {
    const j = (i + 1) % ring.length;
    faces.push([back[i], back[j], front[j], front[i]]);
  }
  return faces;
}

export function worldBounds(parts: AssemblyPart[]): { lo: Vec3; hi: Vec3 } {
  const lo: Vec3 = [Infinity, Infinity, Infinity];
  const hi: Vec3 = [-Infinity, -Infinity, -Infinity];
  for (const part of parts) {
    for (const face of solidFaces(part).slice(0, 2)) {
      for (const p of face) {
        for (let k = 0; k < 3; k++) {
          lo[k] = Math.min(lo[k], p[k]);
          hi[k] = Math.max(hi[k], p[k]);
        }
      }
    }
  }
  return { lo, hi };
}

const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const cross = (a: Vec3, b: Vec3): Vec3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a: Vec3): Vec3 => {
  const l = Math.hypot(a[0], a[1], a[2]) || 1;
  return [a[0] / l, a[1] / l, a[2] / l];
};

/**
 * Projects the assembly for a camera rotated `yawDeg` around the vertical axis
 * and tilted `pitchDeg` down. Screen y grows downward, as in SVG.
 */
export function project(parts: AssemblyPart[], yawDeg: number, pitchDeg = 28): ProjectedView {
  const { lo, hi } = worldBounds(parts);
  const c: Vec3 = [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2];
  const yaw = (yawDeg * Math.PI) / 180;
  const pitch = (pitchDeg * Math.PI) / 180;
  const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);

  /** World -> view space: [screen x, screen y (down), depth toward viewer]. */
  const view = (p: Vec3): Vec3 => {
    const x = p[0] - c[0], y = p[1] - c[1], z = p[2] - c[2];
    const xr = x * cy - z * sy;
    const zr = x * sy + z * cy;
    return [xr, -(y * cp - zr * sp), zr * cp + y * sp];
  };
  const light = norm([-0.4, -0.75, 0.55]); // from upper left, toward the viewer

  const faces: Face[] = [];
  for (const part of parts) {
    solidFaces(part).forEach((poly, i) => {
      const v = poly.map(view);
      const n = norm(cross(sub(v[1], v[0]), sub(v[2], v[0])));
      const facing = Math.abs(n[0] * light[0] + n[1] * light[1] + n[2] * light[2]);
      faces.push({
        partId: part.instance_id,
        points: v.map((q) => [q[0], q[1]] as Point),
        depth: v.reduce((s, q) => s + q[2], 0) / v.length,
        shade: 0.55 + 0.45 * facing,
        kind: i < 2 ? "cap" : "side",
      });
    });
  }
  faces.sort((a, b) => a.depth - b.depth);

  const labels = parts.map((part) => {
    const [n0, n1] = part.n_range;
    const cu = part.outline.reduce((s, p) => s + p[0], 0) / part.outline.length;
    const cv = part.outline.reduce((s, p) => s + p[1], 0) / part.outline.length;
    const q = view(toWorld(part, [cu, cv], (n0 + n1) / 2));
    return { partId: part.instance_id, at: [q[0], q[1]] as Point };
  });

  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const f of faces) for (const [x, y] of f.points) {
    minX = Math.min(minX, x); maxX = Math.max(maxX, x);
    minY = Math.min(minY, y); maxY = Math.max(maxY, y);
  }
  return {
    faces,
    labels,
    bounds: { minX, minY, maxX, maxY },
    box: { lo, hi, project: (p) => { const q = view(p); return [q[0], q[1]]; }, depth: (p) => view(p)[2] },
  };
}
