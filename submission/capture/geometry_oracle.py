"""
Independent oracle for the scrap geometry rules (frontend/lib/geometry/scrapGeometry.ts).

It states the SAME specification with different machinery: Shapely predicates (is_valid, covers, intersects, area), not the TypeScript
segment code. ``make_corpus()`` returns hand-built boundary cases (with areas worked out by hand, asserted against Shapely here)
and seeded random cases. ``frontend/test/fixtures/geometry-corpus.json`` is that output; the Vitest suite requires the TypeScript
validator to agree with it on every case, and ``backend/tests/test_scrap_geometry_oracle.py`` requires the committed file to equal a
fresh run of this module (so the fixture cannot drift or be edited by hand).

Specification (tags in brackets are what the comparison uses):
  outline   a simple polygon, area >= 1 mm2, no repeated point                                  [outline]
  region    (hole or damage) a simple polygon, area >= 1 mm2, no repeated point                  [hole<i>:invalid, damage<i>:invalid]
  hole      strictly inside the material: inside the outline and not touching its boundary      [hole<i>:position]
  damage    inside the material, boundary contact allowed                                        [damage<i>:position]
  any two regions (hole or damage) must not overlap or touch                                     [overlap]
  at most 20 regions                                                                            [count]
Order of checks mirrors the TypeScript: when the outline is invalid the position checks are skipped, the pair check still runs.
"""
from __future__ import annotations

import json
import math
import random
from pathlib import Path
from typing import Any, Dict, List, Optional

from shapely.geometry import Polygon, box
from shapely.ops import unary_union

Pt = List[float]


def _has_repeat(ring: List[Pt]) -> bool:
    n = len(ring)
    return any(ring[i][0] == ring[(i + 1) % n][0] and ring[i][1] == ring[(i + 1) % n][1] for i in range(n))


def _ring_ok(ring: List[Pt]) -> bool:
    if len(ring) < 3 or _has_repeat(ring):
        return False
    p = Polygon(ring)
    return p.is_valid and p.area >= 1.0


def oracle(case: Dict[str, Any]) -> Dict[str, Any]:
    tags: set = set()
    outline: Optional[List[Pt]] = case["outline"]
    base = None
    if outline is not None:
        if not _ring_ok(outline):
            tags.add("outline")
        else:
            base = Polygon(outline)
    else:
        base = box(0, 0, case["length_mm"], case["width_mm"])
    if len(case["holes"]) + len(case["damage"]) > 20:
        tags.add("count")
    rings = []                                                       # (kind, index, polygon or None)
    for kind in ("hole", "damage"):
        for i, ring in enumerate(case["holes" if kind == "hole" else "damage"]):
            if not _ring_ok(ring):
                tags.add(f"{kind}{i + 1}:invalid")
                rings.append((kind, i + 1, None))
            else:
                rings.append((kind, i + 1, Polygon(ring)))
    if base is not None:
        for kind, i, poly in rings:
            if poly is None:
                continue
            if kind == "hole":
                ok = base.covers(poly) and not base.exterior.intersects(poly)
            else:
                ok = base.covers(poly)
            if not ok:
                tags.add(f"{kind}{i}:position")
    for a in range(len(rings)):
        for b in range(a + 1, len(rings)):
            pa, pb = rings[a][2], rings[b][2]
            if pa is not None and pb is not None and pa.intersects(pb):
                tags.add("overlap")
    out: Dict[str, Any] = {"valid": not tags, "tags": sorted(tags)}
    if not tags:
        assert base is not None
        used = unary_union([p for _, _, p in rings]) if rings else None
        out["usable_area_mm2"] = round(base.area - (used.area if used is not None else 0.0), 6)
        minx, miny, maxx, maxy = base.bounds
        out["shift"] = [minx, miny] if outline is not None else [0, 0]
        out["length_mm"] = round(maxx - minx, 6)
        out["width_mm"] = round(maxy - miny, 6)
    return out


def sq(x: float, y: float, w: float, h: float) -> List[Pt]:
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


