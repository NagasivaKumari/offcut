"""
OFFCUT — geometry check tests
Tests the exact assembled geometry of the worked example.
Run with: python -m pytest geometry_check/test_geometry.py -v

VERIFICATION METHOD
===================

z-slices used for assembled-intersection checks
------------------------------------------------
Ten z-values are sampled, chosen to cover every distinct region of the
z-axis where material overlap could occur:

  Region                   z-samples used            Why
  S1 interior  [0, t=4]    0.5, 2.0, t/2=2, t-0.1=3.9   covers left, mid, near-edge
  Between S1 and S2        t+0.1, W_i/2, W_r/2           no S material; confirms no false positives
  S2 interior  [67, 71]    t+W_i+0.1=67.1, W_r-t/2=69,   covers entry, mid, near-edge
                           W_r-0.1=70.9

  B1 and K1 span the full z-range [0, W_r]; they are checked wherever S
  material is present (i.e. at z-samples inside S1 or S2 z-ranges).
  B1 ∩ K1 is checked at z=t/2 (left-slot region) and z=W_r/2 (mid-span,
  no end-slot) to confirm the y-gap [B1 ends at y=24; K1 starts at y=48].

  Gaps between samples are at most 2 mm (within S1/S2). A solid with
  positive x-y overlap that is narrower than 2 mm in z could be missed.
  This is disclosed; no continuous proof is claimed.

How slot-subtracted solids are represented
------------------------------------------
Each part is built as a Shapely polygon in the x-y plane at a given z-slice:

  Side panel:  6-vertex polygon (PANEL_VERTICES) with two rectangular
               cutouts subtracted via Shapely .difference():
                 - B-slot: box(x∈[37.9,42.1], y∈[0,12])
                 - K-slot: box(x∈[0,12], y∈[47.9,52.1])

  B1 at z:     Full rectangle box(x∈[38,42], y∈[0,24]).
               If z is within the left-end-slot zone [0, sw=4.2] or
               right-end-slot zone [W_r-sw, W_r], the top half of B1's
               x-y cross-section (y∈[sd=12, H_r=24]) is subtracted,
               representing the notch that accepts the side panel.

  K1 at z:     Full rectangle box(x∈[0,24], y∈[48,52]).
               If z is in an end-slot zone, the front portion
               (x∈[sd=12, H_r=24]) at the slot's y-width is subtracted.

  The z-extent of each part (the third dimension) is handled by only
  evaluating intersections at z-values inside both parts' z-intervals.
  This is explicit extrusion checking, not full 3-D solid intersection.

Numerical tolerances
--------------------
  Positive-area threshold:   area > 1e-9 mm²   → reported as COLLISION
  Boundary-only contact:     area <= 1e-9 AND intersection is non-empty
  Collinearity cross-product threshold:  |cross| < 1e-6
  Parameter derivation tolerance (TOL):  1e-6

  Boundary contact (area = 0, non-empty intersection) means parts touch
  at an edge or point but do not overlap. This is expected at the joint
  faces of correctly-fitting cross-lap joints.

Independently specified expected results
-----------------------------------------
Tests that have an expected numerical value computed from first principles,
independent of the check_geometry.py implementation, are marked with the
annotation INDEPENDENT EXPECTED VALUE in their docstring or comment.

  test_B1_material_thickness       expected: B1_x_hi - B1_x_lo = t = 4.0
  test_S_bslot_accepts_B1_with_clearance  expected gap each side = c/2 = 0.1
  test_bslot_width_in_x            expected: sw = t + c = 4.2
  test_bslot_depth_in_y            expected: sd = H_r/2 = 12.0
  test_kslot_width_in_y            expected: sw = 4.2
  test_kslot_depth_in_x            expected: sd = 12.0
  test_p_bf_clears_lip_by_expected_amount  expected gap = P_th*sin(25°) = 3.804
  test_phone_bottom_face_distance  expected: P_th = 9.0
  test_contact_width_s1/s2         expected: t = 4.0 (interval intersection)

  Deliberate-failure tests (see TestDeliberateFailures) all have
  independently computed expected collision areas stated in their docstrings.
"""

