"""
Is the exact assembly geometry right? Checked against things that do not share its method.

  analytic         closed-form volumes worked out by hand (boards, a trapezoid, concave L shapes, a hole)
  contact          faces, edges and corners that touch: zero volume, never a collision
  clearance        the touching proxy against exact Euclidean distances between boxes
  differential     random concave polygons against a point-counting oracle, and collision decisions against
                   the clipping method v1 used
  invalid          input that must be refused before it reaches the maths

Only after these pass does the compiler rely on ``offcut.assembly``.
"""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path
from typing import List, Tuple

import pytest
from shapely.geometry import Polygon

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "backend"), str(Path(__file__).resolve().parents[2] / "fabrication")]

from offcut.assembly import (  # noqa: E402
    AXES, COLLISION_VOLUME_MM3, CONTACT_GROW_MM, Prism, contact_graph, overlap_box, shared_volume, touching,
)

from .geometry_oracles import box_distance, box_of, distance_to_union, grid_volume, legacy_collides  # noqa: E402

Pts = List[Tuple[float, float]]


def rect(w: float, h: float) -> Pts:
    return [(0, 0), (w, 0), (w, h), (0, h)]


def prism(iid: str, pts: Pts, u: str, v: str, n: str, n_off: float, t: float, u_off: float = 0.0, v_off: float = 0.0) -> Prism:
    return Prism(iid, Polygon(pts), u, v, n, u_off, v_off, n_off, t)


# L shape: a 40 x 10 leg along the bottom and a 10 x 40 leg up the left side. Concave at (10, 10).
L_SHAPE: Pts = [(0, 0), (40, 0), (40, 10), (10, 10), (10, 40), (0, 40)]
L_AREA = 40 * 10 + 10 * 30


# --- analytic ---------------------------------------------------------------------------------------

def test_crossing_boards_share_thickness_squared_times_height():
    """Two 100 x 40 boards, 4 mm thick, crossing at right angles: the shared volume is 4 x 4 x 40."""
    a = prism("A", rect(100, 40), "x", "y", "z", 48, 4)
    b = prism("B", rect(100, 40), "z", "y", "x", 48, 4)
    assert shared_volume(a, b) == pytest.approx(4 * 4 * 40, abs=1e-9)
    assert shared_volume(b, a) == pytest.approx(640, abs=1e-9)
    assert overlap_box(a, b) == pytest.approx({"x": 4.0, "y": 40.0, "z": 4.0}, abs=1e-9)


def test_same_normal_plates_overlap_by_thickness_times_area():
    a = prism("A", rect(60, 60), "x", "y", "z", 0, 4)
    b = prism("B", rect(60, 60), "x", "y", "z", 2, 4)                         # slabs share 2 mm
    assert shared_volume(a, b) == pytest.approx(2 * 60 * 60, abs=1e-9)
    c = prism("C", rect(60, 60), "x", "y", "z", 2, 4, u_off=30)               # also slid 30 mm sideways
    assert shared_volume(a, c) == pytest.approx(2 * 30 * 60, abs=1e-9)
    assert overlap_box(a, c) == pytest.approx({"x": 30.0, "y": 60.0, "z": 2.0}, abs=1e-9)


def test_trapezoid_crossed_by_a_slab_integrates_a_changing_width():
    """Trapezoid (0,0) (40,0) (30,20) (10,20) in x-y, 3 mm thick in z; a board occupying x in [25, 35].

    Slice length at height y: 10 for y <= 10, then 15 - y/2. Integral = 100 + 75 = 175, times 3 mm = 525.
    """
    trap = prism("T", [(0, 0), (40, 0), (30, 20), (10, 20)], "x", "y", "z", 0, 3)
    board = prism("B", rect(3, 20), "z", "y", "x", 25, 10)
    assert shared_volume(trap, board) == pytest.approx(525.0, abs=1e-9)
    # the same board at x in [10, 20] sees a constant 10 mm slice
    board2 = prism("B2", rect(3, 20), "z", "y", "x", 10, 10)
    assert shared_volume(trap, board2) == pytest.approx(3 * 10 * 20, abs=1e-9)


