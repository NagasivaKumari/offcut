"""
OFFCUT — Worked-example geometry check
=======================================
Coordinate system (all units mm):
  x  rear-to-front   (x=0 at rear edge of side panel, x=D at front)
  y  bottom-to-top   (y=0 at table surface)
  z  left-to-right   (z=0 at outer face of S1, z=W_r at outer face of S2)

This script:
  1. Builds the exact assembled solid extents for S1, S2, B1, K1 and the
     phone cross-section from the worked example in docs/assembly-check.md,
     with the corrections specified:
       - x=0 at rear throughout
       - B1 material thickness = t = 4 mm (not sw); slot accepts t+c = 4.2 mm
       - Lateral contact via interval intersection, width capped at t
       - No stability or equilibrium claims
       - B1 insertion from-above is tested for collision; from-below also tested
  2. Checks assembled solid intersections (positive-area in 2-D cross-sections
     plus explicit z-interval overlap for the third dimension).
  3. Samples B1 and K1 insertion paths for collisions.
  4. Computes the phone-panel contact geometry.
  5. Writes a diagnostic SVG and prints a report.

Physical validity: NONE. No prototype. No friction assumptions. No stability claims.
Sampling note: collision-free results at sampled positions do NOT constitute a
continuous proof of a collision-free path.
"""

import math
import textwrap
from dataclasses import dataclass, field
from typing import List, Tuple

# ---------------------------------------------------------------------------
# Optional Shapely import — required for polygon intersection tests
# ---------------------------------------------------------------------------
try:
    from shapely.geometry import Polygon as ShapelyPolygon, LineString, box
    from shapely.ops import unary_union
    SHAPELY_OK = True
except ImportError:
    SHAPELY_OK = False

# ---------------------------------------------------------------------------
# Parameters (worked example, docs/assembly-check.md)
# ---------------------------------------------------------------------------
t    = 4.0    # cardboard thickness (mm)
c    = 0.2    # slot clearance (mm)
sw   = t + c  # slot width = 4.2 mm (the gap the mating panel slides into)
theta_deg = 25.0
theta = math.radians(theta_deg)
H    = 100.0  # side-panel height
D    = 80.0   # side-panel depth (rear-to-front, x-axis)
H_r  = 24.0   # rail height
L    = 10.0   # cradle-lip height
W_p  = 71.0   # phone width
P_th = 9.0    # phone body thickness
sd   = H_r / 2          # slot depth = 12.0 mm
A    = H * math.tan(theta)        # 46.6 mm angled-face set-back
A_L  = A * L / H                  # 4.66 mm lip surface depth
W_i  = W_p - 2 * t                # 63.0 mm inner spacing
W_r  = W_i + 2 * t                # 71.0 mm rail length  (== W_p at this example)
x_B  = D / 2                      # 40.0 mm B-slot centre x in side panel
y_K  = H / 2                      # 50.0 mm K-slot centre y in side panel
mw   = 10.0   # minimum web width (provisional, unverified)

# B1 material thickness in x-direction = t (not sw).
# The accepting slot in S is sw wide (clearance c on each side).
B1_x_lo = x_B - t / 2    # 38.0
B1_x_hi = x_B + t / 2    # 42.0
S_bslot_x_lo = x_B - sw / 2  # 37.9
S_bslot_x_hi = x_B + sw / 2  # 42.1

# ---------------------------------------------------------------------------
# Part 1 — Side-panel polygon (x-y plane, component-local == global for S1)
# ---------------------------------------------------------------------------
# Coordinate convention: x=0 at rear, x=D at front, y=0 at table.
#
# Vertex listing (S1 inner face, z = t):
#   V0  rear-bottom       (0,     0)
#   V1  front-bottom      (D,     0)
#   V2  lip front corner  (D,     L)
#   V3  lip back corner   (D-A_L, L)   on the angled-face line
#   V4  front-top         (D-A,   H)
#   V5  rear-top          (0,     H)
#
# Collinearity check: V1, V3, V4 must be on the same line.
#   Slope V1→V4 = (D-A - D) / (H - 0) = -A/H
#   Slope V1→V3 = (D-A_L - D) / (L - 0) = -A_L/L = -(A*L/H)/L = -A/H  ✓

V = {
    "V0": (0.0,       0.0),
    "V1": (D,         0.0),
    "V2": (D,         L),
    "V3": (D - A_L,   L),
    "V4": (D - A,     H),
    "V5": (0.0,       H),
}

PANEL_VERTICES = [V["V0"], V["V1"], V["V2"], V["V3"], V["V4"], V["V5"]]

def collinearity_check():
    """V1, V3, V4 must be collinear (all on the angled-face line)."""
    x1, y1 = V["V1"]
    x3, y3 = V["V3"]
    x4, y4 = V["V4"]
    # Cross product of (V3-V1) and (V4-V1) should be zero.
    cross = (x3 - x1) * (y4 - y1) - (y3 - y1) * (x4 - x1)
    return abs(cross) < 1e-6, cross

# ---------------------------------------------------------------------------
# Part 2 — Slot cutouts in the side panel
# ---------------------------------------------------------------------------
# B-slot: opens from bottom edge (y=0), cuts upward.
#   Width sw in x, centred at x_B.  Depth sd in y.
#   The cutout region in the panel x-y plane:
BSLOT_S = {
    "x_lo": S_bslot_x_lo,  # 37.9
    "x_hi": S_bslot_x_hi,  # 42.1
    "y_lo": 0.0,
    "y_hi": sd,             # 12.0
    "axis": "x-width, opens from y=0 upward",
}