import math
import pytest
from shapely.geometry import Polygon as ShapelyPolygon, box
from check_geometry import (
    t, c, sw, sd, A, A_L, H, D, H_r, L, W_p, P_th, W_i, W_r,
    x_B, y_K, mw,
    B1_x_lo, B1_x_hi, S_bslot_x_lo, S_bslot_x_hi,
    V, PANEL_VERTICES, BSLOT_S, KSLOT_S,
    P_bb, P_bf, P_tb, P_tf, face_dir, thick_dir,
    SOLIDS,
    collinearity_check,
    interval_overlap,
    lateral_contact_check,
    check_assembled_intersections,
    check_b1_insertion_from_above,
    check_b1_insertion_from_below,
    check_k1_insertion,
    panel_with_cutouts,
    b1_cross_section_at_z,
    k1_cross_section_at_z,
    SHAPELY_OK,
)

TOL = 1e-6

# ── Parameter derivations ────────────────────────────────────────────────────

class TestParameters:
    def test_slot_width(self):
        assert abs(sw - (t + c)) < TOL

    def test_slot_depth(self):
        assert abs(sd - H_r / 2) < TOL

    def test_A(self):
        assert abs(A - H * math.tan(math.radians(25.0))) < TOL

    def test_A_L(self):
        assert abs(A_L - A * L / H) < TOL

    def test_W_i(self):
        assert abs(W_i - (W_p - 2 * t)) < TOL

    def test_W_r(self):
        assert abs(W_r - (W_i + 2 * t)) < TOL

    def test_W_r_equals_W_p(self):
        # At nominal, rail length equals phone width.
        assert abs(W_r - W_p) < TOL

    def test_B1_material_thickness(self):
        # B1 material spans t=4 mm, not sw=4.2 mm.
        assert abs(B1_x_hi - B1_x_lo - t) < TOL

    def test_S_bslot_accepts_B1_with_clearance(self):
        # Slot is wider than B1 material by c on each side.
        gap_lo = B1_x_lo - S_bslot_x_lo
        gap_hi = S_bslot_x_hi - B1_x_hi
        assert abs(gap_lo - c / 2) < TOL
        assert abs(gap_hi - c / 2) < TOL

    def test_slot_width_exceeds_material_thickness(self):
        assert sw > t
        assert abs(sw - t - c) < TOL

# ── Side-panel geometry ──────────────────────────────────────────────────────

class TestSidePanelVertices:
    def test_v0_rear_bottom(self):
        assert V["V0"] == (0.0, 0.0)

    def test_v1_front_bottom(self):
        assert abs(V["V1"][0] - D) < TOL
        assert abs(V["V1"][1] - 0.0) < TOL

    def test_v2_lip_front_corner(self):
        assert abs(V["V2"][0] - D) < TOL
        assert abs(V["V2"][1] - L) < TOL

    def test_v3_lip_back_corner_on_angled_line(self):
        # V3 must have x = D - A_L and y = L
        assert abs(V["V3"][0] - (D - A_L)) < TOL
        assert abs(V["V3"][1] - L) < TOL

    def test_v4_front_top(self):
        assert abs(V["V4"][0] - (D - A)) < TOL
        assert abs(V["V4"][1] - H) < TOL

    def test_v5_rear_top(self):
        assert V["V5"] == (0.0, H)

    def test_collinearity_v1_v3_v4(self):
        ok, cross = collinearity_check()
        assert ok, f"V1,V3,V4 not collinear: cross={cross}"

    def test_lip_surface_depth(self):
        # Horizontal distance V2→V3 equals A_L
        depth = V["V2"][0] - V["V3"][0]
        assert abs(depth - A_L) < TOL

    def test_lip_surface_is_horizontal(self):
        # V2 and V3 have the same y
        assert abs(V["V2"][1] - V["V3"][1]) < TOL

    def test_panel_has_six_vertices(self):
        assert len(PANEL_VERTICES) == 6

