"""
Joint engagement (C6): notch and cross-lap joints
=================================================
Implements sections 4.2 to 4.6 of ``.kiro/specs/proposal-pipeline/w1d-design.md`` (revision 4). Pure: no network,
no files, no clocks, no randomness. Works on ``Prism`` objects from ``assembly.py``, so a test can build members by hand
without the compiler.

Terms
  solid(P)    the part's outline minus all of its slot voids, extruded (what is cut)
  prism(P)    the outline with no voids removed, extruded
  void_s      the material actually removed by slot s: slot rectangle intersect outline, extruded
  ê_d, ê_w    world axes of a slot's depth and width directions; ê_h the world axis of the member's thickness

Rules (codes in brackets). Numerical tolerances EPS_LEN 1e-6 mm, EPS_AREA 1e-6 mm², EPS_VOL 1e-6 mm³ are for floating
point only. Fabrication allowances are separate: play 0 to 0.5 mm, seat tolerance 0.5 mm (both provisional).
  N0 orientation  guest thickness axis = ê_w, insert = ±ê_d                               [JOINT_ORIENTATION]
  N1 play         0 <= slot width - guest thickness <= 0.5 mm                              [JOINT_PLAY]
  N2 interference vol(solid(G) ∩ solid(H)) <= EPS_VOL. Not C5's 1 mm³: inside a declared joint any overlap counts
                                                                                           [JOINT_INTERFERENCE]
  N3 occupancy    vol((solid(G) ∩ prism(H)) \\ void_s) <= EPS_VOL                          [JOINT_OUTSIDE_SLOT]
  N4 engagement   vol(solid(G) ∩ void_s) > EPS_VOL                                         [JOINT_NOT_ENGAGED]
  N5 seating      common seat rule: SEAT_GAP, SEAT_NO_CONTACT, SEAT_NO_BEARING_FACE
  N6 insertion    pairwise and scene-wide (below)
A cross-lap applies N0, N1, N3, N4 to each slot with the other member as the guest, N2 once, and the mutual_bottoms seat.

Insertion. For a moving member P travelling along d into its final pose, against fixed pieces O:
  s     = the distance at which P's bounding box, moved back along -d, clears the bounding box of all of O; plus 1 mm
  sweep = solid(P) ⊕ {-t·d : t in [0, s]}. Exact: along P's thickness axis the slab is lengthened; in P's plane the
          Minkowski sum of a polygon with a segment is the polygon, its translate, and the parallelogram swept by every edge
  blocked when vol(sweep ∩ solid(Q)) > EPS_VOL for some Q in O
Pairwise: O is the partner only. It tests whether the two members can come together at all. For two bodies the two
directions of a cross-lap must agree (relative motion), so a disagreement is an internal error (INSERTION_INCONSISTENT).
Scene-wide: O is every other instance in its final pose. It tests whether P can go in last, from fully outside the
object, along the declared direction. The two directions may differ. A pairwise volume failure implies a scene failure,
and a violation of that is an internal error too.

Limitations (stated explicitly):
  - Only axis-aligned flat members (2.5D), only straight insertion along one world axis, only notch and cross-lap.
  - Scene-wide insertion is NOT an assembly sequence check: it tests each member inserted last along one declared
    direction, with everything else in place. No order is searched, no other path is tried, and a scene failure does
    not mean the object cannot be assembled. ``assembly_sequence`` is always reported as not checked.
  - Rigid geometry only: no compression of board, no bending, no friction, no strength. Passing says the declared
    geometry is consistent; it says nothing about whether the joint holds.
  - A slanted face never seats (conservative). The ``host_edge`` seat is refused at parse time.
  - A third piece that overlaps P's final pose by less than C5's 1 mm³ still blocks the scene-wide check, because C6
    counts any volume above EPS_VOL.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

import shapely
from shapely import affinity
from shapely.geometry import LineString, Polygon, box
from shapely.geometry.polygon import orient

from .assembly import AXES, Prism, _polygonal, shared_volume
from .proposals import ProposalFinding

EPS_LEN = 1e-6
EPS_AREA = 1e-6
EPS_VOL = 1e-6
EPS_ANG = 1e-9
MAX_PLAY_MM = 0.5
SEAT_TOLERANCE_MM = 0.5
START_CLEARANCE_MM = 1.0

STAGE_EFFECT = ("Counted in the verification stage (C6): joints_verified needs at least one declared joint and every "
                "declared joint passing. A failed joint keeps the design at layout_verified.")
ASSEMBLY_SEQUENCE = {"check": "assembly_sequence", "status": "not_checked",
                     "reason": ("Each joint was checked for insertion last along its declared direction, with all other "
                                "pieces in place. No assembly order was searched.")}
STRUCTURAL = "Strength, stability and whether a joint holds are not assessed."

_EDGE = {"u_min": ("u", -1), "u_max": ("u", +1), "v_min": ("v", -1), "v_max": ("v", +1)}


class InsertionInconsistent(RuntimeError):
    """Two computations that must agree did not. An internal error: the joint is never reported as passing."""


# ---------------------------------------------------------------------------
# Members, slots, directions
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Member:
    iid: str
    solid: Prism        # outline minus every void
    outline: Prism      # outline with no voids, same frame

    @property
    def thickness(self) -> float:
        return self.solid.thickness


@dataclass(frozen=True)
class Slot:
    ref: str            # "<instance>/<slot id>"
    member: str
    edge: str
    width: float
    depth: float
    void: Prism         # the removed material, in the member's frame
    bottom_local: float  # coordinate of the slot bottom along the depth axis, in part coordinates


def world_axis(p: Prism, local: str) -> str:
    return {"u": p.u_axis, "v": p.v_axis, "n": p.n_axis}[local]


def _offset(p: Prism, local: str) -> float:
    return {"u": p.u_offset, "v": p.v_offset, "n": p.n_offset}[local]


def depth_local(edge: str) -> str:
    return _EDGE[edge][0]


def width_local(edge: str) -> str:
    return "v" if depth_local(edge) == "u" else "u"


def parse_direction(d: str) -> Tuple[str, int]:
    if len(d) != 2 or d[0] not in "+-" or d[1] not in AXES:
        raise ValueError(f"direction must be one of +x, -x, +y, -y, +z, -z, got {d!r}")
    return d[1], (1 if d[0] == "+" else -1)


def fmt_direction(axis: str, sign: int) -> str:
    return ("+" if sign > 0 else "-") + axis


def mouth_direction(member: Member, slot: Slot) -> Tuple[str, int]:
    """World direction the slot opens toward: the outward normal of the edge it is cut from."""
    local, sign = _EDGE[slot.edge]
    return world_axis(member.solid, local), sign


def slot_rectangle(outline: Polygon, edge: str, at: float, width: float, depth: float) -> Tuple[float, float, float, float]:
    """The slot as (x0, y0, x1, y1) in part coordinates, from the bounding-box edge it opens on. Recomputed here from
    the declared slot, not taken from the compiler, so the joint check does not depend on the compiler's cutouts."""
    x0, y0, x1, y1 = outline.bounds
    h = width / 2.0
    if edge == "v_min":
        return (at - h, y0, at + h, y0 + depth)
    if edge == "v_max":
        return (at - h, y1 - depth, at + h, y1)
    if edge == "u_min":
        return (x0, at - h, x0 + depth, at + h)
    return (x1 - depth, at - h, x1, at + h)