@pytest.mark.parametrize("x0, x1, expected_per_mm_z", [
    (20, 24, 4 * 10),       # beyond the vertical leg: only the bottom leg (y 0..10) is material
    (5, 9, 4 * 40),         # inside the vertical leg: material over the full 40 mm
    (8, 12, 2 * 40 + 2 * 10),   # straddles the corner: 2 mm of full height, 2 mm of the bottom leg
    (12, 16, 4 * 10),
    (40, 44, 0),            # beyond the L entirely (touching its end face)
])
def test_concave_l_shape_notch(x0, x1, expected_per_mm_z):
    l_plate = prism("L", L_SHAPE, "x", "y", "z", 0, 3)
    board = prism("B", rect(3, 40), "z", "y", "x", x0, x1 - x0)
    assert shared_volume(l_plate, board) == pytest.approx(3 * expected_per_mm_z, abs=1e-9)


def test_a_slab_through_the_notch_shares_nothing():
    """The notch of the L is empty space: a board that sits only in it does not touch the plate."""
    l_plate = prism("L", L_SHAPE, "x", "y", "z", 0, 3)
    inside_notch = prism("N", rect(3, 10), "z", "y", "x", 20, 10, v_off=15)    # x 20..30, y 15..25: all in the notch
    assert shared_volume(l_plate, inside_notch) == 0.0
    assert not contact_graph([l_plate, inside_notch]).collisions


def test_concave_polygons_overlapping_in_the_same_plane():
    """An L plate and a square plate in the same plane: overlap area computed by hand."""
    l_plate = prism("L", L_SHAPE, "x", "y", "z", 0, 4)
    square = prism("S", rect(25, 25), "x", "y", "z", 1, 4, u_off=5, v_off=5)   # x 5..30, y 5..30; slabs share 3 mm
    # material inside the square: bottom leg x 5..30, y 5..10 (25 x 5) plus left leg x 5..10, y 10..30 (5 x 20)
    assert shared_volume(l_plate, square) == pytest.approx(3 * (25 * 5 + 5 * 20), abs=1e-9)


def test_a_hole_is_respected():
    ring = Polygon([(0, 0), (40, 0), (40, 40), (0, 40)], [[(15, 15), (25, 15), (25, 25), (15, 25)]])
    plate = Prism("P", ring, "x", "y", "z", 0, 0, 0, 4)
    plug = prism("G", rect(10, 10), "x", "y", "z", 0, 4, u_off=15, v_off=15)   # exactly fills the hole
    assert shared_volume(plate, plug) == pytest.approx(0.0, abs=1e-9)
    bigger = prism("H", rect(14, 14), "x", "y", "z", 0, 4, u_off=13, v_off=13)  # overlaps the rim by 2 mm all round
    assert shared_volume(plate, bigger) == pytest.approx(4 * (14 * 14 - 10 * 10), abs=1e-9)


def test_swapping_the_plane_axes_changes_nothing():
    """A piece described with (u, v) swapped, and its polygon mirrored to match, is the same piece."""
    rng = random.Random(1)
    for _ in range(20):
        pts = star(rng, 8, 8, 20)
        a = prism("A", pts, "x", "y", "z", 0, 4, u_off=rng.uniform(-3, 3), v_off=rng.uniform(-3, 3))
        swapped = Prism("A", Polygon([(y, x) for x, y in pts]), "y", "x", "z", a.v_offset, a.u_offset, a.n_offset, a.thickness)
        b = prism("B", star(rng, 7, 8, 20), "z", "y", "x", rng.uniform(-6, 6), 5, u_off=rng.uniform(-5, 5))
        assert shared_volume(a, b) == pytest.approx(shared_volume(swapped, b), abs=1e-7)
        assert shared_volume(b, a) == pytest.approx(shared_volume(a, b), abs=1e-7)


# --- boundary contact -----------------------------------------------------------------------------

