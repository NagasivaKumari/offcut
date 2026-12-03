"""
Design proposal compiler (``flat-sheet/1``)
===========================================
Turns a parsed ``Proposal`` into a ``DesignTemplate`` or into findings that say
exactly what is wrong, with numbers. It is a pure function: no network, no
files, no randomness. The proposer is never trusted; every number used
here is recomputed.

What it checks
  PART        dimension ranges, slot width, depth, bounds and spacing
  PLACEMENT   every physical piece placed once, axes are a permutation of x, y, z
  ASSEMBLY    2.5D collision between pieces, and connectivity of the whole

2.5D assembly check: each piece is a flat polygon (perimeter minus slots)
extruded by the material thickness along one world axis. For axis-aligned
pieces this is exact:
  - same thickness axis: slab overlap in 1D plus 2D polygon intersection;
  - different thickness axes: the 3D overlap reduces to 1D interval overlaps
    of the two polygons after clipping each to the other's slab.

Limitations (stated explicitly):
  - Not a general 3D collision engine. Rotated, bent or curved parts are out
    of scope and cannot be expressed in ``flat-sheet/1``.
  - "Touching" (centre gap under 0.3 mm) is not a joint-strength claim.
  - The 0.2 mm slot clearance is an assumption shared with the generators,
    not a measured value.
  - Compiling does not show a design fits anybody's material. That is the
    compatibility engine's job.
"""
from __future__ import annotations

import hashlib
import json
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from . import _FAB_DIR  # noqa: F401
from parts import Cutout, Part

from .assembly import CONTACT_GROW_MM, COLLISION_VOLUME_MM3, Prism, contact_graph
from .proposal_schema import PartIn, PlacementIn, Proposal
from .templates import AssemblyPlacement, DesignTemplate, PartSpec

CLEARANCE_MM = 0.2
SLOT_WIDTH_TOLERANCE_MM = 0.1
MIN_DIMENSION_MM = 10.0
MAX_DIMENSION_MM = 600.0
MIN_THICKNESS_MM = 0.5
MAX_THICKNESS_MM = 12.0
MAX_PIECES = 40
MIN_THICK_ALLOWANCE = 0.3
_AXES = ("x", "y", "z")


# Which check (C1 to C9, see stages.py) each finding code belongs to.
CODE_CHECK: Dict[str, str] = {
    "SCHEMA_INVALID": "C1", "PART_ID_DUPLICATE": "C1", "TOO_MANY_PIECES": "C1",
    "PLACEMENT_COVERAGE": "C1", "PLACEMENT_AXES": "C1",
    "THICKNESS_RANGE": "C2", "DIMENSION_RANGE": "C2",
    "OUTLINE_DUPLICATE_POINT": "C2", "OUTLINE_SELF_INTERSECTS": "C2", "OUTLINE_NO_AREA": "C2",
    "SOLID_SPLIT_OR_HOLED": "C2", "FEATURE_TOO_THIN": "C2",
    "SLOT_WIDTH": "C3", "SLOT_DEPTH": "C3", "SLOT_BOUNDS": "C3", "SLOT_SPACING": "C3",
    "SLOT_MOUTH_NOT_ON_EDGE": "C3", "SLOT_OUTSIDE_PART": "C3", "SLOTS_OVERLAP": "C3",
    "STOCK_GROUP_UNKNOWN": "C1", "SCHEMA_VERSION_NOT_ENABLED": "C1", "ASSEMBLY_INVALID_GEOMETRY": "C5",
    "PART_TOO_LARGE": "C4", "NO_USABLE_MATERIAL": "C4", "THICKNESS_TOO_THICK": "C4", "THICKNESS_TOO_THIN": "C4",
    "THICKNESS_UNKNOWN": "C4", "THICKNESS_OFF_NOMINAL": "C4", "AREA_INSUFFICIENT": "C4",
    "ASSEMBLY_COLLISION": "C5", "ASSEMBLY_NOT_CHECKED": "C5", "ASSEMBLY_DISCONNECTED": "C7",
    "QUANTITY_INSUFFICIENT": "C9", "PLACEMENT_INVALID": "C9", "NOTHING_PLACED": "C9",
}


