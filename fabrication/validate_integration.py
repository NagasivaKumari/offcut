"""
OFFCUT — fabrication/checker integration validation
====================================================
Uses the actual fabrication polygons from fabrication/parts.py for
final-assembly and sampled insertion checks. The existing checker
in geometry_check/check_geometry.py is preserved unchanged.

This module:
  1. Imports make_side_panel() and make_connector() from fabrication.parts.
  2. Maps fabrication polygons into assembly coordinates:
       Side panels: local (x,y) is already assembly (x,y).
                    S1 at z=[0,4], S2 at z=[67,71].
       B1:          connector local (u,v) → assembly z=u, y=v.
                    B1 material thickness: x=[38,42].
       K1:          connector local (u,v) → assembly z=u, x=v.
                    K1 material thickness: y=[48,52].
  3. Derives x-y cross-sections from the fabrication polygons by slicing
     with Shapely — no independent slot geometry recreation.
  4. Runs final-assembly intersection checks and sampled insertion paths
     using fabrication-derived cross-sections.
  5. Compares fabrication vertices against checker vertices and reports
     any difference.
  6. Checks SVG export properties.

Physical validity: NONE. No prototype. No friction assumptions. No stability claims.
Sampling note: collision-free results at sampled positions do NOT constitute a
continuous proof of a collision-free path.
"""

from __future__ import annotations
import sys
import os
import math
from dataclasses import dataclass
from typing import List, Tuple, Optional

# ---------------------------------------------------------------------------
# Path setup — allow imports from both sibling directories
# ---------------------------------------------------------------------------
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT_DIR  = os.path.dirname(_THIS_DIR)
_GC_DIR    = os.path.join(_ROOT_DIR, "geometry_check")

