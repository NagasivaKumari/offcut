"""
The 1 mm³ collision threshold on both sides of the boundary, and the 0.3 to 0.424 mm touching band.
The rules and their rationale are in the docstring of ``offcut.assembly``; these tests pin each statement there.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest
from shapely.geometry import Polygon

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "backend"), str(Path(__file__).resolve().parents[2] / "fabrication")]

from offcut.assembly import COLLISION_VOLUME_MM3, CONTACT_GROW_MM, Prism, contact_graph, shared_volume, touching  # noqa: E402


def rect(w, h):
    return Polygon([(0, 0), (w, 0), (w, h), (0, h)])


def plate(iid, w, h, n_off, t=4.0, u_off=0.0, v_off=0.0, axes=("x", "y", "z")):
    return Prism(iid, rect(w, h), axes[0], axes[1], axes[2], u_off, v_off, n_off, t)


def collides(a, b):
    return bool(contact_graph([a, b]).collisions)


# --- collision threshold: exactly 1 mm³, both sides -------------------------------------------------

@pytest.mark.parametrize("volume, expected", [
    (0.5, False), (0.999, False), (1.0, False), (1.001, True), (1.5, True), (100.0, True),
])
def test_same_orientation_plates_on_both_sides_of_one_cubic_millimetre(volume, expected):
    """Two 10 x 10 mm plates in the same plane whose thicknesses overlap by volume / 100 mm."""
    depth = volume / 100.0
    a = plate("A", 10, 10, 0.0)
    b = plate("B", 10, 10, 4.0 - depth)
    assert shared_volume(a, b) == pytest.approx(volume, abs=1e-9)
    assert collides(a, b) is expected
    assert COLLISION_VOLUME_MM3 == 1.0


@pytest.mark.parametrize("overlap_mm, expected", [(0.0624, False), (0.0625, False), (0.0626, True)])
def test_perpendicular_pieces_on_both_sides_of_one_cubic_millimetre(overlap_mm, expected):
    """A 4 mm plate in x-y and a 4 mm plate in z-y that overlap by overlap_mm along x over a 4 mm height.

    Shared volume = overlap_mm (x) x 4 (y) x 4 (z): 0.0625 mm gives exactly 1 mm³.
    """
    a = plate("A", 40, 4, 0.0)                                       # x 0..40, y 0..4, z 0..4
    b = plate("B", 4, 4, 40.0 - overlap_mm, axes=("z", "y", "x"))     # x 40-d..44-d, y 0..4, z 0..4
    assert shared_volume(a, b) == pytest.approx(overlap_mm * 16, abs=1e-9)
    assert collides(a, b) is expected


def test_a_compact_interference_under_one_cubic_millimetre_is_not_reported():
    """The documented limitation: a 1 x 1 x 0.99 mm corner overlap (0.99 mm³) passes the collision check."""
    a = plate("A", 10, 10, 0.0)
    b = plate("B", 10, 10, 3.01, u_off=9.0, v_off=9.0)               # corner overlap 1 x 1 in the plane, 0.99 through
    assert shared_volume(a, b) == pytest.approx(0.99, abs=1e-9)
    assert not collides(a, b)


def test_a_thin_overlap_over_a_large_area_is_reported():
    a = plate("A", 100, 100, 0.0)
    b = plate("B", 100, 100, 3.99)                                   # 0.01 mm deep over 100 x 100 mm
    assert shared_volume(a, b) == pytest.approx(100.0, abs=1e-6)
    assert collides(a, b)


def test_floating_point_noise_is_far_below_the_threshold():
    """Faces that meet exactly, at awkward coordinates, in both orientations: the volume is numerical dust."""
    worst = 0.0
    for n_off in (0.0, 0.1, 1.0 / 3.0, 12.345678, 1234.5678):
        a = plate("A", 100, 40, n_off)
        b = plate("B", 100, 40, n_off + 4.0)
        c = plate("C", 4, 40, 100.0, axes=("z", "y", "x"), u_off=n_off)       # perpendicular, meeting A's end face
        worst = max(worst, shared_volume(a, b), shared_volume(a, c))
        assert not collides(a, b) and not collides(a, c)
    assert worst < 1e-6 * COLLISION_VOLUME_MM3


# --- touching: the 0.3 to 0.424 mm band ------------------------------------------------------------

LIMIT = 2 * CONTACT_GROW_MM                      # 0.3
DIAGONAL = LIMIT * math.sqrt(2)                  # 0.424


def test_the_band_constants():
    assert LIMIT == pytest.approx(0.3) and DIAGONAL == pytest.approx(0.42426, abs=1e-5)


@pytest.mark.parametrize("side, through, expected", [
    (0.29, 0.29, True),        # 0.410 mm apart, diagonally: touches although above 0.3
    (0.29, 0.31, False),       # 0.420 mm apart: one axis is over 0.3, so it does not
    (0.299, 0.299, True),      # 0.4229 mm apart: the widest touching gap, just under 0.424
    (0.30, 0.0, False),        # 0.300 mm along one axis: exactly at the limit, not touching
    (0.2999, 0.0, True),
])
def test_same_orientation_diagonal_gaps(side, through, expected):
    """Sideways gap in the plane and a gap through the thickness at the same time."""
    a = plate("A", 20, 20, 0.0)
    b = plate("B", 20, 20, 4.0 + through, u_off=20.0 + side)
    distance = math.hypot(side, through)
    assert touching(a, b) is expected, distance
    if expected:
        assert distance < DIAGONAL
    if distance < LIMIT:
        assert expected


@pytest.mark.parametrize("gx, gz, expected", [(0.29, 0.29, True), (0.29, 0.31, False), (0.31, 0.29, False), (0.299, 0.299, True)])
def test_perpendicular_diagonal_gaps(gx, gz, expected):
    """A in x-y (z 0..4); B in z-y beyond A's end in x by gx and above A's top face in z by gz."""
    a = plate("A", 40, 20, 0.0)                                          # x 0..40, z 0..4
    b = plate("B", 10, 20, 40.0 + gx, u_off=4.0 + gz, axes=("z", "y", "x"))  # x 40+gx.., z 4+gz..
    assert touching(a, b) is expected, math.hypot(gx, gz)


def test_three_axis_corner_gap_stays_within_the_bound():
    """Gaps along all three axes: touching only while the total distance stays under 0.424 mm."""
    a = plate("A", 20, 20, 0.0)
    for g in (0.15, 0.2, 0.21, 0.22, 0.25):
        b = plate("B", 20, 20, 4.0 + g, u_off=20.0 + g, v_off=20.0 + g)
        d = math.sqrt(3) * g
        t = touching(a, b)
        assert (not t) or d < DIAGONAL + 1e-9, (g, d)
        if d < LIMIT:
            assert t, (g, d)
