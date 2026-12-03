"""
Stock classes and inventory revisions
=====================================
A ``flat-sheet/2`` proposal does not state a thickness. It names a stock class, and the thickness, category and cutting
process come from the user's measured stock. This module derives the classes from a list of materials, on the server,
so a client cannot invent a class or its thickness. (W1d design, section 3.)

Identity (never a display label):
  stock_class_id     = "sc-" + first 12 hex of SHA-256 over canonical JSON
                       {"category", "thickness_mm" (0.01 mm), "process": {"kind": "knife",
                        "slot_clearance_total_mm": 0.2, "slot_clearance_basis": "process_default"}}
  inventory_revision = "inv-" + first 12 hex of SHA-256 over canonical JSON of every classed scrap:
                       id, stock_class_id, length, width, outline, damaged regions, flute direction, quantity; by id.

Display labels G1, G2, ... are assigned per inventory revision, by increasing thickness and then category. They are
never identity: a label is resolved to a ``stock_class_id`` only together with the revision it was read from.

Limitations (stated explicitly):
  - One process exists: ``knife``, with the provisional 0.2 mm total slot clearance. It is an assumption shared with the
    generators, not a measurement. ``MaterialIn.fit_clearance_mm`` is NOT used: nothing records which process, mate
    thickness or date it came from, so it cannot stand in for a slot clearance (it is reported as ignored).
  - Two categories with the same thickness are two classes: a design bound to 4 mm cardboard is never placed on
    4 mm plywood. There is no substitution between classes.
  - The revision includes the flute direction as well as the listed geometry, because placement depends on it.
  - Materials without a measured thickness belong to no class and do not affect the revision.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from .models import MaterialIn

ROUND_MM = 2
PROCESS_KIND = "knife"
SLOT_CLEARANCE_TOTAL_MM = 0.2            # total (both sides together), the process default
SLOT_CLEARANCE_BASIS = "process_default"


def _hash12(obj: object) -> str:
    canon = json.dumps(obj, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:12]


def process_record() -> Dict[str, object]:
    return {"kind": PROCESS_KIND, "slot_clearance_total_mm": SLOT_CLEARANCE_TOTAL_MM,
            "slot_clearance_basis": SLOT_CLEARANCE_BASIS}


def stock_class_id(category: str, thickness_mm: float) -> str:
    return "sc-" + _hash12({"category": category, "thickness_mm": round(float(thickness_mm), ROUND_MM),
                            "process": process_record()})


@dataclass(frozen=True)
class StockClass:
    stock_class_id: str
    label: str
    category: str
    thickness_mm: float
    material_ids: List[str] = field(default_factory=list)
    pieces: int = 0
    fit_clearance_ignored: List[str] = field(default_factory=list)    # materials whose fit_clearance_mm is ignored

    @property
    def process(self) -> Dict[str, object]:
        return process_record()

    def to_json(self) -> dict:
        return {"stock_class_id": self.stock_class_id, "label": self.label, "group": self.label,
                "category": self.category, "thickness_mm": self.thickness_mm, "process": self.process,
                "material_ids": list(self.material_ids), "pieces": self.pieces, "thickness_provenance": "measured",
                "fit_clearance_ignored": list(self.fit_clearance_ignored)}


@dataclass(frozen=True)
class StockGroups:
    classes: List[StockClass]
    unmeasured_material_ids: List[str]
    inventory_revision: str

    @property
    def groups(self) -> List[StockClass]:          # the display name used by the API since W1c
        return self.classes

    def by_label(self, label: str) -> Optional[StockClass]:
        return next((c for c in self.classes if c.label == label), None)

    def by_id(self, class_id: str) -> Optional[StockClass]:
        return next((c for c in self.classes if c.stock_class_id == class_id), None)

    def class_of(self, m: MaterialIn) -> Optional[StockClass]:
        return next((c for c in self.classes if m.id in c.material_ids), None)

    def to_json(self) -> dict:
        return {"groups": [c.to_json() for c in self.classes], "unmeasured_material_ids": list(self.unmeasured_material_ids),
                "inventory_revision": self.inventory_revision,
                "rule": ("One stock class per category, measured thickness (0.01 mm) and cutting process. Labels G1, G2, ... "
                         "are numbered by increasing thickness, then category, and are valid only for this inventory_revision.")}


def stock_groups(materials: Sequence[MaterialIn]) -> StockGroups:
    by_key: Dict[tuple, List[MaterialIn]] = {}
    unmeasured: List[str] = []
    for m in materials:
        if m.thickness_mm is None:
            unmeasured.append(m.id)
            continue
        by_key.setdefault((round(float(m.thickness_mm), ROUND_MM), m.category.value), []).append(m)
    classes = []
    for i, ((t, cat), ms) in enumerate(sorted(by_key.items()), start=1):
        classes.append(StockClass(stock_class_id(cat, t), f"G{i}", cat, t, [m.id for m in ms], sum(m.quantity for m in ms),
                                  [m.id for m in ms if m.fit_clearance_mm is not None]))
    class_of = {mid: c.stock_class_id for c in classes for mid in c.material_ids}
    scraps = sorted(
        ({"id": m.id, "stock_class_id": class_of[m.id], "length_mm": m.length_mm, "width_mm": m.width_mm,
          "outline_mm": [list(p) for p in m.outline_mm] if m.outline_mm is not None else None,
          "damaged_mm": [[list(p) for p in ring] for ring in m.damaged_mm], "flute_dir": m.flute_dir,
          "quantity": m.quantity}
         for m in materials if m.id in class_of), key=lambda s: s["id"])
    return StockGroups(classes, unmeasured, "inv-" + _hash12(scraps))