# K-slot: opens from rear edge (x=0), cuts forward.
#   Width sw in y, centred at y_K.  Depth sd in x.
KSLOT_S = {
    "x_lo": 0.0,
    "x_hi": sd,             # 12.0
    "y_lo": y_K - sw / 2,   # 47.9
    "y_hi": y_K + sw / 2,   # 52.1
    "axis": "y-width, opens from x=0 forward",
}

# ---------------------------------------------------------------------------
# Part 3 — Phone cross-section (x-y side view)
# ---------------------------------------------------------------------------
# Phone leans at θ from vertical, back face against angled face.
# Anchor: bottom-back corner at V3.
# face_dir: unit vector along the angled face (from front-bottom upward).
#   angled face goes from V1=(D,0) to V4=(D-A, H).
#   direction = (D-A - D, H-0) = (-A, H), magnitude = sqrt(A²+H²)
face_mag = math.hypot(-A, H)
face_dir = (-A / face_mag, H / face_mag)   # (-0.4225, 0.9065)
# thick_dir: perpendicular to face, pointing away from panel (toward front/viewer).
# Rotating face_dir 90° CCW: (fy, -fx) where face = (fx, fy)
thick_dir = (face_dir[1], -face_dir[0])    # (0.9065, 0.4225)

P_h = 150.0  # phone height (illustrative; not a constraint)

P_bb = V["V3"]                                                   # (75.34, 10.00)
P_bf = (P_bb[0] + P_th * thick_dir[0],
        P_bb[1] + P_th * thick_dir[1])                          # (83.50, 13.80)
P_tb = (P_bb[0] + P_h * face_dir[0],
        P_bb[1] + P_h * face_dir[1])                            # (11.97, 145.97)
P_tf = (P_bf[0] + P_h * face_dir[0],
        P_bf[1] + P_h * face_dir[1])                            # (20.13, 149.77)

PHONE_CORNERS = {
    "P_bb": P_bb,
    "P_bf": P_bf,
    "P_tb": P_tb,
    "P_tf": P_tf,
}

# ---------------------------------------------------------------------------
# Part 4 — Assembled solid extents (x, y, z bounding boxes per part)
# ---------------------------------------------------------------------------
# S1: z ∈ [0, t] = [0, 4]
# S2: z ∈ [t+W_i, W_r] = [67, 71]
# B1: x ∈ [B1_x_lo, B1_x_hi] = [38, 42],  y ∈ [0, H_r],  z ∈ [0, W_r]
# K1: x ∈ [0, H_r] = [0, 24],  y ∈ [y_K-t/2, y_K+t/2] = [48, 52],  z ∈ [0, W_r]

SOLIDS = {
    "S1": {"x": (0.0, D),     "y": (0.0, H),    "z": (0.0, t)},
    "S2": {"x": (0.0, D),     "y": (0.0, H),    "z": (t + W_i, W_r)},
    "B1": {"x": (B1_x_lo, B1_x_hi), "y": (0.0, H_r),  "z": (0.0, W_r)},
    "K1": {"x": (0.0, H_r),  "y": (y_K - t/2, y_K + t/2), "z": (0.0, W_r)},
}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def interval_overlap(a_lo, a_hi, b_lo, b_hi):
    """Return (overlap_length, lo, hi). Length is 0 if no overlap."""
    lo = max(a_lo, b_lo)
    hi = min(a_hi, b_hi)
    if hi <= lo:
        return 0.0, lo, hi
    return hi - lo, lo, hi

def boxes_overlap_3d(s1, s2):
    """Check whether two axis-aligned box extents overlap in all three axes."""
    for ax in ("x", "y", "z"):
        length, _, _ = interval_overlap(s1[ax][0], s1[ax][1], s2[ax][0], s2[ax][1])
        if length <= 0:
            return False
    return True

def subtract_slot_from_polygon(poly_verts, slot_x_lo, slot_x_hi, slot_y_lo, slot_y_hi):
    """
    Return the side-panel polygon minus the rectangular slot cutout.
    Uses Shapely difference. Returns a Shapely geometry.
    Requires SHAPELY_OK = True.
    """
    panel = ShapelyPolygon(poly_verts)
    slot  = box(slot_x_lo, slot_y_lo, slot_x_hi, slot_y_hi)
    return panel.difference(slot)

def panel_with_cutouts():
    """
    Return the side-panel x-y cross-section as a Shapely polygon with both
    B-slot and K-slot removed.
    """
    panel = ShapelyPolygon(PANEL_VERTICES)
    bslot = box(BSLOT_S["x_lo"], BSLOT_S["y_lo"],
                BSLOT_S["x_hi"], BSLOT_S["y_hi"])
    kslot = box(KSLOT_S["x_lo"], KSLOT_S["y_lo"],
                KSLOT_S["x_hi"], KSLOT_S["y_hi"])
    return panel.difference(bslot).difference(kslot)

def b1_cross_section_at_z(z_val):
    """
    B1's x-y cross-section is a rectangle [B1_x_lo, B1_x_hi] × [0, H_r]
    with the two end-slots removed.
    Left slot  (z ∈ [0,  sw]): x ∈ [B1_x_lo, B1_x_hi], y ∈ [sd, H_r]  — slot opens from top
    Right slot (z ∈ [W_r-sw, W_r]): same y range.
    At a given z_val, only one or neither slot is present.
    """
    full = box(B1_x_lo, 0.0, B1_x_hi, H_r)
    # Left slot removed if z_val is within [0, sw]
    if 0.0 <= z_val <= sw:
        slot = box(B1_x_lo, sd, B1_x_hi, H_r)
        return full.difference(slot)
    # Right slot removed if z_val is within [W_r-sw, W_r]
    if W_r - sw <= z_val <= W_r:
        slot = box(B1_x_lo, sd, B1_x_hi, H_r)
        return full.difference(slot)
    return full