def make_slot(ref: str, member: Member, edge: str, at: float, width: float, depth: float) -> Slot:
    outline = member.outline.solid
    rect = slot_rectangle(outline, edge, at, width, depth)
    void = _polygonal(box(*rect).intersection(outline))
    if not isinstance(void, Polygon) or void.area <= EPS_AREA:
        raise ValueError(f"{ref}: the slot removes no single region of material")
    x0, y0, x1, y1 = outline.bounds
    bottom = {"v_min": y0 + depth, "v_max": y1 - depth, "u_min": x0 + depth, "u_max": x1 - depth}[edge]
    p = member.solid
    return Slot(ref, member.iid, edge, width, depth,
                Prism(f"{ref} void", void, p.u_axis, p.v_axis, p.n_axis, p.u_offset, p.v_offset, p.n_offset, p.thickness),
                bottom)


# ---------------------------------------------------------------------------
# Faces and the common seat rule (design 4.4)
# ---------------------------------------------------------------------------

def plane_axes(axis: str) -> Tuple[str, str]:
    a, b = (x for x in AXES if x != axis)
    return a, b


@dataclass(frozen=True)
class Face:
    owner: str
    axis: str            # world axis of the normal
    coord: float         # plane coordinate along that axis
    normal: int          # +1 or -1: outward normal is normal * ê_axis
    region: Any          # polygon(s) in plane_axes(axis) coordinates
    label: str

    def describe(self) -> dict:
        return {"owner": self.owner, "plane": f"{self.axis} = {self.coord:g}", "normal": fmt_direction(self.axis, self.normal),
                "face": self.label}


