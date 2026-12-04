"""
Independent placement validator
===============================
Recomputes every guarantee from the *output coordinates* of a placement and
the true part geometry in ``fabrication/parts.py``. It shares no code with the
placer: orientation is rebuilt with ``shapely.affinity`` (trigonometric), the
placer uses exact integer 90-degree vertex maps.

Checks
  SHAPE_MATCH   placed outline + cutouts equal the real part rotated by the
                claimed angle and positioned at the claimed bbox corner
  SHEET_INDEX   every placed part references an existing sheet
  CONTAINMENT   every part lies inside the sheet inset by the edge margin
  NO_OVERLAP    no two parts on one sheet share area
  CLEARANCE     the distance between any two parts is >= clearance
  COMPLETENESS  each required instance appears exactly once, either placed
                or listed as unplaced

Scope: ``passed`` covers the placed parts. A layout with unplaced parts can pass;
``all_parts_placed`` (computed here, not taken from the placer) says whether the
design is complete. Only a passed AND complete layout may be cut.

Tolerances: 1e-3 mm for distances, 1e-3 mm^2 for areas.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from shapely import affinity
from shapely.geometry import Polygon, box

from . import _FAB_DIR  # noqa: F401
from parts import Part

from .models import Check, PlacedPartV2, PlanSettings, ValidationReport

TOL_MM = 1e-3
TOL_AREA = 1e-3


def solid_from_placed(p: PlacedPartV2) -> Polygon:
    """Rebuild the placed solid (outline minus cutouts) from output coordinates."""
    poly = Polygon(p.outline)
    for c in p.cutouts:
        poly = poly.difference(Polygon(c))
    return poly


def expected_solid(part: Part, rotation_deg: int, x_mm: float, y_mm: float) -> Polygon:
    rotated = affinity.rotate(part.shapely_solid(), rotation_deg, origin=(0, 0))
    minx, miny, _, _ = rotated.bounds
    return affinity.translate(rotated, xoff=x_mm - minx, yoff=y_mm - miny)


def _sheet_parts(sheet) -> Tuple[float, float, Optional[list], list, Optional[str]]:
    """Accepts (w, h) or (w, h, outline, damaged, flute_dir)."""
    if len(sheet) == 2:
        return sheet[0], sheet[1], None, [], None
    w, h, outline, damaged, flute = sheet
    return w, h, outline, list(damaged or []), flute


def _containment_problem(solid: Polygon, w: float, h: float, outline, damaged, m: float) -> Optional[str]:
    """Exact-distance containment for irregular or damaged sheets.

    Formulated with distances, not with the buffered region the placer uses:
    the part must lie inside the outline, at least ``m`` from its boundary, and at
    least ``m`` from every damaged region.
    """
    mat = Polygon(outline) if outline else box(0.0, 0.0, w, h)
    if not mat.buffer(TOL_MM).contains(solid):
        return "is not inside the material outline"
    d_edge = solid.distance(mat.exterior)
    if d_edge < m - TOL_MM:
        return f"is {d_edge:.3f} mm from the material edge (edge margin {m:g} mm)"
    for i, ring in enumerate(damaged):
        bad = Polygon(ring)
        if solid.intersection(bad).area > TOL_AREA:
            return f"overlaps damaged region {i + 1}"
        d = solid.distance(bad)
        if d < m - TOL_MM:
            return f"is {d:.3f} mm from damaged region {i + 1} (edge margin {m:g} mm)"
    return None


def validate_layout(
    part_by_instance: Dict[str, Part],
    placed: Sequence[PlacedPartV2],
    unplaced: Sequence[str],
    sheet_sizes: Sequence,
    settings: PlanSettings,
    flute_axis: Optional[Dict[str, Optional[str]]] = None,
    sheet_material_ids: Optional[Sequence[str]] = None,
    sources: Optional[Dict[str, frozenset]] = None,
) -> ValidationReport:
    """``sources`` (instance id -> allowed material ids) adds the SOURCE_MATCH check: every placed instance that names its
    source pieces must sit on a sheet whose material id is one of them. ``sheet_material_ids`` is required with it."""
    if sources and (sheet_material_ids is None or len(sheet_material_ids) != len(sheet_sizes)):
        raise ValueError("sheet_material_ids must give one material id per sheet when sources are checked")
    shape_bad: List[str] = []
    source_bad: List[str] = []
    index_bad: List[str] = []
    contain_bad: List[str] = []
    overlap_bad: List[str] = []
    clear_bad: List[str] = []
    complete_bad: List[str] = []
    flute_bad: List[str] = []

    solids: List[Polygon] = []
    for p in placed:
        if p.sheet_index < 0 or p.sheet_index >= len(sheet_sizes):
            index_bad.append(f"{p.instance_id}: sheet_index {p.sheet_index} does not exist")
            solids.append(solid_from_placed(p))
            continue
        solid = solid_from_placed(p)
        solids.append(solid)

        part = part_by_instance.get(p.instance_id)
        if part is None:
            shape_bad.append(f"{p.instance_id}: unknown part instance")
        else:
            exp = expected_solid(part, p.rotation_deg, p.x_mm, p.y_mm)
            diff = solid.symmetric_difference(exp).area
            if diff > TOL_AREA:
                shape_bad.append(
                    f"{p.instance_id}: outline differs from true part by {diff:.4f} mm2 "
                    f"at rotation {p.rotation_deg}"
                )
            ex = exp.bounds
            if abs((ex[2] - ex[0]) - p.width_mm) > TOL_MM or abs((ex[3] - ex[1]) - p.height_mm) > TOL_MM:
                shape_bad.append(f"{p.instance_id}: reported width/height do not match rotated bbox")

        allowed = (sources or {}).get(p.instance_id)
        if allowed is not None and sheet_material_ids[p.sheet_index] not in allowed:
            source_bad.append(f"{p.instance_id} is on {sheet_material_ids[p.sheet_index]}, which is not one of its declared "
                              f"source pieces ({', '.join(sorted(allowed))})")
        w, h, outline, damaged, flute = _sheet_parts(sheet_sizes[p.sheet_index])
        m = settings.edge_margin_mm
        if outline or damaged:
            problem = _containment_problem(solid, w, h, outline, damaged, m)
            if problem:
                contain_bad.append(f"{p.instance_id} {problem} on sheet {p.sheet_index}")
        else:
            inner = box(m, m, w - m, h - m).buffer(TOL_MM)
            if not inner.contains(solid):
                minx, miny, maxx, maxy = solid.bounds
                contain_bad.append(
                    f"{p.instance_id}: bounds ({minx:.2f},{miny:.2f})-({maxx:.2f},{maxy:.2f}) "
                    f"leave the usable area ({m:.2f},{m:.2f})-({w - m:.2f},{h - m:.2f}) on sheet {p.sheet_index}"
                )
        axis = (flute_axis or {}).get(p.instance_id)
        if axis and flute:
            # Independent of the placer: derive the part axis direction from the rotation angle
            angle = p.rotation_deg % 180
            axis_along_x = (angle == 0) if axis == "u" else (angle == 90)
            if axis_along_x != (flute == "length"):
                flute_bad.append(f"{p.instance_id}: flutes would run across its {axis} axis instead of along it")

    for i in range(len(placed)):
        for j in range(i + 1, len(placed)):
            a, b = placed[i], placed[j]
            if a.sheet_index != b.sheet_index:
                continue
            sa, sb = solids[i], solids[j]
            area = sa.intersection(sb).area
            if area > TOL_AREA:
                overlap_bad.append(f"{a.instance_id} and {b.instance_id} overlap by {area:.3f} mm2")
            else:
                d = sa.distance(sb)
                if d < settings.clearance_mm - TOL_MM:
                    clear_bad.append(
                        f"{a.instance_id} and {b.instance_id} are {d:.3f} mm apart "
                        f"(required {settings.clearance_mm:.3f} mm)"
                    )

    seen: Dict[str, int] = {}
    for p in placed:
        seen[p.instance_id] = seen.get(p.instance_id, 0) + 1
    for iid, n in seen.items():
        if n > 1:
            complete_bad.append(f"{iid} placed {n} times")
    for iid in list(seen) + list(unplaced):
        if iid not in part_by_instance:
            complete_bad.append(f"{iid} is not a part of this design")
    for iid in part_by_instance:
        in_placed = iid in seen
        in_unplaced = iid in unplaced
        if in_placed == in_unplaced:
            complete_bad.append(
                f"{iid} must be exactly one of placed or unplaced"
            )

    def chk(cid: str, label: str, bad: List[str], ok_detail: str) -> Check:
        return Check(id=cid, label=label, passed=not bad,
                     detail=ok_detail if not bad else "; ".join(bad))

    n = len(placed)
    checks = [
        chk("SHAPE_MATCH", "Outlines match the true part geometry", shape_bad,
            f"{n} placed outline(s) equal the real part at the stated rotation."),
        chk("SHEET_INDEX", "Sheet references are valid", index_bad,
            "All parts reference an existing sheet."),
        chk("CONTAINMENT", f"Parts inside the sheet with {settings.edge_margin_mm:g} mm edge margin",
            contain_bad, "Every part lies inside its sheet's usable area."),
        chk("NO_OVERLAP", "No parts overlap", overlap_bad,
            "No two parts on the same sheet share area."),
        chk("CLEARANCE", f"At least {settings.clearance_mm:g} mm between parts", clear_bad,
            "Minimum distance between parts meets the clearance."),
        chk("COMPLETENESS", "Every required part is accounted for", complete_bad,
            "Each part is placed exactly once or listed as unplaced."
            if not unplaced else
            f"Each part is placed exactly once or listed as unplaced. {len(unplaced)} of "
            f"{len(part_by_instance)} part(s) are unplaced, so the design is incomplete."),
    ]
    if sources:
        checks.append(chk("SOURCE_MATCH", "Each part is on one of its declared source pieces", source_bad,
                          f"Each of the {sum(1 for p in placed if p.instance_id in sources)} placed part(s) that name their "
                          "source pieces sits on one of them."))
    if any((flute_axis or {}).values()) and any(_sheet_parts(s)[4] for s in sheet_sizes):
        checks.append(chk("FLUTE_DIRECTION", "Flutes run along the parts that need stiffness", flute_bad,
                          "Every flute-sensitive part is oriented with the sheet's flutes."))
    violations = [c.detail for c in checks if not c.passed]
    # Recomputed here from the validator's own inputs rather than taken from the placer
    all_placed = not complete_bad and all(iid in seen for iid in part_by_instance)
    return ValidationReport(passed=all(c.passed for c in checks), checks=checks,
                            violations=violations, all_parts_placed=all_placed)
