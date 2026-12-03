"""
OFFCUT — fabrication / checker integration tests
=================================================
Run from the fabrication/ directory:
    python -m pytest test_integration.py -v

These tests use the actual fabrication polygons from parts.py for all
assembly checks. The original check_geometry.py is imported unmodified.
"""

import sys, os, math
import pytest

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT_DIR  = os.path.dirname(_THIS_DIR)
sys.path.insert(0, _THIS_DIR)
sys.path.insert(0, os.path.join(_ROOT_DIR, "geometry_check"))

from shapely.geometry import Polygon as ShapelyPolygon

from validate_integration import (
    FAB_SIDE_PANEL_SOLID, FAB_CONNECTOR_SOLID,
    FAB_PANEL_VERTICES, FAB_CONNECTOR_VERTICES,
    fab_b1_xy_cross_section, fab_k1_xy_cross_section,
    compare_panel_vertices, compare_slot_coords,
    compare_connector_cross_sections,
    fab_check_assembled_intersections,
    fab_check_b1_from_above, fab_check_b1_from_below,
    fab_check_k1_from_rear,
    check_svg_exports,
    S1_Z, S2_Z, B1_X, K1_Y,
)
from check_geometry import (
    t, sw, sd, H_r, W_r, W_i, x_B, y_K,
    B1_x_lo, B1_x_hi,
    PANEL_VERTICES as CHECKER_PANEL_VERTICES,
    check_assembled_intersections,
    check_b1_insertion_from_above,
    check_b1_insertion_from_below,
    check_k1_insertion,
)
from parts import (
    SIDE_PANEL_PERIMETER, CONNECTOR_PERIMETER,
    SIDE_PANEL_BSLOT, SIDE_PANEL_KSLOT,
)

TOL_VERTEX  = 0.001   # mm — threshold for "fabrication agrees with checker"
TOL_EXACT   = 1e-9    # mm — threshold for exact slot match
TOL_AREA    = 1e-9    # mm² — positive-area collision threshold
TOL_SYM     = 1e-6    # mm² — symmetric-difference threshold for cross-section agreement


# ── 1. Vertex comparison ─────────────────────────────────────────────────────

class TestVertexComparison:

    def test_all_vertices_within_tolerance(self):
        """
        V0, V1, V2, V5 agree exactly. V3 and V4 differ because checker
        derives them from tan(25°); fabrication uses fixed literals.
        V3 dist ≈ 0.003 mm, V4 dist ≈ 0.031 mm.
        These are documented differences, not bugs.
        Tolerance here is 0.05 mm; the exact amounts are tested separately.
        """
        ok, diffs = compare_panel_vertices(tol=0.05)
        assert ok, (
            f"Vertex differences exceed 0.05 mm: "
            + "; ".join(
                f"V{d.index} dist={d.dist:.6f}" for d in diffs
            )
        )

    def test_v3_known_difference(self):
        """
        INDEPENDENT EXPECTED VALUE:
        Checker V3.x = D - A_L = 80 - H*tan(25°)*L/H = 80 - tan(25°)*10
                      = 80 - 4.6631... = 75.3369...
        Fabrication V3.x = 75.34 (fixed literal)
        Difference = 75.34 - 75.337 = +0.003 mm (fabrication is 0.003 mm larger)
        """
        chk_v3  = CHECKER_PANEL_VERTICES[3]   # (D-A_L, L)
        fab_v3  = FAB_PANEL_VERTICES[3]        # (75.34, 10.0)
        dx = fab_v3[0] - chk_v3[0]
        assert abs(dx - 0.003) < 0.001, (
            f"V3 x-difference = {dx:.6f}, expected ≈ +0.003 mm")
        assert abs(fab_v3[1] - chk_v3[1]) < TOL_EXACT  # y unchanged

    def test_v4_known_difference(self):
        """
        INDEPENDENT EXPECTED VALUE:
        Checker V4.x = D - A = 80 - H*tan(25°) = 80 - 46.6308... = 33.3692...
        Fabrication V4.x = 33.4 (fixed literal)
        Difference = 33.4 - 33.369 = +0.031 mm
        """
        chk_v4  = CHECKER_PANEL_VERTICES[4]
        fab_v4  = FAB_PANEL_VERTICES[4]
        dx = fab_v4[0] - chk_v4[0]
        assert abs(dx - 0.031) < 0.001, (
            f"V4 x-difference = {dx:.6f}, expected ≈ +0.031 mm")
        assert abs(fab_v4[1] - chk_v4[1]) < TOL_EXACT

    def test_vertices_v0_v1_v2_v5_exact(self):
        """V0, V1, V2, V5 are integer or one-decimal coordinates; both sources agree exactly."""
        for i in (0, 1, 2, 5):
            cv = CHECKER_PANEL_VERTICES[i]
            fv = FAB_PANEL_VERTICES[i]
            assert abs(fv[0] - cv[0]) < TOL_EXACT, f"V{i} x mismatch: {cv} vs {fv}"
            assert abs(fv[1] - cv[1]) < TOL_EXACT, f"V{i} y mismatch: {cv} vs {fv}"

    def test_slot_coords_exact_match(self):
        """B-slot and K-slot coordinates are identical in both sources."""
        ok, mismatches = compare_slot_coords(tol=TOL_EXACT)
        assert ok, "Slot coordinate mismatch:\n" + "\n".join(mismatches)