def k1_cross_section_at_z(z_val):
    """
    K1's x-y cross-section is a rectangle [0, H_r] × [y_K-t/2, y_K+t/2]
    with end-slots removed.
    Left slot  (z ∈ [0, sw]):       x ∈ [sd, H_r],  y ∈ [y_K-sw/2, y_K+sw/2]  — slot opens from front face (x=H_r)
    Right slot (z ∈ [W_r-sw, W_r]): same.
    """
    full = box(0.0, y_K - t/2, H_r, y_K + t/2)
    if 0.0 <= z_val <= sw:
        slot = box(sd, y_K - sw/2, H_r, y_K + sw/2)
        return full.difference(slot)
    if W_r - sw <= z_val <= W_r:
        slot = box(sd, y_K - sw/2, H_r, y_K + sw/2)
        return full.difference(slot)
    return full

# ---------------------------------------------------------------------------
# Part 5 — Assembled intersection checks
# ---------------------------------------------------------------------------

@dataclass
class IntersectionResult:
    pair: str
    z_sample: float
    positive_area: bool
    area: float
    boundary_only: bool
    note: str

def check_assembled_intersections():
    """
    Check all part-pair x-y intersections at several z-slices.
    For each pair, z must overlap for the check to be meaningful.
    Uses Shapely for 2-D intersection; checks for positive area vs. boundary-only.
    """
    results = []

    if not SHAPELY_OK:
        return results, "Shapely not available"

    panel_s1 = panel_with_cutouts()
    # S2 is geometrically identical to S1 (same x-y profile); only z-position differs.
    panel_s2 = panel_s1

    # z-slices to sample
    z_samples = [0.5, 2.0, t/2, t-0.1,           # inside S1 z-range [0,4]
                 t+0.1, W_i/2, W_r/2,              # between panels (no S material)
                 t+W_i+0.1, W_r-t/2, W_r-0.1]     # inside S2 z-range [67,71]

    # Pairs to check at each z-slice
    # B1 vs S:   z-overlap of B1 [0,W_r] with S1 [0,t] and S2 [t+W_i, W_r]
    # K1 vs S:   same z-overlap logic
    # B1 vs K1:  z-overlap of both [0,W_r] with each other; check y-gap

    for z in z_samples:
        z = round(z, 4)

        # B1 cross-section at this z
        b1_cs = b1_cross_section_at_z(z)

        # K1 cross-section at this z
        k1_cs = k1_cross_section_at_z(z)

        # --- B1 vs S1 ---
        s1_z_lo, s1_z_hi = 0.0, t  # [0, 4]
        if s1_z_lo < z < s1_z_hi:
            inter = panel_s1.intersection(b1_cs)
            area  = inter.area
            is_boundary = (area < 1e-9 and not inter.is_empty)
            results.append(IntersectionResult(
                pair="B1 ∩ S1", z_sample=z, positive_area=(area > 1e-9),
                area=round(area, 6), boundary_only=is_boundary,
                note="S1 z-range [0,4]; B1 slot should clear S1 bottom edge"))

        # --- B1 vs S2 ---
        s2_z_lo, s2_z_hi = t + W_i, W_r  # [67, 71]
        if s2_z_lo < z < s2_z_hi:
            inter = panel_s2.intersection(b1_cs)
            area  = inter.area
            is_boundary = (area < 1e-9 and not inter.is_empty)
            results.append(IntersectionResult(
                pair="B1 ∩ S2", z_sample=z, positive_area=(area > 1e-9),
                area=round(area, 6), boundary_only=is_boundary,
                note="S2 z-range [67,71]; B1 slot should clear S2 bottom edge"))

        # --- K1 vs S1 ---
        if s1_z_lo < z < s1_z_hi:
            inter = panel_s1.intersection(k1_cs)
            area  = inter.area
            is_boundary = (area < 1e-9 and not inter.is_empty)
            results.append(IntersectionResult(
                pair="K1 ∩ S1", z_sample=z, positive_area=(area > 1e-9),
                area=round(area, 6), boundary_only=is_boundary,
                note="K1 slot should clear S1 rear-edge K-slot"))

        # --- K1 vs S2 ---
        if s2_z_lo < z < s2_z_hi:
            inter = panel_s2.intersection(k1_cs)
            area  = inter.area
            is_boundary = (area < 1e-9 and not inter.is_empty)
            results.append(IntersectionResult(
                pair="K1 ∩ S2", z_sample=z, positive_area=(area > 1e-9),
                area=round(area, 6), boundary_only=is_boundary,
                note="K1 slot should clear S2 rear-edge K-slot"))

        # --- B1 vs K1 (anywhere along z) ---
        # They share the full z range; check y-gap
        b1_y_lo, b1_y_hi = 0.0, H_r         # [0, 24]
        k1_y_lo, k1_y_hi = y_K - t/2, y_K + t/2  # [48, 52]
        y_gap, _, _ = interval_overlap(b1_y_lo, b1_y_hi, k1_y_lo, k1_y_hi)
        if z == round(W_r / 2, 4) or z == round(t / 2, 4):
            inter = b1_cs.intersection(k1_cs)
            area  = inter.area
            results.append(IntersectionResult(
                pair="B1 ∩ K1", z_sample=z, positive_area=(area > 1e-9),
                area=round(area, 6), boundary_only=False,
                note=f"y-gap between B1[0,24] and K1[48,52] = {y_gap} mm"))

    return results, None

# ---------------------------------------------------------------------------
# Part 6 — Insertion path collision checks (sampled)
# ---------------------------------------------------------------------------

@dataclass
class PathResult:
    part: str
    direction: str
    step: int
    y_or_x: float
    z_sample: float
    collision: bool
    area: float
    note: str

