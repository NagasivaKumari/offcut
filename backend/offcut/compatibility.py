"""
Material compatibility engine
=============================
Decides whether a design can be made from the given materials and says why.

Properties that change the verdict (used by the engine):
  length, width, thickness, quantity
Properties that never change the verdict:
  name, notes, free-form properties. Category only adds warnings or notes.

Checks, in order:
  1. Thickness vs the design's slot (per material). Material outside the
     design's thickness range is excluded from placement.
  2. Part size: every part must fit, in some 90-degree rotation, inside at
     least one usable sheet after the edge margin.
  3. Area: total part area vs total usable sheet area (a necessary condition).
  4. Placement: the shape-aware placer and independent validator are run.
     The verdict relies on that real result, never on estimates.

The thickness range for the phone stand is: 3.5 mm minimum (an assumption)
to 4.2 mm maximum (the slot width). Neither is a measured or tested value.
"""
from __future__ import annotations

from typing import List

from .models import CompatibilityResult, Finding, MaterialIn, PlanSettings
from .placement_shape import expand_sheets, place_design
from .templates import DesignTemplate

SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}
THICKNESS_NEAR_MM = 0.1


def _fmt(v: float) -> str:
    return f"{v:g}"


def check_thickness(design: DesignTemplate, m: MaterialIn) -> Finding:
    t = m.thickness_mm
    nominal = design.thickness_mm
    lo, hi = design.min_thickness_mm, design.max_thickness_mm
    if t > hi + 1e-9:
        return Finding(
            code="THICKNESS_TOO_THICK", severity="error", material_id=m.id, measured=t, limit=hi, unit="mm",
            message=(
                f"{m.name}: thickness {_fmt(t)} mm is greater than the {_fmt(hi)} mm slot width "
                f"(design thickness {_fmt(nominal)} mm + {_fmt(design.slot_clearance_mm)} mm clearance). "
                "The parts cannot be inserted into the slots."
            ),
        )
    if t < lo - 1e-9:
        return Finding(
            code="THICKNESS_TOO_THIN", severity="error", material_id=m.id, measured=t, limit=lo, unit="mm",
            message=(
                f"{m.name}: thickness {_fmt(t)} mm is below the {_fmt(lo)} mm minimum for this design. "
                f"The slots are {_fmt(hi)} mm wide, leaving a {_fmt(hi - t)} mm gap; "
                "joints are assumed too loose (engineering assumption, not tested)."
            ),
        )
    if abs(t - nominal) <= THICKNESS_NEAR_MM + 1e-9:
        return Finding(
            code="THICKNESS_OK", severity="info", material_id=m.id,
            message=f"{m.name}: thickness {_fmt(t)} mm matches the {_fmt(nominal)} mm design thickness.",
        )
    return Finding(
        code="THICKNESS_OFF_NOMINAL", severity="warning", material_id=m.id, measured=t, limit=nominal, unit="mm",
        message=(
            f"{m.name}: thickness {_fmt(t)} mm is within the allowed range "
            f"({_fmt(lo)} to {_fmt(hi)} mm) but differs from the {_fmt(nominal)} mm design thickness. "
            f"The joint gap will be {_fmt(round(hi - t, 3))} mm instead of {_fmt(design.slot_clearance_mm)} mm."
        ),
    )


def _binding_dimension(w: float, h: float, uw: float, uh: float) -> tuple:
    """(needed, available) for the dimension that stops a w x h part fitting a uw x uh area.

    A part may be turned 90 degrees. Of the two orientations, take the one that fails by less; in it,
    report the dimension that fails by more. The answer is the smallest enlargement of the sheet that
    would help along one axis, so it is the most useful single number to quote.
    """
    straight = max(w - uw, h - uh)
    turned = max(h - uw, w - uh)
    if straight <= turned:
        return (w, uw) if (w - uw) >= (h - uh) else (h, uh)
    return (h, uw) if (h - uw) >= (w - uh) else (w, uh)


def check_category(design: DesignTemplate, m: MaterialIn) -> List[Finding]:
    cat = m.category.value
    if cat in design.recommended_categories:
        if cat in ("cardboard", "corrugated_cardboard"):
            return [Finding(
                code="CATEGORY_NOTE", severity="info", material_id=m.id,
                message=(
                    f"{m.name}: cardboard thickness varies across a sheet and compresses at joints. "
                    "Measure it in several places; the slot fit is unverified."
                ),
            )]
        return []
    return [Finding(
        code="CATEGORY_UNTESTED", severity="warning", material_id=m.id,
        message=(
            f"{m.name}: category '{cat}' is not a recommended material for this design "
            f"(recommended: {', '.join(design.recommended_categories)}). "
            "Geometry checks still apply; stiffness, cutting method and slot fit are untested."
        ),
    )]


