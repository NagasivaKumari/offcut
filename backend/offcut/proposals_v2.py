"""
Design compiler for ``flat-sheet/2``
====================================
Turns a parsed ``ProposalV2`` plus the measured thickness of its stock group into a ``DesignTemplate``, or into
findings that say what is wrong, with numbers. Pure: no network, no files, no clocks, no randomness. The proposer is
never trusted: every number used here is recomputed.

Checks implemented (see stages.py for how they combine into stages)
  C1  duplicate part ids, piece count, every instance placed once, axes a permutation of x, y, z
  C2  outline is a simple polygon with area, no repeated points, size range, the cut solid is one piece without
      holes, no feature thinner than the minimum feature width
  C3  slot mouth lies on the part boundary, the slot is inside the part, depth between twice the thickness and
      half the extent, margin to the ends of the edge, spacing between slots, no overlapping slots
  C5  no two pieces share volume (exact, see assembly.py)
  C7  the pieces form one connected object
  C6  declared notch and cross-lap joints (joints.py), run only when everything above passed. The result is the
      ``joints`` record; it is not yet counted in the stage (W1d milestone 4), and its failures do not reject the compile.
  C8  declared object_fits checks (objectfit.py), run only when everything above passed, reported as ``object_fit``.
      Not yet counted in the stage (W1d milestone 4). The input-range refusal (OBJECT_OUT_OF_RANGE) is part of C1.

Bookkeeping: a check counts as having RUN only if every one of its sub-checks ran. When a part's outline is invalid its
slots are not examined, so C3 did not run for it and cannot be reported as passed.

Limitations (stated explicitly):
  - General simple polygons, including concave ones, but no holes: interior holes are refused until they are implemented.
  - Slots are rectangular notches on the bounding-box edges. A slot on a concave outline is accepted only if its mouth
    lies on the boundary and the whole slot is inside the part.
  - The minimum feature width is configurable (``min_feature_mm``). Its default, equal to the material thickness, is
    PROVISIONAL: a rule of thumb, not a measurement, and not tested on any material. Every result states the value used
    and where it came from.
  - The 2.5D assembly check is exact only for axis-aligned flat parts. It is not a general 3D check.
  - The slot clearance (0.2 mm default) is an assumption shared with the generators, not a measured value.
"""
from __future__ import annotations

import hashlib
import json
from typing import Dict, List, Optional, Sequence, Set, Tuple

import shapely
from shapely.geometry import LineString, MultiPoint, Polygon, box

from . import _FAB_DIR  # noqa: F401
from parts import Cutout, Part

from .assembly import Prism
from .joints import Member, Slot, evaluate_joints, make_slot
from .objectfit import evaluate_object_fit, range_findings
from .polygons import is_counter_clockwise, thin_features
from .proposal_schema_v2 import AssemblyV2, PartV2, ProposalV2, SlotV2
from .proposals import (
    CLEARANCE_MM, ID_NAMESPACE, ID_VERSION, MAX_THICKNESS_MM, MIN_DIMENSION_MM, MIN_THICKNESS_MM, MIN_THICK_ALLOWANCE,
    CompileOutcome, ProposalFinding, _g, assembly_findings, check_placements, derived_steps,
)
from .stock_groups import PROCESS_KIND, SLOT_CLEARANCE_BASIS
from .templates import AssemblyPlacement, DesignTemplate, PartSpec

MAX_DIMENSION_V2_MM = 2000.0
MAX_INSTANCES = 64
MIN_AREA_MM2 = 1.0
GEOMETRY_TOL_MM = 1e-6
_EDGE_TEXT = {"u_min": "left (u min)", "u_max": "right (u max)", "v_min": "bottom (v min)", "v_max": "top (v max)"}


def instance_ids_v2(part: PartV2) -> List[str]:
    return [part.id] if part.quantity == 1 else [f"{part.id}#{n}" for n in range(1, part.quantity + 1)]


# flat-sheet/2 IDs only (v1 keeps ID_VERSION). Incremented in W1d: slot width removed, slot ids, stock_class_id and the
# clearance basis added to the hash. No W1c v2 ID is reproduced.
ID_VERSION_V2 = ID_VERSION + 1


