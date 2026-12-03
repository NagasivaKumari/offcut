"""
Polygon helpers for the design compiler
=======================================
Pure geometry on Shapely polygons. No proposal types.

Minimum feature width: a feature of the cut outline is "too thin" when a morphological opening removes it.
Opening = erode by r, then dilate by r, with r just under half the minimum width. Corners use mitre joins so
a wide part keeps its sharp corners (round joins would shave every corner and flag good parts).

Limitations (stated explicitly):
  - The width of a removed feature is estimated as the diameter of its largest inscribed circle. For a long
    thin strip that is its width. For a compact blob it is its smaller extent. It is an estimate, reported as one.
  - Features smaller than ``MIN_REPORTED_AREA_FRACTION`` x min_feature^2 are ignored, so a numerical sliver
    is never reported. A thin spike shorter than about a tenth of the minimum width is therefore not flagged.
  - Very acute corners (under about 11 degrees) are bevelled by the mitre limit. Such a spike is itself a thin
    feature, so flagging it is correct, but the measured width there is approximate.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List

import shapely
from shapely.geometry import Polygon

MITRE_LIMIT = 10.0
OPENING_TOLERANCE_MM = 1e-4            # a feature exactly min_feature wide passes; 0.0002 mm under it does not
MIN_REPORTED_AREA_FRACTION = 0.05


@dataclass(frozen=True)
class ThinFeature:
    width_mm: float          # estimated width of the feature
    area_mm2: float
    at: tuple                # a point inside the feature (x, y), in the part's own coordinates


def thin_features(solid: Polygon, min_feature_mm: float) -> List[ThinFeature]:
    """Parts of ``solid`` narrower than ``min_feature_mm``, thinnest first."""
    r = min_feature_mm / 2.0 - OPENING_TOLERANCE_MM
    eroded = solid.buffer(-r, join_style=2, mitre_limit=MITRE_LIMIT)
    opened = eroded.buffer(r, join_style=2, mitre_limit=MITRE_LIMIT)
    removed = solid.difference(opened)
    threshold = MIN_REPORTED_AREA_FRACTION * min_feature_mm ** 2
    out: List[ThinFeature] = []
    for g in getattr(removed, "geoms", [removed]):
        if not isinstance(g, Polygon) or g.area <= threshold:
            continue
        circle = shapely.maximum_inscribed_circle(g, tolerance=0.01)
        x, y = circle.coords[0]
        out.append(ThinFeature(width_mm=2.0 * circle.length, area_mm2=g.area, at=(float(x), float(y))))
    return sorted(out, key=lambda f: f.width_mm)


def is_counter_clockwise(points) -> bool:
    """Signed area of a ring, positive when counter-clockwise (y up)."""
    s = 0.0
    n = len(points)
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return s > 0