def _rect_region(p: Prism, la: str, ia: Tuple[float, float], lb: str, ib: Tuple[float, float], axis: str) -> Polygon:
    """A rectangle given by intervals along two local axes of ``p``, in the world plane normal to ``axis``."""
    wa, wb = world_axis(p, la), world_axis(p, lb)
    a = (ia[0] + _offset(p, la), ia[1] + _offset(p, la))
    b = (ib[0] + _offset(p, lb), ib[1] + _offset(p, lb))
    if (wa, wb) == plane_axes(axis):
        return box(a[0], b[0], a[1], b[1])
    return box(b[0], a[0], b[1], a[1])


def faces(p: Prism) -> List[Face]:
    """Every planar face of the prism whose normal is a world axis. Faces of edges that are not parallel to a coordinate
    axis (sine of the angle above EPS_ANG) are left out: they are never bearing faces (design 4.4, non-parallel faces)."""
    t = p.thickness
    region = p.polygon_in(plane_axes(p.n_axis))
    out = [Face(p.iid, p.n_axis, p.n_offset, -1, region, "thickness face (low side)"),
           Face(p.iid, p.n_axis, p.n_offset + t, +1, region, "thickness face (high side)")]
    poly = orient(p.solid, 1.0)              # exterior counter-clockwise: outward normal of edge (dx, dy) is (dy, -dx)
    for ring in (poly.exterior, *poly.interiors):
        pts = list(ring.coords)
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            dx, dy = x2 - x1, y2 - y1
            length = math.hypot(dx, dy)
            if length <= EPS_LEN:
                continue
            if abs(dy) / length <= EPS_ANG:                           # runs along u; normal along v
                sign = 1 if -dx > 0 else -1
                reg = _rect_region(p, "u", (min(x1, x2), max(x1, x2)), "n", (0.0, t), p.v_axis)
                out.append(Face(p.iid, p.v_axis, (y1 + y2) / 2 + p.v_offset, sign, reg, "edge face"))
            elif abs(dx) / length <= EPS_ANG:                         # runs along v; normal along u
                sign = 1 if dy > 0 else -1
                reg = _rect_region(p, "v", (min(y1, y2), max(y1, y2)), "n", (0.0, t), p.u_axis)
                out.append(Face(p.iid, p.u_axis, (x1 + x2) / 2 + p.u_offset, sign, reg, "edge face"))
    return out


def slot_bottom_face(member: Member, slot: Slot) -> Face:
    """The part of the void's boundary on the slot's bottom line, through the member's thickness. Its outward normal
    (from the member's material) points toward the mouth."""
    p = member.solid
    dl, wl = depth_local(slot.edge), width_local(slot.edge)
    _, sign = _EDGE[slot.edge]
    void = slot.void.solid
    x0, y0, x1, y1 = void.bounds
    b = slot.bottom_local
    line = LineString([(x0 - 1, b), (x1 + 1, b)]) if dl == "v" else LineString([(b, y0 - 1), (b, y1 + 1)])
    pieces = void.boundary.intersection(line.buffer(EPS_LEN))
    k = 0 if wl == "u" else 1
    intervals = []
    for g in getattr(pieces, "geoms", [pieces]):
        if g.is_empty:
            continue
        cs = shapely.get_coordinates(g)[:, k]
        lo, hi = float(cs.min()), float(cs.max())
        if hi - lo > EPS_LEN:
            intervals.append((lo, hi))
    axis = world_axis(p, dl)
    regions = [_rect_region(p, wl, iv, "n", (0.0, p.thickness), axis) for iv in intervals]
    region = shapely.union_all(regions) if regions else Polygon()
    return Face(member.iid, axis, b + _offset(p, dl), sign, region, f"bottom of {slot.ref}")