def canonical_design_id_v2(p: ProposalV2, thickness_mm: float, clearance_mm: float = CLEARANCE_MM,
                           min_feature_mm: Optional[float] = None, stock_class_id: Optional[str] = None,
                           clearance_basis: str = SLOT_CLEARANCE_BASIS) -> str:
    """Deterministic, namespaced ID: ``imported:`` plus 16 hex characters.

    The hash covers the canonical proposal (sorted keys, no whitespace, unset optional fields left out so that adding an
    optional field later does not change existing IDs), the thickness of the stock class, the total slot clearance and
    its basis, the bound ``stock_class_id``, the minimum feature width when it is set explicitly (the default is
    recorded as null), and an ID version. ``stock_group`` in the proposal is replaced by the bound ``stock_class_id``,
    so naming the same class by label or by ID gives the same design ID. ``stock_class_id`` is None only for an
    unbound compile (direct calls in tests); every API path binds a class.
    """
    proposal = p.model_dump(by_alias=True, mode="json", exclude_none=True)
    if stock_class_id is not None:
        proposal["stock_group"] = stock_class_id
    canon = json.dumps(
        {"id_version": ID_VERSION_V2, "slot_clearance_total_mm": clearance_mm, "slot_clearance_basis": clearance_basis,
         "thickness_mm": thickness_mm, "stock_class_id": stock_class_id, "min_feature_mm": min_feature_mm,
         "proposal": proposal},
        sort_keys=True, separators=(",", ":"))
    return f"{ID_NAMESPACE}:" + hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]


def nominal_slot_width(mate_thickness_mm: float, clearance_total_mm: float) -> float:
    """Mate thickness plus the total slot clearance, both rounded to 0.01 mm first (W1d design, 2.3)."""
    return round(round(mate_thickness_mm, 2) + round(clearance_total_mm, 2), 2)


# ---------------------------------------------------------------------------
# Slot geometry (pure, in the part's own coordinates)
# ---------------------------------------------------------------------------

Bounds = Tuple[float, float, float, float]       # x0, y0, x1, y1


def slot_rect(s: SlotV2, width: float, bounds: Bounds) -> Tuple[float, float, float, float]:
    """The notch as (x0, y0, x1, y1). It starts on the named bounding-box edge and runs ``depth_mm`` inward."""
    x0, y0, x1, y1 = bounds
    h = width / 2.0
    if s.edge == "v_min":
        return (s.at_mm - h, y0, s.at_mm + h, y0 + s.depth_mm)
    if s.edge == "v_max":
        return (s.at_mm - h, y1 - s.depth_mm, s.at_mm + h, y1)
    if s.edge == "u_min":
        return (x0, s.at_mm - h, x0 + s.depth_mm, s.at_mm + h)
    return (x1 - s.depth_mm, s.at_mm - h, x1, s.at_mm + h)


def slot_mouth(s: SlotV2, width: float, bounds: Bounds) -> LineString:
    """The segment where the notch meets the bounding-box edge. It must lie on the part boundary."""
    x0, y0, x1, y1 = bounds
    h = width / 2.0
    if s.edge == "v_min":
        return LineString([(s.at_mm - h, y0), (s.at_mm + h, y0)])
    if s.edge == "v_max":
        return LineString([(s.at_mm - h, y1), (s.at_mm + h, y1)])
    if s.edge == "u_min":
        return LineString([(x0, s.at_mm - h), (x0, s.at_mm + h)])
    return LineString([(x1, s.at_mm - h), (x1, s.at_mm + h)])


def _extent_and_span(s: SlotV2, bounds: Bounds) -> Tuple[float, Tuple[float, float]]:
    """(size of the part along the slot's direction, the edge's span along which ``at_mm`` is measured)."""
    x0, y0, x1, y1 = bounds
    if s.edge in ("v_min", "v_max"):
        return (y1 - y0, (x0, x1))
    return (x1 - x0, (y0, y1))


# ---------------------------------------------------------------------------
# Parts: C2 and C3
# ---------------------------------------------------------------------------

class _PartsResult:
    def __init__(self) -> None:
        self.findings: List[ProposalFinding] = []
        self.built: Dict[str, Part] = {}
        self.c2_complete = True          # every C2 sub-check ran for every part
        self.c3_complete = True          # every C3 sub-check ran for every part


def _build_part(part: PartV2, ccw_outline: List[Tuple[float, float]], rects: List[Tuple[float, float, float, float]]) -> Part:
    return Part(part_id=part.id, label=part.label, perimeter=[(float(x), float(y)) for x, y in ccw_outline],
                cutouts=[Cutout(round(x0, 4), round(x1, 4), round(y0, 4), round(y1, 4)) for x0, y0, x1, y1 in rects])


