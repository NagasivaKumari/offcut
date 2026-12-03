"""
Design proposal schema ``flat-sheet/1``
=======================================
Pydantic models only: no geometry, no engine imports. A proposal describes a
flat-sheet product as data. It is parsed here and judged by ``proposals.py``.

Scope of this first version:
  - one uniform material thickness;
  - rectangular parts with rectangular edge slots (notches opening from the
    top or bottom edge);
  - axis-aligned placement of every physical piece in 3D.

Limitations (stated explicitly):
  - This module checks types, finiteness and size limits only. Engineering
    ranges (slot width, depth, spacing, part size) are decided by the compiler
    so that an out-of-range value yields an explanation with numbers.
  - Nothing here says a proposal can be built. That needs the compiler and the
    compatibility engine.
"""
from __future__ import annotations

import re
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_ID = "flat-sheet/1"

MAX_PART_KINDS = 12
MAX_SLOTS_PER_PART = 12
MAX_PLACEMENTS = 200            # the compiler enforces the tighter 40-piece limit with a numeric finding
COORD_LIMIT = 10_000.0

_PART_ID_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,15}$")
_INSTANCE_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,15}(#[0-9]{1,2})?$")
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

Axis = Literal["x", "y", "z"]


def _clean_text(value: str) -> str:
    if _CONTROL_CHARS.search(value):
        raise ValueError("control characters are not allowed")
    return value.strip()


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SlotIn(_Strict):
    """A rectangular notch opening from the top or bottom edge, centred at ``x_mm``."""
    x_mm: float = Field(..., ge=-COORD_LIMIT, le=COORD_LIMIT, allow_inf_nan=False)
    edge: Literal["top", "bottom"]
    width_mm: float = Field(..., gt=0, le=COORD_LIMIT, allow_inf_nan=False)
    depth_mm: float = Field(..., gt=0, le=COORD_LIMIT, allow_inf_nan=False)


class PartIn(_Strict):
    id: str = Field(..., max_length=16)
    label: str = Field(..., min_length=1, max_length=60)
    quantity: int = Field(1, ge=1, le=40)
    width_mm: float = Field(..., gt=0, le=COORD_LIMIT, allow_inf_nan=False)
    height_mm: float = Field(..., gt=0, le=COORD_LIMIT, allow_inf_nan=False)
    slots: List[SlotIn] = Field(default_factory=list, max_length=MAX_SLOTS_PER_PART)

    @field_validator("id")
    @classmethod
    def valid_id(cls, v: str) -> str:
        if not _PART_ID_RE.match(v):
            raise ValueError("part id must be 1 to 16 characters: capital letter first, then capitals, digits or _")
        return v

    @field_validator("label")
    @classmethod
    def clean_label(cls, v: str) -> str:
        v = _clean_text(v)
        if not v:
            raise ValueError("label must not be empty")
        return v


class PlacementIn(_Strict):
    """Where one physical piece sits in the finished object (millimetres).

    The piece's own (u, v) plane maps to world axes ``u_axis`` and ``v_axis``;
    its thickness runs along ``n_axis`` from ``n_offset_mm``. The three axes
    must be x, y and z in some order.
    """
    instance: str = Field(..., max_length=20)
    u_axis: Axis
    v_axis: Axis
    n_axis: Axis
    n_offset_mm: float = Field(..., ge=-COORD_LIMIT, le=COORD_LIMIT, allow_inf_nan=False)
    u_offset_mm: float = Field(0.0, ge=-COORD_LIMIT, le=COORD_LIMIT, allow_inf_nan=False)
    v_offset_mm: float = Field(0.0, ge=-COORD_LIMIT, le=COORD_LIMIT, allow_inf_nan=False)

    @field_validator("instance")
    @classmethod
    def valid_instance(cls, v: str) -> str:
        if not _INSTANCE_RE.match(v):
            raise ValueError("instance must look like WALL or WALL#2")
        return v


class Proposal(_Strict):
    schema_id: Literal["flat-sheet/1"] = Field(..., alias="schema")
    name: str = Field(..., min_length=1, max_length=80)
    summary: str = Field(..., min_length=1, max_length=240)
    # The proposer's own explanation. Shown to the user; never used by the engine.
    rationale: Optional[str] = Field(None, max_length=600)
    thickness_mm: float = Field(..., gt=0, le=1000, allow_inf_nan=False)
    parts: List[PartIn] = Field(..., min_length=1, max_length=MAX_PART_KINDS)
    placements: List[PlacementIn] = Field(..., min_length=1, max_length=MAX_PLACEMENTS)

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    @field_validator("name", "summary")
    @classmethod
    def clean_required(cls, v: str) -> str:
        v = _clean_text(v)
        if not v:
            raise ValueError("must not be empty")
        return v

    @field_validator("rationale")
    @classmethod
    def clean_rationale(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else (_clean_text(v) or None)
