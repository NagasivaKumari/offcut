"""
OFFCUT rectangular placement
=============================
Places the four fixed parts (S1, S2, B1, K1) by bounding rectangle onto
one or more user-supplied rectangular scraps.

Algorithm: shelf-first-fit with 0° / 90° rotation.
  For each scrap, attempt to fit all unplaced parts left-to-right in
  horizontal shelves. Try the smaller area part first if both rotations
  differ.

Limitations (stated explicitly):
  - Bounding-box placement only. The actual part shapes are non-rectangular;
    bounding-box fit does not mean the parts nest without waste.
  - No arbitrary-polygon nesting.
  - No bin-packing optimisation beyond shelf-fit.
  - A successful layout does not establish physical stability.
  - Reports "No layout found by this method" if no arrangement fits.

All units are millimetres. The result includes placed bounding-box outlines
for display; the actual part perimeters (from parts.py) are also returned
for rendering.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Optional, Tuple

from pydantic import BaseModel, Field, field_validator

_FAB_DIR = Path(__file__).parent.parent / "fabrication"
sys.path.insert(0, str(_FAB_DIR))

from parts import all_parts, Part

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

EDGE_MARGIN_MM: float = 5.0        # margin inside each scrap edge
PART_SPACING_MM: float = 3.0       # minimum gap between placed bounding boxes

SCRAP_WIDTH_MIN_MM: float = 1.0
SCRAP_WIDTH_MAX_MM: float = 2000.0
SCRAP_HEIGHT_MIN_MM: float = 1.0
SCRAP_HEIGHT_MAX_MM: float = 2000.0


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class Scrap(BaseModel):
    width_mm: float = Field(..., gt=0, description="Scrap width in mm")
    height_mm: float = Field(..., gt=0, description="Scrap height in mm")

    @field_validator("width_mm")
    @classmethod
    def width_in_range(cls, v: float) -> float:
        if v < SCRAP_WIDTH_MIN_MM:
            raise ValueError(
                f"Width must be at least {SCRAP_WIDTH_MIN_MM} mm, got {v:.1f}"
            )
        if v > SCRAP_WIDTH_MAX_MM:
            raise ValueError(
                f"Width must be at most {SCRAP_WIDTH_MAX_MM} mm, got {v:.1f}"
            )
        return v

    @field_validator("height_mm")
    @classmethod
    def height_in_range(cls, v: float) -> float:
        if v < SCRAP_HEIGHT_MIN_MM:
            raise ValueError(
                f"Height must be at least {SCRAP_HEIGHT_MIN_MM} mm, got {v:.1f}"
            )
        if v > SCRAP_HEIGHT_MAX_MM:
            raise ValueError(
                f"Height must be at most {SCRAP_HEIGHT_MAX_MM} mm, got {v:.1f}"
            )
        return v


class PlacementRequest(BaseModel):
    scraps: List[Scrap] = Field(
        ...,
        min_length=1,
        description="One or more rectangular scraps to place parts onto",
    )

    @field_validator("scraps")
    @classmethod
    def at_least_one_scrap(cls, v: List[Scrap]) -> List[Scrap]:
        if len(v) == 0:
            raise ValueError("At least one scrap is required")
        return v


class PlacedPart(BaseModel):
    part_id: str
    label: str
    scrap_index: int            # which scrap (0-based)
    x_mm: float                 # bounding-box origin x within scrap
    y_mm: float                 # bounding-box origin y within scrap
    width_mm: float             # bounding-box width (after rotation)
    height_mm: float            # bounding-box height (after rotation)
    rotated: bool               # True if 90° rotation was applied
    perimeter: List[Tuple[float, float]]  # actual part shape, translated


class PlacementResponse(BaseModel):
    success: bool
    method: str = "Shelf first-fit, bounding rectangles, 0° and 90° rotation"
    disclaimer: str = (
        "Bounding-box placement only. Part outlines are non-rectangular. "
        "A fit here does not mean the shapes nest without waste, "
        "nor does it establish physical stability."
    )
    placed: List[PlacedPart] = Field(default_factory=list)
    unplaced: List[str] = Field(default_factory=list)
    message: str = ""
    edge_margin_mm: float = EDGE_MARGIN_MM
    part_spacing_mm: float = PART_SPACING_MM
    scraps: List[Scrap] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Placement algorithm
# ---------------------------------------------------------------------------

def _candidate_sizes(
    part: Part,
) -> List[Tuple[float, float, bool]]:
    """
    Return (width, height, rotated) candidates for a part.
    0°:  (bbox_width, bbox_height, False)
    90°: (bbox_height, bbox_width, True)
    Deduplicates if both orientations are identical.
    """
    w0, h0 = part.bbox_width, part.bbox_height
    w90, h90 = h0, w0
    candidates = [(w0, h0, False)]
    if abs(w0 - w90) > 0.001 or abs(h0 - h90) > 0.001:
        candidates.append((w90, h90, True))
    return candidates


def _translate_perimeter(
    perimeter: List[Tuple[float, float]],
    dx: float,
    dy: float,
    rotated: bool,
) -> List[Tuple[float, float]]:
    """
    Translate (and optionally rotate 90° CCW then flip) a perimeter
    into scrap coordinates.

    For 0°: (x, y) → (x + dx, y + dy)
    For 90°: rotate 90° CW about origin: (x, y) → (y, -x)
             then shift so the bounding box lower-left is at (dx, dy).

    After 90° CW: new_x = y, new_y = -x
    Original x ∈ [0, w], y ∈ [0, h]
    After rotation: new_x ∈ [0, h], new_y ∈ [-w, 0]
    Translate so new_y ∈ [0, w]: add w to new_y
    Then shift to (dx, dy).
    """
    if not rotated:
        return [(x + dx, y + dy) for x, y in perimeter]
    else:
        # 90° CW: (x, y) → (y, -x + w)  where w = original bbox_width
        # We need original bbox_x[0] offset for non-origin parts
        xs = [v[0] for v in perimeter]
        ys = [v[1] for v in perimeter]
        x_min = min(xs)
        y_min = min(ys)
        x_max = max(xs)
        # Normalise to origin first, then rotate
        # Shift so bounding box starts at (0,0)
        pts_norm = [(x - x_min, y - y_min) for x, y in perimeter]
        orig_w = x_max - x_min
        # 90° CW: (nx, ny) → (ny, orig_w - nx)  — stays in positive quadrant
        pts_rot = [(ny, orig_w - nx) for nx, ny in pts_norm]
        return [(x + dx, y + dy) for x, y in pts_rot]


class _ShelfPacker:
    """
    Simple shelf-first-fit packer for one rectangular scrap.
    Places rectangles left-to-right; opens new shelf when row is full.
    """

    def __init__(self, scrap_w: float, scrap_h: float):
        self.scrap_w = scrap_w
        self.scrap_h = scrap_h
        self.margin = EDGE_MARGIN_MM
        self.spacing = PART_SPACING_MM
        # usable interior
        self.inner_w = scrap_w - 2 * self.margin
        self.inner_h = scrap_h - 2 * self.margin

        self.shelf_x = 0.0        # cursor x within inner area
        self.shelf_y = 0.0        # cursor y within inner area (bottom of shelf)
        self.shelf_h = 0.0        # tallest item in current shelf

        self.placements: List[Tuple[float, float, float, float]] = []
        # (inner_x, inner_y, pw, ph) of each placed item

    def try_place(self, pw: float, ph: float) -> Optional[Tuple[float, float]]:
        """
        Try to place a pw×ph rectangle. Returns (inner_x, inner_y) on
        success, None if it does not fit.
        """
        if pw > self.inner_w or ph > self.inner_h:
            return None

        gap_x = self.spacing if self.placements else 0.0
        # Try current shelf
        if self.shelf_x + gap_x + pw <= self.inner_w:
            ix = self.shelf_x + gap_x
            iy = self.shelf_y
            self._commit(ix, iy, pw, ph)
            return ix, iy

        # Open new shelf
        new_shelf_y = self.shelf_y + self.shelf_h + self.spacing
        if new_shelf_y + ph > self.inner_h:
            return None  # no vertical space
        ix = 0.0
        iy = new_shelf_y
        self._commit(ix, iy, pw, ph, new_shelf=True)
        return ix, iy

    def _commit(
        self,
        ix: float,
        iy: float,
        pw: float,
        ph: float,
        new_shelf: bool = False,
    ) -> None:
        if new_shelf:
            self.shelf_y = iy
            self.shelf_h = 0.0
            self.shelf_x = 0.0

        self.placements.append((ix, iy, pw, ph))
        self.shelf_x = ix + pw
        if ph > self.shelf_h:
            self.shelf_h = ph


def _validate_placement(
    placed: List[PlacedPart],
    scraps: List[Scrap],
) -> List[str]:
    """
    Independent validation:
    1. All placed bounding boxes lie within their scrap + margin.
    2. No two placed bounding boxes on the same scrap overlap.
    Returns list of violation strings (empty = valid).
    """
    violations = []

    for i, p in enumerate(placed):
        scrap = scraps[p.scrap_index]
        inner_x_lo = EDGE_MARGIN_MM
        inner_y_lo = EDGE_MARGIN_MM
        inner_x_hi = scrap.width_mm - EDGE_MARGIN_MM
        inner_y_hi = scrap.height_mm - EDGE_MARGIN_MM

        p_x1 = p.x_mm + p.width_mm
        p_y1 = p.y_mm + p.height_mm

        if p.x_mm < inner_x_lo - 1e-6:
            violations.append(
                f"{p.part_id}: x_mm={p.x_mm:.2f} < margin {inner_x_lo}"
            )
        if p.y_mm < inner_y_lo - 1e-6:
            violations.append(
                f"{p.part_id}: y_mm={p.y_mm:.2f} < margin {inner_y_lo}"
            )
        if p_x1 > inner_x_hi + 1e-6:
            violations.append(
                f"{p.part_id}: right edge {p_x1:.2f} > scrap inner right {inner_x_hi:.2f}"
            )
        if p_y1 > inner_y_hi + 1e-6:
            violations.append(
                f"{p.part_id}: top edge {p_y1:.2f} > scrap inner top {inner_y_hi:.2f}"
            )

    # Pairwise overlap check on same scrap
    for i in range(len(placed)):
        for j in range(i + 1, len(placed)):
            a, b = placed[i], placed[j]
            if a.scrap_index != b.scrap_index:
                continue
            # Check axis-aligned rectangle overlap
            a_x1 = a.x_mm + a.width_mm
            a_y1 = a.y_mm + a.height_mm
            b_x1 = b.x_mm + b.width_mm
            b_y1 = b.y_mm + b.height_mm

            overlap_x = a.x_mm < b_x1 - 1e-6 and b.x_mm < a_x1 - 1e-6
            overlap_y = a.y_mm < b_y1 - 1e-6 and b.y_mm < a_y1 - 1e-6
            if overlap_x and overlap_y:
                violations.append(
                    f"Overlap: {a.part_id} and {b.part_id} on scrap {a.scrap_index}"
                )

    return violations


def place_parts(request: PlacementRequest) -> PlacementResponse:
    """
    Main placement function. Returns a PlacementResponse.
    Tries each scrap in order; places as many parts as possible per scrap.
    """
    parts = all_parts()
    remaining: List[Part] = list(parts)
    placed_results: List[PlacedPart] = []

    for scrap_idx, scrap in enumerate(request.scraps):
        if not remaining:
            break

        packer = _ShelfPacker(scrap.width_mm, scrap.height_mm)
        still_remaining: List[Part] = []

        for part in remaining:
            candidates = _candidate_sizes(part)
            placed = False

            for pw, ph, rotated in candidates:
                result = packer.try_place(pw, ph)
                if result is not None:
                    inner_x, inner_y = result
                    # Convert inner coords to scrap coords (add margin)
                    sx = inner_x + EDGE_MARGIN_MM
                    sy = inner_y + EDGE_MARGIN_MM

                    perimeter = _translate_perimeter(
                        part.perimeter, sx, sy, rotated
                    )

                    placed_results.append(
                        PlacedPart(
                            part_id=part.part_id,
                            label=part.label,
                            scrap_index=scrap_idx,
                            x_mm=sx,
                            y_mm=sy,
                            width_mm=pw,
                            height_mm=ph,
                            rotated=rotated,
                            perimeter=perimeter,
                        )
                    )
                    placed = True
                    break

            if not placed:
                still_remaining.append(part)

        remaining = still_remaining

    # Validate the result independently
    violations = _validate_placement(placed_results, request.scraps)

    unplaced_ids = [p.part_id for p in remaining]
    success = len(remaining) == 0 and len(violations) == 0

    if violations:
        message = (
            "Placement produced invalid geometry — "
            "violations: " + "; ".join(violations)
        )
    elif not success:
        ids = ", ".join(unplaced_ids)
        message = (
            f"No layout found by this method for part(s): {ids}. "
            "Try larger scraps or add more scraps."
        )
    else:
        message = (
            f"All four parts placed across {len(request.scraps)} scrap(s). "
            "Bounding-box fit confirmed by independent validation."
        )

    return PlacementResponse(
        success=success,
        placed=placed_results,
        unplaced=unplaced_ids,
        message=message,
        scraps=request.scraps,
    )