def _check_outline(pi: int, part: PartV2, out: List[ProposalFinding]) -> Optional[Polygon]:
    """C2 on the outline alone. Returns the polygon when it is usable for the slot checks, else None."""
    pts = part.outline_mm
    ring = f"/parts/{pi}/outline_mm"
    ok = True
    closed = pts + [pts[0]]
    for k in range(len(closed) - 1):
        (x1, y1), (x2, y2) = closed[k], closed[k + 1]
        d = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        if d <= GEOMETRY_TOL_MM:
            out.append(ProposalFinding(
                "OUTLINE_DUPLICATE_POINT", "error",
                f"{part.id}: outline points {k} and {(k + 1) % len(pts)} are the same point ({_g(x1)}, {_g(y1)}). "
                "Do not repeat a point, and do not close the ring by repeating the first point.",
                part_id=part.id, data={"index": k}, path=f"{ring}/{k}", measured=round(d, 9), limit=GEOMETRY_TOL_MM, unit="mm"))
            ok = False
    poly = Polygon(pts)
    hull_area = MultiPoint(pts).convex_hull.area
    if hull_area < MIN_AREA_MM2:                  # collinear or tiny: nothing to cut (the hull tells it from a bow-tie)
        out.append(ProposalFinding(
            "OUTLINE_NO_AREA", "error", f"{part.id}: the outline encloses {_g(round(hull_area, 4))} mm², less than {_g(MIN_AREA_MM2)} mm².",
            part_id=part.id, path=ring, measured=round(hull_area, 6), limit=MIN_AREA_MM2, unit="mm²"))
        return None
    if not poly.is_valid:
        reason = shapely.is_valid_reason(poly)
        out.append(ProposalFinding(
            "OUTLINE_SELF_INTERSECTS", "error",
            f"{part.id}: the outline is not a simple polygon ({reason}). Edges must not cross or touch each other.",
            part_id=part.id, data={"reason": reason}, path=ring))
        return None
    if poly.area < MIN_AREA_MM2:
        out.append(ProposalFinding(
            "OUTLINE_NO_AREA", "error", f"{part.id}: the outline encloses {_g(round(poly.area, 4))} mm², less than {_g(MIN_AREA_MM2)} mm².",
            part_id=part.id, path=ring, measured=round(poly.area, 6), limit=MIN_AREA_MM2, unit="mm²"))
        return None
    x0, y0, x1, y1 = poly.bounds
    for label, size in (("width", x1 - x0), ("height", y1 - y0)):
        if not (MIN_DIMENSION_MM <= size <= MAX_DIMENSION_V2_MM):
            out.append(ProposalFinding(
                "DIMENSION_RANGE", "error",
                f"{part.id}: outline {label} {_g(round(size, 3))} mm is outside the supported range "
                f"{_g(MIN_DIMENSION_MM)} to {_g(MAX_DIMENSION_V2_MM)} mm.",
                part_id=part.id, path=ring, measured=round(size, 4),
                limit=MIN_DIMENSION_MM if size < MIN_DIMENSION_MM else MAX_DIMENSION_V2_MM, unit="mm",
                data={"dimension": label, "value_mm": round(size, 4)}))
            ok = False
    return poly if ok else None