@dataclass(frozen=True)
class ProposalFinding:
    """One engine finding.

    ``check`` is C1 to C9. ``path`` is a JSON pointer into the proposal (None when the finding is
    about the stock, not the proposal). ``measured`` and ``limit`` carry the numbers when a number
    is involved. ``data`` keeps the earlier free-form numbers for compatibility.
    """
    code: str
    severity: str                     # "error" | "warning" | "info"
    message: str
    part_id: Optional[str] = None
    data: Dict[str, object] = field(default_factory=dict)
    path: Optional[str] = None
    measured: Optional[float] = None
    limit: Optional[float] = None
    unit: Optional[str] = None
    check: Optional[str] = None

    def __post_init__(self) -> None:
        if self.check is None:
            object.__setattr__(self, "check", CODE_CHECK.get(self.code))

    def to_json(self) -> dict:
        return {"code": self.code, "check": self.check, "severity": self.severity, "path": self.path,
                "message": self.message, "measured": self.measured, "limit": self.limit, "unit": self.unit,
                "part_id": self.part_id, "data": dict(self.data)}


@dataclass
class CompileOutcome:
    template: Optional[DesignTemplate]
    findings: List[ProposalFinding]
    checks_passed: Set[str] = field(default_factory=set)
    checks_failed: Set[str] = field(default_factory=set)
    # flat-sheet/2 only: derived values recorded in the compiled result (slot widths, joints, object fit). Empty for v1.
    records: Dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.template is not None and not any(f.severity == "error" for f in self.findings)


def _g(v: float) -> str:
    return f"{v:g}"


ID_NAMESPACE = "imported"
ID_VERSION = 1


def canonical_design_id(p: Proposal, clearance_mm: float = CLEARANCE_MM) -> str:
    """Deterministic, namespaced ID: ``imported:`` plus 16 hex characters of a SHA-256 hash.

    The hash covers the canonical proposal (sorted keys, no whitespace), the slot clearance the
    design is compiled with and an ID version. The same input always gives the same ID, key order
    in the source JSON does not matter, and changing any compiled number changes the ID.
    """
    canon = json.dumps(
        {"id_version": ID_VERSION, "slot_clearance_mm": clearance_mm,
         "proposal": p.model_dump(by_alias=True, mode="json")},
        sort_keys=True, separators=(",", ":"))
    return f"{ID_NAMESPACE}:" + hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]


def instance_ids(part: PartIn) -> List[str]:
    return [part.id] if part.quantity == 1 else [f"{part.id}#{n}" for n in range(1, part.quantity + 1)]


# ---------------------------------------------------------------------------
# Parts
# ---------------------------------------------------------------------------

def build_part(p: PartIn) -> Part:
    """Rectangle with edge slots, in the same convention as ``generators._strip``."""
    w, h = float(p.width_mm), float(p.height_mm)
    cutouts = []
    for s in p.slots:
        lo, hi = round(s.x_mm - s.width_mm / 2, 4), round(s.x_mm + s.width_mm / 2, 4)
        y_lo, y_hi = (h - s.depth_mm, h) if s.edge == "top" else (0.0, s.depth_mm)
        cutouts.append(Cutout(lo, hi, round(y_lo, 4), round(y_hi, 4)))
    return Part(part_id=p.id, label=p.label,
                perimeter=[(0.0, 0.0), (w, 0.0), (w, h), (0.0, h)], cutouts=cutouts)