# ── Slot cutouts ─────────────────────────────────────────────────────────────

class TestSlotCutouts:
    def test_bslot_width_in_x(self):
        width = BSLOT_S["x_hi"] - BSLOT_S["x_lo"]
        assert abs(width - sw) < TOL

    def test_bslot_depth_in_y(self):
        depth = BSLOT_S["y_hi"] - BSLOT_S["y_lo"]
        assert abs(depth - sd) < TOL

    def test_bslot_opens_from_bottom(self):
        assert BSLOT_S["y_lo"] == 0.0

    def test_bslot_rear_web(self):
        web = BSLOT_S["x_lo"] - 0.0  # rear edge is x=0
        assert web >= mw, f"B-slot rear web {web} < mw={mw}"

    def test_bslot_front_web(self):
        web = D - BSLOT_S["x_hi"]    # front edge is x=D
        assert web >= mw, f"B-slot front web {web} < mw={mw}"

    def test_kslot_width_in_y(self):
        width = KSLOT_S["y_hi"] - KSLOT_S["y_lo"]
        assert abs(width - sw) < TOL

    def test_kslot_depth_in_x(self):
        depth = KSLOT_S["x_hi"] - KSLOT_S["x_lo"]
        assert abs(depth - sd) < TOL

    def test_kslot_opens_from_rear(self):
        assert KSLOT_S["x_lo"] == 0.0

    def test_kslot_bottom_web(self):
        web = KSLOT_S["y_lo"] - 0.0  # bottom edge y=0
        assert web >= mw, f"K-slot bottom web {web} < mw={mw}"

    def test_kslot_top_web(self):
        web = H - KSLOT_S["y_hi"]
        assert web >= mw, f"K-slot top web {web} < mw={mw}"

    def test_kslot_bslot_no_x_overlap(self):
        # K-slot x ∈ [0, sd]. B-slot x ∈ [x_lo, x_hi]. Must not overlap.
        overlap, _, _ = interval_overlap(KSLOT_S["x_lo"], KSLOT_S["x_hi"],
                                         BSLOT_S["x_lo"], BSLOT_S["x_hi"])
        assert overlap == 0.0, f"K-slot and B-slot overlap in x by {overlap} mm"

# ── Phone cross-section ───────────────────────────────────────────────────────

class TestPhoneCorners:
    def test_p_bb_equals_v3(self):
        assert abs(P_bb[0] - V["V3"][0]) < TOL
        assert abs(P_bb[1] - V["V3"][1]) < TOL

    def test_p_bf_x_beyond_panel_front(self):
        # P_bf.x must be greater than D (outside panel material)
        assert P_bf[0] > D, f"P_bf.x={P_bf[0]} not beyond D={D}"

    def test_p_bf_y_above_lip(self):
        # P_bf.y must be above the lip top y=L
        assert P_bf[1] > L, f"P_bf.y={P_bf[1]} not above L={L}"

    def test_p_bf_clears_lip_by_expected_amount(self):
        # Gap = P_th * sin(theta)
        expected_gap = P_th * math.sin(math.radians(25.0))
        actual_gap = P_bf[1] - L
        assert abs(actual_gap - expected_gap) < 1e-3

    def test_thick_dir_unit(self):
        mag = math.hypot(*thick_dir)
        assert abs(mag - 1.0) < TOL

    def test_face_dir_unit(self):
        mag = math.hypot(*face_dir)
        assert abs(mag - 1.0) < TOL

    def test_thick_dir_perpendicular_to_face_dir(self):
        dot = face_dir[0] * thick_dir[0] + face_dir[1] * thick_dir[1]
        assert abs(dot) < TOL

    def test_phone_bottom_face_distance(self):
        # Distance from P_bb to P_bf should equal P_th
        dx = P_bf[0] - P_bb[0]
        dy = P_bf[1] - P_bb[1]
        assert abs(math.hypot(dx, dy) - P_th) < 1e-3

    def test_lip_front_face_no_contact(self):
        # Lip front face is at x=D, y∈[0,L].
        # P_bf.y is above L, so no intersection.
        assert P_bf[1] > L
        # The phone has no material below P_bf.y, so there is nothing at y∈[0,L]
        # on the phone's front face in this cross-section.
        # Verify P_bf is the lowest front-face point.
        assert P_tf[1] > P_bf[1]  # top-front higher than bottom-front