def seat_rule(reference: Face, candidates: Sequence[Face], tolerance: Optional[float] = None) -> Dict[str, Any]:
    """The common seat rule of design 4.4. Returns the record; ``code`` is None when the seat passes."""
    tol = SEAT_TOLERANCE_MM if tolerance is None else tolerance
    sigma = reference.normal
    rec: Dict[str, Any] = {"status": "failed", "reference": reference.describe(), "g_min_mm": None, "contact_area_mm2": 0.0,
                           "contact_faces": [], "seat_tolerance_mm": tol, "code": None}
    overlaps = []
    for f in candidates:
        if f.axis != reference.axis or f.normal != -sigma:
            continue
        o = _polygonal(reference.region.intersection(f.region))
        if o.area > EPS_AREA:
            overlaps.append((sigma * (f.coord - reference.coord), o, f))
    if not overlaps:
        rec["code"] = "SEAT_NO_BEARING_FACE"
        return rec
    g_min = min(g for g, _, _ in overlaps)
    contact = [(g, o, f) for g, o, f in overlaps if g <= g_min + EPS_LEN]
    area = shapely.union_all([o for _, o, _ in contact]).area
    rec.update(g_min_mm=g_min, contact_area_mm2=area, contact_faces=[f.describe() for _, _, f in contact])
    if not (-EPS_LEN <= g_min <= tol + EPS_LEN):
        rec["code"] = "SEAT_GAP"
    elif area <= EPS_AREA:
        rec["code"] = "SEAT_NO_CONTACT"
    else:
        rec["status"] = "passed"
    return rec


# ---------------------------------------------------------------------------
# Insertion (design 4.5)
# ---------------------------------------------------------------------------

def start_distance(p: Prism, axis: str, sign: int, obstacles: Sequence[Prism]) -> float:
    """How far back along -d the member must start so its bounding box is clear of every obstacle's, plus 1 mm."""
    if not obstacles:
        return START_CLEARANCE_MM
    lo = min(o.aabb()[axis][0] for o in obstacles)
    hi = max(o.aabb()[axis][1] for o in obstacles)
    p_lo, p_hi = p.aabb()[axis]
    gap = (p_hi - lo) if sign > 0 else (hi - p_lo)
    return max(0.0, gap) + START_CLEARANCE_MM


def sweep(p: Prism, axis: str, sign: int, distance: float) -> Prism:
    """The region the member occupies on its way in: solid(P) ⊕ {-t·d : t in [0, distance]}. Exact."""
    disp = -sign * distance
    if axis == p.n_axis:
        return Prism(f"{p.iid} sweep", p.solid, p.u_axis, p.v_axis, p.n_axis, p.u_offset, p.v_offset,
                     p.n_offset + min(0.0, disp), p.thickness + abs(disp))
    du, dv = (disp, 0.0) if axis == p.u_axis else (0.0, disp)
    poly = p.solid
    parts = [poly, affinity.translate(poly, du, dv)]
    for ring in (poly.exterior, *poly.interiors):
        pts = list(ring.coords)
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            quad = Polygon([(x1, y1), (x2, y2), (x2 + du, y2 + dv), (x1 + du, y1 + dv)])
            if quad.area > 0:
                parts.append(quad)
    region = shapely.union_all(parts)
    if not isinstance(region, Polygon):
        raise InsertionInconsistent(f"{p.iid}: the swept region is not one polygon")
    return Prism(f"{p.iid} sweep", region, p.u_axis, p.v_axis, p.n_axis, p.u_offset, p.v_offset, p.n_offset, p.thickness)


def blocked(p: Prism, axis: str, sign: int, obstacles: Sequence[Prism]) -> Tuple[float, List[Dict[str, Any]]]:
    """(start distance, the obstacles the sweep passes through with their swept interference in mm³)."""
    s = start_distance(p, axis, sign, obstacles)
    if not obstacles:
        return s, []
    sw = sweep(p, axis, sign, s)
    out = []
    for q in obstacles:
        v = shared_volume(sw, q)
        if v > EPS_VOL:
            out.append({"instance": q.iid, "swept_mm3": v})
    return s, out


def scene_obstacles(scene: Sequence[Member], moving: str) -> List[Prism]:
    """Every other instance in its final pose. Only the moving member is left out."""
    return [m.solid for m in scene if m.iid != moving]