def _check_slots(pi: int, part: PartV2, poly: Polygon, t: float, clearance: float, out: List[ProposalFinding]
                 ) -> List[Tuple[float, float, float, float]]:
    """C3 for one part. Returns the slot rectangles (valid or not) in order.

    Every part of a proposal comes from one stock class in W1d, so every mate has the class thickness and every slot has
    the same nominal width. The per-slot record (``slot_records``) states the basis.
    """
    width = nominal_slot_width(t, clearance)
    margin_req = max(2 * t, 5.0)
    min_gap = 2 * t
    bounds: Bounds = poly.bounds
    rects: List[Tuple[float, float, float, float]] = []
    for si, s in enumerate(part.slots):
        sp = f"/parts/{pi}/slots/{si}"
        where = f"{part.id}/{s.id} ({_EDGE_TEXT[s.edge]} edge, {_g(s.at_mm)} mm along it)"
        rect = slot_rect(s, width, bounds)
        rects.append(rect)
        extent, (lo, hi) = _extent_and_span(s, bounds)
        if s.depth_mm > extent / 2 + 1e-9:
            out.append(ProposalFinding(
                "SLOT_DEPTH", "error",
                f"{where}: depth {_g(s.depth_mm)} mm exceeds half the part's extent ({_g(extent / 2)} mm of {_g(round(extent, 3))} mm), "
                "which would leave too little material.",
                part_id=part.id, path=f"{sp}/depth_mm", measured=s.depth_mm, limit=round(extent / 2, 4), unit="mm",
                data={"slot": f"{part.id}/{s.id}", "extent_mm": round(extent, 4)}))
        elif s.depth_mm < 2 * t - 1e-9:
            out.append(ProposalFinding(
                "SLOT_DEPTH", "error",
                f"{where}: depth {_g(s.depth_mm)} mm is below the {_g(2 * t)} mm minimum (twice the material thickness) needed to hold a joint.",
                part_id=part.id, path=f"{sp}/depth_mm", measured=s.depth_mm, limit=2 * t, unit="mm", data={"slot": f"{part.id}/{s.id}"}))
        left, right = (s.at_mm - width / 2) - lo, hi - (s.at_mm + width / 2)
        if min(left, right) < margin_req - 1e-9:
            out.append(ProposalFinding(
                "SLOT_BOUNDS", "error",
                f"{where}: leaves {_g(round(min(left, right), 3))} mm to the nearer end of its edge ({_g(round(lo, 3))} to {_g(round(hi, 3))} mm); "
                f"at least {_g(margin_req)} mm must remain.",
                part_id=part.id, path=f"{sp}/at_mm", measured=round(min(left, right), 4), limit=margin_req, unit="mm",
                data={"slot": f"{part.id}/{s.id}", "edge_span_mm": [round(lo, 4), round(hi, 4)]}))
        mouth = slot_mouth(s, width, bounds)
        covered = mouth.intersection(poly.boundary.buffer(GEOMETRY_TOL_MM)).length
        uncovered = mouth.length - covered
        if uncovered > 10 * GEOMETRY_TOL_MM:
            out.append(ProposalFinding(
                "SLOT_MOUTH_NOT_ON_EDGE", "error",
                f"{where}: {_g(round(uncovered, 3))} mm of the {_g(round(mouth.length, 3))} mm opening is not on the part's boundary, "
                "so this is not a notch cut from the edge.",
                part_id=part.id, path=f"{sp}/at_mm", measured=round(uncovered, 4), limit=0, unit="mm", data={"slot": f"{part.id}/{s.id}"}))
        outside = box(*rect).difference(poly.buffer(GEOMETRY_TOL_MM)).area
        if outside > GEOMETRY_TOL_MM:
            out.append(ProposalFinding(
                "SLOT_OUTSIDE_PART", "error",
                f"{where}: {_g(round(outside, 3))} mm² of the slot lies outside the part's outline.",
                part_id=part.id, path=f"{sp}/depth_mm", measured=round(outside, 4), limit=0, unit="mm²", data={"slot": f"{part.id}/{s.id}"}))
    for i in range(len(rects)):
        for j in range(i + 1, len(rects)):
            a, b = box(*rects[i]), box(*rects[j])
            overlap = a.intersection(b).area
            if overlap > GEOMETRY_TOL_MM:
                out.append(ProposalFinding(
                    "SLOTS_OVERLAP", "error", f"{part.id} slots {part.slots[i].id} and {part.slots[j].id} overlap by {_g(round(overlap, 3))} mm².",
                    part_id=part.id, path=f"/parts/{pi}/slots/{j}/at_mm", measured=round(overlap, 4), limit=0, unit="mm²",
                    data={"slots": [f"{part.id}/{part.slots[i].id}", f"{part.id}/{part.slots[j].id}"]}))
            elif a.distance(b) < min_gap - 1e-9:
                out.append(ProposalFinding(
                    "SLOT_SPACING", "error",
                    f"{part.id} slots {part.slots[i].id} and {part.slots[j].id}: {_g(round(a.distance(b), 3))} mm apart; at least {_g(min_gap)} mm "
                    "(twice the thickness) of material must separate slots.",
                    part_id=part.id, path=f"/parts/{pi}/slots/{j}/at_mm", measured=round(a.distance(b), 4), limit=min_gap, unit="mm",
                    data={"slots": [f"{part.id}/{part.slots[i].id}", f"{part.id}/{part.slots[j].id}"]}))
    return rects