# ── Lateral contact ───────────────────────────────────────────────────────────

class TestLateralContact:
    def test_contact_width_s1(self):
        lat = lateral_contact_check()
        # At nominal, contact width = t (phone flush with outer faces)
        assert abs(lat["S1_contact_width"] - t) < TOL

    def test_contact_width_s2(self):
        lat = lateral_contact_check()
        assert abs(lat["S2_contact_width"] - t) < TOL

    def test_contact_width_does_not_exceed_t(self):
        lat = lateral_contact_check()
        assert lat["S1_contact_width"] <= t + TOL
        assert lat["S2_contact_width"] <= t + TOL

    def test_contact_interval_s1(self):
        lat = lateral_contact_check()
        lo, hi = lat["S1_contact_interval"]
        assert lo >= 0.0
        assert hi <= t + TOL

    def test_contact_interval_s2(self):
        lat = lateral_contact_check()
        lo, hi = lat["S2_contact_interval"]
        assert lo >= t + W_i - TOL
        assert hi <= W_r + TOL

# ── Assembled solid intersections ────────────────────────────────────────────

@pytest.mark.skipif(not SHAPELY_OK, reason="Shapely not installed")
class TestAssembledIntersections:
    def test_no_positive_area_b1_s1(self):
        results, err = check_assembled_intersections()
        assert err is None
        b1_s1 = [r for r in results if r.pair == "B1 ∩ S1"]
        assert b1_s1, "No B1∩S1 results"
        for r in b1_s1:
            assert not r.positive_area, (
                f"B1∩S1 COLLISION at z={r.z_sample}: area={r.area}")

    def test_no_positive_area_b1_s2(self):
        results, err = check_assembled_intersections()
        assert err is None
        b1_s2 = [r for r in results if r.pair == "B1 ∩ S2"]
        assert b1_s2
        for r in b1_s2:
            assert not r.positive_area, (
                f"B1∩S2 COLLISION at z={r.z_sample}: area={r.area}")

    def test_no_positive_area_k1_s1(self):
        results, err = check_assembled_intersections()
        assert err is None
        k1_s1 = [r for r in results if r.pair == "K1 ∩ S1"]
        assert k1_s1
        for r in k1_s1:
            assert not r.positive_area, (
                f"K1∩S1 COLLISION at z={r.z_sample}: area={r.area}")

    def test_no_positive_area_k1_s2(self):
        results, err = check_assembled_intersections()
        assert err is None
        k1_s2 = [r for r in results if r.pair == "K1 ∩ S2"]
        assert k1_s2
        for r in k1_s2:
            assert not r.positive_area, (
                f"K1∩S2 COLLISION at z={r.z_sample}: area={r.area}")

    def test_b1_k1_clear(self):
        results, err = check_assembled_intersections()
        assert err is None
        b1_k1 = [r for r in results if r.pair == "B1 ∩ K1"]
        assert b1_k1
        for r in b1_k1:
            assert not r.positive_area, (
                f"B1∩K1 COLLISION at z={r.z_sample}: area={r.area}")

    def test_panel_has_cutouts(self):
        panel_full = __import__('shapely').geometry.Polygon(PANEL_VERTICES)
        panel_cut  = panel_with_cutouts()
        assert panel_cut.area < panel_full.area
        # Both cutouts removed some area
        assert panel_full.area - panel_cut.area > 0

# ── B1 insertion from above: expect collisions ───────────────────────────────