def _check_parts(p: Proposal) -> List[ProposalFinding]:
    out: List[ProposalFinding] = []
    t = p.thickness_mm
    if not (MIN_THICKNESS_MM <= t <= MAX_THICKNESS_MM):
        out.append(ProposalFinding(
            "THICKNESS_RANGE", "error",
            f"Thickness {_g(t)} mm is outside the supported range {_g(MIN_THICKNESS_MM)} to {_g(MAX_THICKNESS_MM)} mm.",
            data={"thickness_mm": t, "min_mm": MIN_THICKNESS_MM, "max_mm": MAX_THICKNESS_MM},
            path="/thickness_mm", measured=t, limit=MIN_THICKNESS_MM if t < MIN_THICKNESS_MM else MAX_THICKNESS_MM,
            unit="mm"))
    required_w = round(t + CLEARANCE_MM, 4)
    margin = max(2 * t, 5.0)
    min_gap = 2 * t

    seen: Dict[str, int] = {}
    for part in p.parts:
        seen[part.id] = seen.get(part.id, 0) + 1
    for pid, n in seen.items():
        if n > 1:
            first_dup = [i for i, pt in enumerate(p.parts) if pt.id == pid][1]
            out.append(ProposalFinding("PART_ID_DUPLICATE", "error",
                                       f"Part id {pid} is used {n} times; ids must be unique.",
                                       part_id=pid, data={"count": n}, path=f"/parts/{first_dup}/id",
                                       measured=n, limit=1, unit="uses"))

    total = sum(part.quantity for part in p.parts)
    if total > MAX_PIECES:
        out.append(ProposalFinding("TOO_MANY_PIECES", "error",
                                   f"The design has {total} physical pieces; the limit is {MAX_PIECES}.",
                                   data={"pieces": total, "max": MAX_PIECES}, path="/parts",
                                   measured=total, limit=MAX_PIECES, unit="pieces"))

    for pi, part in enumerate(p.parts):
        w, h = part.width_mm, part.height_mm
        for label, v in (("width", w), ("height", h)):
            if not (MIN_DIMENSION_MM <= v <= MAX_DIMENSION_MM):
                out.append(ProposalFinding(
                    "DIMENSION_RANGE", "error",
                    f"{part.id}: {label} {_g(v)} mm is outside the supported range "
                    f"{_g(MIN_DIMENSION_MM)} to {_g(MAX_DIMENSION_MM)} mm.",
                    part_id=part.id, data={"dimension": label, "value_mm": v,
                                           "min_mm": MIN_DIMENSION_MM, "max_mm": MAX_DIMENSION_MM},
                    path=f"/parts/{pi}/{label}_mm", measured=v,
                    limit=MIN_DIMENSION_MM if v < MIN_DIMENSION_MM else MAX_DIMENSION_MM, unit="mm"))
        ranges: List[Tuple[float, float, int]] = []
        for i, s in enumerate(part.slots, start=1):
            sp = f"/parts/{pi}/slots/{i - 1}"
            where = f"{part.id} slot {i} ({s.edge}, x = {_g(s.x_mm)} mm)"
            if abs(s.width_mm - required_w) > SLOT_WIDTH_TOLERANCE_MM + 1e-9:
                out.append(ProposalFinding(
                    "SLOT_WIDTH", "error",
                    f"{where}: width {_g(s.width_mm)} mm, but {_g(t)} mm material needs {_g(required_w)} mm "
                    f"(thickness + {_g(CLEARANCE_MM)} mm clearance, tolerance {_g(SLOT_WIDTH_TOLERANCE_MM)} mm).",
                    part_id=part.id, data={"slot": i, "proposed_mm": s.width_mm, "required_mm": required_w,
                                           "tolerance_mm": SLOT_WIDTH_TOLERANCE_MM},
                    path=f"{sp}/width_mm", measured=s.width_mm, limit=required_w, unit="mm"))
            if s.depth_mm > h / 2 + 1e-9:
                out.append(ProposalFinding(
                    "SLOT_DEPTH", "error",
                    f"{where}: depth {_g(s.depth_mm)} mm exceeds half the part height ({_g(h / 2)} mm of {_g(h)} mm), "
                    "which would leave too little material.",
                    part_id=part.id, data={"slot": i, "proposed_mm": s.depth_mm, "max_mm": h / 2, "height_mm": h},
                    path=f"{sp}/depth_mm", measured=s.depth_mm, limit=h / 2, unit="mm"))
            elif s.depth_mm < 2 * t - 1e-9:
                out.append(ProposalFinding(
                    "SLOT_DEPTH", "error",
                    f"{where}: depth {_g(s.depth_mm)} mm is below the {_g(2 * t)} mm minimum "
                    "(twice the material thickness) needed to hold a joint.",
                    part_id=part.id, data={"slot": i, "proposed_mm": s.depth_mm, "min_mm": 2 * t},
                    path=f"{sp}/depth_mm", measured=s.depth_mm, limit=2 * t, unit="mm"))
            lo, hi = s.x_mm - s.width_mm / 2, s.x_mm + s.width_mm / 2
            if lo < margin - 1e-9 or w - hi < margin - 1e-9:
                out.append(ProposalFinding(
                    "SLOT_BOUNDS", "error",
                    f"{where}: spans {_g(round(lo, 3))} to {_g(round(hi, 3))} mm on a {_g(w)} mm wide part; "
                    f"at least {_g(margin)} mm of material must remain at each end.",
                    part_id=part.id, data={"slot": i, "start_mm": round(lo, 4), "end_mm": round(hi, 4),
                                           "part_width_mm": w, "required_margin_mm": margin},
                    path=f"{sp}/x_mm", measured=round(min(lo, w - hi), 4), limit=margin, unit="mm"))
            ranges.append((lo, hi, i))
        ranges.sort()
        for (lo_a, hi_a, ia), (lo_b, hi_b, ib) in zip(ranges, ranges[1:]):
            gap = lo_b - hi_a
            if gap < min_gap - 1e-9:
                out.append(ProposalFinding(
                    "SLOT_SPACING", "error",
                    f"{part.id} slots {ia} and {ib}: {_g(round(gap, 3))} mm apart; at least {_g(min_gap)} mm "
                    "(twice the thickness) of material must separate slots.",
                    part_id=part.id, data={"slots": [ia, ib], "gap_mm": round(gap, 4), "required_mm": min_gap},
                    path=f"/parts/{pi}/slots/{ib - 1}/x_mm", measured=round(gap, 4), limit=min_gap, unit="mm"))
    return out


