"""
Design template registry
========================
A ``DesignTemplate`` describes a design: its parts, thickness constraints,
assembly information and fabrication notes. Geometry is NOT stored here.
``build_parts`` returns ``fabrication.parts.Part`` objects, so
``fabrication/parts.py`` stays the single source of truth.

To add a design: build a ``DesignTemplate`` and call ``register``. Routes and
UI read the registry and need no change.

Stated assumptions (not measured values):
  - ``min_thickness_mm`` (3.5): below this the half-lap joints are assumed
    too loose to hold. This is an engineering assumption, not a test result.
  - ``max_thickness_mm`` = design thickness + slot clearance: material thicker
    than the slot width cannot be inserted.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Tuple

from . import _FAB_DIR  # noqa: F401  (ensures fabrication/ is on sys.path)
from parts import (
    CONNECTOR_PERIMETER, MATERIAL_THICKNESS_MM, SIDE_PANEL_BSLOT, SIDE_PANEL_KSLOT, Part, all_parts,
)

Axis = str  # "x" (depth, rear to front), "y" (height, up), "z" (width, left to right)


@dataclass(frozen=True)
class AssemblyPlacement:
    """Where one flat part sits in the finished object.

    The part's own 2-D coordinates (u, v) map to the world axes ``u_axis`` and
    ``v_axis``. The material thickness runs along ``n_axis`` from ``n_offset``
    to ``n_offset + thickness``. No rotation other than these axis swaps.
    """
    instance_id: str
    u_axis: Axis
    v_axis: Axis
    n_axis: Axis
    n_offset: float
    u_offset: float = 0.0
    v_offset: float = 0.0

PROTOTYPE_DISCLAIMER = "Experimental prototype — physical performance unverified."


@dataclass(frozen=True)
class PartSpec:
    part_id: str
    quantity: int = 1


@dataclass(frozen=True)
class DesignTemplate:
    id: str
    name: str
    summary: str
    description: str
    status: str                         # "implemented" | "experimental"
    complexity: str                     # "Simple" | "Moderate" | "Advanced"
    thickness_mm: float                 # nominal material thickness
    slot_clearance_mm: float            # slot width minus thickness
    min_thickness_mm: float             # assumption, see module docstring
    recommended_categories: Tuple[str, ...]
    parts: Tuple[PartSpec, ...]
    build_parts: Callable[[], List[Part]]
    assembly_steps: Tuple[Tuple[str, str], ...]   # (title, body)
    constraints: Tuple[str, ...]
    assembly: Tuple[AssemblyPlacement, ...] = ()
    category: str = "Desk accessories"
    # Part axis ("u" or "v") the corrugation flutes must run along, per part ID.
    # Used only when the sheet's flute direction is known.
    flute_axis: Dict[str, str] = field(default_factory=dict)
    # Material ids each part may be cut from, per part ID (flat-sheet/2 ``sources``). A part not listed may go on any
    # sheet it is given. The placer honours it and the independent validator re-checks it from the output.
    part_sources: Dict[str, Tuple[str, ...]] = field(default_factory=dict)
    # Digital checks are not physical tests. Becomes "tested" only with recorded physical evidence.
    physical_validation: str = "untested"
    disclaimer: str = PROTOTYPE_DISCLAIMER
    # Where the design came from. Set by the server code that builds the template, never by a client.
    # "builtin" (registry and generators) or "imported" (a compiled proposal). A provider kind is added
    # only together with a recorded, authorised provider call.
    source: str = "builtin"

    def assembled_size_mm(self) -> Dict[str, float] | None:
        """Overall size of the finished object, from the real part geometry and placements."""
        if not self.assembly:
            return None
        pmap = dict(self.instances())
        lo = {"x": float("inf"), "y": float("inf"), "z": float("inf")}
        hi = {"x": float("-inf"), "y": float("-inf"), "z": float("-inf")}
        for a in self.assembly:
            part = pmap[a.instance_id]
            (u0, u1), (v0, v1) = part.bbox_x, part.bbox_y
            for axis, (a0, a1) in ((a.u_axis, (u0 + a.u_offset, u1 + a.u_offset)),
                                   (a.v_axis, (v0 + a.v_offset, v1 + a.v_offset)),
                                   (a.n_axis, (a.n_offset, a.n_offset + self.thickness_mm))):
                lo[axis] = min(lo[axis], a0)
                hi[axis] = max(hi[axis], a1)
        return {
            "width": round(hi["z"] - lo["z"], 3),
            "depth": round(hi["x"] - lo["x"], 3),
            "height": round(hi["y"] - lo["y"], 3),
        }

    @property
    def max_thickness_mm(self) -> float:
        return self.thickness_mm + self.slot_clearance_mm

    def part_map(self) -> Dict[str, Part]:
        return {p.part_id: p for p in self.build_parts()}

    def instances(self) -> List[Tuple[str, Part]]:
        """(instance_id, Part) for every physical piece to cut.

        Quantity 1 keeps the plain part ID. Quantity n > 1 gives ``ID#1``..``ID#n``.
        """
        pmap = self.part_map()
        out: List[Tuple[str, Part]] = []
        for spec in self.parts:
            part = pmap[spec.part_id]
            if spec.quantity == 1:
                out.append((spec.part_id, part))
            else:
                for n in range(1, spec.quantity + 1):
                    out.append((f"{spec.part_id}#{n}", part))
        return out

    def total_part_area_mm2(self) -> float:
        return sum(part.solid_area for _, part in self.instances())

    def total_bbox_area_mm2(self) -> float:
        return sum(part.bbox_width * part.bbox_height for _, part in self.instances())


_REGISTRY: Dict[str, DesignTemplate] = {}


def register(template: DesignTemplate) -> None:
    if template.id in _REGISTRY:
        raise ValueError(f"Duplicate design id: {template.id}")
    ids = [s.part_id for s in template.parts]
    available = {p.part_id for p in template.build_parts()}
    missing = [i for i in ids if i not in available]
    if missing:
        raise ValueError(f"Template {template.id} references unknown parts: {missing}")
    _REGISTRY[template.id] = template


def get_template(design_id: str) -> DesignTemplate | None:
    """A registered design, or a design generated from parameters encoded in its ID."""
    t = _REGISTRY.get(design_id)
    if t is not None:
        return t
    from .generators import resolve  # local import: generators builds on this module
    return resolve(design_id)


def list_templates() -> List[DesignTemplate]:
    return list(_REGISTRY.values())


# ---------------------------------------------------------------------------
# Cardboard phone stand (migrated from the fixed prototype, geometry untouched)
# ---------------------------------------------------------------------------

def _phone_stand_assembly() -> Tuple[AssemblyPlacement, ...]:
    """Assembly positions derived from parts.py, matching the collision-checked
    model in fabrication/validate_integration.py (S1_Z, S2_Z, B1_X, K1_Y).

    S1, S2: side panels in the x-y plane, thickness along z, at the two ends of the rails.
    B1:     base rail standing in the bottom B-slots: its length runs along z, its height along y.
    K1:     back rail lying in the rear K-slots: its length runs along z, its height along x.
    """
    t = MATERIAL_THICKNESS_MM
    rail_length = max(x for x, _ in CONNECTOR_PERIMETER)
    b_slot_centre_x = (SIDE_PANEL_BSLOT[0] + SIDE_PANEL_BSLOT[1]) / 2
    k_slot_centre_y = (SIDE_PANEL_KSLOT[2] + SIDE_PANEL_KSLOT[3]) / 2
    return (
        AssemblyPlacement("S1", "x", "y", "z", 0.0),
        AssemblyPlacement("S2", "x", "y", "z", rail_length - t),
        AssemblyPlacement("B1", "z", "y", "x", b_slot_centre_x - t / 2),
        AssemblyPlacement("K1", "z", "x", "y", k_slot_centre_y - t / 2),
    )


PHONE_STAND = DesignTemplate(
    id="phone-stand",
    name="Cardboard phone stand",
    summary="Four-part flat-pack stand: two side panels and two half-lap rails.",
    description=(
        "A small phone stand cut from 4 mm cardboard. Two identical side panels "
        "(S1, S2) are joined by a base rail (B1) and a back rail (K1) through "
        "4.2 mm slots. The geometry is fixed; no dimensions adapt to your material."
    ),
    status="experimental",
    complexity="Simple",
    thickness_mm=MATERIAL_THICKNESS_MM,
    slot_clearance_mm=0.2,
    min_thickness_mm=3.5,
    recommended_categories=("cardboard", "corrugated_cardboard"),
    parts=(PartSpec("S1"), PartSpec("S2"), PartSpec("B1"), PartSpec("K1")),
    build_parts=all_parts,
    assembly_steps=(
        ("Hold the two side panels above the table",
         "Hold S1 and S2 upright, with the slotted edges facing each other. "
         "The B-slots (bottom) and K-slots (rear) must be aligned."),
        ("Insert B1 upward from below",
         "With the panels held in position, slide B1 up through the bottom "
         "B-slots from underneath. The end tabs of B1 enter the panels from below."),
        ("Set the frame down",
         "Lower the assembly onto a flat surface. B1 should be seated in the "
         "B-slots. The panels now stand with the rail between them."),
        ("Insert K1 from the rear",
         "Slide K1 horizontally into the K-slots from the rear of the frame. "
         "The end tabs of K1 enter the rear-edge slots of S1 and S2."),
    ),
    constraints=(
        "Designed for 4.0 mm material. Slot width is 4.2 mm (0.2 mm clearance).",
        "Material thicker than 4.2 mm cannot be inserted into the slots.",
        "Material thinner than 3.5 mm is assumed to give loose joints (engineering assumption, untested).",
        "Cardboard thickness varies and compresses; measure your sheet before cutting.",
        "Fixed dimensions. Nothing adapts to your phone or material.",
        "A layout that fits does not establish physical stability.",
    ),
    assembly=_phone_stand_assembly(),
)

register(PHONE_STAND)