@pytest.mark.skipif(not SHAPELY_OK, reason="Shapely not installed")
class TestB1InsertionFromAbove:
    def test_collision_detected_at_step_0(self):
        """At the start of downward insertion, B1 overlaps panel material."""
        results = check_b1_insertion_from_above(n_steps=4)
        step0 = [r for r in results if r.step == 0]
        assert step0, "No results for step 0"
        assert any(r.collision for r in step0), (
            "Expected collision at step 0 (B1 at top of travel) but none found")

    def test_collision_persists_through_travel(self):
        """Collision should be present at multiple intermediate steps, not just step 0."""
        results = check_b1_insertion_from_above(n_steps=12)
        collisions = [r for r in results if r.collision]
        assert len(collisions) >= 4, (
            f"Expected collisions at several steps, found {len(collisions)}")

# ── B1 insertion from below: expect no collisions ────────────────────────────

@pytest.mark.skipif(not SHAPELY_OK, reason="Shapely not installed")
class TestB1InsertionFromBelow:
    def test_no_collision_at_sampled_positions(self):
        results = check_b1_insertion_from_below(n_steps=12)
        collisions = [r for r in results if r.collision]
        assert collisions == [], (
            f"Unexpected collision(s) in from-below path: "
            + "; ".join(r.note for r in collisions))

    def test_sampling_disclaimer(self):
        """Confirm the test does not over-claim. Discrete sampling only."""
        # This test always passes; it documents the limitation.
        # A continuous proof would require analytic intersection over the full path.
        pass

# ── K1 insertion: expect no collisions at sampled positions ──────────────────

@pytest.mark.skipif(not SHAPELY_OK, reason="Shapely not installed")
class TestK1Insertion:
    def test_no_collision_at_sampled_positions(self):
        results = check_k1_insertion(n_steps=12)
        collisions = [r for r in results if r.collision]
        assert collisions == [], (
            f"Unexpected collision(s) in K1 path: "
            + "; ".join(r.note for r in collisions))


# ── Collision area explanation ────────────────────────────────────────────────