def _insertion_check(moving: Member, axis: str, sign: int, obstacles: Sequence[Prism], mouth_ok: Optional[bool]) -> Dict[str, Any]:
    s, blk = blocked(moving.solid, axis, sign, obstacles)
    rec: Dict[str, Any] = {"moving": moving.iid, "direction": fmt_direction(axis, sign), "start_distance_mm": s,
                           "obstacles": [o.iid for o in obstacles], "blocked_by": blk, "volume_ok": not blk}
    if mouth_ok is not None:
        rec["mouth_ok"] = mouth_ok
    rec["passed"] = (not blk) and (mouth_ok is not False)
    return rec


# ---------------------------------------------------------------------------
# Joint records
# ---------------------------------------------------------------------------

class _Joint:
    def __init__(self, index: int, jid: str, kind: str, members: Dict[str, str], insert: str) -> None:
        self.index, self.jid, self.kind = index, jid, kind
        self.rec: Dict[str, Any] = {"id": jid, "type": kind, **members, "insert": insert, "rules": [], "seat": None,
                                    "insertion": None, "findings": [], "passed": False}

    def fail(self, code: str, message: str, measured: Optional[float] = None, limit: Optional[float] = None,
             unit: Optional[str] = None, **data: Any) -> None:
        self.rec["findings"].append(ProposalFinding(
            code, "error", f"Joint {self.jid}: {message}", path=f"/joints/{self.index}", measured=measured, limit=limit,
            unit=unit, data={"joint": self.jid, **data}, check="C6").to_json())

    def rule(self, name: str, passed: bool, measured: Optional[float], limit: Optional[float], unit: Optional[str],
             code: str, message: str, **data: Any) -> None:
        self.rec["rules"].append({"rule": name, "passed": passed, "measured": measured, "limit": limit, "unit": unit, **data})
        if not passed:
            self.fail(code, message, measured, limit, unit, **data)

    def finish(self) -> Dict[str, Any]:
        self.rec["passed"] = not self.rec["findings"]
        return self.rec


def _orientation(j: _Joint, host: Member, slot: Slot, guest: Member, axis: str) -> None:
    want_n = world_axis(host.solid, width_local(slot.edge))
    want_d = world_axis(host.solid, depth_local(slot.edge))
    ok = guest.solid.n_axis == want_n and axis == want_d
    j.rule("N0 orientation", ok, None, None, None, "JOINT_ORIENTATION",
           f"{slot.ref}: the mating piece {guest.iid} must have its thickness along {want_n} (the slot's width) and be "
           f"inserted along ±{want_d} (the slot's depth); it has its thickness along {guest.solid.n_axis} and is inserted "
           f"along {axis}.", slot=slot.ref, guest=guest.iid)


def _volumes(j: _Joint, host: Member, slot: Slot, guest: Member) -> None:
    play = slot.width - guest.thickness
    j.rule("N1 play", -EPS_LEN <= play <= MAX_PLAY_MM + EPS_LEN, play, MAX_PLAY_MM, "mm", "JOINT_PLAY",
           f"{slot.ref} is {slot.width:g} mm wide for {guest.iid}, {guest.thickness:g} mm thick: play {play:.4g} mm, "
           f"outside 0 to {MAX_PLAY_MM:g} mm.", slot=slot.ref)
    in_void = shared_volume(guest.solid, slot.void)
    outside = max(0.0, shared_volume(guest.solid, host.outline) - in_void)
    j.rule("N3 occupancy", outside <= EPS_VOL, outside, EPS_VOL, "mm³", "JOINT_OUTSIDE_SLOT",
           f"{outside:.4g} mm³ of {guest.iid} lies inside {host.iid}'s outline but outside {slot.ref}.", slot=slot.ref)
    j.rule("N4 engagement", in_void > EPS_VOL, in_void, EPS_VOL, "mm³", "JOINT_NOT_ENGAGED",
           f"{guest.iid} does not enter {slot.ref} ({in_void:.4g} mm³ inside the slot).", slot=slot.ref)


def _interference(j: _Joint, a: Member, b: Member) -> None:
    v = shared_volume(a.solid, b.solid)
    j.rule("N2 interference", v <= EPS_VOL, v, EPS_VOL, "mm³", "JOINT_INTERFERENCE",
           f"{a.iid} and {b.iid} share {v:.4g} mm³ of material. Inside a declared joint any shared volume is an error.",
           members=[a.iid, b.iid])