def check_b1_insertion_from_above(n_steps=12):
    """
    B1 descends from y=H_r downward to y=0 (final position).
    At each step, check B1's cross-section against S1 and S2.

    B1 starts at y_offset = H_r (top of its travel) and descends to y_offset = 0.
    At travel offset dy, B1's bounding box is:
      x ∈ [B1_x_lo, B1_x_hi]
      y ∈ [dy, dy + H_r]
      z ∈ [0, W_r]

    The question is whether B1's material (excluding its own slots) overlaps
    with S-panel material (excluding the B-slot cutout in S).

    We test at two z-slices: z=t/2 (inside S1) and z=W_r-t/2 (inside S2).
    """
    if not SHAPELY_OK:
        return []

    results = []
    panel = panel_with_cutouts()

    for step in range(n_steps + 1):
        dy = H_r * (1.0 - step / n_steps)   # dy=H_r at start, dy=0 at end
        dy = round(dy, 4)

        # B1 cross-section at this travel position, at z=t/2 (left end slot active)
        z_test_L = t / 2    # 2.0 — inside S1
        z_test_R = W_r - t / 2  # 69.0 — inside S2

        for z_test, label in [(z_test_L, "z≈t/2 (S1 side)"),
                              (z_test_R, "z≈W_r-t/2 (S2 side)")]:
            # B1 cross-section with its slots; translate up by dy
            b1_base = b1_cross_section_at_z(z_test)
            # Translate in y by dy
            b1_moved = ShapelyPolygon(
                [(x, y + dy) for x, y in b1_base.exterior.coords]
            )
            inter = panel.intersection(b1_moved)
            area  = inter.area
            collision = area > 1e-9
            results.append(PathResult(
                part="B1", direction="from_above (−y)",
                step=step, y_or_x=round(dy, 3), z_sample=z_test,
                collision=collision, area=round(area, 6),
                note=f"B1 bottom at y={dy:.1f}, {label}"
            ))

    return results

def check_b1_insertion_from_below(n_steps=12):
    """
    Alternative: B1 ascends from y=−H_r upward to y=0 (final position).
    B1 starts below the table (y_bottom = −H_r) and rises.
    At travel offset dy (0 ≤ dy ≤ H_r), B1's y-range = [dy − H_r, dy].
    Final position: dy = H_r → y ∈ [0, H_r]. ✓

    For a panel standing on the table with B-slot opening downward from y=0:
    as B1 rises, its top enters the B-slot from below.
    """
    if not SHAPELY_OK:
        return []

    results = []
    panel = panel_with_cutouts()

    for step in range(n_steps + 1):
        dy = H_r * step / n_steps   # dy=0 at start (B1 fully below), dy=H_r at end
        dy = round(dy, 4)
        y_b1_bottom = dy - H_r      # starts at -H_r, ends at 0
        y_b1_top    = dy            # starts at 0,    ends at H_r

        for z_test, label in [(t / 2, "z≈t/2 (S1 side)"),
                              (W_r - t / 2, "z≈W_r-t/2 (S2 side)")]:
            b1_base = b1_cross_section_at_z(z_test)
            b1_moved = ShapelyPolygon(
                [(x, y + y_b1_bottom) for x, y in b1_base.exterior.coords]
            )
            inter = panel.intersection(b1_moved)
            area  = inter.area
            collision = area > 1e-9
            results.append(PathResult(
                part="B1", direction="from_below (+y)",
                step=step, y_or_x=round(dy, 3), z_sample=z_test,
                collision=collision, area=round(area, 6),
                note=f"B1 bottom at y={y_b1_bottom:.1f}, top at y={y_b1_top:.1f}, {label}"
            ))

    return results

def check_k1_insertion(n_steps=12):
    """
    K1 slides in the +x direction from behind (x starts at −H_r, ends at 0).
    At travel offset dx (0 ≤ dx ≤ H_r):
      K1 x-range = [dx − H_r, dx]
      Final (dx=H_r): x ∈ [0, H_r] ✓

    Test at z=t/2 (S1 side) and z=W_r−t/2 (S2 side).
    At those z values K1's end-slots are active (slot opens from x=H_r face).
    """
    if not SHAPELY_OK:
        return []

    results = []
    panel = panel_with_cutouts()

    for step in range(n_steps + 1):
        dx = H_r * step / n_steps
        dx = round(dx, 4)
        x_k1_rear  = dx - H_r   # starts at -H_r, ends at 0
        x_k1_front = dx         # starts at 0,    ends at H_r

        for z_test, label in [(t / 2, "z≈t/2 (S1 side)"),
                              (W_r - t / 2, "z≈W_r-t/2 (S2 side)")]:
            k1_base = k1_cross_section_at_z(z_test)
            # K1 moves in x; translate its x-coords by x_k1_rear
            # (base is defined with x starting at 0, so shift by x_k1_rear)
            k1_moved = ShapelyPolygon(
                [(x + x_k1_rear, y) for x, y in k1_base.exterior.coords]
            )
            inter = panel.intersection(k1_moved)
            area  = inter.area
            collision = area > 1e-9
            results.append(PathResult(
                part="K1", direction="from_rear (+x)",
                step=step, y_or_x=round(dx, 3), z_sample=z_test,
                collision=collision, area=round(area, 6),
                note=f"K1 front face at x={x_k1_front:.1f}, rear at x={x_k1_rear:.1f}, {label}"
            ))

    return results