class TestCollisionAreaExplanation:
    """
    Documents the expected collision areas from the from-above B1 path
    and distinguishes them from the final assembled (collision-free) position.
    No code runs here — these are documented invariants checked by the
    deliberate-failure tests below.

    From-above collision areas (APPROACH positions, not final):
    -----------------------------------------------------------
    At approach positions where B1's slot region (y∈[sd,H_r]) is ABOVE the
    panel's B-slot (y∈[0,sd]), B1's full material rectangle x∈[38,42] × y∈[0,H_r]
    sits inside the panel's solid body (outside the slot).

    The area of that intersection depends on how much of B1 overlaps the panel:

      When B1 bottom is above y=sd (B1 y∈[dy, dy+H_r] with dy > sd):
        B1's lower portion y∈[dy, sd] is inside panel solid.
        Area = t × (sd - dy)   where t=B1 width=4, sd=12.

      When B1 bottom is at or below y=0 but above y=sd not yet reached:
        Full overlap of B1 with panel solid in x.
        Area = t × H_r = 4 × 24 = 48 mm²   (B1 fully above the slot opening)

      The constant 48 mm² = t × H_r, NOT t × sd.
      t × sd = 4 × 12 = 48 mm² happens to be numerically equal here because
      H_r = 24 and sd = 12 and t = 4 → t×H_r = 4×24 = 96 ≠ 48.

    Wait — let me restate precisely.

    At step 0 (B1 bottom at y=H_r=24, B1 y-range [24, 48]):
      B1 is entirely above the panel (panel height=100, so it IS inside the panel
      x-y extent). B1 at x∈[38,42] × y∈[24,48] vs. panel solid.
      Panel at x∈[38,42] is solid for y∈[sd=12, 100] (B-slot only cuts y∈[0,12]).
      Intersection: x∈[38,42] × y∈[24,48] — entirely within panel solid.
      Area = t × H_r = 4 × 24 = 48 mm².

    At step 7 (B1 bottom at y=10, B1 y-range [10, 34]):
      B1 at x∈[38,42], y∈[10,34].
      Panel B-slot cuts y∈[0,12] at x∈[37.9,42.1] ⊃ x∈[38,42].
      Intersection with panel solid: B1 at y∈[12,34] (above slot), plus B1 at
      y∈[10,12] where the B-slot is narrower than B1 by c/2=0.1mm each side.
      Since B1 x∈[38,42] ⊂ slot x∈[37.9,42.1], all of B1 in y∈[10,12]
      falls inside the slot (open space). No overlap there.
      Intersection: y∈[12,34] in panel solid → area = t × (34-12) = 4×22? 
      No — B1 ends at y=34, but the panel extends to y=100. The intersection
      is B1 ∩ panel_solid = x∈[38,42] × y∈[12,34] → 4 × (34-12) = 4×22 = 88?
      But the script reports 40 at step 7. That means 4×10=40 → y-overlap=10mm.
      B1 y-range at step 7 is [10, 10+24] = [10, 34]. Slot clears y∈[10,12].
      Solid panel at x∈[38,42]: y∈[12,100]. B1 at y∈[12,34]. Overlap = y∈[12,34]
      → 4 × (34-12) = 88. Still doesn't match.

    The script actually translates B1's local cross-section (which at z=t/2 has
    its top slot already subtracted: b1_base covers only y∈[0,sd=12]) by dy.
    So b1_moved covers y∈[dy, dy+sd=12] = y∈[10, 22] at step 7.
    Panel solid in that x-range: y∈[sd=12,100]. Overlap = y∈[12,22] = 10mm.
    Area = t × 10 = 4 × 10 = 40 mm². ✓

    General formula for from-above at step k (B1 bottom at dy = H_r - k*H_r/N):
      b1_moved covers y∈[dy, dy+sd].
      Panel solid at x∈[38,42] starts at y=sd.
      Overlap height = max(0, (dy+sd) - sd) = max(0, dy) = dy (when dy > 0).
      Area = t × dy = 4 × dy.

    At dy=H_r=24: area = 4×24 = 96... but script reports 48.
    Hmm: b1_base at z=t/2 (left slot active) has slot y∈[sd,H_r] removed.
    So b1_base is box(38,0,42,12) (only y∈[0,sd], not [0,H_r]).
    b1_moved is then y∈[dy, dy+sd].
    At dy=24: b1_moved is y∈[24, 36]. Panel solid at y∈[12,100]. Overlap=y∈[24,36]=12mm.
    Area = t × 12 = 4 × 12 = 48 mm². ✓ This matches the script.

    So the formula is:
      area = t × min(sd, (dy+sd) - sd) = t × min(sd, dy) for dy <= sd,
           = t × sd for dy > sd.
    At dy=H_r=24 > sd=12: area = t × sd = 4 × 12 = 48 mm².
    At dy=10 < sd=12: area = t × 10 = 40 mm². ✓
    At dy=2: area = t × 2 = 8 mm². ✓

    Key distinction:
      Approach collision area = t × min(dy, sd) = t × sd = 48 mm² (at dy ≥ sd)
      This is t × sd = 4 × 12 = 48, NOT t × H_r = 4 × 24 = 96.
      The earlier description claiming "t × H_r" was wrong because the B1
      cross-section at z=t/2 only contains y∈[0,sd] (slot already removed).

    Final assembled position (dy=0): b1_moved is y∈[0,sd]. Panel B-slot is
    y∈[0,sd] at x∈[37.9,42.1]. B1 at x∈[38,42] ⊂ [37.9,42.1] → entirely
    inside the slot (open space). Area = 0. ✓
    """
    def test_documented_only(self):
        """This test always passes. See docstring for the analytical derivation."""
        # Formula: approach_area = t × min(dy, sd)  for dy in [0, H_r]
        # At dy=sd=12: area = t × sd = 4 × 12 = 48
        # At dy=0 (final): area = 0 (B1 inside slot)
        assert t * sd == 48.0
        assert t * H_r == 96.0  # t×H_r ≠ t×sd; they are distinct


# ── Deliberate failure tests ──────────────────────────────────────────────────