# ---------------------------------------------------------------------------
# Placements
# ---------------------------------------------------------------------------

def _check_placements(p: Proposal) -> List[ProposalFinding]:
    return check_placements([iid for part in p.parts for iid in instance_ids(part)],
                            [(pl.instance, pl.u_axis, pl.v_axis, pl.n_axis) for pl in p.placements], "placements")


def check_placements(expected: Sequence[str], placements: Sequence[Tuple[str, str, str, str]],
                     path_prefix: str) -> List[ProposalFinding]:
    """C1: every physical piece is placed exactly once, and each placement's axes are a permutation of x, y, z.

    ``placements`` are (instance, u_axis, v_axis, n_axis). Shared by the v1 and v2 compilers.
    """
    out: List[ProposalFinding] = []
    given = [pl[0] for pl in placements]
    dup = sorted({i for i in given if given.count(i) > 1})
    missing = [i for i in expected if i not in given]
    extra = [i for i in dict.fromkeys(given) if i not in expected]
    if dup or missing or extra:
        bits = []
        if missing:
            bits.append("missing " + ", ".join(missing[:8]))
        if extra:
            bits.append("unknown " + ", ".join(extra[:8]))
        if dup:
            bits.append("placed twice " + ", ".join(dup[:8]))
        out.append(ProposalFinding(
            "PLACEMENT_COVERAGE", "error",
            "Placements must list every physical piece exactly once: " + "; ".join(bits) + ".",
            data={"missing": missing, "unknown": extra, "duplicated": dup}, path=f"/{path_prefix}",
            measured=len(missing) + len(extra) + len(dup), limit=0, unit="problems"))
    for k, (instance, u, v, n) in enumerate(placements):
        if sorted((u, v, n)) != list(_AXES):
            out.append(ProposalFinding(
                "PLACEMENT_AXES", "error",
                f"{instance}: axes u={u}, v={v}, n={n} must be x, y and z in some order.",
                part_id=instance.split("#")[0],
                data={"instance": instance, "axes": [u, v, n]},
                path=f"/{path_prefix}/{k}"))
    return out


# ---------------------------------------------------------------------------
# Assembly: C5 collision and C7 connectivity. The geometry is in assembly.py and is
# checked against analytic and independent results in tests/test_assembly_geometry.py.
# ---------------------------------------------------------------------------

