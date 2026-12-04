"""
Shared-stock allocation with remnant lineage
============================================
Plans several verified designs on one inventory so that no physical material is used twice, and records what is left.

Model
-----
* Every physical piece is one ``Piece``: a user-entered piece (quantity expanded: ``box#1``, ``box#2``) or a *remnant*
  that this module derived from a cut layout. A piece has exactly one status: ``available``, ``consumed`` (it was cut
  and replaced by its remnants) or ``ineligible`` (a remnant too small or too complex to be re-cut).
* A design is placed only on ``available`` pieces whose original material is in the design's stock class. After a
  design is placed, each piece it touched becomes ``consumed`` and its leftover material becomes new pieces whose
  ``parent_id`` points at it. A consumed piece is never offered again, and a remnant is never counted as original
  stock, so a region cannot be spent twice.
* Remnants are derived from real geometry, never from a bounding box:
  ``usable = outline - damaged``; ``consumed zone = union(placed parts) dilated by the cutting clearance``;
  ``remnants = usable - consumed zone``, one piece per connected component. Interior holes of a component become
  excluded regions of the remnant. Coordinates of a remnant are translated so its bounding box starts at (0, 0), and
  its offset in the parent and in the original piece is recorded, so any part can be traced back to the original piece.
* Area bookkeeping per operation: ``usable = parts + kerf + remnants + discarded`` (kerf is the clearance ring around
  the parts). It holds by construction (the remnant geometry is snapped to 0.0001 mm first, then the kerf is the
  difference). The independent check in ``allocation_check.py`` does not rely on it: it re-tests the geometry.

Search (a heuristic, not an optimum)
------------------------------------
Products are placed one after another. With 2 to 4 products every order is evaluated (at most 24) and the best is
chosen by (products placed, total area of eligible remnants). The result reports every order it evaluated. It is the best
among those orders with this placer, which is itself a heuristic. Nothing here is claimed globally optimal.

Limitations (stated explicitly)
-------------------------------
* The placement uses the same placer and the same 5 mm edge margin as the rest of Offcut. A remnant's cut edges are
  treated like any sheet edge, so the next design keeps 5 mm from them. This is conservative.
* A remnant is eligible only if it is at least 40 mm in its smaller bounding-box side and 2500 mm2 in area (the same
  limits as offcut suggestions), has at most 200 outline vertices and at most 20 excluded regions, and is accepted by the
  ``MaterialIn`` validator. Otherwise it is kept in the ledger as ``ineligible`` with the reason and is not offered.
* The geometry and joint stage of a design is decided on the full inventory by the proposal pipeline. This module checks
  only that its layout on the allocated pieces is complete and validated by the placement validator, and that the
  allocation as a whole is consistent. It does not re-run C5 or C6.
* Cutting order is not planned. The ledger lists operations in the order they were planned, and physical cutting of a
  piece that is later consumed again would need that order respected. Measured dimensions of remnants are derived from
  the layout, not measured: ``measurement_source`` says so.
"""
from __future__ import annotations

import copy
import itertools
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

import shapely
from pydantic import ValidationError
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from .compatibility import check_compatibility
from .models import MaterialIn, PlacementResultV2, PlanSettings
from .placement_shape import OFFCUT_MIN_AREA_MM2, OFFCUT_MIN_SIDE_MM
from .sheet_geometry import material_polygon
from .validation import solid_from_placed

SNAP_MM = 1e-4
MITRE_LIMIT = 10.0
MAX_PRODUCTS = 4
MAX_OUTLINE_VERTICES = 200
MAX_EXCLUDED_REGIONS = 20
ELIGIBLE_COMPATIBILITY = ("compatible", "compatible_with_warnings")

Point = Tuple[float, float]


