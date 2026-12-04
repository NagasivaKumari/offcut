"""
Design proposal schema ``flat-sheet/2``
=======================================
Pydantic models only: no geometry and no engine imports. Parsed here, judged by ``proposals_v2.py``.

What v2 adds to v1 (``flat-sheet/1``, which is frozen):
  - parts are general simple polygons (``outline_mm``), not rectangles;
  - thickness is not in the proposal. The proposal names a stock class in ``stock_group`` (its ``stock_class_id``, or a
    display label with the inventory revision it came from), so a proposal cannot invent a thickness that matches nothing;
  - a slot has an ``id`` and no width. The compiler derives the width from the mate's thickness plus the process's total
    slot clearance (W1d). The literal ``"T"`` of W1c is refused like any other stated width;
  - slots sit on the bounding-box edge of the part (``u_min``, ``u_max``, ``v_min``, ``v_max``);
  - intent text (purpose, use context, function) for grouping discovered proposals later.

Joints (W1d, C6): ``notch`` and ``cross_lap`` only. Any other type is refused (JOINT_TYPE_UNSUPPORTED), and so is the
``host_edge`` seat, which is deferred (SEAT_TYPE_DEFERRED; see the W1d design, 4.4). Whether the references exist is
decided by the compiler (C1), and whether the joint engages by ``joints.py`` (C6).

Functional checks (W1d, C8): ``object_fits`` only, an axis-aligned box with a required ``up_axis`` and ``support``
(``below`` or ``none``). Any other kind is refused (OBJECT_CHECK_UNSUPPORTED). Box sizes and clearance are range-checked
here (OBJECT_BOX_INVALID); the coordinate range and the geometry are decided by the compiler and ``objectfit.py``.

Fields that are planned but not yet checked are REFUSED with a message, not ignored: per-part ``holes`` belong to tab
joints, which do not exist yet. Accepting them silently would let a proposal look more checked than it is.

Limitations (stated explicitly):
  - This module checks types, finiteness and size limits only. Whether an outline is a simple polygon, whether a slot
    is on the boundary, and every engineering range are decided by the compiler so that a failure comes back with numbers.
  - Nothing here says a proposal can be built.
"""
from __future__ import annotations

import math
import re
from typing import Any, List, Literal, Optional, Tuple

from pydantic import ConfigDict, Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from .proposal_schema import _INSTANCE_RE, _PART_ID_RE, Axis, _Strict, _clean_text

SCHEMA_ID_V2 = "flat-sheet/2"

MAX_PART_KINDS = 12
MAX_QUANTITY = 20
MAX_VERTICES = 200
MAX_SLOTS_PER_PART = 8
MAX_ASSEMBLY_ENTRIES = 200            # the compiler enforces the tighter 64-instance limit with a numeric finding
COORD_MAX_MM = 2000.0

_STOCK_GROUP_RE = re.compile(r"^(G[0-9]{1,2}|sc-[0-9a-f]{12})$")
# A source piece: the id of one material in the request (a scrap piece "SCR-ABC123#1" or a saved remnant "RMN-...").
_SOURCE_ID_RE = re.compile(r"^[A-Za-z0-9_.#/-]{1,64}$")
MAX_SOURCES_PER_PART = 20
_SLOT_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,15}$")
_SLOT_WIDTH_REFUSAL = ("slot width is derived from the mating thickness and the configured clearance; do not state it")

# Pydantic error types that the evaluator reports under their own finding code instead of SCHEMA_INVALID.
ERROR_CODES = {
    "slot_width_not_allowed": "SLOT_WIDTH_NOT_ALLOWED",
    "slot_id_invalid": "SLOT_ID_INVALID",
    "slot_id_duplicate": "SLOT_ID_DUPLICATE",
    "joint_type_unsupported": "JOINT_TYPE_UNSUPPORTED",
    "seat_type_deferred": "SEAT_TYPE_DEFERRED",
    "seat_type_invalid": "SEAT_TYPE_INVALID",
    "joint_id_invalid": "JOINT_ID_INVALID",
    "joint_id_duplicate": "JOINT_ID_DUPLICATE",
    "object_check_unsupported": "OBJECT_CHECK_UNSUPPORTED",
    "object_box_invalid": "OBJECT_BOX_INVALID",
    "check_id_invalid": "CHECK_ID_INVALID",
    "check_id_duplicate": "CHECK_ID_DUPLICATE",
}

