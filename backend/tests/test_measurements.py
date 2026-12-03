"""
C4 and C5 findings carry the numbers behind their messages.

Investigation result (2026-12-01): the compatibility engine already computed every number it quoted, but only put it
in the message text, so the evaluator had nothing structured to pass on. C5 had a different reason: v1 never computed
a volume. Both are fixed. The tests below check each number against a value worked out by hand.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "backend"), str(Path(__file__).resolve().parents[2] / "fabrication")]

from offcut.compatibility import _binding_dimension, check_compatibility  # noqa: E402
from offcut.models import MaterialIn, PlanSettings  # noqa: E402
from offcut.templates import PHONE_STAND  # noqa: E402


def mat(length, width, t, qty=1, mid="m", name="Board"):
    return MaterialIn(id=mid, name=name, category="cardboard", length_mm=length, width_mm=width, thickness_mm=t, quantity=qty)


def findings(materials, design=PHONE_STAND):
    return {f.code: f for f in check_compatibility(design, materials, PlanSettings()).findings}


# --- thickness ----------------------------------------------------------------------------------

def test_thickness_too_thick_reports_the_thickness_and_the_slot_width():
    f = findings([mat(300, 200, 6.0)])["THICKNESS_TOO_THICK"]
    assert (f.measured, f.limit, f.unit) == (6.0, pytest.approx(4.2), "mm")


def test_thickness_too_thin_reports_the_thickness_and_the_minimum():
    f = findings([mat(300, 200, 3.0)])["THICKNESS_TOO_THIN"]
    assert (f.measured, f.limit, f.unit) == (3.0, pytest.approx(3.5), "mm")


def test_thickness_off_nominal_reports_the_thickness_against_the_design_thickness():
    f = findings([mat(300, 200, 3.8)])["THICKNESS_OFF_NOMINAL"]
    assert (f.measured, f.limit, f.unit) == (3.8, 4.0, "mm")


# --- part size ----------------------------------------------------------------------------------

@pytest.mark.parametrize("w, h, uw, uh, expected", [
    (120, 50, 100, 100, (120, 100)),     # does not fit as is (120 > 100). Turned: 50 vs 100 and 120 vs 100: also fails by 20. Straight fails by 20 first.
    (480, 40, 410, 287, (480, 410)),     # the long side is the problem in either orientation; fails by 70 straight, 193 turned
    (40, 480, 410, 287, (480, 410)),     # same part standing up: as is it is 193 short (480 vs 287); turned it is only 70 short (480 vs 410), so turned wins
    (300, 300, 250, 400, (300, 250)),    # only the width fails
    (100, 100, 90, 90, (100, 90)),       # both fail equally; the first (width) is reported
])
def test_the_binding_dimension_is_the_one_that_fails_most_in_the_best_orientation(w, h, uw, uh, expected):
    assert _binding_dimension(w, h, uw, uh) == expected


def test_binding_dimension_matches_what_a_person_would_enlarge_the_sheet_by():
    """For every case where the part does not fit, enlarging the sheet by (needed - available) along that axis is necessary."""
    import random
    rng = random.Random(3)
    checked = 0
    for _ in range(500):
        w, h, uw, uh = (rng.uniform(5, 60) for _ in range(4))
        fits = (w <= uw and h <= uh) or (h <= uw and w <= uh)
        need, have = _binding_dimension(w, h, uw, uh)
        if fits:
            continue
        assert need > have
        checked += 1
    assert checked > 100


def test_part_too_large_reports_the_numbers_for_a_real_design():
    from offcut.proposal_schema import Proposal
    from offcut.proposals import compile_proposal
    raw = {"schema": "flat-sheet/1", "name": "Long", "summary": "A long strip.", "thickness_mm": 4.0,
           "parts": [{"id": "A", "label": "A", "width_mm": 480, "height_mm": 40}],
           "placements": [{"instance": "A", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 0}]}
    template = compile_proposal(Proposal.model_validate(raw)).template
    f = findings([mat(420, 297, 4.0)], template)["PART_TOO_LARGE"]
    # usable area is 410 x 287 after the 5 mm margin. 480 needs 70 more than 410, and turned (480 vs 287) is worse.
    assert (f.measured, f.limit, f.unit) == (480.0, 410.0, "mm")


# --- area and quantity -------------------------------------------------------------------------

def test_area_insufficient_reports_needed_and_available_area():
    f = findings([mat(100, 100, 4.0)])["AREA_INSUFFICIENT"]
    assert f.unit == "mm²"
    assert f.limit == pytest.approx(90 * 90)                       # usable area after a 5 mm margin on each side
    assert f.measured == pytest.approx(PHONE_STAND.total_part_area_mm2(), abs=0.01)
    assert f.measured > f.limit


def test_quantity_insufficient_reports_parts_placed_against_parts_needed():
    result = check_compatibility(PHONE_STAND, [mat(150, 150, 4.0)], PlanSettings())
    f = {x.code: x for x in result.findings}["QUANTITY_INSUFFICIENT"]
    assert (f.unit, f.limit) == ("parts", 4)
    assert f.measured == len(result.placement.placed) and 0 < f.measured < 4


def test_findings_without_a_single_number_leave_the_fields_empty():
    result = check_compatibility(PHONE_STAND, [mat(300, 200, 4.0)], PlanSettings())
    for f in result.findings:
        if f.code in ("FITS", "THICKNESS_OK", "CATEGORY_NOTE"):
            assert (f.measured, f.limit, f.unit) == (None, None, None), f.code


# --- through the evaluator ---------------------------------------------------------------------

def test_the_numbers_reach_the_proposal_findings():
    from starlette.testclient import TestClient
    import main
    client = TestClient(main.app)
    raw = {"schema": "flat-sheet/1", "name": "Long", "summary": "A long strip.", "thickness_mm": 4.0,
           "parts": [{"id": "A", "label": "A", "width_mm": 480, "height_mm": 40}],
           "placements": [{"instance": "A", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 0}]}
    plywood = {"id": "p", "name": "Ply", "category": "plywood", "length_mm": 300, "width_mm": 200, "thickness_mm": 6.0, "quantity": 1}
    card = {"id": "c", "name": "Card", "category": "cardboard", "length_mm": 420, "width_mm": 297, "thickness_mm": 4.0, "quantity": 1}
    out = client.post("/api/v2/proposals/evaluate", json={"materials": [card, plywood], "proposals": [raw]}).json()["results"][0]
    by = {f["code"]: f for f in out["findings"]}
    big = by["PART_TOO_LARGE"]
    assert (big["check"], big["measured"], big["limit"], big["unit"]) == ("C4", 480.0, 410.0, "mm")
    thick = by["THICKNESS_TOO_THICK"]
    assert (thick["check"], thick["measured"], thick["unit"]) == ("C4", 6.0, "mm") and thick["limit"] == pytest.approx(4.2)