@dataclass
class Piece:
    id: str
    root_id: str
    parent_id: Optional[str]
    material_id: str                       # the user's material record this piece descends from (stock-class filter)
    name: str
    category: str
    thickness_mm: float
    flute_dir: Optional[str]
    length_mm: float
    width_mm: float
    outline: Optional[List[Point]]         # local frame; None = the full length x width rectangle
    excluded: List[List[Point]]            # local frame: damaged, or previously cut
    origin_in_parent: Point
    origin_in_root: Point
    produced_by: Optional[str]
    measurement_source: str
    status: str = "available"              # available | consumed | ineligible
    ineligible_reason: Optional[str] = None
    consumed_by: Optional[str] = None

    def polygon(self) -> Polygon:
        return material_polygon(self.length_mm, self.width_mm, self.outline)

    def usable_polygon(self):
        g = self.polygon()
        if self.excluded:
            g = g.difference(unary_union([Polygon(r) for r in self.excluded]))
        return g

    def usable_area(self) -> float:
        return self.usable_polygon().area

    def material(self) -> MaterialIn:
        return MaterialIn(id=self.id, name=self.name, category=self.category, length_mm=self.length_mm,
                          width_mm=self.width_mm, thickness_mm=self.thickness_mm, quantity=1,
                          outline_mm=self.outline, damaged_mm=self.excluded, flute_dir=self.flute_dir)

    def to_json(self) -> dict:
        return {
            "id": self.id, "root_id": self.root_id, "parent_id": self.parent_id, "material_id": self.material_id,
            "name": self.name, "category": self.category, "thickness_mm": self.thickness_mm,
            "flute_dir": self.flute_dir, "length_mm": self.length_mm, "width_mm": self.width_mm,
            "outline_mm": [list(p) for p in self.outline] if self.outline else None,
            "excluded_regions_mm": [[list(p) for p in r] for r in self.excluded],
            "origin_in_parent_mm": list(self.origin_in_parent), "origin_in_root_mm": list(self.origin_in_root),
            "produced_by": self.produced_by, "measurement_source": self.measurement_source,
            "status": self.status, "ineligible_reason": self.ineligible_reason, "consumed_by": self.consumed_by,
            "usable_area_mm2": round(self.usable_area(), 3),
        }


@dataclass
class Product:
    """A design to allocate. ``allowed_material_ids`` are the user's material records of the design's stock class."""
    label: str
    design_id: str
    template: object                       # DesignTemplate
    allowed_material_ids: Set[str]


@dataclass
class Operation:
    id: str
    product_index: int
    design_id: str
    piece_id: str
    part_instances: List[str]
    placed: List[dict]                     # outlines in the piece's local frame, as placed (PlacedPartV2 dumps)
    usable_area_mm2: float
    parts_area_mm2: float
    kerf_area_mm2: float
    remnant_ids: List[str]
    discarded: List[dict]

    def to_json(self) -> dict:
        return {
            "id": self.id, "product_index": self.product_index, "design_id": self.design_id, "piece_id": self.piece_id,
            "part_instances": self.part_instances, "placed": self.placed,
            "usable_area_mm2": round(self.usable_area_mm2, 3), "parts_area_mm2": round(self.parts_area_mm2, 3),
            "kerf_area_mm2": round(self.kerf_area_mm2, 3), "remnant_ids": self.remnant_ids, "discarded": self.discarded,
        }


@dataclass
class ProductOutcome:
    index: int
    label: str
    design_id: str
    allocated: bool
    reason: Optional[str]
    piece_ids: List[str] = field(default_factory=list)
    materials_used: List[MaterialIn] = field(default_factory=list)
    placement: Optional[PlacementResultV2] = None

    def to_json(self) -> dict:
        return {"index": self.index, "label": self.label, "design_id": self.design_id, "allocated": self.allocated,
                "reason": self.reason, "piece_ids": self.piece_ids,
                "materials_used": [m.model_dump(mode="json") for m in self.materials_used],
                "parts_placed": len(self.placement.placed) if self.placement else 0}


@dataclass
class Simulation:
    order: List[int]
    pieces: List[Piece]
    operations: List[Operation]
    outcomes: List[ProductOutcome]

    def eligible_remnant_area(self) -> float:
        return sum(p.usable_area() for p in self.pieces if p.status == "available" and p.parent_id is not None)

    def score(self) -> Tuple[int, float]:
        return (sum(1 for o in self.outcomes if o.allocated), round(self.eligible_remnant_area(), 3))


def root_pieces(materials: Sequence[MaterialIn]) -> List[Piece]:
    """One piece per physical item (quantity expanded). Pieces without a measured thickness are left out: they are
    never placed (the compatibility engine also leaves them out)."""
    out: List[Piece] = []
    for m in materials:
        if m.thickness_mm is None:
            continue
        for n in range(1, m.quantity + 1):
            pid = m.id if m.quantity == 1 else f"{m.id}#{n}"
            out.append(Piece(
                id=pid, root_id=pid, parent_id=None, material_id=m.id, name=m.name if m.quantity == 1 else f"{m.name} #{n}",
                category=m.category, thickness_mm=m.thickness_mm, flute_dir=m.flute_dir, length_mm=m.length_mm,
                width_mm=m.width_mm, outline=[tuple(p) for p in m.outline_mm] if m.outline_mm else None,
                excluded=[[tuple(p) for p in r] for r in m.damaged_mm], origin_in_parent=(0.0, 0.0),
                origin_in_root=(0.0, 0.0), produced_by=None, measurement_source=m.measurement_source,
            ))
    return out


