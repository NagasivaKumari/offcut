"""
Real sheet geometry for placement
=================================
A sheet is either a rectangle or a user-traced outline, minus damaged regions.
The *usable region* is the material at least the edge margin away from every
outer edge and every damaged region:

    usable = erode(outline, margin) - dilate(union(damaged), margin)

Shapely approximates the round parts of erosion and dilation with chords. The
offsets here are enlarged by 1 / cos(pi / (4 * QUAD_SEGS)) so the polygonal
region always lies inside the exact one: the placer can only be stricter than
the true margin, never looser. The independent validator re-checks the exact
distances.

Limitations: rectangles are the default. Outlines are trusted as entered; their
accuracy depends on the user's measuring or tracing.
"""
from __future__ import annotations

import math
from functools import lru_cache
from typing import List, Optional, Tuple

from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

QUAD_SEGS = 16
_SCALE = 1.0 / math.cos(math.pi / (4 * QUAD_SEGS))

Ring = Tuple[Tuple[float, float], ...]


def material_polygon(width: float, height: float, outline: Optional[List[Tuple[float, float]]]) -> Polygon:
    return Polygon(outline) if outline else box(0.0, 0.0, width, height)


@lru_cache(maxsize=256)
def _usable(width: float, height: float, outline: Optional[Ring], damaged: Tuple[Ring, ...], margin: float) -> BaseGeometry:
    mat = material_polygon(width, height, list(outline) if outline else None)
    region = mat.buffer(-margin * _SCALE, quad_segs=QUAD_SEGS) if margin > 0 else mat
    if damaged:
        bad = unary_union([Polygon(r) for r in damaged])
        bad = bad.buffer(margin * _SCALE, quad_segs=QUAD_SEGS) if margin > 0 else bad
        region = region.difference(bad)
    return region


def usable_region(width: float, height: float, outline, damaged, margin: float) -> BaseGeometry:
    """Region a part must lie inside. Cached; do not mutate the result."""
    o = tuple(tuple(p) for p in outline) if outline else None
    d = tuple(tuple(tuple(p) for p in r) for r in damaged)
    return _usable(float(width), float(height), o, d, float(margin))


def is_irregular(outline, damaged) -> bool:
    return bool(outline) or bool(damaged)