def assembly_findings(prisms: Sequence[Prism], index_of: Dict[str, int], path_prefix: str) -> Tuple[List[ProposalFinding], List[Tuple[str, str]]]:
    """Findings and touching pairs for a whole assembly. Shared by the v1 and v2 compilers.

    ``index_of`` maps an instance to its position in the proposal's placement list, for the JSON pointer.
    """
    graph = contact_graph(prisms)
    out: List[ProposalFinding] = []
    for c in graph.collisions:
        extents = {ax: round(c.box_mm.get(ax, 0.0), 4) for ax in _AXES}
        dims = " x ".join(_g(round(extents[ax], 3)) for ax in _AXES)
        out.append(ProposalFinding(
            "ASSEMBLY_COLLISION", "error",
            f"{c.a} and {c.b} occupy the same space: they share {_g(round(c.volume_mm3, 2))} mm³ "
            f"(overlap box about {dims} mm in x, y, z). A joint needs a slot in one of them where the other passes through.",
            part_id=c.a.split("#")[0],
            data={"pieces": [c.a, c.b], "overlap_mm": extents, "volume_mm3": round(c.volume_mm3, 4)},
            path=f"/{path_prefix}/{index_of[c.a]}", measured=round(c.volume_mm3, 4), limit=COLLISION_VOLUME_MM3, unit="mm³"))
    if len(graph.groups) > 1:
        loose = [i for g in graph.groups[1:] for i in g]
        out.append(ProposalFinding(
            "ASSEMBLY_DISCONNECTED", "error",
            f"The assembly is not one connected object: {', '.join(loose[:8])}"
            f"{' and more' if len(loose) > 8 else ''} touch{'es' if len(loose) == 1 else ''} nothing in the main group "
            f"(touching means closer than {_g(2 * CONTACT_GROW_MM)} mm).",
            data={"groups": graph.groups, "loose": loose, "touch_distance_mm": 2 * CONTACT_GROW_MM},
            path=f"/{path_prefix}/{index_of[loose[0]]}", measured=len(graph.groups), limit=1, unit="groups"))
    return out, graph.touching_pairs


def _check_assembly(p: Proposal, parts: Dict[str, Part]) -> Tuple[List[ProposalFinding], List[Tuple[str, str]]]:
    """Collision and connectivity for a v1 proposal. Returns findings and the touching pairs."""
    pl_by_instance = {pl.instance: pl for pl in p.placements}
    index_of = {pl.instance: k for k, pl in enumerate(p.placements)}
    prisms: List[Prism] = []
    try:
        for part in p.parts:
            solid = parts[part.id].shapely_solid()
            for iid in instance_ids(part):
                pl = pl_by_instance[iid]
                prisms.append(Prism(iid, solid, pl.u_axis, pl.v_axis, pl.n_axis,
                                    pl.u_offset_mm, pl.v_offset_mm, pl.n_offset_mm, p.thickness_mm))
    except ValueError as e:
        return [ProposalFinding("ASSEMBLY_INVALID_GEOMETRY", "error", f"The cut outline of a part is not usable for the assembly check: {e}",
                                path="/parts", check="C5")], []
    return assembly_findings(prisms, index_of, "placements")


# ---------------------------------------------------------------------------
# Template
# ---------------------------------------------------------------------------

def derived_steps(thickness_mm: float, clearance_mm: float, cut_items: Sequence[Tuple[str, int, float, float]],
                  touching: List[Tuple[str, str]], slotted: Dict[str, bool]) -> Tuple[Tuple[str, str], ...]:
    """Assembly steps derived from which pieces touch. ``cut_items`` are (part id, quantity, width, height).

    Shared by the v1 and v2 compilers. The order is a walk over the touching graph, not a checked procedure.
    """
    required_w = round(thickness_mm + clearance_mm, 4)
    cut_list = "; ".join(f"{qty} x {pid} ({_g(w)} x {_g(h)} mm)" for pid, qty, w, h in cut_items)
    steps = [
        ("Cut and label the parts", f"Cut: {cut_list}. Mark each piece with its ID before removing the next."),
        ("Check the slots against your material",
         f"Slide an offcut of your material into one slot. Slots are {_g(required_w)} mm wide for "
         f"{_g(thickness_mm)} mm material; it should enter with light pressure."),
    ]
    adjacency: Dict[str, List[str]] = {}
    for a, b in touching:
        adjacency.setdefault(a, []).append(b)
        adjacency.setdefault(b, []).append(a)
    if adjacency:
        start = max(adjacency, key=lambda k: (len(adjacency[k]), k))
        seen, order = {start}, deque([start])
        lines = [f"Start with {start}."]
        while order:
            cur = order.popleft()
            for nxt in sorted(adjacency[cur]):
                if nxt not in seen:
                    seen.add(nxt)
                    order.append(nxt)
                    how = "slot" if (slotted.get(cur.split('#')[0]) or slotted.get(nxt.split('#')[0])) else "contact"
                    lines.append(f"Join {nxt} to {cur} ({how}).")
        steps.append(("Join the parts",
                      " ".join(lines) + " This order follows which parts touch in the proposal; "
                      "whether it can be assembled in this order has not been checked."))
    return tuple(steps)