def _seat_findings(j: _Joint, seat: Dict[str, Any]) -> None:
    code = seat.get("code")
    if seat["status"] == "passed" or code is None:
        return
    if code == "SEAT_GAP":
        g = seat["g_min_mm"]
        bound = 0.0 if g < 0 else seat["seat_tolerance_mm"]
        j.fail(code, f"the seat gap is {g:.4g} mm, outside 0 to {seat['seat_tolerance_mm']:g} mm "
                     f"({'penetration' if g < 0 else 'not resting'}).", g, bound, "mm")
    elif code == "SEAT_NO_CONTACT":
        j.fail(code, f"the seat faces touch over {seat['contact_area_mm2']:.4g} mm², which is no contact area.",
               seat["contact_area_mm2"], EPS_AREA, "mm²")
    elif code == "SEAT_NO_BEARING_FACE":
        j.fail(code, "no face of the mating piece is parallel to the reference face and overlaps it, so the piece has "
                     "nothing to rest on (slanted faces never seat).")
    else:
        j.fail(code, seat.get("reason", "the seat was not computed."))


def _insertion_findings(j: _Joint, name: str, slot: Slot, pair: Dict[str, Any], scene: Dict[str, Any]) -> None:
    if pair.get("mouth_ok") is False:
        j.fail("INSERTION_MOUTH", f"{name}: {slot.ref} does not open toward the direction {pair['moving']} comes from "
                                  f"({pair['direction']} travel).", check_name=name, slot=slot.ref)
    if not pair["volume_ok"]:
        v = sum(b["swept_mm3"] for b in pair["blocked_by"])
        j.fail("INSERTION_BLOCKED_PAIRWISE", f"{name}: moving {pair['moving']} along {pair['direction']} passes through its "
                                             f"partner ({v:.4g} mm³).", v, EPS_VOL, "mm³", check_name=name, slot=slot.ref,
               blocked_by=pair["blocked_by"])
    elif not scene["volume_ok"]:
        v = sum(b["swept_mm3"] for b in scene["blocked_by"])
        who = ", ".join(b["instance"] for b in scene["blocked_by"])
        j.fail("INSERTION_BLOCKED_SCENE", f"{name}: not insertable last along {scene['direction']} with all other pieces "
                                          f"in place: {pair['moving']} would pass through {who} ({v:.4g} mm³). An "
                                          "assembly order was not searched, so this does not mean the object cannot be "
                                          "assembled.", v, EPS_VOL, "mm³", check_name=name, slot=slot.ref,
               blocked_by=scene["blocked_by"])


def _check_invariant(pair: Dict[str, Any], scene: Dict[str, Any]) -> None:
    if not pair["volume_ok"] and scene["volume_ok"]:
        raise InsertionInconsistent(f"{pair['moving']} along {pair['direction']}: blocked by its partner alone but not "
                                    "with the whole scene, whose obstacles include the partner")


def check_notch(index: int, jid: str, host: Member, slot: Slot, guest: Member, insert: str,
                scene: Sequence[Member]) -> Dict[str, Any]:
    axis, sign = parse_direction(insert)
    j = _Joint(index, jid, "notch", {"host": slot.ref, "guest": guest.iid}, insert)
    _orientation(j, host, slot, guest, axis)
    _volumes(j, host, slot, guest)
    _interference(j, guest, host)
    seat = seat_rule(slot_bottom_face(host, slot), faces(guest.solid))
    seat["kind"] = "slot_bottom"
    j.rec["seat"] = seat
    _seat_findings(j, seat)
    mouth_ok = mouth_direction(host, slot) == (axis, -sign)
    pair = _insertion_check(guest, axis, sign, [host.solid], mouth_ok)
    whole = _insertion_check(guest, axis, sign, scene_obstacles(scene, guest.iid), None)
    _check_invariant(pair, whole)
    j.rec["insertion"] = {"pairwise": {"insert": pair}, "scene": {"insert": whole}}
    _insertion_findings(j, "insert", slot, pair, whole)
    return j.finish()