# ---------------------------------------------------------------------------
# Part 7 — Lateral contact (z-direction, front view)
# ---------------------------------------------------------------------------
def lateral_contact_check():
    """
    Phone occupies z ∈ [0, W_p] when outer-left edge flush with S1 outer face.
    Phone bottom surface at y = L (the lip surface level).
    S1 top surface at y = L spans z ∈ [0, t].
    S2 top surface at y = L spans z ∈ [t + W_i, W_r].
    Contact = intersection of phone z-span with panel z-span, capped at t.
    """
    phone_z = (0.0, W_p)   # [0, 71]
    s1_z    = (0.0, t)      # [0, 4]
    s2_z    = (t + W_i, W_r)  # [67, 71]

    s1_contact, s1_lo, s1_hi = interval_overlap(*phone_z, *s1_z)
    s2_contact, s2_lo, s2_hi = interval_overlap(*phone_z, *s2_z)

    # Contact width cannot exceed panel thickness t
    s1_contact = min(s1_contact, t)
    s2_contact = min(s2_contact, t)

    return {
        "phone_z": phone_z,
        "S1_z": s1_z,
        "S2_z": s2_z,
        "S1_contact_width": round(s1_contact, 4),
        "S1_contact_interval": (s1_lo, s1_hi),
        "S2_contact_width": round(s2_contact, 4),
        "S2_contact_interval": (s2_lo, s2_hi),
        "note": (
            "Contact width = t at nominal (phone flush with outer faces). "
            "This is a bearing surface check only. "
            "No friction or stability inference is made."
        ),
    }

# ---------------------------------------------------------------------------
# Part 8 — SVG diagnostic
# ---------------------------------------------------------------------------
SVG_SCALE = 3.5   # px per mm — side-panel view

def _pt(x_mm, y_mm, ox=50, oy=420):
    """Map mm coordinates to SVG pixels. y is flipped (y=0 at bottom)."""
    return ox + x_mm * SVG_SCALE, oy - y_mm * SVG_SCALE

def _pts(coords):
    return " ".join(f"{_pt(x,y)[0]:.1f},{_pt(x,y)[1]:.1f}" for x, y in coords)