# ── 2. Fabrication polygon properties ────────────────────────────────────────

class TestFabricationPolygons:

    def test_side_panel_solid_valid(self):
        assert FAB_SIDE_PANEL_SOLID.is_valid
        assert not FAB_SIDE_PANEL_SOLID.is_empty

    def test_connector_solid_valid(self):
        assert FAB_CONNECTOR_SOLID.is_valid
        assert not FAB_CONNECTOR_SOLID.is_empty

    def test_connector_description_rectangle_with_corner_cutouts(self):
        """
        CORRECTED DESCRIPTION:
        The connector is a 71×24 rectangle with two upper-corner cutouts,
        not an H-profile.
        Left cutout:  u=[0,4.2],   v=[12,24]
        Right cutout: u=[66.8,71], v=[12,24]
        Solid = bottom bar (71×12) + central bridge (62.6×12) = 1603.2 mm²
        """
        # Verify by checking bounding box and area
        b = FAB_CONNECTOR_SOLID.bounds  # (minx, miny, maxx, maxy)
        assert abs(b[0] - 0.0)  < 1e-9, "connector min-u"
        assert abs(b[2] - 71.0) < 1e-9, "connector max-u"
        assert abs(b[1] - 0.0)  < 1e-9, "connector min-v"
        assert abs(b[3] - 24.0) < 1e-9, "connector max-v"

        expected_area = 71.0 * 12.0 + (66.8 - 4.2) * 12.0  # 1603.2
        assert abs(FAB_CONNECTOR_SOLID.area - expected_area) < 0.01

    def test_connector_corner_cutouts_absent(self):
        """
        The two upper corner regions must NOT be part of the solid.
        Test by checking the solid does not contain points inside the cutout zones.
        """
        from shapely.geometry import Point
        # Left cutout interior point
        left_pt = Point(2.0, 18.0)   # u=2, v=18 — inside left corner cutout
        assert not FAB_CONNECTOR_SOLID.contains(left_pt), \
            "Left corner cutout region is incorrectly solid"
        # Right cutout interior point
        right_pt = Point(69.0, 18.0)  # u=69, v=18 — inside right corner cutout
        assert not FAB_CONNECTOR_SOLID.contains(right_pt), \
            "Right corner cutout region is incorrectly solid"
        # Central bridge interior point — should be solid
        centre_pt = Point(35.0, 18.0)
        assert FAB_CONNECTOR_SOLID.contains(centre_pt), \
            "Central bridge region is incorrectly not solid"


# ── 3. Cross-section derivation ───────────────────────────────────────────────

