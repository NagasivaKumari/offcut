"""
Shape-aware placement (v2)
==========================
Places the real part outlines (perimeter polygons from ``fabrication/parts.py``)
onto one or more rectangular sheets.

Method: greedy bottom-left search.
  - Parts are sorted by bounding-box area, largest first.
  - Each part tries the sheets in order and is put on the first sheet where a
    position exists. Four rotations (0, 90, 180, 270 degrees CCW) are tried.
  - Candidate positions come from a grid (1 to 10 mm, 1/100 of the sheet)
    plus positions next to the edges and vertices of parts already on the
    sheet. The lowest (y, then x) valid candidate wins.
  - A candidate is valid when its bounding box lies inside the sheet minus
    the edge margin and the exact Shapely distance from its cut outline
    (perimeter minus slots) to every placed outline is at least the clearance.
    Candidates are tested row by row with vectorised Shapely calls.

Limits (stated plainly):
  - This is a heuristic. It is NOT optimal nesting and may reject a layout
    that a better algorithm would find.
  - Only the four right-angle rotations are searched.
  - Candidate positions are discrete; slightly tighter packings may exist.
  - Only the rotations allowed in ``PlanSettings.rotations`` are searched.
  - Every result is re-checked by ``validation.validate_layout``, which shares
    no code with this module. ``success`` requires that validation passes.
  - ``place_design(..., layout_extras=False)`` skips two derived outputs, the
    offcut suggestions and the unused-region polygons of each sheet, which
    are then empty lists. Placement, validation, parts placed, part area and
    utilisation are computed exactly as with the default. Only callers that
    need a verdict and never show those outputs (the ideas search) use it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import shapely
from shapely.geometry import Polygon, box
from shapely.ops import unary_union
from shapely import affinity

from . import _FAB_DIR  # noqa: F401
from parts import Part

from .models import (
    MaterialIn, Offcut, PlacedPartV2, PlacementResultV2, PlanSettings, Region, SheetInfo,
)
from .sheet_geometry import is_irregular, material_polygon, usable_region
from .templates import DesignTemplate
from .validation import validate_layout

ROTATIONS = (0, 90, 180, 270)
NUDGE_MM = 1e-4
EPS = 1e-6
ROW_BATCH = 24
QUAD_SEGS_OFFCUT = 16

METHOD = (
    "Shape-aware bottom-left heuristic: real part outlines, rotations {rot} degrees, "
    "configurable clearance. Not an optimal nesting."
)
DISCLAIMER = (
    "A valid layout means the outlines do not overlap and respect the stated margins. "
    "It does not establish physical stability or that the material suits the design."
)


# --- orientation (exact integer rotations, no trigonometry) -----------------

def _rot(pt: Tuple[float, float], deg: int) -> Tuple[float, float]:
    x, y = pt
    if deg == 0:
        return (x, y)
    if deg == 90:
        return (-y, x)
    if deg == 180:
        return (-x, -y)
    if deg == 270:
        return (y, -x)
    raise ValueError(f"Rotation must be one of {ROTATIONS}, got {deg}")


@dataclass
class Oriented:
    deg: int
    width: float
    height: float
    perimeter: List[Tuple[float, float]]
    cutouts: List[List[Tuple[float, float]]]
    polygon: Polygon            # perimeter only
    solid: Polygon              # perimeter minus cutouts: the real cut outline


def orient(part: Part, deg: int) -> Oriented:
    per = [_rot(p, deg) for p in part.perimeter]
    cuts = [
        [_rot(c, deg) for c in ((k.x_lo, k.y_lo), (k.x_hi, k.y_lo), (k.x_hi, k.y_hi), (k.x_lo, k.y_hi))]
        for k in part.cutouts
    ]
    minx = min(p[0] for p in per)
    miny = min(p[1] for p in per)
    maxx = max(p[0] for p in per)
    maxy = max(p[1] for p in per)
    per = [(x - minx, y - miny) for x, y in per]
    cuts = [[(x - minx, y - miny) for x, y in c] for c in cuts]
    poly = Polygon(per)
    solid = poly
    for c in cuts:
        solid = solid.difference(Polygon(c))
    if not isinstance(solid, Polygon) or solid.interiors:
        solid = poly  # conservative fallback; never true for the registered parts
    return Oriented(deg, maxx - minx, maxy - miny, per, cuts, poly, solid)


# --- sheets -----------------------------------------------------------------

@dataclass
class _Sheet:
    info: SheetInfo
    solids: List[Polygon] = field(default_factory=list)     # placed cut outlines


def expand_sheets(materials: Sequence[MaterialIn]) -> List[SheetInfo]:
    """One SheetInfo per physical piece (material quantity expanded). x = length, y = width."""
    sheets: List[SheetInfo] = []
    for m in materials:
        if m.thickness_mm is None:
            continue  # unknown thickness: the compatibility engine excludes it first
        for n in range(1, m.quantity + 1):
            sheets.append(SheetInfo(
                index=len(sheets), material_id=m.id, material_name=m.name, copy_number=n,
                width_mm=m.length_mm, height_mm=m.width_mm, thickness_mm=m.thickness_mm,
                outline=list(m.outline_mm) if m.outline_mm else None,
                damaged=[list(r) for r in m.damaged_mm], flute_dir=m.flute_dir,
            ))
    return sheets


def allowed_for_flute(o_deg: int, part_axis: Optional[str], flute_dir: Optional[str]) -> bool:
    """True if a part rotated by ``o_deg`` has its required flute axis along the sheet's flutes.

    ``part_axis`` is the part's own axis ("u" = its x, "v" = its y) the flutes must follow.
    Rotations 0/180 keep part u along sheet x; 90/270 put part u along sheet y.
    """
    if not part_axis or not flute_dir:
        return True
    u_along_x = o_deg in (0, 180)
    axis_along_x = u_along_x if part_axis == "u" else not u_along_x
    return axis_along_x == (flute_dir == "length")


# --- candidate search -------------------------------------------------------

def _axis_values(lo: float, hi: float, step: float, extra: List[float]) -> List[float]:
    vals = {round(lo, 4), round(hi, 4)}
    n = int((hi - lo) / step)
    for i in range(n + 1):
        vals.add(round(lo + i * step, 4))
    for e in extra:
        if lo - 1e-9 <= e <= hi + 1e-9:
            vals.add(round(min(max(e, lo), hi), 4))
    return sorted(vals)


def _find_position_irregular(
    o: Oriented, sheet: _Sheet, settings: PlanSettings
) -> Optional[Tuple[float, float]]:
    """Lowest, then leftmost, position whose real outline lies inside the usable region
    of an irregular or damaged sheet and keeps the clearance to placed parts."""
    c = settings.clearance_mm
    info = sheet.info
    region = usable_region(info.width_mm, info.height_mm, info.outline, info.damaged, settings.edge_margin_mm)
    if region.is_empty:
        return None
    rx0, ry0, rx1, ry1 = region.bounds
    x_lo, x_hi = rx0, rx1 - o.width
    y_lo, y_hi = ry0, ry1 - o.height
    if x_hi < x_lo - 1e-9 or y_hi < y_lo - 1e-9:
        return None
    shapely.prepare(region)
    step = max(1.0, min(10.0, max(info.width_mm, info.height_mm) / 100.0))
    extra_x: List[float] = []
    extra_y: List[float] = []
    # Positions that put a bbox edge against an edge or vertex of the region
    for geom in getattr(region, "geoms", [region]):
        for ring in [geom.exterior, *geom.interiors]:
            for vx, vy in ring.coords:
                extra_x += [vx + NUDGE_MM, vx - o.width - NUDGE_MM]
                extra_y += [vy + NUDGE_MM, vy - o.height - NUDGE_MM]
    for placed in sheet.solids:
        minx, miny, maxx, maxy = placed.bounds
        extra_x += [maxx + c + NUDGE_MM, minx - c - o.width - NUDGE_MM]
        extra_y += [maxy + c + NUDGE_MM, miny - c - o.height - NUDGE_MM]
        for vx, vy in placed.exterior.coords:
            extra_x += [vx + c + NUDGE_MM, vx - c - o.width - NUDGE_MM]
            extra_y += [vy + c + NUDGE_MM, vy - c - o.height - NUDGE_MM]
    xs = np.asarray(_axis_values(x_lo, x_hi, step, extra_x))
    ys = _axis_values(y_lo, y_hi, step, extra_y)
    ring_xy = np.asarray(o.solid.exterior.coords)
    others = [(s.bounds, s) for s in sheet.solids]

    for y in ys:
        offsets = np.column_stack([xs, np.full(len(xs), y)])
        cands = shapely.polygons(ring_xy[None, :, :] + offsets[:, None, :])
        # Exact containment of the real cut outline in the usable region
        ok = shapely.contains(region, cands)
        if not ok.any():
            continue
        for (bx0, by0, bx1, by1), solid in others:
            if not (y < by1 + c - EPS and by0 < y + o.height + c - EPS):
                continue
            sub = ok & (xs < bx1 + c - EPS) & (bx0 < xs + o.width + c - EPS)
            if not sub.any():
                continue
            bad = shapely.dwithin(cands[sub], solid, c - EPS) if c > EPS else (
                shapely.area(shapely.intersection(cands[sub], solid)) > 1e-9
            )
            ok[np.nonzero(sub)[0][bad]] = False
        if ok.any():
            return (float(xs[int(np.argmax(ok))]), y)
    return None


def _find_position(
    o: Oriented, sheet: _Sheet, settings: PlanSettings
) -> Optional[Tuple[float, float]]:
    if is_irregular(sheet.info.outline, sheet.info.damaged):
        return _find_position_irregular(o, sheet, settings)
    m = settings.edge_margin_mm
    c = settings.clearance_mm
    w, h = sheet.info.width_mm, sheet.info.height_mm
    x_lo, y_lo = m, m
    x_hi, y_hi = w - m - o.width, h - m - o.height
    if x_hi < x_lo - 1e-9 or y_hi < y_lo - 1e-9:
        return None
    # Grid between the edge- and vertex-derived candidates, which give the tight fits.
    # 1/100 of the sheet keeps every tested layout identical while halving search time.
    step = max(1.0, min(10.0, max(w, h) / 100.0))
    extra_x: List[float] = []
    extra_y: List[float] = []
    for placed in sheet.solids:
        minx, miny, maxx, maxy = placed.bounds
        extra_x += [maxx + c + NUDGE_MM, minx - c - o.width - NUDGE_MM, minx]
        extra_y += [maxy + c + NUDGE_MM, miny - c - o.height - NUDGE_MM, miny]
        for vx, vy in placed.exterior.coords:
            extra_x += [vx + c + NUDGE_MM, vx - c - o.width - NUDGE_MM]
            extra_y += [vy + c + NUDGE_MM, vy - c - o.height - NUDGE_MM]
    xs = np.asarray(_axis_values(x_lo, x_hi, step, extra_x))
    ys = _axis_values(y_lo, y_hi, step, extra_y)
    ring_xy = np.asarray(o.solid.exterior.coords)
    others = [(s.bounds, s) for s in sheet.solids]

    for y in ys:                       # lowest y first, then lowest x
        # Bounding-box prefilter: which placed parts could be closer than c?
        near = []
        for (bx0, by0, bx1, by1), solid in others:
            if not (y < by1 + c - EPS and by0 < y + o.height + c - EPS):
                continue
            mask = (xs < bx1 + c - EPS) & (bx0 < xs + o.width + c - EPS)
            if mask.any():
                near.append((mask, solid))
        if not near:
            return (float(xs[0]), y)
        any_near = np.logical_or.reduce([mk for mk, _ in near])
        free = np.nonzero(~any_near)[0]
        first_free = int(free[0]) if len(free) else len(xs)
        # Only the leftmost valid x in this row matters. Test the near candidates that lie
        # left of the first bbox-free position, in small batches, and stop at the first valid one.
        idx_all = np.nonzero(any_near[:first_free])[0]
        for start in range(0, len(idx_all), ROW_BATCH):
            idx = idx_all[start:start + ROW_BATCH]
            ok = np.ones(len(idx), dtype=bool)
            offsets = np.column_stack([xs[idx], np.full(len(idx), y)])
            cands = shapely.polygons(ring_xy[None, :, :] + offsets[:, None, :])
            for mask, solid in near:
                sub = mask[idx] & ok
                if not sub.any():
                    continue
                # Exact distance test on real outlines: reject anything closer than c
                bad = shapely.dwithin(cands[sub], solid, c - EPS) if c > EPS else (
                    shapely.area(shapely.intersection(cands[sub], solid)) > 1e-9
                )
                ok[np.nonzero(sub)[0][bad]] = False
            if ok.any():
                return (float(xs[idx[int(np.argmax(ok))]]), y)
        if first_free < len(xs):
            return (float(xs[first_free]), y)
    return None


def _placed_from(instance_id: str, part: Part, o: Oriented, sheet_index: int,
                 x: float, y: float) -> PlacedPartV2:
    return PlacedPartV2(
        instance_id=instance_id, part_id=part.part_id, label=part.label,
        sheet_index=sheet_index, rotation_deg=o.deg,
        x_mm=x, y_mm=y, width_mm=o.width, height_mm=o.height,
        outline=[(px + x, py + y) for px, py in o.perimeter],
        cutouts=[[(px + x, py + y) for px, py in c] for c in o.cutouts],
    )


def _region(poly: Polygon) -> Region:
    return Region(exterior=[(x, y) for x, y in poly.exterior.coords],
                  holes=[[(x, y) for x, y in r.coords] for r in poly.interiors])


OFFCUT_MIN_SIDE_MM = 40.0
OFFCUT_MIN_AREA_MM2 = 2500.0
OFFCUT_MAX_PER_SHEET = 2


def _largest_rectangle(grid: np.ndarray) -> Tuple[int, int, int, int, int]:
    """Largest all-True axis-aligned rectangle in a boolean grid (histogram method).

    Returns (area_cells, row_top, col_left, rows, cols)."""
    best = (0, 0, 0, 0, 0)
    heights = np.zeros(grid.shape[1], dtype=int)
    for r in range(grid.shape[0]):
        heights = np.where(grid[r], heights + 1, 0)
        stack: List[int] = []
        for col in range(len(heights) + 1):
            hgt = heights[col] if col < len(heights) else 0
            start = col
            while stack and heights[stack[-1]] >= hgt:
                top = stack.pop()
                height = heights[top]
                left = stack[-1] + 1 if stack else 0
                width = col - left
                if height * width > best[0]:
                    best = (int(height * width), r - height + 1, left, int(height), width)
                start = top
            stack.append(col)
    return best


def suggest_offcuts(s: SheetInfo, solids: List[Polygon], clearance: float) -> List[Offcut]:
    """Largest rectangles of real material left after cutting: inside the sheet's shape,
    outside damaged regions, and at least the clearance (min 1 mm) away from every part.
    Computed on a grid, so a suggestion is never larger than the material that is there."""
    mat = material_polygon(s.width_mm, s.height_mm, s.outline)
    if s.damaged:
        mat = mat.difference(unary_union([Polygon(r) for r in s.damaged]))
    if solids:
        mat = mat.difference(unary_union(solids).buffer(max(clearance, 1.0), quad_segs=QUAD_SEGS_OFFCUT))
    if mat.is_empty or mat.area < OFFCUT_MIN_AREA_MM2:
        return []
    res = max(2.0, max(s.width_mm, s.height_mm) / 150.0)
    nx, ny = int(s.width_mm // res), int(s.height_mm // res)
    if nx < 1 or ny < 1:
        return []
    shapely.prepare(mat)
    xs = np.arange(nx) * res
    ys = np.arange(ny) * res
    gx, gy = np.meshgrid(xs, ys)
    cells = shapely.box(gx.ravel(), gy.ravel(), gx.ravel() + res, gy.ravel() + res)
    free = shapely.contains(mat, cells).reshape(ny, nx)
    out: List[Offcut] = []
    for _ in range(OFFCUT_MAX_PER_SHEET):
        area, r0, c0, rows, cols = _largest_rectangle(free)
        L, W = cols * res, rows * res
        if area == 0 or min(L, W) < OFFCUT_MIN_SIDE_MM or L * W < OFFCUT_MIN_AREA_MM2:
            break
        out.append(Offcut(x_mm=round(c0 * res, 2), y_mm=round(r0 * res, 2), length_mm=round(L, 1), width_mm=round(W, 1)))
        free[r0:r0 + rows, c0:c0 + cols] = False
    return out


def _fill_sheet_stats(sheets: List[SheetInfo], placed: List[PlacedPartV2],
                      part_by_instance: Dict[str, Part], settings: PlanSettings,
                      layout_extras: bool = True) -> None:
    from .validation import solid_from_placed
    m = settings.edge_margin_mm
    for s in sheets:
        here = [p for p in placed if p.sheet_index == s.index]
        s.parts_placed = len(here)
        solids = [solid_from_placed(p) for p in here]
        s.part_area_mm2 = round(sum(g.area for g in solids), 3)
        if is_irregular(s.outline, s.damaged):
            mat = material_polygon(s.width_mm, s.height_mm, s.outline)
            if s.damaged:
                mat = mat.difference(unary_union([Polygon(r) for r in s.damaged]))
            s.utilization = round(s.part_area_mm2 / mat.area, 5) if mat.area else 0.0
            free = usable_region(s.width_mm, s.height_mm, s.outline, s.damaged, m)
        else:
            s.utilization = round(s.part_area_mm2 / (s.width_mm * s.height_mm), 5)
            if s.width_mm - 2 * m <= 0 or s.height_mm - 2 * m <= 0:
                continue
            free = box(m, m, s.width_mm - m, s.height_mm - m)
        if not layout_extras:
            continue
        if here:
            s.offcuts = suggest_offcuts(s, solids, settings.clearance_mm)
        if free.is_empty:
            continue
        if solids:
            free = free.difference(unary_union(solids))
        geoms = list(getattr(free, "geoms", [free]))
        s.unused_regions = [_region(g) for g in geoms
                            if isinstance(g, Polygon) and g.area >= 1.0]


def place_design(
    design: DesignTemplate,
    materials: Sequence[MaterialIn],
    settings: PlanSettings,
    *,
    layout_extras: bool = True,
) -> PlacementResultV2:
    """Place every part instance of ``design`` on the given sheets and validate.

    ``layout_extras=False`` leaves each sheet's ``offcuts`` and ``unused_regions`` empty (see module docstring).
    """
    sheets_info = expand_sheets(materials)
    sheets = [_Sheet(info=s) for s in sheets_info]
    instances = design.instances()
    part_by_instance = {iid: part for iid, part in instances}
    order = sorted(instances, key=lambda ip: (-(ip[1].bbox_width * ip[1].bbox_height), ip[0]))

    placed: List[PlacedPartV2] = []
    unplaced: List[str] = []
    for iid, part in order:
        done = False
        # Rotations that give an identical shape (e.g. 180 degrees of a symmetric part) would
        # find the same positions; keep only the lowest angle, which wins ties anyway.
        orientations: List[Oriented] = []
        for deg in settings.rotations:
            o = orient(part, deg)
            if not any(abs(o.width - q.width) < 1e-9 and abs(o.height - q.height) < 1e-9
                       and o.solid.symmetric_difference(q.solid).area < 1e-9 for q in orientations):
                orientations.append(o)
        flute_axis = design.flute_axis.get(part.part_id)
        allowed = design.part_sources.get(part.part_id)
        for sheet in sheets:
            if allowed is not None and sheet.info.material_id not in allowed:
                continue                    # the part names its source pieces; no other sheet is tried
            best: Optional[Tuple[float, float, Oriented]] = None
            for o in orientations:
                if not allowed_for_flute(o.deg, flute_axis, sheet.info.flute_dir):
                    continue
                pos = _find_position(o, sheet, settings)
                if pos is None:
                    continue
                key = (pos[1], pos[0], o.deg)
                if best is None or key < (best[1], best[0], best[2].deg):
                    best = (pos[0], pos[1], o)
            if best is not None:
                x, y, o = best
                placed.append(_placed_from(iid, part, o, sheet.info.index, x, y))
                sheet.solids.append(affinity.translate(o.solid, xoff=x, yoff=y))
                done = True
                break
        if not done:
            unplaced.append(iid)

    # Report parts in the design's declared order
    declared = [iid for iid, _ in instances]
    placed.sort(key=lambda p: declared.index(p.instance_id))
    unplaced.sort(key=declared.index)

    report = validate_layout(
        part_by_instance, placed, unplaced,
        [(s.width_mm, s.height_mm, s.outline, s.damaged, s.flute_dir) for s in sheets_info], settings,
        flute_axis={iid: design.flute_axis.get(p.part_id) for iid, p in instances},
        sheet_material_ids=[s.material_id for s in sheets_info],
        sources={iid: frozenset(design.part_sources[p.part_id]) for iid, p in instances if p.part_id in design.part_sources},
    )
    _fill_sheet_stats(sheets_info, placed, part_by_instance, settings, layout_extras)

    success = report.passed and report.all_parts_placed and not unplaced
    status = "complete" if success else ("invalid" if not report.passed else "incomplete")
    if not report.passed:
        message = "Independent validation FAILED: " + " | ".join(report.violations)
    elif unplaced:
        message = (
            f"Incomplete, not ready to cut: placed {len(placed)} of {len(instances)} parts. "
            f"Could not place: {', '.join(unplaced)}. This heuristic found no position on the "
            "given sheets."
        )
    else:
        used = len({p.sheet_index for p in placed})
        message = (
            f"All {len(instances)} parts placed on {used} sheet(s). "
            "Independent validation passed."
        )
    return PlacementResultV2(
        success=success, status=status, design_id=design.id,
        method=METHOD.format(rot="/".join(str(r) for r in settings.rotations)),
        disclaimer=DISCLAIMER,
        clearance_mm=settings.clearance_mm, edge_margin_mm=settings.edge_margin_mm,
        sheets=sheets_info, placed=placed, unplaced=unplaced, validation=report,
        message=message,
    )