def check_compatibility(
    design: DesignTemplate,
    materials: List[MaterialIn],
    settings: PlanSettings,
    *,
    layout_extras: bool = True,
) -> CompatibilityResult:
    """``layout_extras`` is passed to ``place_design``; the verdict and findings do not depend on it."""
    findings: List[Finding] = []
    usable: List[MaterialIn] = []
    excluded: List[MaterialIn] = []

    unknown: List[MaterialIn] = []
    for m in materials:
        if m.thickness_mm is None:
            unknown.append(m)
            excluded.append(m)
            findings.append(Finding(
                code="THICKNESS_UNKNOWN", severity="warning", material_id=m.id,
                message=(
                    f"{m.name}: thickness has not been measured. This design needs "
                    f"{_fmt(design.min_thickness_mm)} to {_fmt(design.max_thickness_mm)} mm material, "
                    "so this sheet is left out until you record its thickness."
                ),
            ))
            findings.extend(check_category(design, m))
            continue
        f = check_thickness(design, m)
        findings.append(f)
        (excluded if f.severity == "error" else usable).append(m)
        findings.extend(check_category(design, m))

    if not usable:
        if unknown:
            return _finish(design, findings, usable, excluded, None, verdict="needs_information")
        findings.append(Finding(
            code="NO_USABLE_MATERIAL", severity="error",
            message="No selected material has a thickness this design can use.",
        ))
        return _finish(design, findings, usable, excluded, None)

    margin = settings.edge_margin_mm
    parts = design.instances()
    sheets = expand_sheets(usable)

    # Part size against every usable sheet (any of 4 rotations equals 2 swaps of w/h)
    largest = max(sheets, key=lambda s: (s.width_mm - 2 * margin) * (s.height_mm - 2 * margin))
    for iid, part in parts:
        fits_some = False
        for s in sheets:
            uw, uh = s.width_mm - 2 * margin, s.height_mm - 2 * margin
            w, h = part.bbox_width, part.bbox_height
            if (w <= uw and h <= uh) or (h <= uw and w <= uh):
                fits_some = True
                break
        if not fits_some:
            uw = largest.width_mm - 2 * margin
            uh = largest.height_mm - 2 * margin
            need, have = _binding_dimension(part.bbox_width, part.bbox_height, uw, uh)
            findings.append(Finding(
                code="PART_TOO_LARGE", severity="error", part_id=iid, measured=need, limit=round(max(have, 0.0), 4), unit="mm",
                message=(
                    f"{iid} needs {_fmt(part.bbox_width)} x {_fmt(part.bbox_height)} mm, but the largest "
                    f"usable area on any selected sheet is {_fmt(round(max(uw, 0), 2))} x "
                    f"{_fmt(round(max(uh, 0), 2))} mm after the {_fmt(margin)} mm edge margin."
                ),
            ))

    # Area (necessary, not sufficient)
    need = design.total_part_area_mm2()
    have = sum(max(s.width_mm - 2 * margin, 0) * max(s.height_mm - 2 * margin, 0) for s in sheets)
    if need > have:
        findings.append(Finding(
            code="AREA_INSUFFICIENT", severity="warning", measured=round(need, 3), limit=round(have, 3), unit="mm²",
            message=(
                f"The parts need {need:,.0f} mm2 of material but the usable sheet area is only "
                f"{have:,.0f} mm2 after margins, so not every part can fit. Add more or larger sheets."
            ),
        ))

    # Skip placement only when no part fits any sheet; otherwise the real
    # placement decides between compatible, partial and incompatible.
    too_large = {f.part_id for f in findings if f.code == "PART_TOO_LARGE"}
    if len(too_large) == len(parts):
        return _finish(design, findings, usable, excluded, None)

    placement = place_design(design, usable, settings, layout_extras=layout_extras)
    if placement.success:
        # Excluded sheets do not block the design when the usable sheets suffice.
        for f in findings:
            if f.code.startswith("THICKNESS_TOO_"):
                f.severity = "warning"
                f.message += " This sheet was excluded from the layout."
        sheets_used = len({p.sheet_index for p in placement.placed})
        findings.append(Finding(
            code="FITS", severity="info",
            message=(
                f"All {len(parts)} parts were placed on {sheets_used} sheet(s) and the independent "
                f"validator confirmed containment, no overlap and {_fmt(settings.clearance_mm)} mm clearance."
            ),
        ))
    elif placement.validation.passed and placement.placed:
        total_sheets = len(sheets)
        findings.append(Finding(
            code="QUANTITY_INSUFFICIENT", severity="warning", measured=len(placement.placed), limit=len(parts), unit="parts",
            message=(
                f"Every part fits a sheet on its own, but they do not all fit together on the "
                f"{total_sheets} available sheet(s). {placement.message} "
                "Add another piece or select a larger one."
            ),
        ))
        if unknown:
            findings.append(Finding(
                code="THICKNESS_UNKNOWN_HINT", severity="info",
                message="Recording the thickness of the sheets marked above may make more material usable.",
            ))
        return _finish(design, findings, usable, excluded, placement, verdict="partially_compatible")
    else:
        findings.append(Finding(
            code="PLACEMENT_INVALID" if placement.validation.violations else "NOTHING_PLACED",
            severity="error",
            message=placement.message,
        ))
    return _finish(design, findings, usable, excluded, placement)


def _finish(design, findings, usable, excluded, placement, verdict=None) -> CompatibilityResult:
    findings.sort(key=lambda f: SEVERITY_ORDER[f.severity])
    errors = [f for f in findings if f.severity == "error"]
    warnings = [f for f in findings if f.severity == "warning"]
    if verdict == "needs_information":
        summary = f"Record the thickness of your material to check it against {design.name}."
    elif verdict == "partially_compatible":
        n_total = len(design.instances())
        n_placed = len(placement.placed) if placement else 0
        summary = f"{n_placed} of {n_total} parts fit. More material is needed for {', '.join(placement.unplaced)}."
    elif errors:
        verdict = "incompatible"
        summary = f"{design.name} cannot be made from this material: " + errors[0].message
    elif warnings:
        verdict = "compatible_with_warnings"
        summary = (
            f"{design.name} fits, with {len(warnings)} warning(s) to review before cutting."
        )
    else:
        verdict = "compatible"
        summary = f"{design.name} fits the selected material."
    return CompatibilityResult(
        design_id=design.id, verdict=verdict, summary=summary, findings=findings,
        usable_material_ids=[m.id for m in usable],
        excluded_material_ids=[m.id for m in excluded],
        placement=placement,
    )