def _snap(g):
    return shapely.set_precision(g, SNAP_MM, mode="valid_output")


def derive_remnants(piece: Piece, solids: Sequence[Polygon], clearance_mm: float, op_id: str):
    """Returns (parts_area, kerf_area, remnants, discarded). Pure geometry on the piece's own frame."""
    usable = piece.usable_polygon()
    parts = unary_union(list(solids)) if solids else Polygon()
    zone = parts.buffer(max(clearance_mm, 0.0), join_style=2, mitre_limit=MITRE_LIMIT) if not parts.is_empty else parts
    remainder = _snap(usable.difference(zone)) if not zone.is_empty else _snap(usable)
    comps = [g for g in getattr(remainder, "geoms", [remainder]) if isinstance(g, Polygon) and not g.is_empty]
    remnants: List[Piece] = []
    discarded: List[dict] = []
    k = 0
    for g in sorted(comps, key=lambda c: (-c.area, c.bounds)):
        k += 1
        rid = f"{piece.root_id}/{op_id}.{k}"
        minx, miny, maxx, maxy = g.bounds
        ring = list(g.exterior.coords)[:-1]
        rect = len(ring) == 4 and abs(g.area - (maxx - minx) * (maxy - miny)) < 1e-6
        shifted = [(round(x - minx, 4), round(y - miny, 4)) for x, y in ring]
        holes = [[(round(x - minx, 4), round(y - miny, 4)) for x, y in list(r.coords)[:-1]] for r in g.interiors]
        reason = None
        if g.area < OFFCUT_MIN_AREA_MM2:
            reason = f"area {g.area:.0f} mm2 is under the {OFFCUT_MIN_AREA_MM2:.0f} mm2 minimum"
        elif min(maxx - minx, maxy - miny) < OFFCUT_MIN_SIDE_MM:
            reason = f"smaller side {min(maxx - minx, maxy - miny):.1f} mm is under the {OFFCUT_MIN_SIDE_MM:.0f} mm minimum"
        elif len(ring) > MAX_OUTLINE_VERTICES:
            reason = f"outline has {len(ring)} vertices, over the {MAX_OUTLINE_VERTICES} the inventory accepts"
        elif len(holes) > MAX_EXCLUDED_REGIONS:
            reason = f"{len(holes)} excluded regions, over the {MAX_EXCLUDED_REGIONS} the inventory accepts"
        if reason is not None and g.area < 1.0:
            discarded.append({"area_mm2": round(g.area, 4), "reason": reason, "bounds_in_piece_mm": [round(v, 3) for v in g.bounds]})
            continue
        rem = Piece(
            id=rid, root_id=piece.root_id, parent_id=piece.id, material_id=piece.material_id, name=f"{piece.name} remnant {op_id}.{k}",
            category=piece.category, thickness_mm=piece.thickness_mm, flute_dir=piece.flute_dir,
            length_mm=round(maxx - minx, 4), width_mm=round(maxy - miny, 4), outline=None if rect else shifted, excluded=holes,
            origin_in_parent=(round(minx, 4), round(miny, 4)),
            origin_in_root=(round(piece.origin_in_root[0] + minx, 4), round(piece.origin_in_root[1] + miny, 4)),
            produced_by=op_id, measurement_source=f"derived from the cut layout of {op_id} (not measured)",
        )
        if reason is None:
            try:
                rem.material()
            except ValidationError as e:
                reason = "rejected by the inventory validator: " + str(e.errors()[0].get("msg", ""))[:120]
        if reason is not None:
            rem.status, rem.ineligible_reason = "ineligible", reason
        remnants.append(rem)
    remnant_area = sum(g.area for g in comps)
    kerf = usable.area - parts.area - remnant_area
    return parts.area, kerf, remnants, discarded


def _try_place(product: Product, pieces: List[Piece], settings: PlanSettings):
    cands = [p for p in pieces if p.status == "available" and p.material_id in product.allowed_material_ids]
    if not cands:
        return None, "no available piece of the design's stock class is left"
    if len(cands) > 50:
        return None, "more than 50 candidate pieces; the placer accepts at most 50"
    compat = check_compatibility(product.template, [p.material() for p in cands], settings, layout_extras=False)
    pl = compat.placement
    if pl is None or not pl.success or compat.verdict not in ELIGIBLE_COMPATIBILITY:
        why = (pl.message if pl is not None else compat.summary) or compat.verdict
        return None, f"does not fit the remaining stock: {why}"
    return (pl, cands), None


@dataclass
class _State:
    pieces: List[Piece]
    ops: List[Operation]
    outcomes: Dict[int, ProductOutcome]
    counter: int