def test_face_to_face_contact_is_not_a_collision_but_is_touching():
    a = prism("A", rect(60, 60), "x", "y", "z", 0, 4)
    b = prism("B", rect(60, 60), "x", "y", "z", 4, 4)                          # slabs meet exactly
    assert shared_volume(a, b) == 0.0 and touching(a, b)
    g = contact_graph([a, b])
    assert not g.collisions and g.touching_pairs == [("A", "B")] and g.groups == [["A", "B"]]


def test_perpendicular_face_contact():
    a = prism("A", rect(40, 40), "x", "y", "z", 0, 4)                           # x 0..40
    b = prism("B", rect(4, 40), "z", "y", "x", 40, 4)                           # x 40..44: starts where A ends
    assert shared_volume(a, b) == 0.0 and touching(a, b)


def test_edge_and_corner_contact():
    a = prism("A", rect(10, 10), "x", "y", "z", 0, 4)
    edge = prism("E", rect(10, 10), "x", "y", "z", 4, 4, u_off=10)             # shares an edge only (x = 10, z = 4)
    corner = prism("C", rect(10, 10), "x", "y", "z", 4, 4, u_off=10, v_off=10)  # shares one corner point
    for other in (edge, corner):
        assert shared_volume(a, other) == 0.0
        assert not contact_graph([a, other]).collisions
        assert touching(a, other)


def test_floating_point_noise_at_a_boundary_is_not_a_collision():
    a = prism("A", rect(100, 40), "x", "y", "z", 0, 4)
    for noise in (1e-12, 1e-9, 1e-7):
        b = prism("B", rect(100, 40), "x", "y", "z", 4 - noise, 4)
        assert shared_volume(a, b) < 1e-3
        assert not contact_graph([a, b]).collisions


def test_the_collision_threshold_is_a_volume():
    a = prism("A", rect(100, 40), "x", "y", "z", 0, 4)
    deep = prism("B", rect(100, 40), "x", "y", "z", 3.5, 4)                     # 0.5 mm deep: 2000 mm3
    sliver = prism("S", rect(100, 40), "x", "y", "z", 3.9999, 4)                # 0.0001 mm deep: 0.4 mm3
    assert shared_volume(a, deep) == pytest.approx(0.5 * 4000)
    assert contact_graph([a, deep]).collisions
    assert shared_volume(a, sliver) == pytest.approx(0.0001 * 4000)
    assert shared_volume(a, sliver) < COLLISION_VOLUME_MM3
    assert not contact_graph([a, sliver]).collisions


# --- clearance -------------------------------------------------------------------------------------

GAPS = [0.0, 0.1, 0.29, 0.2999, 0.3001, 0.31, 1.0, 3.0]


@pytest.mark.parametrize("gap", GAPS)
def test_touching_depends_on_the_gap_along_thickness(gap):
    a = prism("A", rect(50, 50), "x", "y", "z", 0, 4)
    b = prism("B", rect(50, 50), "x", "y", "z", 4 + gap, 4)
    assert touching(a, b) is (gap < 2 * CONTACT_GROW_MM)


@pytest.mark.parametrize("gap", GAPS)
def test_touching_depends_on_the_gap_within_the_plane(gap):
    a = prism("A", rect(50, 50), "x", "y", "z", 0, 4)
    b = prism("B", rect(50, 50), "x", "y", "z", 0, 4, u_off=50 + gap)
    assert touching(a, b) is (gap < 2 * CONTACT_GROW_MM)


@pytest.mark.parametrize("gap", GAPS)
def test_touching_depends_on_the_gap_between_perpendicular_pieces(gap):
    a = prism("A", rect(40, 40), "x", "y", "z", 0, 4)
    b = prism("B", rect(4, 40), "z", "y", "x", 40 + gap, 4)
    assert touching(a, b) is (gap < 2 * CONTACT_GROW_MM)