class TestCrossSectionDerivation:

    def test_b1_cross_section_at_left_end_slot_zone(self):
        """
        At z=2.0 (inside left corner cutout, u=[0,4.2]):
        Fabrication connector spans v=[0,12] only.
        B1 x-y cross-section = x∈[38,42] × y∈[0,12].
        INDEPENDENT EXPECTED VALUE: area = t × sd = 4 × 12 = 48 mm²
        """
        cs = fab_b1_xy_cross_section(2.0)
        assert cs is not None
        assert abs(cs.area - 4.0 * 12.0) < 1e-9

    def test_b1_cross_section_at_mid_span(self):
        """
        At z=35.0 (central bridge, v=[0,24]):
        B1 x-y cross-section = x∈[38,42] × y∈[0,24].
        INDEPENDENT EXPECTED VALUE: area = t × H_r = 4 × 24 = 96 mm²
        """
        cs = fab_b1_xy_cross_section(35.0)
        assert cs is not None
        assert abs(cs.area - 4.0 * 24.0) < 1e-9

    def test_b1_cross_section_at_right_end_slot_zone(self):
        """
        At z=69.0 (right corner cutout, u=[66.8,71]):
        Fabrication connector spans v=[0,12] only.
        Area = 4 × 12 = 48 mm²
        """
        cs = fab_b1_xy_cross_section(69.0)
        assert cs is not None
        assert abs(cs.area - 4.0 * 12.0) < 1e-9

    def test_k1_cross_section_at_left_end_slot_zone(self):
        """
        At z=2.0: K1 mapping z=u, x=v → x∈[0,12] (bottom bar only).
        K1 x-y cross-section = x∈[0,12] × y∈K1_Y=[48,52].
        INDEPENDENT EXPECTED VALUE: area = sd × t = 12 × 4 = 48 mm²
        """
        cs = fab_k1_xy_cross_section(2.0)
        assert cs is not None
        expected = sd * t  # 12 × 4 = 48
        assert abs(cs.area - expected) < 1e-9

    def test_k1_cross_section_at_mid_span(self):
        """
        At z=35.0: connector spans v=[0,24] → K1 x∈[0,24].
        K1 x-y cross-section = x∈[0,24] × y∈[48,52].
        INDEPENDENT EXPECTED VALUE: area = H_r × t = 24 × 4 = 96 mm²
        """
        cs = fab_k1_xy_cross_section(35.0)
        assert cs is not None
        assert abs(cs.area - H_r * t) < 1e-9

    def test_b1_cross_sections_agree_with_checker(self):
        """
        Fabrication and checker B1 x-y cross-sections must agree
        (symmetric_difference < TOL_SYM) at key z-slices.
        """
        ok, mismatches = compare_connector_cross_sections(tol=TOL_SYM)
        assert ok, "Connector cross-sections differ:\n" + "\n".join(mismatches)

    def test_b1_cross_section_no_material_outside_z_range(self):
        """No B1 material at z=-1 (outside connector z-range [0,71])."""
        cs = fab_b1_xy_cross_section(-1.0)
        assert cs is None

    def test_b1_cross_section_no_material_at_z_beyond_range(self):
        """No B1 material at z=72."""
        cs = fab_b1_xy_cross_section(72.0)
        assert cs is None


# ── 4. Final-assembly intersection checks ─────────────────────────────────────

class TestFabAssembledIntersections:

    def setup_method(self):
        self.results, self.err = fab_check_assembled_intersections()

    def test_no_error(self):
        assert self.err is None

    def test_b1_s1_no_collision(self):
        b1_s1 = [r for r in self.results if r.pair == "B1 ∩ S1"]
        assert b1_s1, "No B1∩S1 results produced"
        for r in b1_s1:
            assert not r.positive_area, (
                f"B1∩S1 COLLISION (fab) z={r.z_sample} area={r.area}")

    def test_b1_s2_no_collision(self):
        b1_s2 = [r for r in self.results if r.pair == "B1 ∩ S2"]
        assert b1_s2
        for r in b1_s2:
            assert not r.positive_area, (
                f"B1∩S2 COLLISION (fab) z={r.z_sample} area={r.area}")

    def test_k1_s1_no_collision(self):
        k1_s1 = [r for r in self.results if r.pair == "K1 ∩ S1"]
        assert k1_s1
        for r in k1_s1:
            assert not r.positive_area, (
                f"K1∩S1 COLLISION (fab) z={r.z_sample} area={r.area}")

    def test_k1_s2_no_collision(self):
        k1_s2 = [r for r in self.results if r.pair == "K1 ∩ S2"]
        assert k1_s2
        for r in k1_s2:
            assert not r.positive_area, (
                f"K1∩S2 COLLISION (fab) z={r.z_sample} area={r.area}")

    def test_b1_k1_no_collision(self):
        b1_k1 = [r for r in self.results if r.pair == "B1 ∩ K1"]
        assert b1_k1
        for r in b1_k1:
            assert not r.positive_area, (
                f"B1∩K1 COLLISION (fab) z={r.z_sample} area={r.area}")

    def test_fabrication_matches_original_checker(self):
        """Fabrication and checker assembled results must agree on collision/clear."""
        chk_results, _ = check_assembled_intersections()
        chk_by_pair = {}
        for r in chk_results:
            chk_by_pair.setdefault(r.pair, []).append(r)
        for r in self.results:
            matches = chk_by_pair.get(r.pair, [])
            same_z  = [c for c in matches if abs(c.z_sample - r.z_sample) < 1e-6]
            if same_z:
                for c in same_z:
                    assert r.positive_area == c.positive_area, (
                        f"Disagreement at {r.pair} z={r.z_sample}: "
                        f"fab={r.positive_area} checker={c.positive_area}")


