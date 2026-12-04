"""Pydantic models for the v2 API. All lengths are millimetres."""
from __future__ import annotations

import math
from enum import Enum
from typing import Annotated, List, Literal, Optional, Tuple, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from shapely.geometry import Polygon

from .proposal_schema import Proposal
from .proposal_schema_v2 import ProposalV2

LIMIT_MM_MAX = 2000.0
MAX_SHEETS_TOTAL = 50


class Category(str, Enum):
    cardboard = "cardboard"
    corrugated_cardboard = "corrugated_cardboard"
    plywood = "plywood"
    mdf = "mdf"
    acrylic = "acrylic"
    foam_board = "foam_board"
    plastic_sheet = "plastic_sheet"
    other = "other"


MAX_OUTLINE_VERTICES = 200
MAX_DAMAGED_REGIONS = 20
MAX_DAMAGED_VERTICES = 100

Point = Tuple[float, float]


def _check_ring(points: List[Point], label: str, max_vertices: int) -> Polygon:
    if not 3 <= len(points) <= max_vertices:
        raise ValueError(f"{label} needs 3 to {max_vertices} points, got {len(points)}")
    for x, y in points:
        if not (math.isfinite(x) and math.isfinite(y)) or abs(x) > 10 * LIMIT_MM_MAX or abs(y) > 10 * LIMIT_MM_MAX:
            raise ValueError(f"{label} has an invalid coordinate")
    poly = Polygon(points)
    if not poly.is_valid:
        raise ValueError(f"{label} crosses itself; edges must not intersect")
    if poly.area < 1.0:
        raise ValueError(f"{label} has no area")
    return poly


class MaterialIn(BaseModel):
    """A material record as used by the engine. Name and category are labels;
    length, width, thickness, quantity, outline and damaged regions drive geometry.

    Shape: a rectangle ``length_mm`` × ``width_mm`` unless ``outline_mm`` is
    given. An outline is a simple polygon in mm; it is moved so its bounding box
    starts at (0, 0), and length and width become its bounding-box size.
    ``damaged_mm`` are regions inside the piece that must not be used.
    """
    id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=80)
    category: Category
    length_mm: float = Field(..., ge=1.0, le=LIMIT_MM_MAX)
    width_mm: float = Field(..., ge=1.0, le=LIMIT_MM_MAX)
    # None means "not measured yet". Such material is never placed; the
    # compatibility engine reports that more information is needed.
    thickness_mm: Optional[float] = Field(..., ge=0.1, le=50.0)
    quantity: int = Field(1, ge=1, le=100)
    outline_mm: Optional[List[Point]] = None
    damaged_mm: List[List[Point]] = Field(default_factory=list, max_length=MAX_DAMAGED_REGIONS)
    # Direction the corrugation flutes run, relative to length (x) or width (y)
    flute_dir: Optional[Literal["length", "width"]] = None
    # Slot clearance measured with a cut test-fit sample; None = use the design default
    fit_clearance_mm: Optional[float] = Field(None, ge=0.0, le=2.0)
    # Where the size, outline and excluded regions come from. "user_entered": typed by the user (whether they measured it is not
    # recorded). "derived_from_cut_layout": a saved remnant whose geometry Offcut derived from a planned cut; it is NOT measured.
    # The client says which; it changes only how the piece is described, never how it is placed or checked.
    measurement_source: Literal["user_entered", "derived_from_cut_layout"] = "user_entered"
    @model_validator(mode="after")
    def normalise_shape(self) -> "MaterialIn":
        dx = dy = 0.0
        if self.outline_mm is not None:
            poly = _check_ring(self.outline_mm, "Outline", MAX_OUTLINE_VERTICES)
            minx, miny, maxx, maxy = poly.bounds
            if maxx - minx > LIMIT_MM_MAX or maxy - miny > LIMIT_MM_MAX:
                raise ValueError(f"Outline must fit within {LIMIT_MM_MAX:g} × {LIMIT_MM_MAX:g} mm")
            if maxx - minx < 1.0 or maxy - miny < 1.0:
                raise ValueError("Outline is too small")
            dx, dy = -minx, -miny
            ring = list(poly.exterior.coords)[:-1]
            if Polygon(ring).exterior.is_ccw is False:
                ring = ring[::-1]
            self.outline_mm = [(round(x + dx, 4), round(y + dy, 4)) for x, y in ring]
            self.length_mm = round(maxx - minx, 4)
            self.width_mm = round(maxy - miny, 4)
        damaged = []
        for i, ring in enumerate(self.damaged_mm):
            _check_ring(ring, f"Damaged region {i + 1}", MAX_DAMAGED_VERTICES)
            damaged.append([(round(x + dx, 4), round(y + dy, 4)) for x, y in ring])
        self.damaged_mm = damaged
        return self

    @property
    def is_rectangle(self) -> bool:
        return self.outline_mm is None and not self.damaged_mm


