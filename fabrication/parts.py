"""
OFFCUT fabrication geometry
===========================
Fixed prototype geometry. No angle formulas. No derived alternate vertices.

All coordinates are in millimetres.
Coordinate system: x=0 at rear of side panel, x increases toward front.
                   y=0 at bottom, y increases upward.

Experimental prototype — physical performance unverified.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Tuple

try:
    from shapely.geometry import Polygon as ShapelyPolygon, box
    from shapely.ops import unary_union
    SHAPELY_OK = True
except ImportError:
    SHAPELY_OK = False

# ---------------------------------------------------------------------------
# Fixed geometry constants (do not derive from angle formulas)
# ---------------------------------------------------------------------------

MATERIAL_THICKNESS_MM = 4.0

# Side panel — exact perimeter vertices (closed ring, CCW)
SIDE_PANEL_PERIMETER: List[Tuple[float, float]] = [
    (0.0,   0.0),
    (80.0,  0.0),
    (80.0,  10.0),
    (75.34, 10.0),
    (33.4,  100.0),
    (0.0,   100.0),
]

# Side panel — rectangular cutouts
SIDE_PANEL_BSLOT = (37.9, 42.1, 0.0,  12.0)   # (x_lo, x_hi, y_lo, y_hi)
SIDE_PANEL_KSLOT = (0.0,  12.0,  47.9, 52.1)

# Connector — exact perimeter vertices (closed ring, CCW)
CONNECTOR_PERIMETER: List[Tuple[float, float]] = [
    (0.0,  0.0),
    (71.0, 0.0),
    (71.0, 12.0),
    (66.8, 12.0),
    (66.8, 24.0),
    (4.2,  24.0),
    (4.2,  12.0),
    (0.0,  12.0),
]

# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class Cutout:
    """A rectangular cutout to be subtracted from a part outline."""
    x_lo: float
    x_hi: float
    y_lo: float
    y_hi: float

    @property
    def width(self) -> float:
        return self.x_hi - self.x_lo

    @property
    def height(self) -> float:
        return self.y_hi - self.y_lo


@dataclass
class Part:
    """A flat cardboard part defined by its perimeter and optional cutouts."""
    part_id: str
    label: str
    perimeter: List[Tuple[float, float]]
    cutouts: List[Cutout] = field(default_factory=list)

    # --- Bounding box (axis-aligned, over perimeter vertices only) ---
    @property
    def bbox_x(self) -> Tuple[float, float]:
        xs = [v[0] for v in self.perimeter]
        return min(xs), max(xs)

    @property
    def bbox_y(self) -> Tuple[float, float]:
        ys = [v[1] for v in self.perimeter]
        return min(ys), max(ys)

    @property
    def bbox_width(self) -> float:
        lo, hi = self.bbox_x
        return hi - lo

    @property
    def bbox_height(self) -> float:
        lo, hi = self.bbox_y
        return hi - lo

    # --- Shapely solid (perimeter minus all cutouts) ---
    def shapely_solid(self):
        if not SHAPELY_OK:
            raise RuntimeError("Shapely is required for solid geometry.")
        poly = ShapelyPolygon(self.perimeter)
        for cut in self.cutouts:
            poly = poly.difference(box(cut.x_lo, cut.y_lo, cut.x_hi, cut.y_hi))
        return poly

    @property
    def solid_area(self) -> float:
        return self.shapely_solid().area

    @property
    def perimeter_area(self) -> float:
        """Area enclosed by the perimeter alone (no cutouts)."""
        if not SHAPELY_OK:
            raise RuntimeError("Shapely is required.")
        return ShapelyPolygon(self.perimeter).area

    def is_valid(self) -> bool:
        """True if the solid geometry is a valid, non-empty, non-self-intersecting polygon."""
        if not SHAPELY_OK:
            raise RuntimeError("Shapely is required.")
        s = self.shapely_solid()
        return s.is_valid and not s.is_empty and s.area > 0.0


# ---------------------------------------------------------------------------
# Part constructors
# ---------------------------------------------------------------------------

def make_side_panel(part_id: str, label: str) -> Part:
    """
    Side panel with exact fixed perimeter and two rectangular cutouts.
    Perimeter: [(0,0),(80,0),(80,10),(75.34,10),(33.4,100),(0,100)]
    B-slot: x=[37.9,42.1], y=[0,12]
    K-slot: x=[0,12], y=[47.9,52.1]
    """
    bslot = Cutout(*SIDE_PANEL_BSLOT)
    kslot = Cutout(*SIDE_PANEL_KSLOT)
    return Part(
        part_id=part_id,
        label=label,
        perimeter=list(SIDE_PANEL_PERIMETER),
        cutouts=[bslot, kslot],
    )


def make_connector(part_id: str, label: str) -> Part:
    """
    Connector (B1 or K1) with exact fixed perimeter, no internal cutouts.
    Perimeter: [(0,0),(71,0),(71,12),(66.8,12),(66.8,24),(4.2,24),(4.2,12),(0,12)]
    The two end tabs (x=[0,4.2] and x=[66.8,71], y=[12,24]) are the
    half-lap tenons; the central notch (x=[4.2,66.8], y=[12,24]) is open.
    """
    return Part(
        part_id=part_id,
        label=label,
        perimeter=list(CONNECTOR_PERIMETER),
        cutouts=[],
    )


# ---------------------------------------------------------------------------
# The four parts
# ---------------------------------------------------------------------------

def all_parts() -> List[Part]:
    """Return S1, S2, B1, K1 in that order."""
    return [
        make_side_panel("S1", "Side panel S1"),
        make_side_panel("S2", "Side panel S2"),
        make_connector("B1", "Base rail B1"),
        make_connector("K1", "Back rail K1"),
    ]