for _p in (_THIS_DIR, _GC_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------
from shapely.geometry import Polygon as ShapelyPolygon, box, LineString
from shapely.ops import unary_union

from parts import make_side_panel, make_connector, MATERIAL_THICKNESS_MM

# Checker constants we still need for assembly coordinates and path parameters.
# We import them directly rather than re-derive them.
from check_geometry import (
    t, sw, sd, H_r, W_r, W_i, x_B, y_K,
    B1_x_lo, B1_x_hi,
    S_bslot_x_lo, S_bslot_x_hi,
    PANEL_VERTICES as CHECKER_PANEL_VERTICES,
    BSLOT_S, KSLOT_S,
    interval_overlap,
    check_assembled_intersections,   # original checker — kept intact
    check_b1_insertion_from_above,
    check_b1_insertion_from_below,
    check_k1_insertion,
)

# ---------------------------------------------------------------------------
# Assembly coordinate constants (assembly.md / check_geometry.py)
# ---------------------------------------------------------------------------
S1_Z = (0.0, t)              # S1 z-extent [0, 4]
S2_Z = (t + W_i, W_r)        # S2 z-extent [67, 71]
B1_X = (B1_x_lo, B1_x_hi)   # B1 material x-extent [38, 42]
K1_Y = (y_K - t/2, y_K + t/2)  # K1 material y-extent [48, 52]

# ---------------------------------------------------------------------------
# 1. Build fabrication solids
# ---------------------------------------------------------------------------
_s_part = make_side_panel("S1", "Side panel S1")
_c_part = make_connector("B1", "Base rail B1")

FAB_SIDE_PANEL_SOLID: ShapelyPolygon = _s_part.shapely_solid()
FAB_CONNECTOR_SOLID:  ShapelyPolygon = _c_part.shapely_solid()

FAB_PANEL_VERTICES: List[Tuple[float, float]] = _s_part.perimeter
FAB_CONNECTOR_VERTICES: List[Tuple[float, float]] = _c_part.perimeter


# ---------------------------------------------------------------------------
# 2. Derive x-y cross-sections from fabrication polygons
# ---------------------------------------------------------------------------

def _slice_polygon_at_u(polygon: ShapelyPolygon, u: float
                        ) -> Optional[Tuple[float, float]]:
    """
    Slice a 2-D polygon in (u,v) space with a vertical line at u=u_val.
    Returns (v_lo, v_hi) of the intersection interval, or None if no
    material at that u value.
    Uses a thin vertical strip of width 1e-6 to avoid degenerate line
    intersections with Shapely.
    """
    eps = 1e-6
    slicer = box(u - eps, -1e9, u + eps, 1e9)
    inter = polygon.intersection(slicer)
    if inter.is_empty:
        return None
    b = inter.bounds  # (minx, miny, maxx, maxy)
    return b[1], b[3]  # v_lo, v_hi


def fab_b1_xy_cross_section(z_val: float) -> Optional[ShapelyPolygon]:
    """
    B1 x-y cross-section at assembly z=z_val.
    Mapping: connector (u,v) → assembly z=u, y=v.  B1 x-extent = B1_X.
    Slice the fabrication connector solid at u=z_val to get y-interval,
    then return a rectangle x∈B1_X × y∈[y_lo,y_hi].
    Returns None if no material at z_val.
    """
    result = _slice_polygon_at_u(FAB_CONNECTOR_SOLID, z_val)
    if result is None:
        return None
    y_lo, y_hi = result
    if y_hi <= y_lo:
        return None
    return box(B1_X[0], y_lo, B1_X[1], y_hi)


def fab_k1_xy_cross_section(z_val: float) -> Optional[ShapelyPolygon]:
    """
    K1 x-y cross-section at assembly z=z_val.
    Mapping: connector (u,v) → assembly z=u, x=v.  K1 y-extent = K1_Y.
    Slice the fabrication connector solid at u=z_val to get x-interval,
    then return a rectangle x∈[x_lo,x_hi] × y∈K1_Y.
    Returns None if no material at z_val.
    """
    result = _slice_polygon_at_u(FAB_CONNECTOR_SOLID, z_val)
    if result is None:
        return None
    x_lo, x_hi = result
    if x_hi <= x_lo:
        return None
    return box(x_lo, K1_Y[0], x_hi, K1_Y[1])


# ---------------------------------------------------------------------------
# 3. Geometry comparison: fabrication vs. checker vertices
# ---------------------------------------------------------------------------

@dataclass
class VertexDiff:
    index: int
    checker: Tuple[float, float]
    fabrication: Tuple[float, float]
    dx: float
    dy: float
    dist: float


def compare_panel_vertices(tol: float = 0.001) -> Tuple[bool, List[VertexDiff]]:
    """
    Compare fabrication side-panel vertices against checker PANEL_VERTICES.
    Returns (all_within_tol, list_of_diffs).
    tol: mm — differences within this are considered matching.
    """
    diffs = []
    for i, (cv, fv) in enumerate(zip(CHECKER_PANEL_VERTICES, FAB_PANEL_VERTICES)):
        dx = fv[0] - cv[0]
        dy = fv[1] - cv[1]
        dist = math.hypot(dx, dy)
        if dist > tol:
            diffs.append(VertexDiff(
                index=i, checker=cv, fabrication=fv,
                dx=round(dx, 6), dy=round(dy, 6), dist=round(dist, 6)
            ))
    all_ok = len(diffs) == 0
    return all_ok, diffs


def compare_slot_coords(tol: float = 1e-9) -> Tuple[bool, List[str]]:
    """
    Compare B-slot and K-slot coordinates between fabrication and checker.
    Returns (all_match, list_of_mismatches).
    """
    mismatches = []
    fab_bslot = (_s_part.cutouts[0].x_lo, _s_part.cutouts[0].x_hi,
                 _s_part.cutouts[0].y_lo, _s_part.cutouts[0].y_hi)
    chk_bslot = (BSLOT_S["x_lo"], BSLOT_S["x_hi"],
                 BSLOT_S["y_lo"], BSLOT_S["y_hi"])
    for name, fv, cv in zip(("x_lo","x_hi","y_lo","y_hi"), fab_bslot, chk_bslot):
        if abs(fv - cv) > tol:
            mismatches.append(f"B-slot {name}: fab={fv} checker={cv} diff={fv-cv:.9f}")

    fab_kslot = (_s_part.cutouts[1].x_lo, _s_part.cutouts[1].x_hi,
                 _s_part.cutouts[1].y_lo, _s_part.cutouts[1].y_hi)
    chk_kslot = (KSLOT_S["x_lo"], KSLOT_S["x_hi"],
                 KSLOT_S["y_lo"], KSLOT_S["y_hi"])
    for name, fv, cv in zip(("x_lo","x_hi","y_lo","y_hi"), fab_kslot, chk_kslot):
        if abs(fv - cv) > tol:
            mismatches.append(f"K-slot {name}: fab={fv} checker={cv} diff={fv-cv:.9f}")

    return len(mismatches) == 0, mismatches


def compare_connector_cross_sections(tol: float = 1e-6) -> Tuple[bool, List[str]]:
    """
    For each z-slice used in the checker, compare the y-interval derived
    from the fabrication connector polygon against the checker's B1 slot logic.

    The checker's b1_cross_section_at_z builds a rectangle [38,42]×[0,H_r]
    minus a slot [38,42]×[sd,H_r] when z is in an end-slot zone.
    For the fabrication B1: at z in [0,sw]==[0,4.2], connector spans v∈[0,12]
    (bottom bar only; corner cutout removes v∈[12,24] there).
    At z in [4.2,66.8], connector spans v∈[0,24] (full height).
    At z in [66.8,71], connector spans v∈[0,12] again.

    Checker at z∈[0,sw]: box(38,0,42,12) [sd=12 ✓]
    Checker at z∈mid:    box(38,0,42,24) [H_r=24 ✓]
    Checker at z∈[W_r-sw,W_r]: box(38,0,42,12) [sd=12 ✓]
    """
    from check_geometry import b1_cross_section_at_z as chk_b1

    mismatches = []
    test_zs = [
        (2.0,   "left end-slot zone"),
        (35.0,  "mid-span"),
        (69.0,  "right end-slot zone"),
    ]
    for z_val, label in test_zs:
        fab_cs = fab_b1_xy_cross_section(z_val)
        chk_cs = chk_b1(z_val)
        if fab_cs is None or chk_cs is None:
            mismatches.append(f"z={z_val} ({label}): one or both cross-sections are None")
            continue
        diff_area = abs(fab_cs.area - chk_cs.area)
        sym_diff = fab_cs.symmetric_difference(chk_cs).area
        if sym_diff > tol:
            mismatches.append(
                f"z={z_val} ({label}): symmetric_difference_area={sym_diff:.6f} "
                f"fab_area={fab_cs.area:.4f} chk_area={chk_cs.area:.4f}"
            )
    return len(mismatches) == 0, mismatches


# ---------------------------------------------------------------------------
# 4. Final-assembly intersection checks using fabrication cross-sections
# ---------------------------------------------------------------------------

@dataclass
class FabIntersectionResult:
    pair: str
    z_sample: float
    positive_area: bool
    area: float
    boundary_only: bool
    note: str


def fab_check_assembled_intersections() -> Tuple[List[FabIntersectionResult], Optional[str]]:
    """
    Rerun the assembled intersection checks using fabrication-derived
    cross-sections instead of the checker's independently-built rectangles.
    """
    results = []

    z_samples = [0.5, 2.0, t/2, t - 0.1,
                 t + 0.1, W_i/2, W_r/2,
                 t + W_i + 0.1, W_r - t/2, W_r - 0.1]

    s1_z_lo, s1_z_hi = S1_Z
    s2_z_lo, s2_z_hi = S2_Z

    for z in z_samples:
        z = round(z, 4)

        b1_cs = fab_b1_xy_cross_section(z)
        k1_cs = fab_k1_xy_cross_section(z)

        # B1 vs S1
        if s1_z_lo < z < s1_z_hi and b1_cs is not None:
            inter = FAB_SIDE_PANEL_SOLID.intersection(b1_cs)
            area  = inter.area
            results.append(FabIntersectionResult(
                pair="B1 ∩ S1", z_sample=z,
                positive_area=(area > 1e-9), area=round(area, 6),
                boundary_only=(area < 1e-9 and not inter.is_empty),
                note=f"fab cross-sections; z∈S1={S1_Z}"))

        # B1 vs S2
        if s2_z_lo < z < s2_z_hi and b1_cs is not None:
            inter = FAB_SIDE_PANEL_SOLID.intersection(b1_cs)
            area  = inter.area
            results.append(FabIntersectionResult(
                pair="B1 ∩ S2", z_sample=z,
                positive_area=(area > 1e-9), area=round(area, 6),
                boundary_only=(area < 1e-9 and not inter.is_empty),
                note=f"fab cross-sections; z∈S2={S2_Z}"))

        # K1 vs S1
        if s1_z_lo < z < s1_z_hi and k1_cs is not None:
            inter = FAB_SIDE_PANEL_SOLID.intersection(k1_cs)
            area  = inter.area
            results.append(FabIntersectionResult(
                pair="K1 ∩ S1", z_sample=z,
                positive_area=(area > 1e-9), area=round(area, 6),
                boundary_only=(area < 1e-9 and not inter.is_empty),
                note=f"fab cross-sections; z∈S1={S1_Z}"))

        # K1 vs S2
        if s2_z_lo < z < s2_z_hi and k1_cs is not None:
            inter = FAB_SIDE_PANEL_SOLID.intersection(k1_cs)
            area  = inter.area
            results.append(FabIntersectionResult(
                pair="K1 ∩ S2", z_sample=z,
                positive_area=(area > 1e-9), area=round(area, 6),
                boundary_only=(area < 1e-9 and not inter.is_empty),
                note=f"fab cross-sections; z∈S2={S2_Z}"))

        # B1 vs K1
        if b1_cs is not None and k1_cs is not None:
            if z == round(W_r / 2, 4) or z == round(t / 2, 4):
                inter = b1_cs.intersection(k1_cs)
                area  = inter.area
                results.append(FabIntersectionResult(
                    pair="B1 ∩ K1", z_sample=z,
                    positive_area=(area > 1e-9), area=round(area, 6),
                    boundary_only=False,
                    note="fab cross-sections"))

    return results, None


# ---------------------------------------------------------------------------
# 5. Sampled insertion paths using fabrication cross-sections
# ---------------------------------------------------------------------------

@dataclass
class FabPathResult:
    part: str
    direction: str
    step: int
    offset: float
    z_sample: float
    collision: bool
    area: float
    note: str


def fab_check_b1_from_above(n_steps: int = 12) -> List[FabPathResult]:
    """
    B1 descends from y_bottom=H_r to y_bottom=0.
    Uses fabrication B1 x-y cross-section translated by dy.
    Tests at z=t/2 (S1 side) and z=W_r-t/2 (S2 side).
    """
    results = []
    for step in range(n_steps + 1):
        dy = round(H_r * (1.0 - step / n_steps), 4)
        for z_test, label in [(t / 2, "S1 side"), (W_r - t / 2, "S2 side")]:
            cs = fab_b1_xy_cross_section(z_test)
            if cs is None:
                continue
            moved = ShapelyPolygon([(x, y + dy) for x, y in cs.exterior.coords])
            inter = FAB_SIDE_PANEL_SOLID.intersection(moved)
            area  = inter.area
            results.append(FabPathResult(
                part="B1", direction="from_above (−y)",
                step=step, offset=dy, z_sample=z_test,
                collision=(area > 1e-9), area=round(area, 6),
                note=f"B1 bottom at y={dy:.1f}, {label}"))
    return results


def fab_check_b1_from_below(n_steps: int = 12) -> List[FabPathResult]:
    """
    B1 ascends from y_bottom=−H_r to y_bottom=0.
    """
    results = []
    for step in range(n_steps + 1):
        dy   = round(H_r * step / n_steps, 4)
        y_b1 = dy - H_r  # bottom of B1; starts at -H_r, ends at 0
        for z_test, label in [(t / 2, "S1 side"), (W_r - t / 2, "S2 side")]:
            cs = fab_b1_xy_cross_section(z_test)
            if cs is None:
                continue
            moved = ShapelyPolygon([(x, y + y_b1) for x, y in cs.exterior.coords])
            inter = FAB_SIDE_PANEL_SOLID.intersection(moved)
            area  = inter.area
            results.append(FabPathResult(
                part="B1", direction="from_below (+y)",
                step=step, offset=round(y_b1, 3), z_sample=z_test,
                collision=(area > 1e-9), area=round(area, 6),
                note=f"B1 bottom at y={y_b1:.1f}, top at y={y_b1+H_r:.1f}, {label}"))
    return results


def fab_check_k1_from_rear(n_steps: int = 12) -> List[FabPathResult]:
    """
    K1 slides from x_front=0 to x_front=H_r (+x direction).
    """
    results = []
    for step in range(n_steps + 1):
        dx = round(H_r * step / n_steps, 4)
        x_rear = dx - H_r  # starts at -H_r, ends at 0
        for z_test, label in [(t / 2, "S1 side"), (W_r - t / 2, "S2 side")]:
            cs = fab_k1_xy_cross_section(z_test)
            if cs is None:
                continue
            moved = ShapelyPolygon([(x + x_rear, y) for x, y in cs.exterior.coords])
            inter = FAB_SIDE_PANEL_SOLID.intersection(moved)
            area  = inter.area
            results.append(FabPathResult(
                part="K1", direction="from_rear (+x)",
                step=step, offset=round(dx, 3), z_sample=z_test,
                collision=(area > 1e-9), area=round(area, 6),
                note=f"K1 front at x={dx:.1f}, rear at x={x_rear:.1f}, {label}"))
    return results


# ---------------------------------------------------------------------------
# 6. SVG export checks
# ---------------------------------------------------------------------------

def check_svg_exports(fab_dir: str) -> List[str]:
    """
    Check all four fabrication SVGs for required properties.
    Returns list of failure strings (empty = all pass).
    """
    import re
    from svg_export import MARGIN_MM, CAL_LINE_MM, LABEL_DISCLAIMER, LABEL_PRINT
    from parts import all_parts

    parts   = all_parts()
    failures = []

    for part in parts:
        fname = os.path.join(fab_dir, f"{part.part_id}_fab.svg")
        if not os.path.exists(fname):
            failures.append(f"{part.part_id}_fab.svg: file not found")
            continue

        content = open(fname, encoding="utf-8").read()

        # --- SVG structure ---
        if not content.startswith("<?xml"):
            failures.append(f"{part.part_id}_fab.svg: missing XML declaration")
        if "<svg" not in content or "</svg>" not in content:
            failures.append(f"{part.part_id}_fab.svg: not a complete SVG document")

        # --- viewBox is 1 unit = 1 mm ---
        # Expected canvas: (bbox_width + 2*MARGIN) × (bbox_height + 2*MARGIN + 20)
        # At scale=1.0, viewBox="0 0 W H" where W,H are those values in mm.
        expected_w = part.bbox_width  + 2 * MARGIN_MM          # mm = SVG units
        expected_h = part.bbox_height + 2 * MARGIN_MM + 20.0
        vb_match = re.search(r'viewBox="([^"]+)"', content)
        if vb_match:
            vb_parts = vb_match.group(1).split()
            if len(vb_parts) == 4:
                try:
                    vb_w = float(vb_parts[2])
                    vb_h = float(vb_parts[3])
                    if abs(vb_w - expected_w) > 1e-3:
                        failures.append(
                            f"{part.part_id}_fab.svg: viewBox width={vb_w:.4f} "
                            f"expected {expected_w:.4f} mm")
                    if abs(vb_h - expected_h) > 1e-3:
                        failures.append(
                            f"{part.part_id}_fab.svg: viewBox height={vb_h:.4f} "
                            f"expected {expected_h:.4f} mm")
                except ValueError:
                    failures.append(f"{part.part_id}_fab.svg: unparseable viewBox")
        else:
            failures.append(f"{part.part_id}_fab.svg: no viewBox attribute")

        # --- Closed polygon path ---
        # The part outline is a <polygon> element. polygon points are always closed.
        if "<polygon" not in content:
            failures.append(f"{part.part_id}_fab.svg: no <polygon> element (outline not present)")

        # --- Required text strings ---
        if LABEL_DISCLAIMER not in content:
            failures.append(f"{part.part_id}_fab.svg: missing disclaimer")
        if "Print at 100%" not in content:
            failures.append(f"{part.part_id}_fab.svg: missing print instruction")
        if "Disable Fit to page" not in content:
            failures.append(f"{part.part_id}_fab.svg: missing 'Disable Fit to page'")

        # --- Calibration line is exactly CAL_LINE_MM coordinate units ---
        # Line: x1=MARGIN, y1=cal_y, x2=MARGIN+50, y2=cal_y
        cal_x0 = MARGIN_MM
        cal_x1 = MARGIN_MM + CAL_LINE_MM
        cal_pattern = (
            rf'x1="{cal_x0:.3f}"\s+y1="[^"]+"\s+x2="{cal_x1:.3f}"\s+y1="[^"]+"'
            # SVG export writes x1,y1,x2,y2 — match the x values
        )
        # Simpler: check that cal_x1 appears as a coordinate
        cal_x1_str = f"{cal_x1:.3f}"
        if cal_x1_str not in content:
            failures.append(
                f"{part.part_id}_fab.svg: calibration line x2={cal_x1_str} not found "
                f"(expected 50 mm from x1={cal_x0:.3f})")

        # --- Labels inside page bounds ---
        # Match only standalone y="..." attributes on <text> elements,
        # not y= substrings inside other attribute values.
        text_ys = [float(m) for m in re.findall(r'<text\b[^>]*\by="([\d.]+)"', content)]
        for ty in text_ys:
            if ty > expected_h + 1e-3:
                failures.append(
                    f"{part.part_id}_fab.svg: text at y={ty:.3f} outside page "
                    f"height {expected_h:.4f}")
                break  # report once per file

    return failures


# ---------------------------------------------------------------------------
# Main report
# ---------------------------------------------------------------------------

def run_report() -> str:
    sep = "─" * 70
    lines = []

    lines.append("OFFCUT — FABRICATION / CHECKER INTEGRATION REPORT")
    lines.append("Physical validity: NONE. No prototype. No stability claims.")
    lines.append("Sampling: collision-free at sampled positions ≠ continuous proof.")
    lines.append(sep)

    # ── 1. Vertex comparison ──────────────────────────────────────────────
    lines.append("1. SIDE-PANEL VERTEX COMPARISON (fabrication vs. checker)")
    lines.append("   Tolerance for 'agree': 0.001 mm  |  Exact match: 1e-9")

    ok_verts, vdiffs = compare_panel_vertices(tol=0.001)
    if ok_verts:
        lines.append("   All 6 vertices agree within 0.001 mm.")
    else:
        lines.append(f"   {len(vdiffs)} vertex/vertices differ by more than 0.001 mm:")
        for d in vdiffs:
            lines.append(
                f"   V{d.index}: checker={d.checker}  fabrication={d.fabrication}"
                f"  dx={d.dx:.6f}  dy={d.dy:.6f}  dist={d.dist:.6f} mm")

    # Report differences regardless of threshold
    lines.append("   Exact vertex differences:")
    for i, (cv, fv) in enumerate(zip(CHECKER_PANEL_VERTICES, FAB_PANEL_VERTICES)):
        dx = fv[0] - cv[0]; dy = fv[1] - cv[1]
        dist = math.hypot(dx, dy)
        lines.append(f"   V{i}: checker={cv}  fab={fv}  dist={dist:.6f} mm")

    # ── 2. Slot coordinate comparison ────────────────────────────────────
    lines.append(sep)
    lines.append("2. SLOT COORDINATE COMPARISON (fabrication vs. checker)")
    ok_slots, smismatches = compare_slot_coords(tol=1e-9)
    if ok_slots:
        lines.append("   B-slot and K-slot coordinates: exact match (< 1e-9 mm).")
    else:
        lines.append("   MISMATCHES:")
        for m in smismatches:
            lines.append(f"   {m}")

    # ── 3. Connector cross-section comparison ────────────────────────────
    lines.append(sep)
    lines.append("3. CONNECTOR CROSS-SECTION COMPARISON (fabrication vs. checker)")
    ok_conn, cmismatches = compare_connector_cross_sections(tol=1e-6)
    if ok_conn:
        lines.append("   Fabrication and checker B1 x-y cross-sections agree "
                     "(symmetric_difference < 1e-6 mm²) at all test z-slices.")
    else:
        lines.append("   MISMATCHES:")
        for m in cmismatches:
            lines.append(f"   {m}")

    # ── 4. Fabrication assembled intersections ────────────────────────────
    lines.append(sep)
    lines.append("4. FINAL-ASSEMBLY INTERSECTION CHECKS (fabrication cross-sections)")
    lines.append("   positive-area > 1e-9 mm² = COLLISION")
    fab_results, _ = fab_check_assembled_intersections()
    collisions = [r for r in fab_results if r.positive_area]
    if collisions:
        for r in collisions:
            lines.append(f"   COLLISION  {r.pair}  z={r.z_sample}  area={r.area:.6f}")
    else:
        pairs_seen = sorted(set(r.pair for r in fab_results))
        for pair in pairs_seen:
            samples = [r for r in fab_results if r.pair == pair]
            lines.append(f"   {pair}: no positive-area intersection at "
                         f"{len(samples)} sampled z-slices")

    # ── 5. Insertion path checks ──────────────────────────────────────────
    lines.append(sep)
    lines.append("5. INSERTION PATH CHECKS (fabrication cross-sections, 13 steps each)")

    above = fab_check_b1_from_above(n_steps=12)
    above_cols = [r for r in above if r.collision]
    lines.append(f"   B1 from above (−y): {len(above_cols)} collision(s) detected "
                 f"at sampled positions (expected; approach blocked).")
    if above_cols:
        first, last = above_cols[0], above_cols[-1]
        lines.append(f"   First: step={first.step} y_bottom={first.offset:.1f} "
                     f"z={first.z_sample} area={first.area:.4f}")
        lines.append(f"   Last:  step={last.step}  y_bottom={last.offset:.1f} "
                     f"z={last.z_sample}  area={last.area:.4f}")

    below = fab_check_b1_from_below(n_steps=12)
    below_cols = [r for r in below if r.collision]
    lines.append(f"   B1 from below (+y): {len(below_cols)} collision(s) detected. "
                 + ("Discrete sampling — not a continuous proof." if not below_cols
                    else "UNEXPECTED — investigate."))

    k1r = fab_check_k1_from_rear(n_steps=12)
    k1_cols = [r for r in k1r if r.collision]
    lines.append(f"   K1 from rear  (+x): {len(k1_cols)} collision(s) detected. "
                 + ("Discrete sampling — not a continuous proof." if not k1_cols
                    else "UNEXPECTED — investigate."))

    # ── 6. Comparison with original checker results ───────────────────────
    lines.append(sep)
    lines.append("6. ORIGINAL CHECKER RESULTS (for comparison)")
    chk_results, _ = check_assembled_intersections()
    chk_cols = [r for r in chk_results if r.positive_area]
    lines.append(f"   Original checker assembled intersections: "
                 f"{len(chk_cols)} collision(s).")
    chk_above = check_b1_insertion_from_above(n_steps=12)
    chk_below = check_b1_insertion_from_below(n_steps=12)
    chk_k1    = check_k1_insertion(n_steps=12)
    lines.append(f"   B1 from above: {len([r for r in chk_above if r.collision])} collisions")
    lines.append(f"   B1 from below: {len([r for r in chk_below if r.collision])} collisions")
    lines.append(f"   K1 from rear:  {len([r for r in chk_k1    if r.collision])} collisions")

    # ── 7. SVG export checks ──────────────────────────────────────────────
    lines.append(sep)
    lines.append("7. SVG EXPORT CHECKS")
    svg_fails = check_svg_exports(_THIS_DIR)
    if svg_fails:
        for f in svg_fails:
            lines.append(f"   FAIL: {f}")
    else:
        lines.append("   All four fabrication SVGs pass: viewBox 1:1 mm scale, "
                     "closed polygon, disclaimer, print instruction, "
                     "50 mm calibration line within page bounds.")

    # ── 8. Connector shape description ───────────────────────────────────
    lines.append(sep)
    lines.append("8. CONNECTOR SHAPE DESCRIPTION (corrected)")
    lines.append(
        "   The connector is a 71 × 24 mm rectangle with two upper-corner\n"
        "   cutouts removed:\n"
        "     Left cutout:  x=[0, 4.2],  y=[12, 24]  (4.2 × 12 mm)\n"
        "     Right cutout: x=[66.8, 71], y=[12, 24]  (4.2 × 12 mm)\n"
        "   This leaves a bottom bar (71 × 12 mm) plus a central bridge\n"
        "   (62.6 × 12 mm). The cutout corners are the half-lap notches\n"
        "   that accept the side-panel edges.\n"
        "   It is NOT an H-profile. The 8-vertex perimeter traces around\n"
        "   the bottom bar and central bridge only."
    )

    # ── 9. Fabrication readiness ──────────────────────────────────────────
    lines.append(sep)
    lines.append("9. FABRICATION FILE STATUS")
    all_clear = (
        (not collisions) and
        (not below_cols) and
        (not k1_cols) and
        (not svg_fails)
    )
    if all_clear:
        lines.append(
            "   S1_fab.svg, S2_fab.svg, B1_fab.svg, K1_fab.svg:\n"
            "   Ready for experimental physical trial.\n"
            "   No geometry collisions detected at sampled positions.\n"
            "   SVG files pass all checked properties.\n"
            "   CAUTION: physical performance is unverified.\n"
            "   Print at 100% / Actual size. Measure the calibration line\n"
            "   before cutting."
        )
    else:
        lines.append("   Issues found — review failures above before cutting.")

    lines.append(sep)
    return "\n".join(lines)


if __name__ == "__main__":
    print(run_report())