def generate_svg():
    lines = []
    W_svg, H_svg = 900, 580
    lines.append(f'<svg xmlns="http://www.w3.org/2000/svg" '
                 f'viewBox="0 0 {W_svg} {H_svg}" '
                 f'width="{W_svg}" height="{H_svg}" '
                 f'font-family="monospace" font-size="10">')
    lines.append(f'<rect width="{W_svg}" height="{H_svg}" fill="#18140f"/>')

    title = "OFFCUT geometry check — side-panel x-y cross-section (x=0 rear, x=D front)"
    lines.append(f'<text x="10" y="18" font-size="11" fill="#c8a96e">{title}</text>')
    lines.append(f'<text x="10" y="32" font-size="9" fill="#6a5a4a" '
                 f'font-style="italic">Geometric check only. No physical validation. '
                 f'Scale {SVG_SCALE}px/mm.</text>')

    # --- Side panel outline (with cutouts shown as filled holes) ---
    panel_pts = _pts(PANEL_VERTICES)
    lines.append(f'<polygon points="{panel_pts}" '
                 f'fill="#b8864e" fill-opacity="0.22" '
                 f'stroke="#c8a96e" stroke-width="1.5"/>')

    # B-slot cutout
    bx0, by0 = _pt(BSLOT_S["x_lo"], BSLOT_S["y_lo"])
    bx1, by1 = _pt(BSLOT_S["x_hi"], BSLOT_S["y_hi"])
    lines.append(f'<rect x="{min(bx0,bx1):.1f}" y="{min(by0,by1):.1f}" '
                 f'width="{abs(bx1-bx0):.1f}" height="{abs(by1-by0):.1f}" '
                 f'fill="#18140f" stroke="#8ecf8e" stroke-width="1" stroke-dasharray="3,2"/>')

    # K-slot cutout
    kx0, ky0 = _pt(KSLOT_S["x_lo"], KSLOT_S["y_lo"])
    kx1, ky1 = _pt(KSLOT_S["x_hi"], KSLOT_S["y_hi"])
    lines.append(f'<rect x="{min(kx0,kx1):.1f}" y="{min(ky0,ky1):.1f}" '
                 f'width="{abs(kx1-kx0):.1f}" height="{abs(ky1-ky0):.1f}" '
                 f'fill="#18140f" stroke="#8ecf8e" stroke-width="1" stroke-dasharray="3,2"/>')

    # B1 material cross-section (assembled, at z=t/2)
    bx0b, by0b = _pt(B1_x_lo, 0.0)
    bx1b, by1b = _pt(B1_x_hi, H_r)
    lines.append(f'<!-- B1 material at x=[{B1_x_lo},{B1_x_hi}], y=[0,{H_r}] -->')
    lines.append(f'<rect x="{min(bx0b,bx1b):.1f}" y="{min(by0b,by1b):.1f}" '
                 f'width="{abs(bx1b-bx0b):.1f}" height="{abs(by1b-by0b):.1f}" '
                 f'fill="#4ecf8e" fill-opacity="0.25" stroke="#8ecf8e" stroke-width="1.2"/>')
    # B1 top-slot cutout (the part B1 loses to accept S, at the slot region y=[sd,H_r])
    bsx0, bsy0 = _pt(B1_x_lo, sd)
    bsx1, bsy1 = _pt(B1_x_hi, H_r)
    lines.append(f'<rect x="{min(bsx0,bsx1):.1f}" y="{min(bsy0,bsy1):.1f}" '
                 f'width="{abs(bsx1-bsx0):.1f}" height="{abs(bsy1-bsy0):.1f}" '
                 f'fill="#18140f" stroke="#8ecf8e" stroke-width="0.8" stroke-dasharray="2,2"/>')

    # K1 cross-section (assembled, at this z-slice outside slot regions)
    kx0k, ky0k = _pt(0.0,  y_K - t/2)
    kx1k, ky1k = _pt(H_r,  y_K + t/2)
    lines.append(f'<!-- K1 at x=[0,{H_r}], y=[{y_K-t/2},{y_K+t/2}] -->')
    lines.append(f'<rect x="{min(kx0k,kx1k):.1f}" y="{min(ky0k,ky1k):.1f}" '
                 f'width="{abs(kx1k-kx0k):.1f}" height="{abs(ky1k-ky0k):.1f}" '
                 f'fill="#cf8e4e" fill-opacity="0.35" stroke="#cfae6e" stroke-width="1.2"/>')

    # Phone cross-section
    phone_pts = _pts([P_bb, P_bf, P_tf, P_tb])
    lines.append(f'<polygon points="{phone_pts}" '
                 f'fill="#4060a0" fill-opacity="0.30" '
                 f'stroke="#8ab0e0" stroke-width="1.5" stroke-dasharray="5,3"/>')

    # --- Contact point P_bb ---
    px, py = _pt(*P_bb)
    lines.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4" fill="#f0c060"/>')

    # --- Lip surfaces highlighted ---
    v2_pt = _pt(*V["V2"])
    v3_pt = _pt(*V["V3"])
    v1_pt = _pt(*V["V1"])
    lines.append(f'<line x1="{v1_pt[0]:.1f}" y1="{v1_pt[1]:.1f}" '
                 f'x2="{v2_pt[0]:.1f}" y2="{v2_pt[1]:.1f}" '
                 f'stroke="#e08040" stroke-width="2.5"/>')
    lines.append(f'<line x1="{v2_pt[0]:.1f}" y1="{v2_pt[1]:.1f}" '
                 f'x2="{v3_pt[0]:.1f}" y2="{v3_pt[1]:.1f}" '
                 f'stroke="#e08040" stroke-width="2.5"/>')

    # --- Vertex labels ---
    for name, (vx, vy) in V.items():
        sx, sy = _pt(vx, vy)
        lines.append(f'<text x="{sx+3:.1f}" y="{sy-3:.1f}" font-size="9" fill="#888">'
                     f'{name}({vx:.1f},{vy:.1f})</text>')

    # --- Phone corner labels ---
    phone_label_color = "#8ab0e0"
    for name, (cx, cy) in PHONE_CORNERS.items():
        sx, sy = _pt(cx, cy)
        lines.append(f'<text x="{sx+4:.1f}" y="{sy:.1f}" font-size="9" '
                     f'fill="{phone_label_color}">{name}({cx:.2f},{cy:.2f})</text>')

    # --- Table line ---
    tx0, ty = _pt(0, 0)
    tx1, _  = _pt(D + 15, 0)
    lines.append(f'<line x1="{tx0:.1f}" y1="{ty:.1f}" x2="{tx1:.1f}" y2="{ty:.1f}" '
                 f'stroke="#444" stroke-width="1" stroke-dasharray="6,3"/>')
    lines.append(f'<text x="{tx1+2:.1f}" y="{ty+3:.1f}" font-size="9" fill="#444">y=0</text>')

    # --- Axes ---
    ax0, ay0 = _pt(0, 0)
    ax1, _   = _pt(D + 5, 0)
    _, ay1   = _pt(0, H + 5)
    lines.append(f'<line x1="{ax0:.1f}" y1="{ay0:.1f}" x2="{ax1:.1f}" y2="{ay0:.1f}" '
                 f'stroke="#555" stroke-width="0.6"/>')
    lines.append(f'<text x="{ax1+2:.1f}" y="{ay0+3:.1f}" font-size="9" fill="#555">x→front</text>')
    lines.append(f'<line x1="{ax0:.1f}" y1="{ay0:.1f}" x2="{ax0:.1f}" y2="{ay1:.1f}" '
                 f'stroke="#555" stroke-width="0.6"/>')
    lines.append(f'<text x="{ax0-6:.1f}" y="{ay1-2:.1f}" font-size="9" fill="#555">y↑</text>')

    # --- Slot extent annotations ---
    bslot_lbl_x, bslot_lbl_y = _pt(x_B, -8)
    lines.append(f'<text x="{bslot_lbl_x:.1f}" y="{bslot_lbl_y:.1f}" '
                 f'text-anchor="middle" font-size="8" fill="#8ecf8e">'
                 f'B-slot sw={sw} in x, sd={sd} in y</text>')

    kslot_lbl_x, kslot_lbl_y = _pt(-12, y_K)
    lines.append(f'<text x="{kslot_lbl_x:.1f}" y="{kslot_lbl_y:.1f}" '
                 f'text-anchor="end" font-size="8" fill="#8ecf8e">'
                 f'K-slot sd={sd} in x</text>')

    # --- B1 material vs slot annotation ---
    b1_mid_x, b1_mid_y = _pt((B1_x_lo + B1_x_hi)/2, H_r + 6)
    lines.append(f'<text x="{b1_mid_x:.1f}" y="{b1_mid_y:.1f}" '
                 f'text-anchor="middle" font-size="8" fill="#8ecf8e">'
                 f'B1 mat=[{B1_x_lo},{B1_x_hi}] slot accepts [{S_bslot_x_lo},{S_bslot_x_hi}]</text>')

    # --- Contact point label ---
    cpx, cpy = _pt(*P_bb)
    lines.append(f'<line x1="{cpx+5:.1f}" y1="{cpy-5:.1f}" '
                 f'x2="{cpx+50:.1f}" y2="{cpy-25:.1f}" stroke="#f0c060" stroke-width="0.8"/>')
    lines.append(f'<text x="{cpx+52:.1f}" y="{cpy-26:.1f}" font-size="9" fill="#f0c060">'
                 f'P_bb=V3: point contact (geometric)</text>')

    # --- Lip-front-face gap annotation ---
    p_bf_x, p_bf_y = _pt(*P_bf)
    v2_x, v2_y = _pt(*V["V2"])
    lines.append(f'<line x1="{p_bf_x:.1f}" y1="{p_bf_y:.1f}" '
                 f'x2="{v2_x:.1f}" y2="{v2_y:.1f}" '
                 f'stroke="#f06060" stroke-width="1" stroke-dasharray="4,2"/>')
    lines.append(f'<text x="{(p_bf_x+v2_x)/2+4:.1f}" y="{(p_bf_y+v2_y)/2:.1f}" '
                 f'font-size="8" fill="#f06060">'
                 f'P_bf clears lip top by {P_bf[1]-L:.2f}mm</text>')

    # --- Legend ---
    lx, ly = 580, 60
    items = [
        ("#c8a96e", "1.5", "none", "Side panel outline"),
        ("#8ecf8e", "1",   "3,2",  "Slot cutouts (B-slot, K-slot)"),
        ("#8ecf8e", "1.2", "none", "B1 assembled cross-section"),
        ("#cfae6e", "1.2", "none", "K1 assembled cross-section"),
        ("#8ab0e0", "1.5", "5,3",  "Phone cross-section"),
        ("#e08040", "2.5", "none", "Cradle lip surfaces"),
        ("#f0c060", "0",   "none", "Contact point P_bb (●)"),
        ("#f06060", "1",   "4,2",  "Lip-front gap (no contact)"),
    ]
    lines.append(f'<rect x="{lx-5}" y="{ly-15}" width="310" height="{len(items)*16+10}" '
                 f'fill="#100d09" stroke="#3a3028" stroke-width="1" rx="4"/>')
    for i, (col, sw_l, da, label) in enumerate(items):
        y_i = ly + i * 16
        da_attr = f'stroke-dasharray="{da}"' if da != "none" else ""
        lines.append(f'<line x1="{lx}" y1="{y_i}" x2="{lx+20}" y2="{y_i}" '
                     f'stroke="{col}" stroke-width="{sw_l}" {da_attr}/>')
        if col == "#f0c060" and sw_l == "0":
            lines.append(f'<circle cx="{lx+10}" cy="{y_i}" r="3" fill="#f0c060"/>')
        lines.append(f'<text x="{lx+25}" y="{y_i+4}" font-size="9" fill="#aaa">{label}</text>')

    lines.append('</svg>')
    return "\n".join(lines)