class CompileOptions(BaseModel):
    """How a flat-sheet/2 proposal is compiled. Every value used is reported back in the result."""
    model_config = ConfigDict(extra="forbid")
    # Narrowest feature a part may have. None uses the provisional default: the material thickness.
    min_feature_mm: Optional[float] = Field(None, ge=0.5, le=20.0, allow_inf_nan=False)
    # The inventory revision a stock-class label (G1, G2, ...) was read from. Required when a proposal names its stock
    # class by label; a revision that is not the current one is refused with 409 INVENTORY_STALE (W1d design, 3.2).
    inventory_revision: Optional[str] = Field(None, pattern=r"^inv-[0-9a-f]{12}$")


ALLOWED_ROTATIONS = (0, 90, 180, 270)


class PlanSettings(BaseModel):
    clearance_mm: float = Field(3.0, ge=0.0, le=50.0,
                                description="Minimum gap between any two parts")
    edge_margin_mm: float = Field(5.0, ge=0.0, le=100.0,
                                  description="Minimum gap between a part and the sheet edge")
    rotations: List[int] = Field(default_factory=lambda: list(ALLOWED_ROTATIONS),
                                 description="Counter-clockwise rotations the placer may use")

    @field_validator("rotations")
    @classmethod
    def valid_rotations(cls, v: List[int]) -> List[int]:
        if not v:
            raise ValueError("At least one rotation is required")
        bad = [r for r in v if r not in ALLOWED_ROTATIONS]
        if bad:
            raise ValueError(f"Rotations must be in {list(ALLOWED_ROTATIONS)}, got {bad}")
        return sorted(set(v))


class PlanRequest(BaseModel):
    design_id: str = Field(..., min_length=1, max_length=64)
    materials: List[MaterialIn] = Field(..., min_length=1, max_length=50)
    settings: PlanSettings = Field(default_factory=PlanSettings)
    # An imported proposal, flat-sheet/1 or flat-sheet/2, chosen explicitly by its "schema" field (never by
    # guessing). The server compiles it itself and requires design_id to equal the compiled ID; nothing geometric
    # from the client is trusted. A v2 proposal's thickness comes from the stock groups the server derives from
    # ``materials``. Absent for all other designs.
    proposal: Optional[Annotated[Union[Proposal, ProposalV2], Field(discriminator="schema_id")]] = None
    # Options for compiling a flat-sheet/2 proposal. Refused with any other design.
    compile_options: Optional["CompileOptions"] = None

    @model_validator(mode="after")
    def options_only_for_v2(self) -> "PlanRequest":
        if self.compile_options is not None and not isinstance(self.proposal, ProposalV2):
            raise ValueError("compile_options applies only to flat-sheet/2 proposals")
        return self

    @field_validator("materials")
    @classmethod
    def unique_ids(cls, v: List[MaterialIn]) -> List[MaterialIn]:
        ids = [m.id for m in v]
        if len(set(ids)) != len(ids):
            raise ValueError("Material ids must be unique within a request")
        return v

    @model_validator(mode="after")
    def cap_total_sheets(self) -> "PlanRequest":
        total = sum(m.quantity for m in self.materials)
        if total > MAX_SHEETS_TOTAL:
            raise ValueError(f"At most {MAX_SHEETS_TOTAL} sheets in total, got {total}")
        return self