L = [[0, 0], [200, 0], [200, 80], [80, 80], [80, 200], [0, 200]]                       # area 200*80 + 80*120 = 25600
U = [[0, 0], [200, 0], [200, 200], [160, 200], [160, 40], [40, 40], [40, 200], [0, 200]]  # area 200*200 - 120*160 = 20800
DUMBBELL = [[0, 0], [60, 0], [60, 49], [140, 49], [140, 0], [200, 0], [200, 100], [140, 100], [140, 51], [60, 51], [60, 100], [0, 100]]  # neck 2 mm


def hand_cases() -> List[Dict[str, Any]]:
    def c(name: str, length: float, width: float, outline, holes, damage, hand_area: Optional[float] = None, note: str = "") -> Dict[str, Any]:
        return {"name": name, "length_mm": length, "width_mm": width, "outline": outline, "holes": holes, "damage": damage,
                "hand_area_mm2": hand_area, "note": note}
    return [
        c("plain rectangle", 100, 50, None, [], [], 5000.0),
        c("L-shaped stock", 200, 200, L, [], [], 25600.0, "200*80 + 80*120"),
        c("U-shaped stock", 200, 200, U, [], [], 20800.0, "200*200 - 120*160"),
        c("L-shape moved away from the origin", 0, 0, [[x + 100, y + 50] for x, y in L], [], [], 25600.0, "shifted by (100, 50)"),
        c("L-shape, clockwise order", 200, 200, list(reversed(L)), [], [], 25600.0),
        c("hole 0.5 mm from the boundary", 100, 100, None, [sq(0.5, 40, 9.5, 20)], [], 100 * 100 - 9.5 * 20, "gap of 0.5 mm"),
        c("hole touching the boundary at a point", 100, 100, None, [[[0, 50], [10, 40], [10, 60]]], [], None, "vertex on the edge"),
        c("hole sharing a stretch of the boundary", 100, 100, None, [sq(0, 40, 10, 20)], [], None, "edge on the edge"),
        c("three separate holes", 200, 100, None, [sq(10, 10, 20, 20), sq(60, 30, 10, 10), sq(120, 50, 30, 30)], [], 20000 - 400 - 100 - 900),
        c("hole in the arm of an L", 200, 200, L, [sq(20, 120, 30, 40)], [], 25600 - 1200),
        c("damage touching an edge", 100, 100, None, [], [sq(0, 0, 20, 20)], 10000 - 400, "corner of the piece"),
        c("damage running along an edge", 100, 100, None, [], [sq(0, 30, 15, 40)], 10000 - 600),
        c("damage sticking out of the piece", 100, 100, None, [], [sq(90, 90, 20, 20)], None),
        c("damage touching a hole", 100, 100, None, [sq(20, 20, 20, 20)], [sq(40, 20, 10, 10)], None, "share a boundary"),
        c("damage overlapping a hole", 100, 100, None, [sq(20, 20, 20, 20)], [sq(30, 30, 20, 20)], None),
        c("damage inside a hole", 100, 100, None, [sq(20, 20, 40, 40)], [sq(30, 30, 10, 10)], None, "already excluded"),
        c("hole inside damage", 100, 100, None, [sq(30, 30, 10, 10)], [sq(20, 20, 40, 40)], None),
        c("two damage regions touching", 100, 100, None, [], [sq(10, 10, 20, 20), sq(30, 10, 20, 20)], None),
        c("two damage regions apart", 100, 100, None, [], [sq(10, 10, 20, 20), sq(31, 10, 20, 20)], 10000 - 800),
        c("hole bridging the notch of an L (all vertices inside, an edge outside)", 200, 200, L, [[[150, 40], [40, 40], [40, 150]]], [], None,
          "the hypotenuse from (150,40) to (40,150) crosses the empty corner"),
        c("damage bridging the notch of an L", 200, 200, L, [], [[[150, 40], [40, 40], [40, 150]]], None),
        c("bow-tie outline", 100, 100, [[0, 0], [100, 100], [100, 0], [0, 100]], [], [], None),
        c("outline touching itself at a vertex", 100, 100, [[0, 0], [100, 0], [100, 50], [50, 50], [100, 100], [0, 100], [0, 50], [50, 50]], [], [], None),
        c("collinear outline (no area)", 100, 100, [[0, 0], [50, 50], [100, 100]], [], [], None),
        c("outline with a repeated point", 100, 100, [[0, 0], [100, 0], [100, 0], [100, 100], [0, 100]], [], [], None),
        c("tiny valid hole, 1.5 mm2", 100, 100, None, [sq(40, 40, 1.5, 1)], [], 10000 - 1.5),
        c("tiny hole under the engine's 1 mm2", 100, 100, None, [sq(40, 40, 0.9, 1)], [], None),
        c("tiny damage region, exactly 1 mm2", 100, 100, None, [], [sq(40, 40, 1, 1)], 10000 - 1.0),
        c("narrow neck, 2 mm wide", 200, 100, DUMBBELL, [], [], None, "valid; nothing can be placed in the neck, which is the placer's business"),
        c("21 tiny regions", 300, 200, None, [sq(10 * i + 5, 10, 2, 2) for i in range(21)], [], None),
        c("20 regions is allowed", 300, 100, None, [sq(10 * i + 5, 10, 2, 2) for i in range(20)], [], 30000 - 20 * 4),
        c("hole with a self-crossing ring", 100, 100, None, [[[20, 20], [40, 40], [40, 20], [20, 40]]], [], None),
        c("hole larger than the piece", 100, 100, None, [sq(-10, -10, 120, 120)], [], None),
    ]