# ---------------------------------------------------------------------------
# Part 9 — Run everything and produce report
# ---------------------------------------------------------------------------

def main():
    report = []
    sep = "─" * 70

    report.append("OFFCUT GEOMETRY CHECK — WORKED EXAMPLE")
    report.append("Coordinate system: x=0 at rear, x=D=80 at front; y=0 at table.")
    report.append("Physical validation: NONE. No prototype. No stability inference.")
    report.append(sep)

    # --- Parameters ---
    report.append("PARAMETERS")
    report.append(f"  t={t}  c={c}  sw={sw}  sd={sd}  θ={theta_deg}°")
    report.append(f"  H={H}  D={D}  H_r={H_r}  L={L}")
    report.append(f"  W_p={W_p}  P_th={P_th}  W_i={W_i}  W_r={W_r}")
    report.append(f"  x_B={x_B}  y_K={y_K}  A={A:.3f}  A_L={A_L:.3f}")
    report.append(f"  B1 material x-span: [{B1_x_lo}, {B1_x_hi}]  (thickness t={t})")
    report.append(f"  S B-slot x-span:    [{S_bslot_x_lo}, {S_bslot_x_hi}]  (slot width sw={sw})")
    report.append(sep)

    # --- Collinearity ---
    report.append("COLLINEARITY CHECK (V1, V3, V4)")
    ok, cross = collinearity_check()
    report.append(f"  Cross-product of (V3-V1)×(V4-V1) = {cross:.8f}")
    report.append(f"  {'PASS: collinear within 1e-6' if ok else 'FAIL: not collinear'}")
    report.append(sep)

    # --- Side-panel vertices ---
    report.append("SIDE-PANEL POLYGON VERTICES (component-local, x=0 rear)")
    for name, (vx, vy) in V.items():
        report.append(f"  {name} = ({vx:.4f}, {vy:.4f})")
    report.append(f"  B-slot: x∈[{BSLOT_S['x_lo']},{BSLOT_S['x_hi']}]  "
                  f"y∈[{BSLOT_S['y_lo']},{BSLOT_S['y_hi']}]  (opens from y=0)")
    report.append(f"  K-slot: x∈[{KSLOT_S['x_lo']},{KSLOT_S['x_hi']}]  "
                  f"y∈[{KSLOT_S['y_lo']:.2f},{KSLOT_S['y_hi']:.2f}]  (opens from x=0)")
    report.append(sep)

    # --- Phone corners ---
    report.append("PHONE CROSS-SECTION CORNERS (x-y side view, mm)")
    for name, (cx, cy) in PHONE_CORNERS.items():
        report.append(f"  {name} = ({cx:.4f}, {cy:.4f})")
    report.append(f"  face_dir  = ({face_dir[0]:.4f}, {face_dir[1]:.4f})")
    report.append(f"  thick_dir = ({thick_dir[0]:.4f}, {thick_dir[1]:.4f})")
    report.append(f"  P_bf.y = {P_bf[1]:.4f};  lip top at y=L={L}")
    report.append(f"  P_bf clears lip top by {P_bf[1]-L:.4f} mm")
    report.append(f"  Lip front face (x={D}, y∈[0,{L}]) does NOT contact P_bf")
    report.append(sep)

    # --- Contact surfaces ---
    report.append("CONTACT SURFACES (geometric; no friction inference)")
    report.append(f"  1. P_bb=V3=({P_bb[0]:.2f},{P_bb[1]:.2f}): point contact on lip surface.")
    report.append(f"     Geometric block against downward motion along angled face.")
    report.append(f"  2. Phone back face on angled panel edge: geometric block into panel.")
    report.append(f"  3. Lip front face (x={D}, y∈[0,{L}]): NO contact with phone.")
    report.append(f"     Forward sliding (increasing x) is NOT geometrically blocked.")
    report.append(f"     Resistance to forward sliding is force-balance / friction dependent.")
    report.append(sep)

    # --- Lateral contact ---
    report.append("LATERAL CONTACT (z-direction, front view)")
    lat = lateral_contact_check()
    report.append(f"  Phone z-span: [{lat['phone_z'][0]}, {lat['phone_z'][1]}]")
    report.append(f"  S1 z-span:    [{lat['S1_z'][0]}, {lat['S1_z'][1]}]")
    report.append(f"  S2 z-span:    [{lat['S2_z'][0]}, {lat['S2_z'][1]}]")
    report.append(f"  S1 contact interval: {lat['S1_contact_interval']}  "
                  f"width = {lat['S1_contact_width']} mm")
    report.append(f"  S2 contact interval: {lat['S2_contact_interval']}  "
                  f"width = {lat['S2_contact_width']} mm")
    report.append(f"  Contact width capped at t={t} mm per side.")
    report.append(f"  {lat['note']}")
    report.append(sep)

    if not SHAPELY_OK:
        report.append("SHAPELY NOT AVAILABLE — intersection checks skipped.")
        report.append(sep)
    else:
        # --- Assembled intersections ---
        report.append("ASSEMBLED SOLID INTERSECTION CHECKS")
        report.append("  (positive-area = COLLISION; boundary-only or none = no collision at sample)")
        inter_results, err = check_assembled_intersections()
        if err:
            report.append(f"  Error: {err}")
        else:
            prev_pair = None
            for r in inter_results:
                if r.pair != prev_pair:
                    report.append(f"\n  Pair: {r.pair}")
                    prev_pair = r.pair
                status = "COLLISION" if r.positive_area else \
                         ("BOUNDARY" if r.boundary_only else "clear")
                report.append(f"    z={r.z_sample:5.2f}  area={r.area:9.4f}  {status:10s}  {r.note}")
        report.append(sep)

        # --- B1 from above ---
        report.append("B1 INSERTION PATH — FROM ABOVE (−y direction) [SUSPECTED COLLISION]")
        report.append("  B1 descends from y_bottom=H_r=24 to y_bottom=0.")
        above_results = check_b1_insertion_from_above(n_steps=12)
        any_collision = False
        for r in above_results:
            status = "COLLISION" if r.collision else "no collision at sample"
            if r.collision:
                any_collision = True
                report.append(f"  step={r.step:2d} y_offset={r.y_or_x:5.1f}  {r.z_sample:.1f}  "
                               f"area={r.area:.4f}  *** {status} ***  {r.note}")
        if not any_collision:
            report.append("  No collisions detected at sampled positions.")
            report.append("  NOTE: discrete sampling — does not prove continuous collision-free path.")
        else:
            report.append("  NOTE: discrete sampling — collision detected, exact entry point not determined.")
        report.append(sep)

        # --- B1 from below ---
        report.append("B1 INSERTION PATH — FROM BELOW (+y direction) [ALTERNATIVE]")
        report.append("  B1 rises from y_bottom=−H_r=−24 to y_bottom=0.")
        below_results = check_b1_insertion_from_below(n_steps=12)
        any_collision = False
        for r in below_results:
            status = "COLLISION" if r.collision else "no collision at sample"
            if r.collision:
                any_collision = True
                report.append(f"  step={r.step:2d} y_bottom={r.y_or_x-H_r:5.1f}  {r.z_sample:.1f}  "
                               f"area={r.area:.4f}  *** {status} ***  {r.note}")
        if not any_collision:
            report.append("  No collisions detected at sampled positions.")
            report.append("  NOTE: discrete sampling — does not prove continuous collision-free path.")
        else:
            report.append("  NOTE: discrete sampling — collision detected.")
        report.append(sep)

        # --- K1 insertion ---
        report.append("K1 INSERTION PATH — FROM REAR (+x direction)")
        report.append("  K1 slides from x_front=0 to x_front=H_r=24.")
        k1_results = check_k1_insertion(n_steps=12)
        any_collision = False
        for r in k1_results:
            status = "COLLISION" if r.collision else "no collision at sample"
            if r.collision:
                any_collision = True
                report.append(f"  step={r.step:2d} x_front={r.y_or_x:5.1f}  {r.z_sample:.1f}  "
                               f"area={r.area:.4f}  *** {status} ***  {r.note}")
        if not any_collision:
            report.append("  No collisions detected at sampled positions.")
            report.append("  NOTE: discrete sampling — does not prove continuous collision-free path.")
        else:
            report.append("  NOTE: discrete sampling — collision detected.")
        report.append(sep)

    # --- SVG ---
    svg_path = "d:/offcut/geometry_check/check_geometry.svg"
    svg_content = generate_svg()
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(svg_content)
    report.append(f"SVG written to: {svg_path}")
    report.append(sep)

    full_report = "\n".join(report)
    print(full_report)

    report_path = "d:/offcut/geometry_check/check_report.txt"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(full_report)
    print(f"Report written to: {report_path}")


if __name__ == "__main__":
    main()
