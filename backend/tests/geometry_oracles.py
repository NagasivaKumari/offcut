"""
Independent references for the assembly geometry. None of these use ``offcut.assembly``'s method.

  grid_volume        counts sample points inside both prisms. Its point-in-polygon test is written here
                     (even-odd ray casting in numpy). It reads vertex coordinates from a Prism and calls
                     no Shapely geometry operation.
  legacy_collides    the clipping and erosion algorithm the v1 compiler used before the exact method
                     replaced it. A different algorithm, kept as a cross-check of collision decisions.
  box_distance       exact Euclidean distance between axis-aligned boxes (closed form).
  boxes_of           the boxes that make up a prism built from rectangles, for exact distances.
"""
from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

import numpy as np
from shapely import affinity
from shapely.geometry import box

from offcut.assembly import AXES, Prism

Box = Dict[str, Tuple[float, float]]


# --- vertices -----------------------------------------------------------------------------------

def vertices(prism: Prism) -> np.ndarray:
    """Exterior ring vertices (N, 2) in the piece's own (u, v) plane. Prisms here have no holes."""
    assert not prism.solid.interiors, "oracle supports polygons without holes"
    return np.asarray(prism.solid.exterior.coords)[:-1]


def point_in_polygon(points: np.ndarray, poly: np.ndarray) -> np.ndarray:
    """Even-odd ray casting. ``points`` (N, 2), ``poly`` (M, 2). Returns a boolean array.

    Points exactly on an edge may fall either way; callers use sample points that are not on edges.
    """
    x, y = points[:, 0], points[:, 1]
    inside = np.zeros(len(points), dtype=bool)
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        crosses = (y1 > y) != (y2 > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            x_at = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
        inside ^= crosses & (x < x_at)
    return inside


def contains_world(prism: Prism, pts: np.ndarray) -> np.ndarray:
    """Which world points (N, 3) are inside the prism. Axis order of ``pts`` columns is x, y, z."""
    idx = {ax: i for i, ax in enumerate(AXES)}
    n = pts[:, idx[prism.n_axis]]
    ok = (n >= prism.n_offset) & (n <= prism.n_offset + prism.thickness)
    uv = np.column_stack([pts[:, idx[prism.u_axis]] - prism.u_offset, pts[:, idx[prism.v_axis]] - prism.v_offset])
    return ok & point_in_polygon(uv, vertices(prism))


# --- volume by counting points ------------------------------------------------------------------

def grid_volume(a: Prism, b: Prism, step: float = 0.25, jitter: Tuple[float, float, float] = (0.0713, 0.0377, 0.0529)) -> float:
    """Shared volume estimated on a regular grid of cell centres over the overlap of the two bounding boxes.

    The grid origin is shifted by an arbitrary fraction of a step so cell centres rarely sit on a face.
    """
    ba, bb = a.aabb(), b.aabb()
    lo = [max(ba[ax][0], bb[ax][0]) for ax in AXES]
    hi = [min(ba[ax][1], bb[ax][1]) for ax in AXES]
    if any(h <= l for l, h in zip(lo, hi)):
        return 0.0
    axes_pts = []
    for k in range(3):
        n = max(1, int(math.ceil((hi[k] - lo[k]) / step)))
        s = (hi[k] - lo[k]) / n                              # cell size that tiles the range exactly
        axes_pts.append(lo[k] + (np.arange(n) + 0.5 + jitter[k]) * s)
        axes_pts[-1] = np.clip(axes_pts[-1], lo[k], hi[k])
    cell = np.prod([(hi[k] - lo[k]) / len(axes_pts[k]) for k in range(3)])
    total = 0
    xs, ys, zs = axes_pts
    # chunk over x so memory stays small
    for x in xs:
        yy, zz = np.meshgrid(ys, zs, indexing="ij")
        pts = np.column_stack([np.full(yy.size, x), yy.ravel(), zz.ravel()])
        total += int(np.count_nonzero(contains_world(a, pts) & contains_world(b, pts)))
    return float(total * cell)


# --- the v1 clipping method, kept as an independent decision oracle ------------------------------

_EPS = 0.01
_BIG = 1.0e6


def _poly_in(prism: Prism, axes: Tuple[str, str]):
    poly = affinity.translate(prism.solid, prism.u_offset, prism.v_offset)
    if (prism.u_axis, prism.v_axis) != axes:
        poly = affinity.affine_transform(poly, [0, 1, 1, 0, 0, 0])
    return poly


def _eroded(geom):
    return geom.buffer(-_EPS / 2, join_style=2)


def legacy_collides(a: Prism, b: Prism) -> bool:
    """The clipping and erosion test v1 used: overlap above 0.01 mm in every direction."""
    ba, bb = a.aabb(), b.aabb()
    for ax in AXES:
        if min(ba[ax][1], bb[ax][1]) <= max(ba[ax][0], bb[ax][0]):
            return False
    na, nb = a.n_axis, b.n_axis
    a0, a1 = a.slab
    b0, b1 = b.slab
    if na == nb:
        if min(a1, b1) - max(a0, b0) <= _EPS:
            return False
        axes = tuple(ax for ax in AXES if ax != na)
        return not _eroded(_poly_in(a, axes).intersection(_poly_in(b, axes))).is_empty
    w = next(ax for ax in AXES if ax not in (na, nb))
    region_a = _eroded(_poly_in(a, (nb, w)).intersection(box(b0, -_BIG, b1, _BIG)))
    region_b = _eroded(_poly_in(b, (na, w)).intersection(box(a0, -_BIG, a1, _BIG)))
    if region_a.is_empty or region_b.is_empty:
        return False

    def spans(g):
        parts = list(getattr(g, "geoms", [g]))
        return [(p.bounds[1], p.bounds[3]) for p in parts if not p.is_empty]

    overlap = sum(max(0.0, min(h1, h2) - max(l1, l2)) for l1, h1 in spans(region_a) for l2, h2 in spans(region_b))
    return overlap > 1e-6


# --- exact distance between boxes ----------------------------------------------------------------

def grid_error_bound_for_box(extents: Tuple[float, float, float], step: float) -> float:
    """Largest error ``grid_volume`` can make when the shared region is an axis-aligned box with these extents.

    Each grid cell is counted whole or not at all, so only cells cut by the region's boundary are wrong. They lie
    within one cell of the boundary, so the error is at most one cell layer over the surface: step x surface area,
    plus the edge and corner cells counted twice (12 edges of length L, each at most step^2 x L). The result is
    an upper bound, not an estimate, and it holds only for a box-shaped region.
    """
    a, b, c = extents
    surface = 2 * (a * b + b * c + a * c)
    edges = 4 * (a + b + c)
    return step * surface + step * step * edges


def box_of(prism: Prism) -> Box:
    return prism.aabb()


def box_distance(p: Box, q: Box) -> float:
    gaps = [max(0.0, q[ax][0] - p[ax][1], p[ax][0] - q[ax][1]) for ax in AXES]
    return math.sqrt(sum(g * g for g in gaps))


def distance_to_union(p: Box, others: Sequence[Box]) -> float:
    return min(box_distance(p, o) for o in others)