class SheetInfo(BaseModel):
    index: int
    material_id: str
    material_name: str
    copy_number: int                # 1-based among this material's quantity
    width_mm: float                 # x extent (bounding box for irregular sheets)
    height_mm: float                # y extent
    thickness_mm: float
    # Real shape. None = the full width × height rectangle.
    outline: Optional[List["Point"]] = None
    damaged: List[List["Point"]] = Field(default_factory=list)
    flute_dir: Optional[str] = None
    # Largest axis-aligned rectangles of material left after cutting, clear of parts
    # (by the clearance) and damage. Suggestions only; saved as scraps on user confirmation.
    offcuts: List["Offcut"] = Field(default_factory=list)
    parts_placed: int = 0
    part_area_mm2: float = 0.0
    utilization: float = 0.0        # part_area / sheet area, from real geometry
    unused_regions: List["Region"] = Field(default_factory=list)


class Region(BaseModel):
    exterior: List[Point]
    holes: List[List[Point]] = Field(default_factory=list)


class Offcut(BaseModel):
    x_mm: float
    y_mm: float
    length_mm: float
    width_mm: float


SheetInfo.model_rebuild()


class PlacedPartV2(BaseModel):
    instance_id: str
    part_id: str
    label: str
    sheet_index: int
    rotation_deg: int               # counter-clockwise, y up
    x_mm: float                     # lower-left of rotated bounding box
    y_mm: float
    width_mm: float                 # rotated bounding box
    height_mm: float
    outline: List[Point]            # perimeter in sheet coordinates
    cutouts: List[List[Point]]      # cutout polygons in sheet coordinates


class Check(BaseModel):
    id: str
    label: str
    passed: bool
    detail: str


VALIDATION_SCOPE = (
    "The checks cover the parts that were placed. 'passed' can be true while parts are "
    "unplaced; 'all_parts_placed' and the placement 'status' say whether the design is complete."
)


class ValidationReport(BaseModel):
    # True when every placed part is geometrically valid and every part is accounted for.
    # It does NOT mean the design can be made: see all_parts_placed.
    passed: bool
    checks: List[Check]
    violations: List[str]
    # Computed by the validator from its own inputs, independent of the placer's flag
    all_parts_placed: bool = False
    scope: str = VALIDATION_SCOPE


PlacementStatus = Literal["complete", "incomplete", "invalid"]


class PlacementResultV2(BaseModel):
    # success == (status == "complete"): every part placed and validation passed.
    success: bool
    # complete: ready to cut. incomplete: placed parts are valid but some parts did not fit;
    # not ready to cut. invalid: the validator found a geometric problem; must not be cut.
    status: PlacementStatus
    design_id: str
    method: str
    disclaimer: str
    clearance_mm: float
    edge_margin_mm: float
    sheets: List[SheetInfo]
    placed: List[PlacedPartV2]
    unplaced: List[str]
    validation: ValidationReport
    message: str


class Finding(BaseModel):
    code: str
    severity: str                   # "error" | "warning" | "info"
    message: str
    material_id: Optional[str] = None
    part_id: Optional[str] = None
    # The numbers behind the message, when there is one pair worth comparing. null otherwise.
    # PART_TOO_LARGE: the part dimension that fails by most (in the orientation that fails by least) and the usable size.
    measured: Optional[float] = None
    limit: Optional[float] = None
    unit: Optional[str] = None


class CompatibilityResult(BaseModel):
    design_id: str
    # "compatible" | "compatible_with_warnings" | "partially_compatible"
    # | "incompatible" | "needs_information"
    verdict: str
    summary: str
    findings: List[Finding]
    usable_material_ids: List[str]
    excluded_material_ids: List[str]
    placement: Optional[PlacementResultV2] = None
