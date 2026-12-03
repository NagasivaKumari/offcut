"""
Migration of ``flat-sheet/1`` proposals to ``flat-sheet/2``
==========================================================
A pure, explicit conversion. Every change it makes is listed in the returned record; anything that cannot be
expressed in v2 without changing the cut geometry is refused with a reason, never adjusted.

What is converted, and how
  rectangle width x height          outline (0,0) (w,0) (w,h) (0,h), the same vertex order v1 cuts
  slot edge "top" / "bottom"        "v_max" / "v_min";  x_mm -> at_mm;  depth unchanged
  slot width (a number)             removed: v2 derives it (thickness + total clearance), ONLY if the number equals that
                                    exactly. The derived width is listed in the record (``slot_widths``)
  slot order                        ids s1, s2, ... in v1 order (v1 slots have no ids)
  thickness_mm                      removed from the proposal. Recorded as the thickness of stock group G1, which the
                                    caller must supply when compiling (``record.stock_groups``)
  summary                           purpose
  placements                        assembly (same fields, same meaning)
  name, rationale, part ids, labels, quantities   unchanged

What is refused (the record lists every reason)
  SLOT_WIDTH_NOT_EXACT     v1 accepts a slot within 0.1 mm of thickness + clearance and cuts it at the declared width.
                           v2 always cuts thickness + clearance, so migrating would change the slot. Refused.
  QUANTITY_OVER_V2_LIMIT   v1 allows 40 of one part, v2 allows 20.
  TOO_MANY_SLOTS_FOR_V2    v1 allows 12 slots per part, v2 allows 8.
  THICKNESS_PRECISION      v2 stock classes hold thickness to 0.01 mm. A finer v1 thickness would change. Refused.

The v1 proposal is never modified. Migration does not compile: whether the result is valid v2 is decided by the v2
compiler, which has more checks than v1 (slot mouth on the boundary, minimum feature width). A proposal can therefore
compile under v1 and be rejected under v2 for a reason v1 never checked; the equivalence tests report such cases.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .proposal_schema import Proposal
from .proposal_schema_v2 import MAX_QUANTITY, MAX_SLOTS_PER_PART, SCHEMA_ID_V2, ProposalV2
from .proposals import CLEARANCE_MM, canonical_design_id
from .proposals_v2 import nominal_slot_width

MIGRATION_VERSION = 2                    # 2 (W1d): slot ids, no slot width, derived widths recorded
DEFAULT_GROUP = "G1"
EXACT_TOL_MM = 1e-9
_EDGE = {"top": "v_max", "bottom": "v_min"}


@dataclass(frozen=True)
class MigrationIssue:
    code: str
    path: str
    message: str
    measured: Optional[float] = None
    limit: Optional[float] = None
    unit: Optional[str] = None

    def to_json(self) -> dict:
        return {"code": self.code, "path": self.path, "message": self.message,
                "measured": self.measured, "limit": self.limit, "unit": self.unit}


@dataclass
class MigrationRecord:
    migration_version: int
    from_schema: str
    to_schema: str
    from_design_id: str
    clearance_mm: float
    stock_groups: Dict[str, float]               # group alias -> thickness the v1 proposal declared
    changes: List[str] = field(default_factory=list)
    issues: List[MigrationIssue] = field(default_factory=list)
    slot_widths: List[dict] = field(default_factory=list)     # derived width and its basis, per converted slot

    @property
    def ok(self) -> bool:
        return not self.issues

    def to_json(self) -> dict:
        return {"migration_version": self.migration_version, "from_schema": self.from_schema, "to_schema": self.to_schema,
                "from_design_id": self.from_design_id, "clearance_mm": self.clearance_mm, "stock_groups": dict(self.stock_groups),
                "changes": list(self.changes), "issues": [i.to_json() for i in self.issues],
                "slot_widths": [dict(s) for s in self.slot_widths]}


def migrate_v1_to_v2(v1: Proposal, clearance_mm: float = CLEARANCE_MM,
                     stock_group: str = DEFAULT_GROUP) -> Tuple[Optional[ProposalV2], MigrationRecord]:
    """Convert a parsed v1 proposal. Returns (None, record) when it cannot be converted without changing geometry."""
    t = float(v1.thickness_mm)
    required = nominal_slot_width(t, clearance_mm)
    record = MigrationRecord(MIGRATION_VERSION, "flat-sheet/1", SCHEMA_ID_V2, canonical_design_id(v1, clearance_mm),
                             clearance_mm, {stock_group: t})
    record.changes.append(f"thickness_mm {t:g} moved out of the proposal: it is the thickness of stock group {stock_group}")
    record.changes.append("summary renamed to purpose; placements renamed to assembly")
    if abs(round(t, 2) - t) > EXACT_TOL_MM:
        record.issues.append(MigrationIssue(
            "THICKNESS_PRECISION", "/thickness_mm",
            f"thickness_mm {t:g} has more precision than the 0.01 mm a flat-sheet/2 stock class holds, so converting would "
            "change it. Not converted.", measured=t, limit=round(t, 2), unit="mm"))

    parts = []
    for pi, part in enumerate(v1.parts):
        if part.quantity > MAX_QUANTITY:
            record.issues.append(MigrationIssue(
                "QUANTITY_OVER_V2_LIMIT", f"/parts/{pi}/quantity",
                f"{part.id}: quantity {part.quantity} is above the flat-sheet/2 limit of {MAX_QUANTITY}.",
                measured=part.quantity, limit=MAX_QUANTITY, unit="pieces"))
        if len(part.slots) > MAX_SLOTS_PER_PART:
            record.issues.append(MigrationIssue(
                "TOO_MANY_SLOTS_FOR_V2", f"/parts/{pi}/slots",
                f"{part.id}: {len(part.slots)} slots; flat-sheet/2 allows {MAX_SLOTS_PER_PART} per part.",
                measured=len(part.slots), limit=MAX_SLOTS_PER_PART, unit="slots"))
        w, h = float(part.width_mm), float(part.height_mm)
        slots = []
        for si, s in enumerate(part.slots):
            if abs(s.width_mm - required) > EXACT_TOL_MM:
                record.issues.append(MigrationIssue(
                    "SLOT_WIDTH_NOT_EXACT", f"/parts/{pi}/slots/{si}/width_mm",
                    f"{part.id} slot {si + 1}: v1 cuts it {s.width_mm:g} mm wide. flat-sheet/2 always cuts thickness + clearance = "
                    f"{required:g} mm, so converting would change the slot. Not converted.",
                    measured=s.width_mm, limit=required, unit="mm"))
            slot_id = f"s{si + 1}"
            slots.append({"id": slot_id, "edge": _EDGE[s.edge], "at_mm": s.x_mm, "depth_mm": s.depth_mm})
            record.slot_widths.append({"slot": f"{part.id}/{slot_id}", "from_path": f"/parts/{pi}/slots/{si}",
                                       "nominal_width_mm": required, "mate_thickness_mm": t,
                                       "slot_clearance_total_mm": clearance_mm, "width_basis": "stock_class_thickness"})
        parts.append({"id": part.id, "label": part.label, "quantity": part.quantity,
                      "outline_mm": [[0.0, 0.0], [w, 0.0], [w, h], [0.0, h]], "slots": slots})
    if any(p["slots"] for p in parts):
        record.changes.append(f"slot widths removed: flat-sheet/2 derives {required:g} mm (thickness {t:g} + clearance "
                              f"{clearance_mm:g}); slots get ids s1, s2, ... in v1 order")
    record.changes.append("rectangles written as four-vertex outlines in the order v1 cuts them")
    if record.issues:
        return None, record

    doc = {
        "schema": SCHEMA_ID_V2, "name": v1.name, "purpose": v1.summary, "stock_group": stock_group,
        "parts": parts,
        "assembly": [{"instance": pl.instance, "u_axis": pl.u_axis, "v_axis": pl.v_axis, "n_axis": pl.n_axis,
                      "u_offset_mm": pl.u_offset_mm, "v_offset_mm": pl.v_offset_mm, "n_offset_mm": pl.n_offset_mm}
                     for pl in v1.placements],
    }
    if v1.rationale:
        doc["rationale"] = v1.rationale
    return ProposalV2.model_validate(doc), record