def _random_box_prism(rng: random.Random, iid: str, centre_spread: float) -> Prism:
    perm = rng.sample(AXES, 3)
    w, h, t = rng.uniform(5, 20), rng.uniform(5, 20), rng.uniform(2, 6)
    return prism(iid, rect(w, h), perm[0], perm[1], perm[2], rng.uniform(-centre_spread, centre_spread), t,
                 u_off=rng.uniform(-centre_spread, centre_spread), v_off=rng.uniform(-centre_spread, centre_spread))


def test_touching_never_misses_a_close_pair_and_never_reaches_far():
    """Against exact Euclidean distances between boxes: pieces within 0.3 mm always touch; pieces that touch are within 0.3 x sqrt(2) x ... 0.424 mm."""
    rng = random.Random(7)
    near, far_ok = 0, 0
    limit = 2 * CONTACT_GROW_MM * math.sqrt(2)
    for _ in range(3000):
        a = _random_box_prism(rng, "A", 12)
        b = _random_box_prism(rng, "B", 12)
        # move b so the closest gap is small, to get many informative pairs
        ba, bb = box_of(a), box_of(b)
        shift = {ax: rng.uniform(-0.5, 0.5) - (bb[ax][0] - ba[ax][1] if bb[ax][0] >= ba[ax][1] else 0) for ax in AXES}
        d = box_distance(ba, bb)
        if d > 2.0:
            continue
        t = touching(a, b)
        if d <= 2 * CONTACT_GROW_MM - 1e-9:
            assert t, f"missed a pair {d:.4f} mm apart"
            near += 1
        if t:
            assert d <= limit + 1e-9, f"touching pair {d:.4f} mm apart"
            far_ok += 1
        if not t:
            assert d > 2 * CONTACT_GROW_MM - 1e-9
    assert near > 20 and far_ok > 20, (near, far_ok)


def test_touching_a_concave_notch_uses_the_real_outline():
    """A block sits in the L's notch with a known gap to the nearest wall. Distance is exact: the L is two boxes."""
    l_plate = prism("L", L_SHAPE, "x", "y", "z", 0, 4)
    l_boxes = [box_of(prism("l1", rect(40, 10), "x", "y", "z", 0, 4)),
               box_of(prism("l2", rect(10, 40), "x", "y", "z", 0, 4))]
    for gap in (0.05, 0.2, 0.29, 0.31, 0.5, 2.0):
        block = prism("K", rect(5, 5), "x", "y", "z", 0, 4, u_off=10 + gap, v_off=10 + gap + 3)   # in the notch, gap from the vertical leg
        d = distance_to_union(box_of(block), l_boxes)
        assert d == pytest.approx(min(gap, gap + 3), abs=1e-9)
        assert touching(l_plate, block) is (d < 2 * CONTACT_GROW_MM)
    # the bounding boxes overlap the whole time, so a bounding-box test could not tell these apart
    assert box_distance(box_of(l_plate), box_of(block)) == 0.0


# --- differential --------------------------------------------------------------------------------