def _check_parts(p: ProposalV2, t: float, clearance: float, min_feature: float) -> _PartsResult:
    res = _PartsResult()
    out = res.findings
    seen: Dict[str, List[int]] = {}
    for pi, part in enumerate(p.parts):
        seen.setdefault(part.id, []).append(pi)
    for pid, idxs in seen.items():
        if len(idxs) > 1:
            out.append(ProposalFinding("PART_ID_DUPLICATE", "error", f"Part id {pid} is used {len(idxs)} times; ids must be unique.",
                                       part_id=pid, data={"count": len(idxs)}, path=f"/parts/{idxs[1]}/id",
                                       measured=len(idxs), limit=1, unit="uses"))
    total = sum(part.quantity for part in p.parts)
    if total > MAX_INSTANCES:
        out.append(ProposalFinding("TOO_MANY_PIECES", "error", f"The design has {total} physical pieces; the limit is {MAX_INSTANCES}.",
                                   data={"pieces": total, "max": MAX_INSTANCES}, path="/parts", measured=total, limit=MAX_INSTANCES, unit="pieces"))

    for pi, part in enumerate(p.parts):
        before = len(out)
        poly = _check_outline(pi, part, out)
        if poly is None:
            res.c2_complete = res.c3_complete = False         # slots and the cut solid were not examined
            continue
        rects = _check_slots(pi, part, poly, t, clearance, out)
        if len(out) > before:                                 # a slot problem: the cut solid is not worth examining
            res.c2_complete = False
            continue
        ccw = list(part.outline_mm) if is_counter_clockwise(part.outline_mm) else list(reversed(part.outline_mm))
        built = _build_part(part, ccw, rects)
        solid = built.shapely_solid()
        ring = f"/parts/{pi}/outline_mm"
        if not isinstance(solid, Polygon) or solid.interiors or solid.is_empty:
            pieces = len(getattr(solid, "geoms", [solid]))
            out.append(ProposalFinding(
                "SOLID_SPLIT_OR_HOLED", "error",
                f"{part.id}: after the slots are cut the part is {pieces} separate pieces or has a hole, so it cannot be cut as one part.",
                part_id=part.id, path=ring, measured=pieces, limit=1, unit="pieces"))
            continue
        thin = thin_features(solid, min_feature)
        if thin:
            worst = thin[0]
            out.append(ProposalFinding(
                "FEATURE_TOO_THIN", "error",
                f"{part.id}: {len(thin)} feature(s) narrower than {_g(min_feature)} mm; the thinnest is about {_g(round(worst.width_mm, 2))} mm "
                f"near ({_g(round(worst.at[0], 1))}, {_g(round(worst.at[1], 1))}) mm. Thin features tear when cut and handled.",
                part_id=part.id, path=ring, measured=round(worst.width_mm, 3), limit=min_feature, unit="mm",
                data={"features": len(thin), "at": [round(worst.at[0], 3), round(worst.at[1], 3)], "area_mm2": round(worst.area_mm2, 3)}))
            continue
        res.built[part.id] = built
    return res


# ---------------------------------------------------------------------------
# Compile
# ---------------------------------------------------------------------------

MIN_FEATURE_LIMITS_MM = (0.5, 20.0)


def min_feature_option(thickness_mm: float, min_feature_mm: Optional[float]) -> Tuple[float, str]:
    """The minimum feature width to use and a statement of where it came from."""
    if min_feature_mm is None:
        return (float(thickness_mm), "provisional default: equal to the material thickness (an untested rule of thumb)")
    return (float(min_feature_mm), "set by the request")


def slot_records(p: ProposalV2, built: Dict[str, Part], t: float, clearance: float, clearance_basis: str,
                 mates: Dict[str, Tuple[str, float]]) -> Tuple[List[dict], List[ProposalFinding]]:
    """One record per slot per instance, with every derived value (W1d design, 2.3), and SLOT_UNJOINED warnings.

    ``mates`` maps "<instance>/<slot id>" to (mate instance, mate thickness) for slots in a declared joint.
    """
    records: List[dict] = []
    warnings: List[ProposalFinding] = []
    for pi, part in enumerate(p.parts):
        if not part.slots:
            continue
        outline = Polygon(built[part.id].perimeter)
        bounds = outline.bounds
        for iid in instance_ids_v2(part):
            for si, s in enumerate(part.slots):
                ref = f"{iid}/{s.id}"
                mate = mates.get(ref)
                mate_t = mate[1] if mate else t
                w = nominal_slot_width(mate_t, clearance)
                void = box(*slot_rect(s, w, bounds)).intersection(outline)
                records.append({
                    "slot": ref, "part_id": part.id, "nominal_width_mm": w,
                    "mate": mate[0] if mate else None, "mate_thickness_mm": mate_t,
                    "slot_clearance_total_mm": clearance, "slot_clearance_basis": clearance_basis, "process": PROCESS_KIND,
                    "width_basis": "mate_thickness" if mate else "stock_class_thickness",
                    "depth_mm": s.depth_mm, "void_area_mm2": round(void.area, 6)})
        unjoined = [s for s in part.slots
                    if not any(f"{iid}/{s.id}" in mates for iid in instance_ids_v2(part))]
        for s in unjoined:
            si = part.slots.index(s)
            warnings.append(ProposalFinding(
                "SLOT_UNJOINED", "warning",
                f"{part.id}/{s.id} is in no declared joint, so its mate is unknown. It is cut for the stock class thickness "
                f"({_g(t)} mm + {_g(clearance)} mm clearance), and its engagement is not checked.",
                part_id=part.id, path=f"/parts/{pi}/slots/{si}", data={"slot": f"{part.id}/{s.id}"}, check="C3"))
    return records, warnings


