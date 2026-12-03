"""
Object fit (C8): does a declared object fit, and does it rest on something?
===========================================================================
Implements section 5 of ``.kiro/specs/proposal-pipeline/w1d-design.md`` (revision 4). Pure: no network, no files, no
clocks, no randomness. Works on ``Prism`` objects from ``assembly.py``.

An ``object_fits`` check is an axis-aligned box in the world frame (``at_mm`` is its minimum corner), a required
``up_axis`` and a required ``support`` (``below`` or ``none``).

  bottom face   the box face whose outward normal is -up. Along the up axis k it is at at[k] if up is positive and at
                at[k] + box[k] if up is negative
  envelope      the box grown by the object clearance on every face except the bottom face
  F1 free space vol(box ∩ solid(piece)) > EPS_VOL                          -> OBJECT_COLLIDES (measured: that volume)
                vol(box ∩ solid) <= EPS_VOL < vol(envelope ∩ solid)        -> OBJECT_CLEARANCE_SHORT (measured: the
                envelope volume, limit: the clearance). Faces that only touch give 0 and pass
  F2 support    only for support "below": the common seat rule of the joints (design 4.4) with the bottom face as the
                reference and every piece face whose outward normal is +up as a candidate. Slanted faces never count, and
                slot voids are never support because faces come from the cut solid. A gap g = b - c_face (along up) in
                [-EPS_LEN, seat tolerance] and a union contact area > EPS_AREA pass; anything else is OBJECT_UNSUPPORTED
  support none  F2 does not run. The result says "support not checked" and never calls the object supported or resting

Input range (C1, OBJECT_OUT_OF_RANGE): the box and its envelope must lie inside ``world_range()`` on every axis. This is a
product input limit derived from the schema's piece limits, not a geometric result: inside the range, only F1 and F2 decide.

Limitations (stated explicitly):
  - Boxes only, axis-aligned, rigid. No real object shape, no centre of mass, no tipping, no load: "rests on" means a
    face lies under the bottom face within the provisional 0.5 mm seat tolerance with some contact area, nothing more.
  - The object clearance (0.2 mm default) is a provisional assumption, separate from the slot clearance.
  - EPS_VOL (1e-6 mm³) applies to the box as well as the envelope. A box overlapping a piece by more than that collides,
    even when the overlap is a film thinner than EPS_LEN over a large face (see the W1d milestone 3 report, F3).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from shapely.geometry import box as _rect

from . import joints as _joints
from . import proposal_schema_v2 as _schema
from . import proposals as _proposals
from .assembly import AXES, Prism, shared_volume
from .joints import Face, faces, parse_direction, plane_axes, seat_rule
from .proposals import ProposalFinding

EPS_LEN = _joints.EPS_LEN
EPS_AREA = _joints.EPS_AREA
EPS_VOL = _joints.EPS_VOL

STAGE_EFFECT = ("Reported on its own (C8). Object fit is not a rung: it never raises or lowers the verification stage.")
NOT_CHECKED_SUPPORT = {"support": "not_checked", "reason": "declared support: none"}


def world_range() -> Tuple[float, float]:
    """The per-axis range every piece accepted by the flat-sheet/2 schema lies in, computed from the schema limits.

    Outline coordinates are in [0, C] and assembly offsets in [-C, C] (C = COORD_MAX_MM); thickness is at most
    MAX_THICKNESS_MM. Any world axis can be a piece's u, v or n axis, so the lowest reachable coordinate is -C and the
    highest is C + max(C, MAX_THICKNESS_MM). Read at call time, so a change to the limits changes the range.
    """
    c = float(_schema.COORD_MAX_MM)
    t = float(_proposals.MAX_THICKNESS_MM)
    return (-c, c + max(c, t))


def object_clearance(check) -> Tuple[float, str]:
    if check.clearance_mm is None:
        return float(_schema.OBJECT_CLEARANCE_DEFAULT_MM), "provisional default"
    return float(check.clearance_mm), "declared"


def box_bounds(check) -> Tuple[Dict[str, float], Dict[str, float]]:
    lo = {a: float(check.at_mm[i]) for i, a in enumerate(AXES)}
    hi = {a: float(check.at_mm[i] + check.box_mm[i]) for i, a in enumerate(AXES)}
    return lo, hi


def envelope_bounds(check) -> Tuple[Dict[str, float], Dict[str, float]]:
    """The box grown by the clearance on every face except the bottom face (the one facing -up)."""
    k, s = parse_direction(check.up_axis)
    c, _ = object_clearance(check)
    lo, hi = box_bounds(check)
    elo, ehi = dict(lo), dict(hi)
    for a in AXES:
        if a != k:
            elo[a] -= c
            ehi[a] += c
    if s > 0:
        ehi[k] += c          # bottom at lo[k]: not grown
    else:
        elo[k] -= c          # bottom at hi[k]: not grown
    return elo, ehi


def bottom_coordinate(check) -> float:
    k, s = parse_direction(check.up_axis)
    lo, hi = box_bounds(check)
    return lo[k] if s > 0 else hi[k]


def _prism(iid: str, lo: Dict[str, float], hi: Dict[str, float], k: str) -> Prism:
    a, b = plane_axes(k)
    return Prism(iid, _rect(lo[a], lo[b], hi[a], hi[b]), a, b, k, 0.0, 0.0, lo[k], hi[k] - lo[k])


def range_findings(index: int, check) -> List[ProposalFinding]:
    """C1: OBJECT_OUT_OF_RANGE for every axis side where the envelope (which contains the box) leaves world_range()."""
    lo_lim, hi_lim = world_range()
    elo, ehi = envelope_bounds(check)
    out = []
    for a in AXES:
        for value, bound, side in ((elo[a], lo_lim, "low"), (ehi[a], hi_lim, "high")):
            crossed = value < bound - EPS_LEN if side == "low" else value > bound + EPS_LEN
            if crossed:
                out.append(ProposalFinding(
                    "OBJECT_OUT_OF_RANGE", "error",
                    f"Functional check {check.id}: the object's box with its clearance reaches {a} = {round(value, 6):g} mm, "
                    f"outside the input range {lo_lim:g} to {hi_lim:g} mm. This is an input limit (no piece of a flat-sheet/2 "
                    "design can reach beyond it), not a result about whether the object fits.",
                    path=f"/functional_checks/{index}/at_mm", measured=round(value, 6), limit=bound, unit="mm", check="C1",
                    data={"check": check.id, "axis": a, "side": side}))
    return out


def check_object(index: int, check, pieces: Sequence[Prism]) -> Dict[str, Any]:
    k, s = parse_direction(check.up_axis)
    c, basis = object_clearance(check)
    lo, hi = box_bounds(check)
    elo, ehi = envelope_bounds(check)
    b = bottom_coordinate(check)
    box_p = _prism(f"{check.id} box", lo, hi, k)
    env_p = _prism(f"{check.id} envelope", elo, ehi, k)
    findings: List[dict] = []

    def fail(code: str, message: str, measured=None, limit=None, unit=None, **data) -> None:
        findings.append(ProposalFinding(code, "error", f"Functional check {check.id} ({check.object}): {message}",
                                        path=f"/functional_checks/{index}", measured=measured, limit=limit, unit=unit,
                                        check="C8", data={"check": check.id, **data}).to_json())

    per_piece = []
    for q in pieces:
        vb, ve = shared_volume(box_p, q), shared_volume(env_p, q)
        per_piece.append({"instance": q.iid, "box_mm3": vb, "envelope_mm3": ve})
        if vb > EPS_VOL:
            fail("OBJECT_COLLIDES", f"the object would share {vb:.4g} mm³ with {q.iid}.", vb, EPS_VOL, "mm³", instance=q.iid)
        elif ve > EPS_VOL:
            fail("OBJECT_CLEARANCE_SHORT", f"the object fits with no clearance, but its {c:g} mm clearance envelope "
                                           f"overlaps {q.iid} by {ve:.4g} mm³.", ve, c, "mm³", instance=q.iid)
    free_ok = not findings
    rec: Dict[str, Any] = {
        "id": check.id, "kind": check.kind, "object": check.object, "box_mm": list(check.box_mm), "at_mm": list(check.at_mm),
        "up_axis": check.up_axis, "support": check.support, "clearance_mm": c, "clearance_basis": basis,
        "bottom": {"axis": k, "coordinate_mm": b, "outward_normal": ("-" if s > 0 else "+") + k},
        "envelope": {"min_mm": [elo[a] for a in AXES], "max_mm": [ehi[a] for a in AXES]},
        "free_space": {"status": "verified" if free_ok else "failed", "pieces": per_piece},
    }
    if check.support == "below":
        a1, a2 = plane_axes(k)
        reference = Face(f"{check.id} bottom", k, b, -s, _rect(lo[a1], lo[a2], hi[a1], hi[a2]), "object bottom face")
        candidates = [f for q in pieces for f in faces(q)]
        seat = seat_rule(reference, candidates, _joints.SEAT_TOLERANCE_MM)
        rec["support_result"] = {
            "status": "verified" if seat["status"] == "passed" else "failed", "g_min_mm": seat["g_min_mm"],
            "support_area_mm2": seat["contact_area_mm2"], "contact_faces": seat["contact_faces"],
            "seat_tolerance_mm": seat["seat_tolerance_mm"], "seat_code": seat["code"],
            "note": f"A gap of up to {seat['seat_tolerance_mm']:g} mm (provisional) counts as resting on a face."}
        if seat["status"] != "passed":
            code = seat["code"]
            if code == "SEAT_GAP":
                g = seat["g_min_mm"]
                fail("OBJECT_UNSUPPORTED", f"the nearest face below is {g:.4g} mm from the object's bottom, outside 0 to "
                                           f"{seat['seat_tolerance_mm']:g} mm.", g, 0.0 if g < 0 else seat["seat_tolerance_mm"],
                     "mm", seat_code=code)
            elif code == "SEAT_NO_CONTACT":
                fail("OBJECT_UNSUPPORTED", f"the faces below touch the object over {seat['contact_area_mm2']:.4g} mm² only.",
                     seat["contact_area_mm2"], EPS_AREA, "mm²", seat_code=code)
            else:
                fail("OBJECT_UNSUPPORTED", "no flat face facing up lies under the object's bottom face (slanted faces "
                                           "and slot openings never count).", 0.0, EPS_AREA, "mm²", seat_code=code)
        summary = "free space and support verified"
    else:
        rec["support_result"] = dict(NOT_CHECKED_SUPPORT)
        summary = "free space verified; support not checked"
    rec["findings"] = findings
    rec["passed"] = not findings
    rec["status"] = "verified" if rec["passed"] else "failed"
    rec["summary"] = summary if rec["passed"] else "failed"
    return rec


def evaluate_object_fit(checks: Sequence[Any], pieces: Sequence[Prism]) -> Dict[str, Any]:
    """The object-fit result for a design (design 5.4)."""
    lo, hi = world_range()
    base = {"stage_effect": STAGE_EFFECT, "input_range_mm": [lo, hi],
            "tolerances": {"EPS_LEN_mm": EPS_LEN, "EPS_AREA_mm2": EPS_AREA, "EPS_VOL_mm3": EPS_VOL,
                           "seat_tolerance_mm": _joints.SEAT_TOLERANCE_MM,
                           "default_object_clearance_mm": _schema.OBJECT_CLEARANCE_DEFAULT_MM,
                           "basis": "provisional defaults, not measured"}}
    if not checks:
        return {"status": "not_declared", "message": "No functional checks declared; object fit was not checked.",
                "checks": [], **base}
    out = [check_object(i, c, pieces) for i, c in enumerate(checks)]
    return {"status": "verified" if all(r["passed"] for r in out) else "failed", "checks": out, **base}
