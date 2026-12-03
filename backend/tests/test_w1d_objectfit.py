"""W1d milestone 3: object fit (C8).

Test-plan IDs F1 ... F12 are from .kiro/specs/proposal-pipeline/w1d-design.md section 8. Fixtures are built here from
rectangles and polygons, independently of the compiler; every expected number is worked out in the comment next to it.

Common fixture (world frame, mm):
  BASE  flat, x, y in [0, 100], z in [0, 4]                       top face at z = 4
  W1    standing, x in [25.8, 29.8], y in [10, 90], z in [4, 64]    inside face x = 29.8
  W2    standing, x in [70.2, 74.2], y in [10, 90], z in [4, 64]    inside face x = 70.2   (40.4 mm between the walls)
  box   40 x 40 x 50 at (30, 30, 4), up = +z, support below, clearance 0.2
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError
from shapely.geometry import Polygon, box
from starlette.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "backend"))
sys.path.insert(0, str(_ROOT / "fabrication"))

import main                                                       # noqa: E402
import offcut.objectfit as F                                      # noqa: E402
import offcut.proposal_schema_v2 as S                             # noqa: E402
import offcut.proposals as P                                      # noqa: E402
from offcut.assembly import COLLISION_VOLUME_MM3, Prism           # noqa: E402
from offcut.proposal_schema_v2 import ObjectFitV2, ProposalV2     # noqa: E402
from offcut.proposals_v2 import compile_v2, instance_solids      # noqa: E402
from offcut.stock_groups import stock_class_id                    # noqa: E402

client = TestClient(main.app)
SC = stock_class_id("corrugated_cardboard", 4.0)


def flat(iid, x0, y0, x1, y1, z0, t=4.0, solid=None):
    return Prism(iid, solid if solid is not None else box(x0, y0, x1, y1), "x", "y", "z", 0, 0, z0, t)


def wall(iid, x0, y=(10, 90), z=(4, 64)):
    """Standing in the y-z plane: u = y, v = z, n = x, thickness 4 from x0."""
    return Prism(iid, box(0, 0, y[1] - y[0], z[1] - z[0]), "y", "z", "x", y[0], z[0], x0, 4.0)


BASE = flat("BASE", 0, 0, 100, 100, 0)


def walls(gap=40.4, centre=50.0):
    return [wall("W1", centre - gap / 2 - 4), wall("W2", centre + gap / 2)]


def check(**kw):
    d = {"id": "f1", "kind": "object_fits", "object": "pen pot", "box_mm": [40, 40, 50], "at_mm": [30, 30, 4],
         "up_axis": "+z", "support": "below", "clearance_mm": 0.2}
    d.update(kw)
    return ObjectFitV2.model_validate(d)


def run(c, pieces):
    return F.check_object(0, c, pieces)


def codes(r):
    return [f["code"] for f in r["findings"]]


def finding(r, code):
    return [f for f in r["findings"] if f["code"] == code]


# --- F1 to F8: support and free space ---------------------------------------------------------------

def test_f1_the_box_rests_on_the_base_between_the_walls():
    r = run(check(), [BASE, *walls()])
    assert r["passed"] and codes(r) == [] and r["summary"] == "free space and support verified"
    sup = r["support_result"]
    assert sup["g_min_mm"] == 0.0 and sup["support_area_mm2"] == pytest.approx(40 * 40, abs=1e-9)
    assert [f["owner"] for f in sup["contact_faces"]] == ["BASE"]       # the walls' tops at z = 64 are not under it
    assert r["bottom"] == {"axis": "z", "coordinate_mm": 4.0, "outward_normal": "-z"}
    # envelope: grown 0.2 on x and y both sides and on top, not at the bottom
    assert r["envelope"] == {"min_mm": [29.8, 29.8, 4.0], "max_mm": [pytest.approx(70.2), pytest.approx(70.2), pytest.approx(54.2)]}
    assert all(p["box_mm3"] == 0 and p["envelope_mm3"] == 0 for p in r["free_space"]["pieces"])


@pytest.mark.parametrize("raise_mm, ok", [(0.5, True), (0.5001, False)])
def test_f2_gap_boundary(raise_mm, ok):
    r = run(check(at_mm=[30, 30, 4 + raise_mm]), [BASE, *walls()])
    assert r["support_result"]["g_min_mm"] == pytest.approx(raise_mm, abs=1e-12)
    assert r["passed"] is ok
    if not ok:
        (f,) = finding(r, "OBJECT_UNSUPPORTED")
        assert (f["measured"], f["limit"], f["data"]["seat_code"]) == (pytest.approx(0.5001, abs=1e-12), 0.5, "SEAT_GAP")


def test_f3_penetration_collides():
    """Lowered 0.01: 40 x 40 x 0.01 = 16 mm³ inside the base."""
    r = run(check(at_mm=[30, 30, 3.99]), [BASE, *walls()])
    (f,) = finding(r, "OBJECT_COLLIDES")
    assert f["measured"] == pytest.approx(16.0, abs=1e-9) and f["data"]["instance"] == "BASE"


def test_f3_spec_case_lowered_1e_7_collides_under_the_approved_rule():
    """Decided in the milestone 3 review: the box must fail. The F1 rule compares the shared VOLUME with EPS_VOL = 1e-6 mm³:
    40 x 40 x 1e-7 = 1.6e-4 mm³, which is above it, so F1 reports OBJECT_COLLIDES. The seat gap (a length, compared with
    EPS_LEN = 1e-6 mm) is within tolerance, which is why the earlier test-plan text expected a pass; that expectation was
    wrong and has been corrected in the design (section 8, F3). The threshold is unchanged."""
    r = run(check(at_mm=[30, 30, 4 - 1e-7]), [BASE, *walls()])
    (f,) = finding(r, "OBJECT_COLLIDES")
    assert f["measured"] == pytest.approx(1600 * 1e-7, rel=1e-6)
    assert r["support_result"]["status"] == "verified" and r["support_result"]["g_min_mm"] == pytest.approx(-1e-7, abs=1e-12)


def test_f3b_an_overlap_below_c5s_1_mm3_still_collides_in_c8():
    """Lowered 0.0005: 1600 x 0.0005 = 0.8 mm³, below C5's 1 mm³ but above C8's EPS_VOL."""
    r = run(check(at_mm=[30, 30, 4 - 0.0005]), [BASE])
    (f,) = finding(r, "OBJECT_COLLIDES")
    assert f["measured"] == pytest.approx(0.8, abs=1e-9) and f["measured"] < COLLISION_VOLUME_MM3


def test_f4_half_footprint_and_edge_touch():
    half = run(check(at_mm=[80, 30, 4]), [BASE])                          # x in [80, 120]: 20 x 40 over the base
    assert half["passed"] and half["support_result"]["support_area_mm2"] == pytest.approx(800.0, abs=1e-9)
    edge = run(check(at_mm=[100, 30, 4]), [BASE])                         # x in [100, 140]: a line along x = 100
    (f,) = finding(edge, "OBJECT_UNSUPPORTED")
    assert (f["measured"], f["data"]["seat_code"]) == (0.0, "SEAT_NO_BEARING_FACE")


def test_f5_overlapping_supports_are_counted_once():
    """Two plates with tops at z = 4: x in [0, 60] and x in [40, 100] (they overlap each other, which is C5's business, not
    C8's; the fixture only exercises the union). Under the footprint x in [30, 70]: 30 x 40 = 1200 on each, sum 2400,
    union 40 x 40 = 1600."""
    r = run(check(), [flat("P1", 0, 0, 60, 100, 0), flat("P2", 40, 0, 100, 100, 0)])
    sup = r["support_result"]
    assert sup["support_area_mm2"] == pytest.approx(1600.0, abs=1e-9) and len(sup["contact_faces"]) == 2


def test_f6_a_slot_void_is_not_support():
    """The base has a slot x in [47.9, 52.1], y in [80, 100]. Footprint x in [30, 70], y in [60, 100]:
    1600 - 4.2 x 20 = 1516 mm²."""
    slotted = flat("BASE", 0, 0, 100, 100, 0, solid=box(0, 0, 100, 100).difference(box(47.9, 80, 52.1, 100)))
    r = run(check(at_mm=[30, 60, 4]), [slotted])
    assert r["passed"] and r["support_result"]["support_area_mm2"] == pytest.approx(1600 - 4.2 * 20, abs=1e-9)


def test_f7_a_slanted_face_is_not_support():
    """A plate in the x-z plane (y in [48, 52]) whose top edge slopes from z = 40 at x = 0 to z = 50 at x = 100. A box
    above it (bottom z = 50; the slope is at most 47 under x in [30, 70]) has no flat face below."""
    s = Prism("SLOPE", Polygon([(0, 0), (100, 0), (100, 50), (0, 40)]), "x", "z", "y", 0, 0, 48, 4.0)
    r = run(check(box_mm=[40, 20, 20], at_mm=[30, 40, 50]), [s])
    assert codes(r) == ["OBJECT_UNSUPPORTED"] and r["findings"][0]["data"]["seat_code"] == "SEAT_NO_BEARING_FACE"
    assert r["free_space"]["status"] == "verified"


def test_f8_the_clearance_envelope():
    # 40.4 mm: the 40 mm box plus 0.2 a side exactly reaches both walls: touching, 0 mm³
    assert run(check(), [BASE, *walls(40.4)])["passed"]
    # 40.3 mm: the box is clear (0.15 a side) but the envelope reaches 0.05 mm into each wall, over the envelope's depth
    # (40 + 2 x 0.2 = 40.4) and height (50 + 0.2 = 50.2; the bottom is not grown): 0.05 x 40.4 x 50.2 = 101.404 per wall
    short = run(check(), [BASE, *walls(40.3)])
    f = finding(short, "OBJECT_CLEARANCE_SHORT")
    assert [x["data"]["instance"] for x in f] == ["W1", "W2"]
    assert [x["measured"] for x in f] == [pytest.approx(101.404, abs=1e-6)] * 2
    assert sum(x["measured"] for x in f) == pytest.approx(202.808, abs=1e-6) and all(x["limit"] == 0.2 for x in f)
    assert all(p["box_mm3"] == 0 for p in short["free_space"]["pieces"])
    # 39.9 mm: the box itself is 0.05 mm into each wall over 40 x 50: 100 mm³ per wall
    tight = run(check(), [BASE, *walls(39.9)])
    assert [x["measured"] for x in finding(tight, "OBJECT_COLLIDES")] == [pytest.approx(100.0, abs=1e-6)] * 2


def test_f8d_a_declared_clearance_is_used_not_the_slot_clearance():
    """Walls at 40.3 with clearance 0.1: the envelope is 40.2 wide, inside 40.3: passes. The slot clearance (0.2) would
    fail it."""
    r = run(check(clearance_mm=0.1), [BASE, *walls(40.3)])
    assert r["passed"] and r["clearance_mm"] == 0.1 and r["clearance_basis"] == "declared"
    default = run(check(clearance_mm=None), [BASE, *walls(40.4)])
    assert default["clearance_mm"] == 0.2 and default["clearance_basis"] == "provisional default"


# --- F9: the input range, checked against transformed geometry ------------------------------------

def test_f9_world_range_is_derived_from_the_schema_limits(monkeypatch):
    assert F.world_range() == (-2000.0, 4000.0)
    monkeypatch.setattr(S, "COORD_MAX_MM", 1000.0)
    assert F.world_range() == (-1000.0, 2000.0)
    monkeypatch.setattr(P, "MAX_THICKNESS_MM", 1500.0)                   # if thickness could exceed the outline limit
    assert F.world_range() == (-1000.0, 2500.0)


def _vertex_world_bounds(p: Prism):
    pts = [{p.u_axis: u + p.u_offset, p.v_axis: v + p.v_offset, p.n_axis: n}
           for u, v in p.solid.exterior.coords for n in (p.n_offset, p.n_offset + p.thickness)]
    return {a: (min(q[a] for q in pts), max(q[a] for q in pts)) for a in "xyz"}


def test_f9_every_piece_the_schema_accepts_lies_inside_the_range_and_the_range_is_reached():
    """Acceptance condition: the bound is checked against transformed geometry, not taken from the design text.
    Every axis assignment (6), every extreme offset (-2000 or 2000 on u, v and n), the largest outline (0 to 2000 on both
    axes) and the thinnest and thickest board (0.5, 12 mm): 6 x 8 x 2 = 96 pieces. Every transformed vertex lies inside
    [-2000, 4000], and both ends are reached, so the range is the tightest one."""
    from itertools import permutations, product
    lo, hi = F.world_range()
    seen_lo, seen_hi, n = float("inf"), float("-inf"), 0
    for axes in permutations("xyz"):
        for (ou, ov, on), t in product(product((-2000.0, 2000.0), repeat=3), (P.MIN_THICKNESS_MM, P.MAX_THICKNESS_MM)):
            p = Prism("P", box(0, 0, S.COORD_MAX_MM, S.COORD_MAX_MM), *axes, ou, ov, on, t)
            wb = _vertex_world_bounds(p)
            for a in "xyz":
                assert lo <= wb[a][0] and wb[a][1] <= hi, (axes, ou, ov, on, t, a, wb[a])
                seen_lo, seen_hi = min(seen_lo, wb[a][0]), max(seen_hi, wb[a][1])
            n += 1
    assert n == 96 and (seen_lo, seen_hi) == (lo, hi)


def test_f9_the_schema_refuses_just_beyond_its_limits_and_a_compiled_extreme_piece_reaches_4000():
    def part_and_place(coord=2000.0, offset=2000.0):
        return {"schema": "flat-sheet/2", "name": "Big", "purpose": "Extreme.", "stock_group": SC,
                "parts": [{"id": "BIG", "label": "Big", "outline_mm": [[0, 0], [coord, 0], [coord, coord], [0, coord]]}],
                "assembly": [{"instance": "BIG", "u_axis": "x", "v_axis": "y", "n_axis": "z",
                              "u_offset_mm": offset, "v_offset_mm": offset, "n_offset_mm": offset}]}
    with pytest.raises(ValidationError):
        ProposalV2.model_validate(part_and_place(coord=2000.01))
    with pytest.raises(ValidationError):
        ProposalV2.model_validate(part_and_place(offset=2000.01))
    p = ProposalV2.model_validate(part_and_place())
    out = compile_v2(p, 4.0, stock_class_id=SC)
    assert out.ok
    (solid,) = instance_solids(p, {b.part_id: b for b in out.template.build_parts()}, 4.0)
    assert _vertex_world_bounds(solid) == {"x": (2000.0, 4000.0), "y": (2000.0, 4000.0), "z": (2000.0, 2004.0)}
    assert solid.aabb() == _vertex_world_bounds(solid)


@pytest.mark.parametrize("at, ok, measured, limit", [
    ([0, 0, 3949.8], True, None, None),           # top 3999.8, envelope top 4000.0: the boundary
    ([0, 0, 3949.9], False, 4000.1, 4000.0),      # envelope top 4000.1
    ([0, 0, -2000.0], True, None, None),          # the bottom is not grown: exactly -2000
    ([0, 0, -2000.01], False, -2000.01, -2000.0),
])
def test_f9_the_range_boundary(at, ok, measured, limit):
    found = F.range_findings(0, check(at_mm=at))
    assert (not found) is ok
    if not ok:
        (f,) = found
        assert (f.code, f.check, f.measured, f.limit, f.unit) == ("OBJECT_OUT_OF_RANGE", "C1", measured, limit, "mm")
        assert "infeasible" not in f.message.lower() and "not a result about whether the object fits" in f.message


def test_f9_out_of_range_is_refused_at_c1_through_the_api_and_never_called_infeasible():
    raw = _design(functional_checks=[{**_check_raw(), "at_mm": [30, 30, 3949.9]}])
    r = client.post("/api/v2/proposals/compile", json={"proposal": raw, "materials": MATS}).json()
    assert r["status"] == "rejected" and r["failed_at"] == "compile"
    assert [(f["code"], f["check"], f["measured"]) for f in r["findings"] if f["severity"] == "error"] == [
        ("OBJECT_OUT_OF_RANGE", "C1", 4000.1)]
    assert "infeasible" not in json.dumps(r).lower() and "object_fit" not in r


def test_f9_a_far_box_inside_the_range_is_judged_by_geometry_not_position():
    r = run(check(at_mm=[3000, 3000, 3000]), [BASE, *walls()])
    assert F.range_findings(0, check(at_mm=[3000, 3000, 3000])) == []
    assert r["free_space"]["status"] == "verified"
    (f,) = finding(r, "OBJECT_UNSUPPORTED")
    assert f["data"]["seat_code"] == "SEAT_NO_BEARING_FACE"


# --- F10: value limits (schema) ------------------------------------------------------------------------

@pytest.mark.parametrize("change, code", [
    ({"box_mm": [1, 1, 1]}, None),
    ({"box_mm": [0.99, 10, 10]}, "object_box_invalid"),
    ({"box_mm": [10, 10, 2000.01]}, "object_box_invalid"),
    ({"clearance_mm": 5}, None),
    ({"clearance_mm": 5.01}, "object_box_invalid"),
    ({"clearance_mm": -0.01}, "object_box_invalid"),
    ({"kind": "shelf_load"}, "object_check_unsupported"),
    ({"id": "F1"}, "check_id_invalid"),
    ({"up_axis": "z"}, "literal_error"),
    ({"support": "maybe"}, "literal_error"),
])
def test_f10_value_limits(change, code):
    raw = {**_check_raw(), **change}
    if code is None:
        ObjectFitV2.model_validate(raw)
        return
    with pytest.raises(ValidationError) as e:
        ObjectFitV2.model_validate(raw)
    assert code in [x["type"] for x in e.value.errors()]


@pytest.mark.parametrize("missing", ["up_axis", "support", "box_mm", "at_mm"])
def test_f10_required_fields(missing):
    raw = _check_raw()
    del raw[missing]
    with pytest.raises(ValidationError) as e:
        ObjectFitV2.model_validate(raw)
    assert [(x["type"], x["loc"]) for x in e.value.errors()] == [("missing", (missing,))]


def test_f10_codes_reach_the_api():
    raw = _design(functional_checks=[{**_check_raw(), "box_mm": [0.5, 10, 10]}, {**_check_raw(), "id": "f2", "kind": "x"}])
    r = client.post("/api/v2/proposals/compile", json={"proposal": raw, "materials": MATS}).json()
    got = {f["code"] for f in r["findings"]}
    assert {"OBJECT_BOX_INVALID", "OBJECT_CHECK_UNSUPPORTED"} <= got and r["failed_at"] == "schema"
    dup = client.post("/api/v2/proposals/compile",
                      json={"proposal": _design(functional_checks=[_check_raw(), _check_raw()]), "materials": MATS}).json()
    assert "CHECK_ID_DUPLICATE" in {f["code"] for f in dup["findings"]}


# --- F11, F12 ----------------------------------------------------------------------------------------

# The spec's words (design 5.3: "supported, resting or held") plus "rests". "holds" is left out: the only occurrence is
# the milestone 2 disclaimer "whether a joint holds are not assessed", which claims nothing about the object.
_WORDS = re.compile(r"\b(supported|resting|rests|held)\b", re.IGNORECASE)


def test_f11_support_none_checks_free_space_only_and_never_claims_support():
    floating = check(at_mm=[30, 30, 20], support="none")                    # 16 mm above the base, touching nothing
    r = run(floating, [BASE, *walls()])
    assert r["passed"] and r["support_result"] == {"support": "not_checked", "reason": "declared support: none"}
    assert r["summary"] == "free space verified; support not checked"
    assert not _WORDS.search(json.dumps(r))
    # the same box with support "below" fails: nothing is under it within 0.5 mm
    assert codes(run(check(at_mm=[30, 30, 20]), [BASE, *walls()])) == ["OBJECT_UNSUPPORTED"]


def test_f11_the_whole_api_response_never_claims_support_for_support_none():
    raw = _design(functional_checks=[{**_check_raw(), "at_mm": [30, 30, 20], "support": "none"}])
    r = client.post("/api/v2/proposals/verify", json={"proposal": raw, "materials": MATS})
    assert r.status_code == 200
    body = r.json()
    assert body["object_fit"]["status"] == "verified"
    assert body["object_fit"]["checks"][0]["summary"] == "free space verified; support not checked"
    assert not _WORDS.search(r.text), _WORDS.search(r.text)


def test_f11_the_scan_sees_proposer_text_so_it_is_not_vacuous():
    """The proposer's own words are echoed back (purpose, name). The scan above passes because Offcut adds none of the
    words; a proposer who writes them is quoted, which this test shows the scan would notice."""
    raw = _design(purpose="Held in place by the walls.", functional_checks=[{**_check_raw(), "at_mm": [30, 30, 20], "support": "none"}])
    r = client.post("/api/v2/proposals/verify", json={"proposal": raw, "materials": MATS})
    assert _WORDS.search(r.text).group(0) == "Held"
    assert not _WORDS.search(json.dumps(r.json()["object_fit"]))


def test_f12_up_minus_z_the_bottom_face_is_at_the_top_of_the_box():
    """A ceiling plate at z in [100, 104]. The box z in [50, 100] with up = -z: its bottom face (outward normal +z) is at
    at[z] + box[z] = 100 and bears against the plate's low face: g = 0, area 1600. The envelope grows downward
    (z from 49.8), not at z = 100."""
    ceiling = flat("CEIL", 0, 0, 100, 100, 100)
    r = run(check(at_mm=[30, 30, 50], up_axis="-z"), [ceiling])
    assert r["bottom"] == {"axis": "z", "coordinate_mm": 100.0, "outward_normal": "+z"}
    assert r["passed"] and r["support_result"]["g_min_mm"] == 0.0
    assert r["support_result"]["support_area_mm2"] == pytest.approx(1600.0, abs=1e-9)
    assert r["envelope"]["min_mm"][2] == pytest.approx(49.8) and r["envelope"]["max_mm"][2] == 100.0
    lowered = run(check(at_mm=[30, 30, 49.7], up_axis="-z"), [ceiling])          # bottom 99.7: g = 0.3
    assert lowered["passed"] and lowered["support_result"]["g_min_mm"] == pytest.approx(0.3, abs=1e-9)
    assert not run(check(at_mm=[30, 30, 50], up_axis="+z"), [ceiling])["passed"]   # up = +z: nothing below z = 50


def test_no_checks_is_not_declared_and_the_overall_status_needs_every_check():
    assert F.evaluate_object_fit([], [BASE])["status"] == "not_declared"
    good, bad = check(), check(id="f2", at_mm=[30, 30, 3.99])
    assert F.evaluate_object_fit([good], [BASE, *walls()])["status"] == "verified"
    assert F.evaluate_object_fit([good, bad], [BASE, *walls()])["status"] == "failed"


# --- end to end ------------------------------------------------------------------------------------

MATS = [{"id": "box", "name": "box", "category": "corrugated_cardboard", "length_mm": 420, "width_mm": 297,
         "thickness_mm": 4.0, "quantity": 2}]


def _check_raw():
    return {"id": "f1", "kind": "object_fits", "object": "pen pot", "box_mm": [40, 40, 50], "at_mm": [30, 30, 4],
            "up_axis": "+z", "support": "below", "clearance_mm": 0.2}


def _design(**kw):
    """The common fixture as a proposal: BASE and two walls standing on it, 40.4 mm apart."""
    raw = {"schema": "flat-sheet/2", "name": "Pot stand", "purpose": "A stand for a pot.", "stock_group": SC,
           "parts": [{"id": "BASE", "label": "Base", "outline_mm": [[0, 0], [100, 0], [100, 100], [0, 100]]},
                     {"id": "WALL", "label": "Wall", "quantity": 2, "outline_mm": [[0, 0], [80, 0], [80, 60], [0, 60]]}],
           "assembly": [{"instance": "BASE", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 0},
                        {"instance": "WALL#1", "u_axis": "y", "v_axis": "z", "n_axis": "x", "u_offset_mm": 10,
                         "v_offset_mm": 4, "n_offset_mm": 25.8},
                        {"instance": "WALL#2", "u_axis": "y", "v_axis": "z", "n_axis": "x", "u_offset_mm": 10,
                         "v_offset_mm": 4, "n_offset_mm": 70.2}]}
    raw.update(kw)
    return raw


def test_end_to_end_the_compiled_holder_fits_the_pot_and_the_stage_is_unchanged():
    r = client.post("/api/v2/proposals/verify", json={"proposal": _design(functional_checks=[_check_raw()]),
                                                      "materials": MATS}).json()
    assert r["status"] == "verified" and r["verification"]["stage"] == "layout_verified"
    fit = r["object_fit"]
    assert fit["status"] == "verified" and fit["checks"][0]["support_result"]["support_area_mm2"] == pytest.approx(1600.0)
    # milestone 4: C8 ran and passed, and is not a rung: the design without joints stays at layout_verified
    assert "never raises or lowers the verification stage" in fit["stage_effect"]
    assert "C8" in r["verification"]["checks_run"] and r["verification"]["failed_checks"] == []
    narrow = _design(functional_checks=[{**_check_raw(), "box_mm": [40.3, 40, 50], "at_mm": [29.85, 30, 4]}])
    n = client.post("/api/v2/proposals/verify", json={"proposal": narrow, "materials": MATS}).json()
    # 40.3 box in a 40.4 gap: clear by 0.05 a side, envelope 0.15 into each wall over 40.4 x 50.2: 304.212 mm³ per wall
    assert n["object_fit"]["status"] == "failed"
    assert [round(f["measured"], 6) for f in n["object_fit"]["checks"][0]["findings"]] == [304.212, 304.212]


def _cross_with_lid(functional_checks):
    """A valid proposal whose declared joint fails C6: the W1d X4 case. A (x-z plane, y in [48, 52]) and B (y-z plane,
    x in [48, 52]) cross through 30 mm slots; a lid lies flat on both at z in [60, 64]. Inserting A last along -z passes
    through the lid (1600 mm³), so the joint fails with INSERTION_BLOCKED_SCENE. C1 to C5 and C7 all pass."""
    rect = [[0, 0], [100, 0], [100, 60], [0, 60]]
    return {"schema": "flat-sheet/2", "name": "Covered cross", "purpose": "A cross with a lid.", "stock_group": SC,
            "parts": [{"id": "A", "label": "A", "outline_mm": rect, "slots": [{"id": "s1", "edge": "v_min", "at_mm": 50, "depth_mm": 30}]},
                      {"id": "B", "label": "B", "outline_mm": rect, "slots": [{"id": "s1", "edge": "v_max", "at_mm": 50, "depth_mm": 30}]},
                      {"id": "LID", "label": "Lid", "outline_mm": [[0, 0], [100, 0], [100, 100], [0, 100]]}],
            "assembly": [{"instance": "A", "u_axis": "x", "v_axis": "z", "n_axis": "y", "n_offset_mm": 48},
                         {"instance": "B", "u_axis": "y", "v_axis": "z", "n_axis": "x", "n_offset_mm": 48},
                         {"instance": "LID", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 60}],
            "joints": [{"id": "j1", "type": "cross_lap", "a": "A/s1", "b": "B/s1", "seat": "mutual_bottoms", "insert": "-z"}],
            "functional_checks": functional_checks}


def test_c8_is_evaluated_independently_when_c6_fails():
    """Review point: C6 failing must not skip C8. f1 sits on the lid (bottom z = 64): gap 0, area 40 x 40 = 1600 mm²,
    verified. f2 is the same box lowered 0.01 mm into the lid: 1600 x 0.01 = 16 mm³, OBJECT_COLLIDES. Both are computed,
    so C8 really ran on this design and did not return a default."""
    f1 = {**_check_raw(), "at_mm": [30, 30, 64]}
    f2 = {**_check_raw(), "id": "f2", "at_mm": [30, 30, 63.99]}
    r = client.post("/api/v2/proposals/verify", json={"proposal": _cross_with_lid([f1, f2]), "materials": MATS}).json()
    assert r["status"] == "verified" and r["verification"]["stage"] == "layout_verified"
    assert not [f for f in r["findings"] if f["severity"] == "error"]
    joints = r["joints"]
    assert joints["status"] == "failed"
    assert [f["code"] for f in joints["joints"][0]["findings"]] == ["INSERTION_BLOCKED_SCENE"]
    fit = r["object_fit"]
    assert fit["status"] == "failed" and [c["id"] for c in fit["checks"]] == ["f1", "f2"]
    c1, c2 = fit["checks"]
    assert c1["status"] == "verified" and c1["support_result"]["g_min_mm"] == 0.0
    assert c1["support_result"]["support_area_mm2"] == pytest.approx(1600.0, abs=1e-9)
    assert [f["owner"] for f in c1["support_result"]["contact_faces"]] == ["LID"]
    first = c2["findings"][0]
    assert (first["code"], first["data"]["instance"]) == ("OBJECT_COLLIDES", "LID")
    assert [f["code"] for f in c2["findings"]] == ["OBJECT_COLLIDES", "OBJECT_UNSUPPORTED"]   # 0.01 mm into the lid: gap -0.01
    assert c2["findings"][0]["measured"] == pytest.approx(16.0, abs=1e-9)
    # the same design with f1 alone: C6 still fails, C8 is verified
    only = client.post("/api/v2/proposals/verify", json={"proposal": _cross_with_lid([f1]), "materials": MATS}).json()
    assert only["joints"]["status"] == "failed" and only["object_fit"]["status"] == "verified"


def test_c8_runs_even_when_the_joint_engine_reports_an_internal_inconsistency(monkeypatch):
    """The strongest C6 failure (an internal error) does not stop C8 either."""
    import offcut.joints as J
    orig = J.blocked

    def wrong(p, axis, sign, obstacles):
        flip = p.iid == "B" and [o.iid for o in obstacles] == ["A"]
        return orig(p, axis, -sign if flip else sign, obstacles)

    monkeypatch.setattr(J, "blocked", wrong)
    p = ProposalV2.model_validate(_cross_with_lid([{**_check_raw(), "at_mm": [30, 30, 64]}]))
    out = compile_v2(p, 4.0, stock_class_id=SC)
    assert out.ok
    assert [f["code"] for f in out.records["joints"]["joints"][0]["findings"]] == ["INSERTION_INCONSISTENT"]
    assert out.records["object_fit"]["status"] == "verified"


def test_without_functional_checks_the_design_id_is_unchanged_and_fit_is_not_declared():
    a = client.post("/api/v2/proposals/compile", json={"proposal": _design(), "materials": MATS}).json()
    b = client.post("/api/v2/proposals/compile", json={"proposal": _design(functional_checks=[_check_raw()]),
                                                       "materials": MATS}).json()
    assert a["object_fit"]["status"] == "not_declared" and a["design_id"] != b["design_id"]