def _step(state: _State, products: Sequence[Product], idx: int, settings: PlanSettings) -> _State:
    """Place product ``idx`` on the stock in ``state``. Returns a NEW state; the argument is never changed, so a state can be
    shared by every order that begins with the same products."""
    pieces = copy.deepcopy(state.pieces)
    ops = list(state.ops)
    outcomes = dict(state.outcomes)
    counter = state.counter
    prod = products[idx]
    found, why = _try_place(prod, pieces, settings)
    if found is None:
        outcomes[idx] = ProductOutcome(idx, prod.label, prod.design_id, False, why)
        return _State(pieces, ops, outcomes, counter)
    pl, cands = found
    by_piece: Dict[str, List] = {}
    for s in pl.sheets:
        if s.parts_placed:
            by_piece[s.material_id] = [p for p in pl.placed if p.sheet_index == s.index]
    used = [p for p in cands if p.id in by_piece]
    new_pieces: List[Piece] = []
    for piece in used:
        counter += 1
        op_id = f"op{counter}"
        placed = by_piece[piece.id]
        solids = [solid_from_placed(p) for p in placed]
        parts_a, kerf_a, rems, disc = derive_remnants(piece, solids, settings.clearance_mm, op_id)
        piece.status, piece.consumed_by = "consumed", op_id
        new_pieces.extend(rems)
        ops.append(Operation(op_id, idx, prod.design_id, piece.id, [p.instance_id for p in placed],
                             [p.model_dump(mode="json") for p in placed], piece.usable_area(), parts_a, kerf_a,
                             [r.id for r in rems], disc))
    pieces.extend(new_pieces)
    outcomes[idx] = ProductOutcome(idx, prod.label, prod.design_id, True, None, [p.id for p in used],
                                   [p.material() for p in used], pl)
    return _State(pieces, ops, outcomes, counter)


def _finish(state: _State, order: Sequence[int], n: int) -> Simulation:
    return Simulation(list(order), state.pieces, state.ops, [state.outcomes[i] for i in range(n)])


def simulate(inventory: Sequence[MaterialIn], products: Sequence[Product], order: Sequence[int], settings: PlanSettings) -> Simulation:
    state = _State(root_pieces(inventory), [], {}, 0)
    for idx in order:
        state = _step(state, products, idx, settings)
    return _finish(state, order, len(products))


DEFAULT_MAX_SECONDS = 30.0


def allocate(inventory: Sequence[MaterialIn], products: Sequence[Product], settings: PlanSettings,
             *, search: str = "all_orders", max_seconds: float = DEFAULT_MAX_SECONDS) -> Tuple[Simulation, List[dict], dict]:
    """Evaluate orders of up to ``MAX_PRODUCTS`` products. Returns (best simulation, per-order report, search info).

    ``search="all_orders"`` evaluates every order, in lexicographic order of the user's product list (the given order first),
    sharing the work of common prefixes. It stops starting new orders once ``max_seconds`` has passed (the given order is always
    evaluated) and says so in the search info. ``search="given_order"`` evaluates only the order the user gave.
    """
    if not 1 <= len(products) <= MAX_PRODUCTS:
        raise ValueError(f"between 1 and {MAX_PRODUCTS} products are supported")
    if search not in ("all_orders", "given_order"):
        raise ValueError("search must be 'all_orders' or 'given_order'")
    n = len(products)
    all_orders = list(itertools.permutations(range(n)))
    orders = all_orders if search == "all_orders" else all_orders[:1]
    start = time.monotonic()
    cache: Dict[Tuple[int, ...], _State] = {(): _State(root_pieces(inventory), [], {}, 0)}
    sims: List[Simulation] = []
    stopped = False
    for o in orders:
        if sims and time.monotonic() - start > max_seconds:
            stopped = True
            break
        k = max(j for j in range(len(o) + 1) if tuple(o[:j]) in cache)
        state = cache[tuple(o[:k])]
        for j in range(k, len(o)):
            state = _step(state, products, o[j], settings)
            cache[tuple(o[:j + 1])] = state
        sims.append(_finish(state, o, n))
    best_i = max(range(len(sims)), key=lambda i: (sims[i].score(), -i))
    report = [{"order": [products[i].label for i in s.order], "products_allocated": s.score()[0],
               "eligible_remnant_area_mm2": s.score()[1], "chosen": i == best_i} for i, s in enumerate(sims)]
    info = {"mode": search, "orders_possible": len(all_orders), "orders_evaluated": len(sims), "stopped_by_time_limit": stopped,
            "max_seconds": max_seconds, "seconds": round(time.monotonic() - start, 2),
            "objective": "most products allocated, then largest total area of eligible remnants; ties keep the earlier order"}
    return sims[best_i], report, info