def compile_proposal(p: Proposal) -> CompileOutcome:
    """Compile a proposal. Never raises for bad content: problems come back as findings."""
    findings = _check_parts(p) + _check_placements(p)
    errors = [f for f in findings if f.severity == "error"]
    parts = {pt.id: build_part(pt) for pt in p.parts}
    touching: List[Tuple[str, str]] = []
    # C1 to C3 always run. A check passes when no error finding belongs to it.
    ran = {"C1", "C2", "C3"}
    if errors:
        findings.append(ProposalFinding(
            "ASSEMBLY_NOT_CHECKED", "info",
            "The collision and connectivity checks were skipped because earlier errors must be fixed first."))
    else:
        asm, touching = _check_assembly(p, parts)
        findings += asm
        ran |= {"C5", "C7"}
    failed = {f.check for f in findings if f.severity == "error" and f.check}
    passed = ran - failed
    if any(f.severity == "error" for f in findings):
        return CompileOutcome(None, findings, passed, failed)

    t = float(p.thickness_mm)
    placements = tuple(
        AssemblyPlacement(pl.instance, pl.u_axis, pl.v_axis, pl.n_axis, pl.n_offset_mm, pl.u_offset_mm, pl.v_offset_mm)
        for pl in p.placements)
    by_id = {pt.id: pt for pt in p.parts}
    ordered = tuple(PartSpec(pt.id, pt.quantity) for pt in p.parts)
    pieces = sum(pt.quantity for pt in p.parts)
    slotted = {pt.id: bool(pt.slots) for pt in p.parts}
    description = (f"{p.summary} Imported proposal compiled for {_g(t)} mm material: "
                   f"{pieces} pieces, slots {_g(round(t + CLEARANCE_MM, 4))} mm wide.")
    if p.rationale:
        description += f" Proposer's rationale (their words, not checked by Offcut): {p.rationale}"
    template = DesignTemplate(
        id=canonical_design_id(p),
        name=p.name,
        summary=p.summary,
        description=description,
        status="experimental",
        complexity="Simple" if pieces <= 6 else "Moderate" if pieces <= 15 else "Advanced",
        thickness_mm=t,
        slot_clearance_mm=CLEARANCE_MM,
        min_thickness_mm=round(max(0.1, t - MIN_THICK_ALLOWANCE), 2),
        recommended_categories=("cardboard", "corrugated_cardboard"),
        parts=ordered,
        build_parts=lambda parts_=parts, order_=tuple(by_id): [parts_[i] for i in order_],
        assembly_steps=derived_steps(t, CLEARANCE_MM, [(pt.id, pt.quantity, pt.width_mm, pt.height_mm) for pt in p.parts],
                                     touching, slotted),
        constraints=(
            f"Imported proposal. Compiled for {_g(t)} mm material; slots are {_g(round(t + CLEARANCE_MM, 4))} mm "
            f"({_g(CLEARANCE_MM)} mm clearance, an assumption).",
            "The assembly check is exact only for axis-aligned flat parts (2.5D). It is not a general 3D check.",
            "Touching parts are not proof of a strong joint. Strength and stability are unknown.",
            "Experimental and physically untested.",
        ),
        assembly=placements,
        category="Imported proposals",
        source="imported",
    )
    return CompileOutcome(template, findings, passed, failed)