# ── 5. Insertion path checks ──────────────────────────────────────────────────

class TestFabInsertionPaths:

    def test_b1_from_above_has_collisions(self):
        """B1 descending from above collides with panel material."""
        results = fab_check_b1_from_above(n_steps=12)
        collisions = [r for r in results if r.collision]
        assert len(collisions) >= 4, (
            f"Expected several approach collisions, found {len(collisions)}")

    def test_b1_from_above_collision_at_step0(self):
        results = fab_check_b1_from_above(n_steps=4)
        step0 = [r for r in results if r.step == 0]
        assert any(r.collision for r in step0), \
            "No collision at step 0 (B1 at top of travel)"

    def test_b1_from_below_no_collisions(self):
        """B1 rising from below: no collision at sampled positions."""
        results = fab_check_b1_from_below(n_steps=12)
        collisions = [r for r in results if r.collision]
        assert collisions == [], (
            "Unexpected collision(s) in B1 from-below path:\n"
            + "\n".join(r.note for r in collisions))

    def test_k1_from_rear_no_collisions(self):
        """K1 sliding from rear: no collision at sampled positions."""
        results = fab_check_k1_from_rear(n_steps=12)
        collisions = [r for r in results if r.collision]
        assert collisions == [], (
            "Unexpected collision(s) in K1 from-rear path:\n"
            + "\n".join(r.note for r in collisions))

    def test_fab_insertion_matches_original_checker_b1_above(self):
        """Fabrication and checker agree on collision/clear for B1 from above."""
        fab_r  = fab_check_b1_from_above(n_steps=12)
        chk_r  = check_b1_insertion_from_above(n_steps=12)
        # Match by (step, z_sample)
        chk_map = {(r.step, round(r.z_sample, 3)): r.collision for r in chk_r}
        for r in fab_r:
            key = (r.step, round(r.z_sample, 3))
            if key in chk_map:
                assert r.collision == chk_map[key], (
                    f"B1-above step={r.step} z={r.z_sample}: "
                    f"fab={r.collision} checker={chk_map[key]}")

    def test_fab_insertion_matches_original_checker_b1_below(self):
        fab_r = fab_check_b1_from_below(n_steps=12)
        chk_r = check_b1_insertion_from_below(n_steps=12)
        chk_map = {(r.step, round(r.z_sample, 3)): r.collision for r in chk_r}
        for r in fab_r:
            key = (r.step, round(r.z_sample, 3))
            if key in chk_map:
                assert r.collision == chk_map[key], (
                    f"B1-below step={r.step} z={r.z_sample}: "
                    f"fab={r.collision} checker={chk_map[key]}")

    def test_fab_insertion_matches_original_checker_k1(self):
        fab_r = fab_check_k1_from_rear(n_steps=12)
        chk_r = check_k1_insertion(n_steps=12)
        chk_map = {(r.step, round(r.z_sample, 3)): r.collision for r in chk_r}
        for r in fab_r:
            key = (r.step, round(r.z_sample, 3))
            if key in chk_map:
                assert r.collision == chk_map[key], (
                    f"K1 step={r.step} z={r.z_sample}: "
                    f"fab={r.collision} checker={chk_map[key]}")


# ── 6. SVG export checks ──────────────────────────────────────────────────────

class TestSVGExports:

    def test_svg_exports_pass_all_checks(self):
        failures = check_svg_exports(_THIS_DIR)
        assert failures == [], "SVG export failures:\n" + "\n".join(failures)