def star(rng: random.Random, n: int, r_min: float, r_max: float) -> Pts:
    """A random simple polygon: n vertices at increasing angles around the origin, random radii (often concave)."""
    def gaps(angles):
        return [b - a for a, b in zip(angles, angles[1:] + [angles[0] + 2 * math.pi])]

    angles = sorted(rng.uniform(0, 2 * math.pi) for _ in range(n))
    # star-shaped about the origin is simple only if the origin is inside: every angular gap under half a turn
    while min(gaps(angles)) < 0.15 or max(gaps(angles)) > 2.8:
        angles = sorted(rng.uniform(0, 2 * math.pi) for _ in range(n))
    radii = [rng.uniform(r_min, r_max) for _ in angles]                       # one radius per vertex: star-shaped, so simple
    pts = [(math.cos(a) * r, math.sin(a) * r) for a, r in zip(angles, radii)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    out = [(x - min(xs), y - min(ys)) for x, y in pts]
    assert Polygon(out).is_valid and Polygon(out).area > 1.0
    return out


def _random_pair(rng: random.Random):
    pa, pb = star(rng, rng.randint(5, 11), 8, 22), star(rng, rng.randint(5, 11), 8, 22)
    perm_a, perm_b = rng.sample(AXES, 3), rng.sample(AXES, 3)
    if rng.random() < 0.35:
        perm_b = perm_a                                                       # force some same-normal pairs
    a = prism("A", pa, perm_a[0], perm_a[1], perm_a[2], rng.uniform(0, 8), rng.uniform(2, 8),
              u_off=rng.uniform(0, 6), v_off=rng.uniform(0, 6))
    b = prism("B", pb, perm_b[0], perm_b[1], perm_b[2], rng.uniform(0, 8), rng.uniform(2, 8),
              u_off=rng.uniform(0, 6), v_off=rng.uniform(0, 6))
    return a, b


def test_random_concave_polygons_agree_with_a_point_counting_oracle():
    rng = random.Random(20261201)
    compared, worst = 0, 0.0
    for _ in range(80):
        a, b = _random_pair(rng)
        exact = shared_volume(a, b)
        grid = grid_volume(a, b, step=0.2)
        err = abs(exact - grid)
        tol = 0.04 * exact + 3.0
        assert err <= tol, f"exact {exact:.3f} vs grid {grid:.3f} (tolerance {tol:.3f})\n{a}\n{b}"
        if exact > 20:
            compared += 1
            worst = max(worst, err / exact)
    assert compared >= 25, f"only {compared} pairs overlapped by more than 20 mm3; the test would be weak"
    assert worst < 0.04, worst


def test_collision_decisions_agree_with_the_clipping_method_v1_used():
    rng = random.Random(99)
    decided = 0
    for _ in range(150):
        a, b = _random_pair(rng)
        v = shared_volume(a, b)
        if v > 2.0:
            assert legacy_collides(a, b), f"exact method found {v:.2f} mm3 but the clipping method saw nothing"
            decided += 1
        elif v < 1e-6:
            assert not legacy_collides(a, b), "clipping method found overlap where the exact volume is zero"
            decided += 1
    assert decided >= 100


# --- invalid geometry -----------------------------------------------------------------------------

def test_invalid_geometry_is_refused_before_any_maths():
    bow_tie = Polygon([(0, 0), (10, 10), (10, 0), (0, 10)])
    assert not bow_tie.is_valid
    with pytest.raises(ValueError, match="valid polygon"):
        Prism("X", bow_tie, "x", "y", "z", 0, 0, 0, 4)
    with pytest.raises(ValueError, match="valid polygon"):
        Prism("X", Polygon(), "x", "y", "z", 0, 0, 0, 4)
    with pytest.raises(ValueError, match="valid polygon"):                      # collinear points: no area
        Prism("X", Polygon([(0, 0), (5, 0), (10, 0)]), "x", "y", "z", 0, 0, 0, 4)
    with pytest.raises(ValueError, match="axes"):
        Prism("X", Polygon(rect(5, 5)), "x", "x", "z", 0, 0, 0, 4)
    with pytest.raises(ValueError, match="finite"):
        Prism("X", Polygon(rect(5, 5)), "x", "y", "z", float("nan"), 0, 0, 4)
    with pytest.raises(ValueError, match="finite"):
        Prism("X", Polygon(rect(5, 5)), "x", "y", "z", 0, 0, float("inf"), 4)
    with pytest.raises(ValueError, match="thickness"):
        Prism("X", Polygon(rect(5, 5)), "x", "y", "z", 0, 0, 0, -1)
    with pytest.raises(ValueError, match="one valid polygon"):
        from shapely.geometry import MultiPolygon
        Prism("X", MultiPolygon([Polygon(rect(5, 5)), Polygon([(10, 0), (15, 0), (15, 5), (10, 5)])]), "x", "y", "z", 0, 0, 0, 4)


def test_a_piece_is_not_described_in_the_wrong_plane():
    p = prism("A", rect(5, 5), "x", "y", "z", 0, 4)
    with pytest.raises(ValueError, match="plane axes"):
        p.polygon_in(("x", "z"))