def random_cases(seed: int = 20261203, n: int = 220) -> List[Dict[str, Any]]:
    rng = random.Random(seed)

    def star(cx: float, cy: float, r_lo: float, r_hi: float, k: int) -> List[Pt]:
        angles = sorted(rng.uniform(0, 2 * math.pi) for _ in range(k))
        return [[round(cx + rng.uniform(r_lo, r_hi) * math.cos(a), 2), round(cy + rng.uniform(r_lo, r_hi) * math.sin(a), 2)] for a in angles]

    out: List[Dict[str, Any]] = []
    for i in range(n):
        L_, W_ = rng.choice([100, 150, 200, 300]), rng.choice([80, 120, 200])
        outline: Optional[List[Pt]] = None
        if rng.random() < 0.6:
            outline = star(L_ / 2, W_ / 2, min(L_, W_) * 0.2, min(L_, W_) * 0.5, rng.randint(3, 11))
            if rng.random() < 0.25 and len(outline) >= 4:                    # corrupt: swap two vertices (usually crosses)
                a, b = rng.sample(range(len(outline)), 2)
                outline[a], outline[b] = outline[b], outline[a]
        holes, damage = [], []
        for _ in range(rng.choice([0, 0, 1, 2, 3])):
            cx, cy = rng.uniform(0, L_), rng.uniform(0, W_)
            ring = star(cx, cy, 2, rng.choice([4, 8, 15]), rng.randint(3, 7))
            (holes if rng.random() < 0.5 else damage).append(ring)
        out.append({"name": f"random {i}", "length_mm": L_, "width_mm": W_, "outline": outline, "holes": holes, "damage": damage,
                    "hand_area_mm2": None, "note": "seeded random"})
    return out


def make_corpus() -> Dict[str, Any]:
    cases = hand_cases() + random_cases()
    for case in cases:
        case["expected"] = oracle(case)
        if case["hand_area_mm2"] is not None:                             # the arithmetic done by hand must match Shapely's area
            assert case["expected"]["valid"], case["name"]
            assert abs(case["expected"]["usable_area_mm2"] - case["hand_area_mm2"]) < 1e-6, (case["name"], case["expected"], case["hand_area_mm2"])
    return {"seed": 20261203, "generated_by": "submission/capture/geometry_oracle.py (Shapely predicates)", "cases": cases}


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    corpus = make_corpus()
    path = root / "frontend" / "test" / "fixtures" / "geometry-corpus.json"
    path.write_text(json.dumps(corpus, indent=1) + "\n", encoding="utf-8", newline="\n")
    valid = sum(1 for c in corpus["cases"] if c["expected"]["valid"])
    print(f"wrote {path}: {len(corpus['cases'])} cases, {valid} valid, {len(corpus['cases']) - valid} invalid")