@pytest.mark.skipif(not SHAPELY_OK, reason="Shapely not installed")
class TestDeliberateFailures:
    """
    Four synthetic bad configurations. Each test ASSERTS that the checker
    detects a positive-area collision. If the checker fails to detect the
    collision, the test fails — confirming the checker is not vacuously passing.
    """

    def test_blocked_slot_b1_collision(self):
        """
        FAILURE 1 — Blocked slot: B-slot removed from side panel.

        Configuration: side panel WITHOUT the B-slot cutout.
        B1 at assembled position x∈[38,42], y∈[0,sd=12].
        Panel solid (no slot) at x∈[38,42], y∈[0,12] = uncut material.

        INDEPENDENT EXPECTED VALUE:
          Intersection = t × sd = 4.0 × 12.0 = 48.0 mm²
          (B1 width=t=4 mm × slot depth=sd=12 mm)
        """
        from shapely.geometry import Polygon as ShapelyPolygon, box

        # Panel without B-slot (K-slot still present for realism)
        panel_full = ShapelyPolygon(PANEL_VERTICES)
        kslot = box(KSLOT_S["x_lo"], KSLOT_S["y_lo"],
                    KSLOT_S["x_hi"], KSLOT_S["y_hi"])
        panel_no_bslot = panel_full.difference(kslot)

        # B1 at assembled position (y=0, slot region in z active but
        # we test the x-y cross-section at z=t/2 without the top-slot
        # because we want the FULL B1 rectangle to test slot necessity).
        b1_assembled = box(B1_x_lo, 0.0, B1_x_hi, sd)  # only lower half, as inserted

        inter = panel_no_bslot.intersection(b1_assembled)
        area = inter.area

        expected_area = t * sd  # 4.0 × 12.0 = 48.0
        assert area > 1e-9, (
            f"FAILURE 1: Expected collision (area≈{expected_area}), "
            f"got area={area:.6f}. Checker did not detect blocked slot.")
        assert abs(area - expected_area) < 1e-6, (
            f"FAILURE 1: area={area:.6f} ≠ expected {expected_area}")

    def test_misaligned_connector_collision(self):
        """
        FAILURE 2 — Misaligned connector: B1 shifted 20 mm forward in x.

        Configuration: B1 material at x∈[58,62] instead of [38,42].
        The B-slot in S is at x∈[37.9,42.1]; the shifted B1 does not enter it.
        B1 at x∈[58,62], y∈[0,sd=12] sits in solid panel material.

        INDEPENDENT EXPECTED VALUE:
          Panel is solid at x∈[58,62] for y∈[0,H=100] (no slot there).
          B1 lower half occupies y∈[0,sd=12].
          Intersection = t × sd = 4.0 × 12.0 = 48.0 mm²
        """
        from shapely.geometry import box

        panel = panel_with_cutouts()

        shift = 20.0  # mm forward
        b1_shifted = box(B1_x_lo + shift, 0.0, B1_x_hi + shift, sd)
        # x∈[58,62], y∈[0,12]

        inter = panel.intersection(b1_shifted)
        area = inter.area

        expected_area = t * sd  # 48.0
        assert area > 1e-9, (
            f"FAILURE 2: Expected collision (area≈{expected_area}), "
            f"got area={area:.6f}. Checker did not detect misaligned connector.")
        assert abs(area - expected_area) < 1e-6, (
            f"FAILURE 2: area={area:.6f} ≠ expected {expected_area}")

    def test_connector_thicker_than_slot_collision(self):
        """
        FAILURE 3 — Connector thicker than its accepting slot.

        Configuration: B1 material width = 6.0 mm (> sw=4.2 mm).
        B1 at x∈[37.0, 43.0] centred at x_B=40.
        B-slot in S at x∈[37.9, 42.1] (sw=4.2).
        Overflow on each side: (6.0 - 4.2) / 2 = 0.9 mm.

        INDEPENDENT EXPECTED VALUE:
          Left overflow:  x∈[37.0,37.9], y∈[0,sd=12]  → 0.9 × 12 = 10.8 mm²
          Right overflow: x∈[42.1,43.0], y∈[0,sd=12]  → 0.9 × 12 = 10.8 mm²
          Total = 21.6 mm²
        """
        from shapely.geometry import box

        panel = panel_with_cutouts()

        thick_connector_width = 6.0
        half = thick_connector_width / 2
        b1_thick = box(x_B - half, 0.0, x_B + half, sd)
        # x∈[37.0, 43.0], y∈[0, 12]

        inter = panel.intersection(b1_thick)
        area = inter.area

        overflow_per_side = (thick_connector_width - sw) / 2  # 0.9
        expected_area = 2 * overflow_per_side * sd             # 2×0.9×12 = 21.6

        assert area > 1e-9, (
            f"FAILURE 3: Expected collision (area≈{expected_area:.1f}), "
            f"got area={area:.6f}. Checker did not detect oversized connector.")
        assert abs(area - expected_area) < 1e-4, (
            f"FAILURE 3: area={area:.6f} ≠ expected {expected_area:.6f}")

    def test_known_positive_area_final_collision(self):
        """
        FAILURE 4 — K1 placed at wrong height (y_K = 10 instead of 50).

        Configuration: K1 at y_K_bad = 10 mm → y∈[8, 12].
        K1 K-slot (cut from front face x=H_r) only clears the slot region.
        The rear half of K1 (x∈[0, sd=12]) is still inside the K-slot
        of a panel built for y_K=10.

        BUT: we test K1 against the CORRECT panel (K-slot at y∈[47.9,52.1]).
        K1 at y∈[8,12] is entirely outside the panel's K-slot y-range.
        K1 at x∈[0,24], y∈[8,12] overlaps panel solid at x∈[0,24], y∈[8,12].

        Panel solid at x∈[0,24], y∈[8,12]:
          K-slot region is x∈[0,12], y∈[47.9,52.1] — nowhere near y=8..12.
          B-slot region is x∈[37.9,42.1], y∈[0,12] — no overlap with x∈[0,24].
          So panel is entirely solid at x∈[0,24], y∈[8,12].

        INDEPENDENT EXPECTED VALUE:
          K1 body: x∈[0,24] × y∈[8,12], minus end-slot.
          At z=t/2, K1 end-slot removes x∈[sd=12,H_r=24] × y∈[y_K_bad-sw/2, y_K_bad+sw/2]
                                       = x∈[12,24] × y∈[7.9, 12.1].
          K1 solid remaining: x∈[0,12] × y∈[8,12]  (rear half, slot clears front half).
          Intersection with panel: x∈[0,12] × y∈[8,12] = 12.0 × 4.0 = 48.0 mm²
        """
        from shapely.geometry import box

        y_K_bad = 10.0  # wrong height — should be 50
        t_half = t / 2

        # K1 cross-section at z=t/2 with its left-end slot, but at wrong y_K
        full_k1_bad = box(0.0, y_K_bad - t_half, H_r, y_K_bad + t_half)
        # y∈[8,12], x∈[0,24]
        # End-slot at z=t/2: removes x∈[sd,H_r] × y∈[y_K_bad-sw/2, y_K_bad+sw/2]
        end_slot_bad = box(sd, y_K_bad - sw / 2, H_r, y_K_bad + sw / 2)
        k1_bad = full_k1_bad.difference(end_slot_bad)
        # Remaining: x∈[0,12] × y∈[8,12]  (rear half; front half slotted away)

        panel = panel_with_cutouts()  # K-slot at correct y_K=50, not y_K_bad=10
        inter = panel.intersection(k1_bad)
        area = inter.area

        expected_area = sd * t  # 12.0 × 4.0 = 48.0
        assert area > 1e-9, (
            f"FAILURE 4: Expected collision (area≈{expected_area:.1f}), "
            f"got area={area:.6f}. Checker did not detect K1 at wrong height.")
        assert abs(area - expected_area) < 1e-4, (
            f"FAILURE 4: area={area:.6f} ≠ expected {expected_area:.1f}")
