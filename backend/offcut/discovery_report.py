"""
Discovery inventory report and concept distinctness
===================================================
Pure functions (no network, no files, no clocks) that say what Offcut knows about the pieces a discovery run was asked to
design for, and whether the concepts that came back are different from each other.

``inventory_report`` is computed from the same ``MaterialIn`` records the engine verifies against. It is shown to the user
before anything is sent and is also written into the request, so what the user sees is what the model is told. It reports
facts (usable area from the real outline minus every excluded region, never the bounding box) and unknowns. An unknown
either blocks a piece (no thickness: it belongs to no stock class and is never placed) or limits what can be claimed (no
recorded corrugation direction: a design that depends on grain cannot be checked on that piece).

``find_duplicates`` flags a concept whose part set or title repeats an earlier one. It never removes a concept: it reports
that the concept is not a different design, and the user decides.

Limitations (stated explicitly):
  - The unknowns listed are the ones the inventory model can represent. It has no condition, grain for wood products, or
    measurement-confidence field, so "typed by the user, not independently measured" is a standing statement, not a check.
  - Distinctness compares part sizes, counts and slots. Two different products made of identical parts are reported as the
    same. A real difference in function between identical-looking part sets is not detected.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from .models import MaterialIn
from .sheet_geometry import usable_region
from .stock_groups import SLOT_CLEARANCE_TOTAL_MM, stock_groups

CARDBOARD = ("cardboard", "corrugated_cardboard")
MIN_REGION_AREA_MM2 = 1.0          # the engine's own smallest region (models.py: a ring under 1 mm2 has no area)
STANDING_NOTE = ("Dimensions, outline and thickness are typed by the user. Offcut has not measured them and does not know how "
                 "accurate they are.")
STANDING_NOTE_MIXED = ("Pieces you entered were typed by you; Offcut has not measured them and does not know how accurate they are. "
                       "Saved remnants have a size, outline and excluded regions derived from a cut layout; they have not been measured. "
                       "Thickness and material of a remnant are those of the piece it was cut from.")


def standing_note(materials: Sequence[Any]) -> str:
    return STANDING_NOTE_MIXED if any(getattr(m, "measurement_source", "user_entered") == "derived_from_cut_layout" for m in materials) else STANDING_NOTE


def _unknown(code: str, message: str, blocks: bool) -> Dict[str, Any]:
    return {"code": code, "message": message, "blocks": blocks}


DERIVED = "derived_from_cut_layout"


def _source(m: Any) -> str:
    return getattr(m, "measurement_source", "user_entered")
USER_NOTE = "typed by the user; Offcut has not checked it and whether it was physically measured is not recorded"
DERIVED_NOTE = "derived from a saved cut layout, not physically measured"


def measurement(m: MaterialIn) -> Dict[str, Any]:
    """Where a piece's size, outline and excluded regions come from. ``measured`` is False for a derived remnant and None (not
    recorded) for a user-entered piece: Offcut never claims a measurement it did not see."""
    if _source(m) == DERIVED:
        return {"source": DERIVED, "measured": False, "note": DERIVED_NOTE}
    return {"source": "user_entered", "measured": None, "note": USER_NOTE}


def measurement_phrase(m: MaterialIn) -> str:
    """The words the prompt uses for one piece."""
    return f"measurement: {DERIVED_NOTE} (measured: false)" if _source(m) == DERIVED else f"measurement: {USER_NOTE}"


def any_derived(materials: Sequence[MaterialIn]) -> bool:
    return any(_source(m) == DERIVED for m in materials)


def process_report(edge_margin_mm: float) -> Dict[str, Any]:
    """What the checker can and cannot judge, stated once for every selected piece. Nothing here is a measurement."""
    return {
        "kind": "flat parts cut from one sheet, modelled as a 2D knife cut",
        "assumed": [
            f"slot width = thickness + {SLOT_CLEARANCE_TOTAL_MM:g} mm total clearance (a provisional value that has not been measured for any material)",
            "minimum feature width = the sheet thickness (an untested rule of thumb)",
            f"every part keeps {edge_margin_mm:g} mm from the piece edge and from every excluded region, and 3 mm from other parts",
        ],
        "not_modelled": [
            "bending, folding or curved forms", "glue, screws, stitching or any other fastener",
            "strength, stiffness, load or stability", "the order of assembly",
        ],
    }


def piece_report(m: MaterialIn, class_id: Optional[str], edge_margin_mm: float) -> Dict[str, Any]:
    usable = usable_region(m.length_mm, m.width_mm, m.outline_mm, m.damaged_mm, 0.0)
    placeable = usable_region(m.length_mm, m.width_mm, m.outline_mm, m.damaged_mm, edge_margin_mm)
    cat = m.category.value
    unknowns: List[Dict[str, Any]] = []
    if m.thickness_mm is None:
        unknowns.append(_unknown("THICKNESS_UNKNOWN", "thickness is not recorded, so no design can be made from this piece until it is measured",
                                 True))
    if cat in CARDBOARD and m.flute_dir is None:
        unknowns.append(_unknown("FLUTE_UNKNOWN", "corrugation direction is not recorded, so a design that depends on it cannot be "
                                 "checked on this piece", False))
    if cat == "other":
        unknowns.append(_unknown("MATERIAL_UNKNOWN", "the material is recorded only as 'other', so cutting method and slot fit are not "
                                 "modelled for it; geometry is still checked", False))
    elif cat in CARDBOARD:
        unknowns.append(_unknown("PROCESS_UNTESTED", "slot fit in cardboard is assumed: cardboard compresses and its thickness varies, "
                                 "and nothing has been test-fitted", False))
    else:
        unknowns.append(_unknown("PROCESS_UNTESTED", f"the cutting method and slot fit for {cat.replace('_', ' ')} are assumed, not tested; "
                                 "geometry is still checked", False))
    if _source(m) == DERIVED:
        unknowns.append(_unknown("DIMENSIONS_DERIVED", "its size, outline and excluded regions were derived from a saved cut layout and have "
                                 "not been physically measured; the real remnant may differ", False))
    if placeable.is_empty or placeable.area < MIN_REGION_AREA_MM2:
        unknowns.append(_unknown("NO_PLACEABLE_AREA", f"after the {edge_margin_mm:g} mm edge margin and the excluded regions no material is "
                                 "left to place a part on", True))
    return {
        "id": m.id, "category": cat, "thickness_mm": m.thickness_mm, "quantity": m.quantity,
        "shape": "rectangle" if m.outline_mm is None else "outline",
        "bbox_mm": [m.length_mm, m.width_mm], "outline_vertices": len(m.outline_mm) if m.outline_mm else 4,
        "excluded_regions": len(m.damaged_mm), "flute_dir": m.flute_dir, "stock_class_id": class_id,
        "usable": class_id is not None and not any(u["blocks"] for u in unknowns),
        "usable_area_mm2": round(usable.area, 2), "placeable_area_mm2": round(placeable.area, 2),
        "measurement": measurement(m), "unknowns": unknowns,
    }


def inventory_report(materials: Sequence[MaterialIn], edge_margin_mm: float = 5.0) -> Dict[str, Any]:
    groups = stock_groups(list(materials))
    class_of = {mid: c.stock_class_id for c in groups.classes for mid in c.material_ids}
    pieces = [piece_report(m, class_of.get(m.id), edge_margin_mm) for m in materials]
    usable = [p for p in pieces if p["usable"]]
    return {
        "edge_margin_mm": edge_margin_mm, "pieces": pieces, "usable_pieces": len(usable), "standing_note": standing_note(materials),
        "can_discover": bool(usable), "process": process_report(edge_margin_mm),
        "blocked_reason": None if usable else "No selected piece can be designed for. " + " ".join(
            f"{p['id']}: {u['message']}." for p in pieces for u in p["unknowns"] if u["blocks"]),
        "stock_class_ids": [c.stock_class_id for c in groups.classes],
    }


def proposal_signature(proposal: Any) -> Optional[tuple]:
    """What a proposal's parts are, ignoring ids, labels and names: sorted (sorted bounding-box sides, quantity, slots)."""
    if not isinstance(proposal, dict) or not isinstance(proposal.get("parts"), list):
        return None
    sig = []
    for part in proposal["parts"]:
        try:
            xs = [float(p[0]) for p in part["outline_mm"]]
            ys = [float(p[1]) for p in part["outline_mm"]]
            sides = tuple(sorted((round(max(xs) - min(xs), 1), round(max(ys) - min(ys), 1))))
            sig.append((sides, int(part.get("quantity", 1)), len(part.get("slots") or [])))
        except (KeyError, TypeError, ValueError, IndexError):
            return None
    return tuple(sorted(sig))


def find_duplicates(concepts: Sequence[Dict[str, Any]]) -> List[Optional[Dict[str, Any]]]:
    """For each concept, None if it is new, or ``{"of": index, "reason": ...}`` if it repeats an earlier concept."""
    out: List[Optional[Dict[str, Any]]] = []
    seen: List[tuple] = []
    for i, c in enumerate(concepts):
        sig = proposal_signature(c.get("proposal"))
        title = " ".join(str(c.get("title", "")).lower().split())
        hit: Optional[Dict[str, Any]] = None
        for j, (sj, tj) in enumerate(seen):
            if sig is not None and sig == sj:
                hit = {"of": j, "reason": "its parts have the same sizes, counts and slots as an earlier concept"}
                break
            if title and title == tj:
                hit = {"of": j, "reason": "it has the same title as an earlier concept"}
                break
        out.append(hit)
        seen.append((sig, title))
    return out
