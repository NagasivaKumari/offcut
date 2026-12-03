"""
Assembly geometry (2.5D)
========================
Collision and contact between flat pieces of constant thickness whose planes are
parallel to the coordinate planes. Each piece is a ``Prism``: a simple polygon
(its cut outline, slots removed) extruded by the material thickness along one
world axis.

Exact method. For two prisms:

  same thickness axis        V = (overlap of the two thickness intervals)
                                 x area(polygon A intersect polygon B)
  different thickness axes   V = integral over w of a(w) * b(w) dw
                             w is the one world axis both polygons span. a(w) is
                             the length of the slice of A (clipped to B's slab) at w,
                             b(w) the same for B. Both are piecewise linear in w
                             between polygon vertex heights, so their product is
                             quadratic on each piece and three interior samples
                             integrate it exactly: (2 f1 - f2 + 2 f3) / 3 * h.

Polygons may be concave. The slices are computed by Shapely line intersections,
so the only approximation is floating point.

Limitations (stated explicitly):
  - Valid only for right prisms parallel to coordinate planes. No rotations other
    than axis assignment, no bending, no curved parts, no tolerance stack-up.
  - Touching is a connectivity proxy, not a joint check. See "Touching" below.
  - A collision is a shared volume above 1 mm³. See "Collision threshold" below.

Collision threshold (``COLLISION_VOLUME_MM3`` = 1 mm³). PROVISIONAL, not tested physically.
  Rule: two pieces collide when the volume they both occupy is strictly greater than 1 mm³. 1.0 mm³ exactly is
  not a collision; 1.001 mm³ is.
  Why a volume and why this size:
    - It must sit far above floating-point noise. Polygon operations on these coordinates leave volumes around
      1e-9 mm³ where faces meet exactly; 1 mm³ is nine orders of magnitude above that.
    - It is below what a cut can resolve. Knife and laser cuts deviate by about 0.1 mm. Spread over a typical
      joint face of 4 x 12 mm, 1 mm³ is a layer about 0.02 mm thick, well inside that deviation and inside the 0.2 mm
      slot clearance. Corrugated board also compresses by more than that.
  What it misses, and why that matters:
    - A compact interference smaller than 1 mm³ is not reported, for example a 1 x 1 x 0.99 mm corner overlap.
      In compressible board that is harmless. In rigid board (plywood, MDF, acrylic) a 1 mm overlap at a corner can
      stop parts going together. The threshold is a single global value; it does not depend on the material.
    - Thin overlaps over a large area ARE reported: 0.01 mm over 100 x 100 mm is 100 mm³.

Touching (``CONTACT_GROW_MM`` = 0.15 mm, so pieces within 0.3 mm). A connectivity proxy, PROVISIONAL.
  Rule: two pieces touch when each, grown by 0.15 mm (a round offset in its own plane, and 0.15 mm on both faces of
  its thickness), shares volume with the other.
  What that means as a distance d between the closest points of the two pieces:
    - d < 0.3 mm: always touching.
    - d >= 0.3 x sqrt(2) = 0.424 mm: never touching.
    - 0.3 <= d < 0.424 mm: depends on direction. The growth is round within a piece's plane but separate along its
      thickness, so a gap that runs diagonally between "in the plane" and "through the thickness" is allowed to be
      longer than a gap along one axis. Example (same orientation): sideways 0.29 mm and through-thickness 0.29 mm is
      0.41 mm apart and touches; sideways 0.29 mm and through-thickness 0.31 mm is 0.42 mm apart and does not.
      The bound 0.424 is reached, for parallel and for perpendicular pieces (tested).
  Why 0.3 mm: a slot is the board thickness plus 0.2 mm, so a correctly seated tab leaves 0.1 mm on each side. Those
  must count as touching, with margin. Pieces a person would see as separate (0.5 mm and more) never count.
  What it does not mean: touching is not a joint, not engagement and not strength. A design must not rely on a gap
  between 0.3 and 0.424 mm being treated one way or the other.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import shapely
from shapely import affinity
from shapely.geometry import LineString, Polygon, box

AXES: Tuple[str, str, str] = ("x", "y", "z")
COLLISION_VOLUME_MM3 = 1.0
CONTACT_GROW_MM = 0.15
_TOUCH_VOLUME_MM3 = 1e-9
_TINY = 1e-12


@dataclass(frozen=True)
class Prism:
    """A flat piece in the assembly.

    ``solid`` is in the piece's own (u, v) plane. World coordinates are
    ``world[u_axis] = u + u_offset``, ``world[v_axis] = v + v_offset``, and the thickness
    runs along ``n_axis`` from ``n_offset`` to ``n_offset + thickness``.
    """
    iid: str
    solid: Polygon
    u_axis: str
    v_axis: str
    n_axis: str
    u_offset: float
    v_offset: float
    n_offset: float
    thickness: float

    def __post_init__(self) -> None:
        if sorted((self.u_axis, self.v_axis, self.n_axis)) != list(AXES):
            raise ValueError(f"{self.iid}: axes must be x, y and z in some order")
        if not isinstance(self.solid, Polygon) or self.solid.is_empty or not self.solid.is_valid:
            raise ValueError(f"{self.iid}: the cut outline must be one valid polygon")
        for name in ("u_offset", "v_offset", "n_offset", "thickness"):
            if not math.isfinite(getattr(self, name)):
                raise ValueError(f"{self.iid}: {name} must be finite")
        if self.thickness <= 0:
            raise ValueError(f"{self.iid}: thickness must be positive")

    @property
    def slab(self) -> Tuple[float, float]:
        return (self.n_offset, self.n_offset + self.thickness)

    def aabb(self) -> Dict[str, Tuple[float, float]]:
        x0, y0, x1, y1 = self.solid.bounds
        return {self.u_axis: (x0 + self.u_offset, x1 + self.u_offset),
                self.v_axis: (y0 + self.v_offset, y1 + self.v_offset),
                self.n_axis: self.slab}

    def polygon_in(self, axes: Tuple[str, str]) -> Polygon:
        """The outline in world coordinates, with ``axes[0]`` as x and ``axes[1]`` as y."""
        poly = affinity.translate(self.solid, self.u_offset, self.v_offset)
        if axes == (self.u_axis, self.v_axis):
            return poly
        if axes == (self.v_axis, self.u_axis):
            return affinity.affine_transform(poly, [0, 1, 1, 0, 0, 0])      # swap the two coordinates
        raise ValueError(f"{self.iid}: {axes} are not the plane axes of this piece")

    def grown(self, grow: float) -> "Prism":
        """The piece expanded by ``grow`` in its plane (round offset, so Euclidean) and in thickness on both sides."""
        return Prism(self.iid, self.solid.buffer(grow),
                     self.u_axis, self.v_axis, self.n_axis, self.u_offset, self.v_offset,
                     self.n_offset - grow, self.thickness + 2 * grow)


def _aabb_disjoint(a: Prism, b: Prism) -> bool:
    ba, bb = a.aabb(), b.aabb()
    return any(min(ba[ax][1], bb[ax][1]) <= max(ba[ax][0], bb[ax][0]) for ax in AXES)


def _slice_length(region, w: float, lo: float, hi: float) -> float:
    return region.intersection(LineString([(lo - 1.0, w), (hi + 1.0, w)])).length


def _polygonal(geom):
    """Only the area-bearing parts of a geometry. Contact along an edge or at a point has no volume."""
    parts = [g for g in getattr(geom, "geoms", [geom]) if isinstance(g, Polygon) and g.area > 0]
    return shapely.union_all(parts) if parts else Polygon()


@dataclass
class _Perpendicular:
    volume: float
    w_range: Optional[Tuple[float, float]]
    region_a: object
    region_b: object


def _perpendicular(a: Prism, b: Prism) -> _Perpendicular:
    """Shared volume of two prisms whose thickness axes differ. See the module docstring."""
    na, nb = a.n_axis, b.n_axis
    w = next(ax for ax in AXES if ax not in (na, nb))
    pa = a.polygon_in((nb, w))                    # coordinates (nb, w)
    pb = b.polygon_in((na, w))                    # coordinates (na, w)
    big_a = (pa.bounds[1] - 1.0, pa.bounds[3] + 1.0)
    big_b = (pb.bounds[1] - 1.0, pb.bounds[3] + 1.0)
    region_a = _polygonal(pa.intersection(box(b.slab[0], big_a[0], b.slab[1], big_a[1])))
    region_b = _polygonal(pb.intersection(box(a.slab[0], big_b[0], a.slab[1], big_b[1])))
    empty = _Perpendicular(0.0, None, region_a, region_b)
    if region_a.is_empty or region_b.is_empty:
        return empty
    lo = max(region_a.bounds[1], region_b.bounds[1])
    hi = min(region_a.bounds[3], region_b.bounds[3])
    if hi - lo <= _TINY:
        return empty
    ys = sorted({lo, hi}.union(
        float(y) for geom in (region_a, region_b) for y in shapely.get_coordinates(geom)[:, 1] if lo < y < hi))
    xa0, xa1 = region_a.bounds[0], region_a.bounds[2]
    xb0, xb1 = region_b.bounds[0], region_b.bounds[2]
    volume = 0.0
    pos_lo, pos_hi = None, None
    for w0, w1 in zip(ys, ys[1:]):
        h = w1 - w0
        if h <= _TINY:
            continue
        f = []
        for frac in (0.25, 0.5, 0.75):
            w_s = w0 + h * frac
            f.append(_slice_length(region_a, w_s, xa0, xa1) * _slice_length(region_b, w_s, xb0, xb1))
        volume += h * (2 * f[0] - f[1] + 2 * f[2]) / 3.0
        if max(f) > _TINY:
            pos_lo = w0 if pos_lo is None else pos_lo
            pos_hi = w1
    if volume <= _TINY or pos_lo is None:
        return empty
    return _Perpendicular(volume, (pos_lo, pos_hi), region_a, region_b)


def shared_volume(a: Prism, b: Prism) -> float:
    """Volume (mm3) that the two pieces both occupy. Exact for the supported case."""
    if _aabb_disjoint(a, b):
        return 0.0
    if a.n_axis == b.n_axis:
        n_overlap = min(a.slab[1], b.slab[1]) - max(a.slab[0], b.slab[0])
        if n_overlap <= 0:
            return 0.0
        axes = tuple(ax for ax in AXES if ax != a.n_axis)
        return n_overlap * _polygonal(a.polygon_in(axes).intersection(b.polygon_in(axes))).area
    return _perpendicular(a, b).volume


def overlap_box(a: Prism, b: Prism) -> Optional[Dict[str, float]]:
    """Extent (mm) along x, y and z of the smallest axis-aligned box around the shared volume, or None."""
    if _aabb_disjoint(a, b):
        return None
    if a.n_axis == b.n_axis:
        n_overlap = min(a.slab[1], b.slab[1]) - max(a.slab[0], b.slab[0])
        if n_overlap <= 0:
            return None
        axes = tuple(ax for ax in AXES if ax != a.n_axis)
        inter = _polygonal(a.polygon_in(axes).intersection(b.polygon_in(axes)))
        if inter.is_empty or inter.area <= 0:
            return None
        x0, y0, x1, y1 = inter.bounds
        return {axes[0]: x1 - x0, axes[1]: y1 - y0, a.n_axis: n_overlap}
    perp = _perpendicular(a, b)
    if perp.w_range is None:
        return None
    na, nb = a.n_axis, b.n_axis
    w = next(ax for ax in AXES if ax not in (na, nb))
    w0, w1 = perp.w_range
    clip = box(-1e9, w0, 1e9, w1)
    ra = perp.region_a.intersection(clip)
    rb = perp.region_b.intersection(clip)
    if ra.is_empty or rb.is_empty:
        return None
    return {w: w1 - w0, nb: ra.bounds[2] - ra.bounds[0], na: rb.bounds[2] - rb.bounds[0]}


def touching(a: Prism, b: Prism, grow: float = CONTACT_GROW_MM) -> bool:
    """True when the two pieces, each grown by ``grow``, share volume. See the module limitations."""
    if _aabb_disjoint(a.grown(grow), b.grown(grow)):
        return False
    return shared_volume(a.grown(grow), b.grown(grow)) > _TOUCH_VOLUME_MM3


@dataclass(frozen=True)
class Collision:
    a: str
    b: str
    volume_mm3: float
    box_mm: Dict[str, float]


@dataclass
class ContactGraph:
    collisions: List[Collision]
    touching_pairs: List[Tuple[str, str]]
    groups: List[List[str]]            # connected groups, largest first


def contact_graph(prisms: Sequence[Prism], collision_volume: float = COLLISION_VOLUME_MM3,
                  grow: float = CONTACT_GROW_MM) -> ContactGraph:
    """Collisions, touching pairs and connected groups for a whole assembly."""
    collisions: List[Collision] = []
    pairs: List[Tuple[str, str]] = []
    for i in range(len(prisms)):
        for j in range(i + 1, len(prisms)):
            a, b = prisms[i], prisms[j]
            v = shared_volume(a, b)
            if v > collision_volume:
                collisions.append(Collision(a.iid, b.iid, v, overlap_box(a, b) or {}))
                pairs.append((a.iid, b.iid))
            elif touching(a, b, grow):
                pairs.append((a.iid, b.iid))
    parent = {p.iid: p.iid for p in prisms}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in pairs:
        parent[find(a)] = find(b)
    groups: Dict[str, List[str]] = {}
    for p in prisms:
        groups.setdefault(find(p.iid), []).append(p.iid)
    return ContactGraph(collisions, pairs, sorted(groups.values(), key=len, reverse=True))