MAX_FUNCTIONAL_CHECKS = 10
BOX_MIN_MM, BOX_MAX_MM = 1.0, 2000.0
OBJECT_CLEARANCE_MAX_MM = 5.0
OBJECT_CLEARANCE_DEFAULT_MM = 0.2           # provisional; a separate constant from the slot clearance
_CHECK_ID_RE = re.compile(r"^f[0-9]{1,3}$")

MAX_JOINTS = 64
JOINT_TYPES = ("notch", "cross_lap")
_JOINT_ID_RE = re.compile(r"^j[0-9]{1,3}$")
_SLOT_REF_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,15}(#[0-9]{1,3})?/[a-z][a-z0-9_]{0,15}$")
Direction = Literal["+x", "-x", "+y", "-y", "+z", "-z"]
_SEAT_FOR = {"notch": "slot_bottom", "cross_lap": "mutual_bottoms"}

Edge = Literal["u_min", "u_max", "v_min", "v_max"]
Grain = Literal["any", "along_u", "along_v"]
FamilyHint = Literal["cardboard", "corrugated_cardboard", "plywood", "mdf", "acrylic", "foam_board", "plastic_sheet", "other"]

_NOT_YET = {
    "holes": "interior holes are not supported yet (planned with tab joints)",
    "thickness_mm": "a v2 proposal has no thickness: it names a stock_group and the thickness is measured from the user's stock",
}


def _finite(v: float, label: str) -> float:
    if not math.isfinite(v):
        raise ValueError(f"{label} must be a finite number")
    return v


class SlotV2(_Strict):
    """A rectangular notch opening from a bounding-box edge, ``at_mm`` along that edge, ``depth_mm`` into the part.

    There is no width field. The compiler derives the width from the mate's thickness plus the process's total slot
    clearance and records the derived value (W1d design, 2.3). A ``width`` key is refused with SLOT_WIDTH_NOT_ALLOWED.
    """
    id: str = Field(..., max_length=16)
    edge: Edge
    at_mm: float = Field(..., ge=-COORD_MAX_MM, le=COORD_MAX_MM, allow_inf_nan=False)
    depth_mm: float = Field(..., gt=0, le=COORD_MAX_MM, allow_inf_nan=False)
    width: Optional[Any] = None                       # refused while set

    @field_validator("id")
    @classmethod
    def valid_id(cls, v: str) -> str:
        if not _SLOT_ID_RE.match(v):
            raise PydanticCustomError("slot_id_invalid", "slot id must match ^[a-z][a-z0-9_]{0,15}$ (for example s1)")
        return v

    @field_validator("width")
    @classmethod
    def refuse_width(cls, v: Any) -> Any:
        if v is not None:
            raise PydanticCustomError("slot_width_not_allowed", _SLOT_WIDTH_REFUSAL)
        return v


class PartV2(_Strict):
    id: str = Field(..., max_length=16)
    label: str = Field(..., min_length=1, max_length=60)
    quantity: int = Field(1, ge=1, le=MAX_QUANTITY)
    outline_mm: List[Tuple[float, float]] = Field(..., min_length=3, max_length=MAX_VERTICES)
    slots: List[SlotV2] = Field(default_factory=list, max_length=MAX_SLOTS_PER_PART)
    grain: Grain = "any"
    holes: Optional[List[Any]] = None                 # planned: refused while set
    # The material ids this part may be cut from. None: any piece of the stock class. Every copy of the part is placed
    # on exactly one of these pieces, or reported unplaced. None when absent, so a proposal without sources keeps its ID.
    sources: Optional[List[str]] = Field(None, min_length=1, max_length=MAX_SOURCES_PER_PART)

    @field_validator("id")
    @classmethod
    def valid_id(cls, v: str) -> str:
        if not _PART_ID_RE.match(v):
            raise ValueError("part id must be 1 to 16 characters: capital letter first, then capitals, digits or _")
        return v

    @field_validator("sources")
    @classmethod
    def valid_sources(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return v
        for s in v:
            if not _SOURCE_ID_RE.match(s):
                raise ValueError("each source must be a material id from the request (1 to 64 letters, digits, _ . # / -)")
        dup = sorted({s for s in v if v.count(s) > 1})
        if dup:
            raise PydanticCustomError("source_duplicate", "sources must be unique within a part; repeated: {dup}",
                                      {"dup": ", ".join(dup)})
        return v

    @field_validator("label")
    @classmethod
    def clean_label(cls, v: str) -> str:
        v = _clean_text(v)
        if not v:
            raise ValueError("label must not be empty")
        return v

    @field_validator("outline_mm")
    @classmethod
    def finite_in_range(cls, pts: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
        for i, (x, y) in enumerate(pts):
            for label, c in (("x", x), ("y", y)):
                _finite(c, f"outline point {i} {label}")
                if not (0.0 <= c <= COORD_MAX_MM):
                    raise ValueError(f"outline point {i} {label} = {c:g} mm is outside 0 to {COORD_MAX_MM:g} mm")
        return pts

    @field_validator("slots")
    @classmethod
    def unique_slot_ids(cls, v: List[SlotV2]) -> List[SlotV2]:
        ids = [s.id for s in v]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            raise PydanticCustomError("slot_id_duplicate", "slot ids must be unique within a part; repeated: {dup}",
                                      {"dup": ", ".join(dup)})
        return v

    @field_validator("holes")
    @classmethod
    def refuse_holes(cls, v: Optional[List[Any]]) -> Optional[List[Any]]:
        if v is not None:
            raise ValueError(_NOT_YET["holes"])
        return v


class AssemblyV2(_Strict):
    """Where one physical piece sits in the finished object, in millimetres. Same meaning as v1 placements."""
    instance: str = Field(..., max_length=20)
    u_axis: Axis
    v_axis: Axis
    n_axis: Axis
    u_offset_mm: float = Field(0.0, ge=-COORD_MAX_MM, le=COORD_MAX_MM, allow_inf_nan=False)
    v_offset_mm: float = Field(0.0, ge=-COORD_MAX_MM, le=COORD_MAX_MM, allow_inf_nan=False)
    n_offset_mm: float = Field(..., ge=-COORD_MAX_MM, le=COORD_MAX_MM, allow_inf_nan=False)

    @field_validator("instance")
    @classmethod
    def valid_instance(cls, v: str) -> str:
        if not _INSTANCE_RE.match(v):
            raise ValueError("instance must look like WALL or WALL#2")
        return v


class JointV2(_Strict):
    """A declared joint (W1d design, 4.1). ``insert`` is the direction in which the moving member (the guest of a notch,
    ``a`` of a cross-lap) travels to its final position. References are checked by the compiler (C1)."""
    id: str = Field(..., max_length=4)
    type: str = Field(..., max_length=20)
    seat: str = Field(..., max_length=20)
    insert: Direction
    host: Optional[str] = Field(None, max_length=40)     # notch: "<instance>/<slot id>"
    guest: Optional[str] = Field(None, max_length=20)    # notch: "<instance>"
    a: Optional[str] = Field(None, max_length=40)        # cross_lap: "<instance>/<slot id>" of the moving member
    b: Optional[str] = Field(None, max_length=40)        # cross_lap: "<instance>/<slot id>"

    @field_validator("id")
    @classmethod
    def valid_id(cls, v: str) -> str:
        if not _JOINT_ID_RE.match(v):
            raise PydanticCustomError("joint_id_invalid", "joint id must match ^j[0-9]{1,3}$ (for example j1)")
        return v

    @field_validator("type")
    @classmethod
    def supported_type(cls, v: str) -> str:
        if v not in JOINT_TYPES:
            raise PydanticCustomError(
                "joint_type_unsupported",
                "joint type '{t}' is not supported. Supported: notch, cross_lap. Other joints (tab in hole, glue, ...) are "
                "not checked, so they are refused rather than ignored", {"t": v})
        return v

    @field_validator("seat")
    @classmethod
    def supported_seat(cls, v: str, info) -> str:
        if v == "host_edge":
            raise PydanticCustomError(
                "seat_type_deferred",
                "seat host_edge is deferred: under the notch rules a guest cannot bear on the host's edge beside the slot "
                "with positive area, so it cannot be verified (W1d design, 4.4)")
        t = info.data.get("type")
        if t in _SEAT_FOR and v != _SEAT_FOR[t]:
            raise PydanticCustomError("seat_type_invalid", "a {t} joint uses seat '{want}'", {"t": t, "want": _SEAT_FOR[t]})
        return v

    @field_validator("host", "a", "b")
    @classmethod
    def slot_ref(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not _SLOT_REF_RE.match(v):
            raise ValueError("a slot reference looks like WALL/s1 or WALL#2/s1")
        return v

    @field_validator("guest")
    @classmethod
    def instance_ref(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not _INSTANCE_RE.match(v):
            raise ValueError("guest must be an instance such as WALL or WALL#2")
        return v

    @model_validator(mode="after")
    def members_for_type(self) -> "JointV2":
        need = {"notch": ("host", "guest"), "cross_lap": ("a", "b")}[self.type]
        other = {"notch": ("a", "b"), "cross_lap": ("host", "guest")}[self.type]
        missing = [f for f in need if getattr(self, f) is None]
        extra = [f for f in other if getattr(self, f) is not None]
        if missing or extra:
            raise ValueError(f"a {self.type} joint has exactly the fields {', '.join(need)}"
                             + (f"; missing {', '.join(missing)}" if missing else "")
                             + (f"; not allowed {', '.join(extra)}" if extra else ""))
        return self


class ObjectFitV2(_Strict):
    """An object the design must hold (W1d design, 5.1): an axis-aligned box in the world frame, ``at_mm`` its minimum
    corner. ``up_axis`` and ``support`` are required: nothing is assumed about which way is up or whether the object
    rests on something."""
    id: str = Field(..., max_length=4)
    kind: str = Field(..., max_length=30)
    object: str = Field(..., min_length=1, max_length=40)     # a label only
    box_mm: Tuple[float, float, float]
    at_mm: Tuple[float, float, float]
    up_axis: Direction
    support: Literal["below", "none"]
    clearance_mm: Optional[float] = None                     # None: the provisional default, reported as such

    @field_validator("id")
    @classmethod
    def valid_id(cls, v: str) -> str:
        if not _CHECK_ID_RE.match(v):
            raise PydanticCustomError("check_id_invalid", "functional check id must match ^f[0-9]{1,3}$ (for example f1)")
        return v

    @field_validator("kind")
    @classmethod
    def supported_kind(cls, v: str) -> str:
        if v != "object_fits":
            raise PydanticCustomError("object_check_unsupported",
                                      "functional check kind '{k}' is not supported. Supported: object_fits", {"k": v})
        return v

    @field_validator("object")
    @classmethod
    def clean_object(cls, v: str) -> str:
        v = _clean_text(v)
        if not v:
            raise ValueError("object must not be empty")
        return v

    @field_validator("box_mm")
    @classmethod
    def box_in_range(cls, v: Tuple[float, float, float]) -> Tuple[float, float, float]:
        for i, x in enumerate(v):
            if not (math.isfinite(x) and BOX_MIN_MM <= x <= BOX_MAX_MM):
                raise PydanticCustomError("object_box_invalid", "box_mm[{i}] = {x} mm is outside {lo} to {hi} mm",
                                          {"i": i, "x": x, "lo": BOX_MIN_MM, "hi": BOX_MAX_MM})
        return v

    @field_validator("at_mm")
    @classmethod
    def at_finite(cls, v: Tuple[float, float, float]) -> Tuple[float, float, float]:
        for i, x in enumerate(v):
            if not math.isfinite(x):
                raise PydanticCustomError("object_box_invalid", "at_mm[{i}] must be a finite number", {"i": i})
        return v

    @field_validator("clearance_mm")
    @classmethod
    def clearance_in_range(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not (math.isfinite(v) and 0.0 <= v <= OBJECT_CLEARANCE_MAX_MM):
            raise PydanticCustomError("object_box_invalid", "clearance_mm = {x} mm is outside 0 to {hi} mm",
                                      {"x": v, "hi": OBJECT_CLEARANCE_MAX_MM})
        return v


class FunctionV2(_Strict):
    action: str = Field(..., min_length=1, max_length=60)
    objects: List[str] = Field(default_factory=list, max_length=5)

    @field_validator("action")
    @classmethod
    def clean_action(cls, v: str) -> str:
        return _clean_text(v)

    @field_validator("objects")
    @classmethod
    def clean_objects(cls, v: List[str]) -> List[str]:
        out = []
        for s in v:
            if len(s) > 40:
                raise ValueError("each object is at most 40 characters")
            out.append(_clean_text(s))
        return out


class ProposalV2(_Strict):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_id: Literal["flat-sheet/2"] = Field(..., alias="schema")
    name: str = Field(..., min_length=1, max_length=80)
    purpose: str = Field(..., min_length=1, max_length=400)
    use_context: Optional[str] = Field(None, max_length=200)
    function: Optional[FunctionV2] = None
    rationale: Optional[str] = Field(None, max_length=600)      # the proposer's explanation; display only
    # A stock class: its stock_class_id ("sc-" + 12 hex), or a display label such as "G1". A label is valid only with the
    # inventory_revision it was read from (compile_options.inventory_revision); see stock_groups.py.
    stock_group: str = Field(..., max_length=15)
    material_family_hint: Optional[FamilyHint] = None            # display only; never used by the engine
    parts: List[PartV2] = Field(..., min_length=1, max_length=MAX_PART_KINDS)
    assembly: List[AssemblyV2] = Field(..., min_length=1, max_length=MAX_ASSEMBLY_ENTRIES)
    assembly_steps: List[str] = Field(default_factory=list, max_length=20)
    assumptions: List[str] = Field(default_factory=list, max_length=10)
    # None when absent, so a proposal without joints keeps its design ID (exclude_none in the canonical form).
    joints: Optional[List[JointV2]] = Field(None, max_length=MAX_JOINTS)
    # None when absent, so a proposal without functional checks keeps its design ID.
    functional_checks: Optional[List[ObjectFitV2]] = Field(None, max_length=MAX_FUNCTIONAL_CHECKS)
    thickness_mm: Optional[float] = None                         # never accepted: thickness comes from the stock group

    @field_validator("name", "purpose")
    @classmethod
    def clean_required(cls, v: str) -> str:
        v = _clean_text(v)
        if not v:
            raise ValueError("must not be empty")
        return v

    @field_validator("use_context", "rationale")
    @classmethod
    def clean_optional(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else (_clean_text(v) or None)

    @field_validator("stock_group")
    @classmethod
    def valid_group(cls, v: str) -> str:
        if not _STOCK_GROUP_RE.match(v):
            raise ValueError("stock_group must be a stock_class_id (sc- and 12 hex characters) or a label such as G1")
        return v

    @field_validator("assembly_steps")
    @classmethod
    def clean_steps(cls, v: List[str]) -> List[str]:
        return [_check_len(_clean_text(s), 300, "each step") for s in v]

    @field_validator("assumptions")
    @classmethod
    def clean_assumptions(cls, v: List[str]) -> List[str]:
        return [_check_len(_clean_text(s), 200, "each assumption") for s in v]

    @field_validator("joints")
    @classmethod
    def unique_joint_ids(cls, v: Optional[List[JointV2]]) -> Optional[List[JointV2]]:
        if v is None:
            return v
        ids = [j.id for j in v]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            raise PydanticCustomError("joint_id_duplicate", "joint ids must be unique; repeated: {dup}", {"dup": ", ".join(dup)})
        return v

    @field_validator("functional_checks")
    @classmethod
    def unique_check_ids(cls, v: Optional[List[ObjectFitV2]]) -> Optional[List[ObjectFitV2]]:
        if v is None:
            return v
        ids = [c.id for c in v]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            raise PydanticCustomError("check_id_duplicate", "functional check ids must be unique; repeated: {dup}",
                                      {"dup": ", ".join(dup)})
        return v

    @field_validator("thickness_mm")
    @classmethod
    def refuse_planned(cls, v: Any, info) -> Any:
        if v is not None:
            raise ValueError(_NOT_YET[info.field_name])
        return v


def _check_len(s: str, n: int, label: str) -> str:
    if len(s) > n:
        raise ValueError(f"{label} is at most {n} characters")
    return s