def compile_v2(p: ProposalV2, thickness_mm: float, clearance_mm: float = CLEARANCE_MM,
               min_feature_mm: Optional[float] = None, stock_class_id: Optional[str] = None,
               clearance_basis: str = SLOT_CLEARANCE_BASIS) -> CompileOutcome:
    """Compile a v2 proposal for the measured thickness of its stock group. Never raises for bad content.

    ``min_feature_mm`` defaults to the thickness, which is provisional (see the module limitations). It changes which
    parts are accepted, not their geometry, but it is part of the design ID: the same ID must always mean "checked under
    the same rules", so a layout or cutting-sheet request that resends different options is refused (the ID no longer matches).
    The result lists which checks passed and failed. A check that did not run is in neither list.
    """
    t = float(thickness_mm)
    min_feature, min_feature_source = min_feature_option(t, min_feature_mm)
    lo, hi = MIN_FEATURE_LIMITS_MM
    if not (lo <= min_feature <= hi):
        raise ValueError(f"min_feature_mm must be between {lo:g} and {hi:g} mm")      # a request error, not a design finding
    findings: List[ProposalFinding] = []
    if not (MIN_THICKNESS_MM <= t <= MAX_THICKNESS_MM):
        findings.append(ProposalFinding(
            "THICKNESS_RANGE", "error",
            f"The thickness of stock group {p.stock_group} is {_g(t)} mm, outside the supported range "
            f"{_g(MIN_THICKNESS_MM)} to {_g(MAX_THICKNESS_MM)} mm.",
            path="/stock_group", measured=t, limit=MIN_THICKNESS_MM if t < MIN_THICKNESS_MM else MAX_THICKNESS_MM, unit="mm",
            data={"stock_group": p.stock_group}))
        return CompileOutcome(None, findings, set(), {"C2"})

    parts = _check_parts(p, t, clearance_mm, min_feature)
    findings += parts.findings
    expected = [iid for part in p.parts for iid in instance_ids_v2(part)]
    findings += check_placements(expected, [(a.instance, a.u_axis, a.v_axis, a.n_axis) for a in p.assembly], "assembly")
    findings += check_joint_references(p)
    for ci, check in enumerate(p.functional_checks or []):
        findings += range_findings(ci, check)

    ran: Set[str] = {"C1"}
    if parts.c2_complete:
        ran.add("C2")
    if parts.c3_complete:
        ran.add("C3")
    errors_so_far = [f for f in findings if f.severity == "error"]
    touching: List[Tuple[str, str]] = []
    if errors_so_far:
        findings.append(ProposalFinding(
            "ASSEMBLY_NOT_CHECKED", "info",
            "The collision and connectivity checks were skipped because earlier errors must be fixed first."))
    else:
        by_instance = {a.instance: a for a in p.assembly}
        index_of = {a.instance: k for k, a in enumerate(p.assembly)}
        prisms: List[Prism] = []
        try:
            for part in p.parts:
                solid = parts.built[part.id].shapely_solid()
                for iid in instance_ids_v2(part):
                    a: AssemblyV2 = by_instance[iid]
                    prisms.append(Prism(iid, solid, a.u_axis, a.v_axis, a.n_axis, a.u_offset_mm, a.v_offset_mm, a.n_offset_mm, t))
            asm, touching = assembly_findings(prisms, index_of, "assembly")
        except ValueError as e:
            asm = [ProposalFinding("ASSEMBLY_INVALID_GEOMETRY", "error", f"A cut outline is not usable for the assembly check: {e}",
                                   path="/parts", check="C5")]
        findings += asm
        ran |= {"C5", "C7"}
    failed = {f.check for f in findings if f.severity == "error" and f.check}
    passed = ran - failed
    if any(f.severity == "error" for f in findings):
        return CompileOutcome(None, findings, passed, failed)
    mates = joint_mates(p, t)
    records, unjoined = slot_records(p, parts.built, t, clearance_mm, clearance_basis, mates)
    findings += unjoined
    joints_record = evaluate_declared_joints(p, parts.built, t, records)
    fit_record = evaluate_object_fit(p.functional_checks or [], instance_solids(p, parts.built, t))
    design_id = canonical_design_id_v2(p, t, clearance_mm, min_feature_mm, stock_class_id, clearance_basis)
    return CompileOutcome(_template(p, t, clearance_mm, parts.built, touching, min_feature, min_feature_source, design_id),
                          findings, passed, failed,
                          records={"slots": records, "joints": joints_record, "object_fit": fit_record})