def check_cross_lap(index: int, jid: str, a: Member, sa: Slot, b: Member, sb: Slot, insert: str,
                    scene: Sequence[Member]) -> Dict[str, Any]:
    axis, sign = parse_direction(insert)
    j = _Joint(index, jid, "cross_lap", {"a": sa.ref, "b": sb.ref}, insert)
    _orientation(j, a, sa, b, axis)
    _orientation(j, b, sb, a, axis)
    _volumes(j, a, sa, b)
    _volumes(j, b, sb, a)
    _interference(j, a, b)
    mouth_a = mouth_direction(a, sa) == (axis, sign)
    mouth_b = mouth_direction(b, sb) == (axis, -sign)
    if mouth_a and mouth_b:
        seat = seat_rule(slot_bottom_face(a, sa), [slot_bottom_face(b, sb)])
    else:
        seat = {"status": "not_computed", "code": "SEAT_NOT_COMPUTED",
                "reason": "the slots do not open toward each other along the insertion direction, so they have no "
                          "facing bottoms to compare"}
    seat["kind"] = "mutual_bottoms"
    j.rec["seat"] = seat
    _seat_findings(j, seat)
    pair_a = _insertion_check(a, axis, sign, [b.solid], mouth_a)
    pair_b = _insertion_check(b, axis, -sign, [a.solid], mouth_b)
    if pair_a["volume_ok"] != pair_b["volume_ok"]:
        raise InsertionInconsistent(f"{a.iid} into {b.iid} and {b.iid} into {a.iid} disagree although the relative "
                                    "motion is the same")
    scene_a = _insertion_check(a, axis, sign, scene_obstacles(scene, a.iid), None)
    scene_b = _insertion_check(b, axis, -sign, scene_obstacles(scene, b.iid), None)
    _check_invariant(pair_a, scene_a)
    _check_invariant(pair_b, scene_b)
    j.rec["insertion"] = {"pairwise": {"insert_a": pair_a, "insert_b": pair_b},
                          "scene": {"insert_a": scene_a, "insert_b": scene_b}}
    _insertion_findings(j, "insert_a", sa, pair_a, scene_a)
    _insertion_findings(j, "insert_b", sb, pair_b, scene_b)
    return j.finish()


def evaluate_joints(declared: Sequence[Any], members: Dict[str, Member], slots: Dict[str, Slot]) -> Dict[str, Any]:
    """The joints result for a design (design 4.6). ``declared`` are parsed JointV2 objects whose references the
    compiler has already resolved. An internal inconsistency fails the joint; it is never shown as a pass."""
    base = {"stage_effect": STAGE_EFFECT, "assembly_sequence": dict(ASSEMBLY_SEQUENCE), "structural": STRUCTURAL,
            "tolerances": {"EPS_LEN_mm": EPS_LEN, "EPS_AREA_mm2": EPS_AREA, "EPS_VOL_mm3": EPS_VOL,
                           "play_mm": [0.0, MAX_PLAY_MM], "seat_tolerance_mm": SEAT_TOLERANCE_MM,
                           "basis": "provisional defaults, not measured"}}
    if not declared and len(members) == 1:
        # W1d milestone 4 amendment: a single physical piece has nothing to join. Takes precedence over not_declared.
        # (A single-piece design cannot declare a valid joint: the members must differ, JOINT_MEMBERS_SAME.)
        return {"status": "not_applicable", "message": "Single-piece design: there is no joint to check.", "joints": [],
                **base}
    if not declared:
        return {"status": "not_declared", "message": "No joints declared; joint engagement was not checked.", "joints": [],
                **base}
    scene = list(members.values())
    out = []
    for i, jd in enumerate(declared):
        try:
            if jd.type == "notch":
                s = slots[jd.host]
                out.append(check_notch(i, jd.id, members[s.member], s, members[jd.guest], jd.insert, scene))
            else:
                sa, sb = slots[jd.a], slots[jd.b]
                out.append(check_cross_lap(i, jd.id, members[sa.member], sa, members[sb.member], sb, jd.insert, scene))
        except InsertionInconsistent as e:
            j = _Joint(i, jd.id, jd.type, {}, jd.insert)
            j.fail("INSERTION_INCONSISTENT", f"internal error, the joint is not passed: {e}.")
            out.append(j.finish())
    status = "verified" if all(r["passed"] for r in out) else "failed"
    return {"status": status, "joints": out, **base}