def instance_solids(p: ProposalV2, built: Dict[str, Part], t: float) -> List[Prism]:
    """Every instance's cut solid (voids removed) in its final pose, for the object-fit check (C8)."""
    by_instance = {a.instance: a for a in p.assembly}
    out = []
    for part in p.parts:
        solid = built[part.id].shapely_solid()
        for iid in instance_ids_v2(part):
            a = by_instance[iid]
            out.append(Prism(iid, solid, a.u_axis, a.v_axis, a.n_axis, a.u_offset_mm, a.v_offset_mm, a.n_offset_mm, t))
    return out


# ---------------------------------------------------------------------------
# Joints: references (C1) and engagement (C6, joints.py)
# ---------------------------------------------------------------------------

def _split_ref(ref: str) -> Tuple[str, str]:
    inst, sid = ref.split("/", 1)
    return inst, sid


def check_joint_references(p: ProposalV2) -> List[ProposalFinding]:
    """C1 for declared joints: every reference names an existing instance and slot, the two members differ, and no slot
    is in two joints. Geometry is not looked at here."""
    out: List[ProposalFinding] = []
    part_of = {iid: part for part in p.parts for iid in instance_ids_v2(part)}
    used: Dict[str, str] = {}
    for ji, j in enumerate(p.joints or []):
        path = f"/joints/{ji}"
        slot_refs = [(j.host, "host")] if j.type == "notch" else [(j.a, "a"), (j.b, "b")]
        members = []
        for ref, field in slot_refs:
            inst, sid = _split_ref(ref)
            members.append(inst)
            part = part_of.get(inst)
            if part is None:
                out.append(ProposalFinding("JOINT_REF_UNKNOWN", "error", f"Joint {j.id}: {field} {ref} names instance {inst}, "
                                           "which is not in the design.", path=f"{path}/{field}", check="C1",
                                           data={"joint": j.id, "ref": ref}))
                continue
            if sid not in {s.id for s in part.slots}:
                out.append(ProposalFinding("JOINT_REF_UNKNOWN", "error", f"Joint {j.id}: {field} {ref} names slot {sid}, "
                                           f"which part {part.id} does not have.", path=f"{path}/{field}", check="C1",
                                           data={"joint": j.id, "ref": ref}))
                continue
            if ref in used:
                out.append(ProposalFinding("SLOT_IN_TWO_JOINTS", "error", f"Slot {ref} is in joints {used[ref]} and {j.id}; "
                                           "a slot can be in one joint only.", path=f"{path}/{field}", check="C1",
                                           data={"joint": j.id, "ref": ref, "other_joint": used[ref]}))
            used.setdefault(ref, j.id)
        if j.type == "notch":
            members.append(j.guest)
            if j.guest not in part_of:
                out.append(ProposalFinding("JOINT_REF_UNKNOWN", "error", f"Joint {j.id}: guest {j.guest} is not an instance "
                                           "of the design.", path=f"{path}/guest", check="C1", data={"joint": j.id, "ref": j.guest}))
        if len(members) == 2 and members[0] == members[1]:
            out.append(ProposalFinding("JOINT_MEMBERS_SAME", "error", f"Joint {j.id}: both members are {members[0]}; a joint "
                                       "connects two different pieces.", path=path, check="C1", data={"joint": j.id}))
    return out


def joint_mates(p: ProposalV2, t: float) -> Dict[str, Tuple[str, float]]:
    """Slot reference -> (mate instance, mate thickness) for every slot in a declared joint. W1d: one stock class per
    proposal, so every mate has the class thickness."""
    mates: Dict[str, Tuple[str, float]] = {}
    for j in p.joints or []:
        if j.type == "notch":
            mates[j.host] = (j.guest, t)
        else:
            mates[j.a] = (_split_ref(j.b)[0], t)
            mates[j.b] = (_split_ref(j.a)[0], t)
    return mates


def evaluate_declared_joints(p: ProposalV2, built: Dict[str, Part], t: float, slot_recs: List[dict]) -> dict:
    """Build the members and slots from the compiled parts and the assembly, and run C6 (joints.py)."""
    by_instance = {a.instance: a for a in p.assembly}
    members: Dict[str, Member] = {}
    slots: Dict[str, Slot] = {}
    width_of = {r["slot"]: r["nominal_width_mm"] for r in slot_recs}
    for part in p.parts:
        solid = built[part.id].shapely_solid()
        outline = Polygon(built[part.id].perimeter)
        for iid in instance_ids_v2(part):
            a = by_instance[iid]
            frame = (a.u_axis, a.v_axis, a.n_axis, a.u_offset_mm, a.v_offset_mm, a.n_offset_mm, t)
            m = Member(iid, Prism(iid, solid, *frame), Prism(f"{iid} outline", outline, *frame))
            members[iid] = m
            for s in part.slots:
                ref = f"{iid}/{s.id}"
                slots[ref] = make_slot(ref, m, s.edge, s.at_mm, width_of[ref], s.depth_mm)
    return evaluate_joints(p.joints or [], members, slots)


def _template(p: ProposalV2, t: float, clearance: float, built: Dict[str, Part], touching: List[Tuple[str, str]],
              min_feature: float, min_feature_source: str, design_id: str) -> DesignTemplate:
    placements = tuple(AssemblyPlacement(a.instance, a.u_axis, a.v_axis, a.n_axis, a.n_offset_mm, a.u_offset_mm, a.v_offset_mm)
                       for a in p.assembly)
    order = tuple(part.id for part in p.parts)
    pieces = sum(part.quantity for part in p.parts)
    slotted = {part.id: bool(part.slots) for part in p.parts}
    cut_items = []
    for part in p.parts:
        x0, y0, x1, y1 = built[part.id].shapely_solid().bounds
        cut_items.append((part.id, part.quantity, round(x1 - x0, 3), round(y1 - y0, 3)))
    steps = list(derived_steps(t, clearance, cut_items, touching, slotted))
    for i, s in enumerate(p.assembly_steps, start=1):
        steps.append((f"Proposer's step {i} (not checked)", s))
    description = (f"{p.purpose} Imported proposal compiled for {_g(t)} mm material: {pieces} pieces, slots "
                   f"{_g(round(t + clearance, 4))} mm wide.")
    if p.rationale:
        description += f" Proposer's rationale (their words, not checked by Offcut): {p.rationale}"
    constraints = [
        f"Imported proposal (flat-sheet/2). Compiled for {_g(t)} mm material; slots are {_g(round(t + clearance, 4))} mm "
        f"({_g(clearance)} mm clearance, an assumption).",
        f"Minimum feature width {_g(min_feature)} mm ({min_feature_source}).",
        "The assembly check is exact only for axis-aligned flat parts (2.5D). It is not a general 3D check.",
        ("Declared joints are checked each on its own (engagement, seat, insertion); the assembly order is not searched."
         if p.joints else "No joints are declared, so joint engagement is not checked."),
        ("Declared objects are checked as boxes for free space and, where declared, support."
         if p.functional_checks else "No object is declared, so the fit of the intended object is not checked."),
        "Touching parts are not proof of a strong joint, and strength is not assessed.",
        "Experimental and physically untested.",
    ] + [f"Unverified (proposer's assumption): {a}" for a in p.assumptions]
    flute = {part.id: ("u" if part.grain == "along_u" else "v") for part in p.parts if part.grain != "any"}
    return DesignTemplate(
        id=design_id, name=p.name, summary=p.purpose, description=description,
        status="experimental", complexity="Simple" if pieces <= 6 else "Moderate" if pieces <= 15 else "Advanced",
        thickness_mm=t, slot_clearance_mm=clearance, min_thickness_mm=round(max(0.1, t - MIN_THICK_ALLOWANCE), 2),
        recommended_categories=("cardboard", "corrugated_cardboard"),
        parts=tuple(PartSpec(part.id, part.quantity) for part in p.parts),
        build_parts=lambda built_=built, order_=order: [built_[i] for i in order_],
        assembly_steps=tuple(steps), constraints=tuple(constraints), assembly=placements,
        category="Imported proposals", flute_axis=flute, source="imported",
        part_sources={part.id: tuple(part.sources) for part in p.parts if part.sources},
    )
