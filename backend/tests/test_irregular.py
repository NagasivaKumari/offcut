"""
Irregular scraps, damaged regions, flute direction, offcut suggestions and placement status
===========================================================================================
Run from d:/offcut:
    python -m pytest backend/tests/test_irregular.py -v

Covers the experimental Milestone 1 fields of ``MaterialIn`` (``outline_mm``,
``damaged_mm``, ``flute_dir``) through the engine and the v2 API, and the
``status`` / ``all_parts_placed`` fields that keep an incomplete layout from
being reported as ready to cut.

Every geometric claim is re-measured here with Shapely on the returned
coordinates; the engine's own flags are never the only evidence.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from shapely.geometry import Polygon, box
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.main import app  # noqa: E402
from offcut.models import MaterialIn, PlacedPartV2, PlanSettings  # noqa: E402
from offcut.placement_shape import allowed_for_flute, place_design  # noqa: E402
from offcut.templates import PHONE_STAND  # noqa: E402
from offcut.validation import solid_from_placed, validate_layout  # noqa: E402

client = TestClient(app)
SETTINGS = PlanSettings()
M = SETTINGS.edge_margin_mm
C = SETTINGS.clearance_mm
TOL = 1e-3

DAMAGE = [(100.0, 50.0), (200.0, 50.0), (200.0, 150.0), (100.0, 150.0)]
L_SHAPE = [(0.0, 0.0), (300.0, 0.0), (300.0, 80.0), (120.0, 80.0), (120.0, 200.0), (0.0, 200.0)]
NOTCH = box(120.0, 80.0, 300.0, 200.0)   # the part of the 300 x 200 bbox the L does not cover


def mat(**extra) -> MaterialIn:
    base = dict(id="m1", name="Probe", category="cardboard", length_mm=300, width_mm=200,
                thickness_mm=4.0, quantity=1)
    return MaterialIn(**{**base, **extra})


def mat_json(**extra) -> dict:
    base = {"id": "m1", "name": "Probe", "category": "cardboard", "length_mm": 300, "width_mm": 200,
            "thickness_mm": 4.0, "quantity": 1}
    return {**base, **extra}


def solids(result):
    return [solid_from_placed(p) for p in result.placed]


def sheet_tuple(s):
    return (s.width_mm, s.height_mm, s.outline, s.damaged, s.flute_dir)


def shifted(p: PlacedPartV2, dx: float, dy: float) -> PlacedPartV2:
    return p.model_copy(update={
        "x_mm": p.x_mm + dx, "y_mm": p.y_mm + dy,
        "outline": [(x + dx, y + dy) for x, y in p.outline],
        "cutouts": [[(x + dx, y + dy) for x, y in c] for c in p.cutouts],
    })


def revalidate(result, placed, flute_axis=None):
    part_by_instance = dict(PHONE_STAND.instances())
    return validate_layout(part_by_instance, placed, result.unplaced,
                           [sheet_tuple(s) for s in result.sheets], SETTINGS, flute_axis=flute_axis)


def failed(report):
    return {c.id for c in report.checks if not c.passed}


# --- input validation -------------------------------------------------------

def test_outline_is_normalised_to_origin_and_sets_bbox_size():
    m = mat(outline_mm=[(10, 20), (110, 20), (110, 70), (10, 70)])
    xs = [p[0] for p in m.outline_mm]
    ys = [p[1] for p in m.outline_mm]
    assert min(xs) == 0 and min(ys) == 0
    assert (m.length_mm, m.width_mm) == (100, 50)
    assert Polygon(m.outline_mm).exterior.is_ccw


def test_damaged_regions_move_with_the_outline():
    m = mat(outline_mm=[(10, 20), (310, 20), (310, 220), (10, 220)],
            damaged_mm=[[(110, 70), (210, 70), (210, 170), (110, 170)]])
    assert Polygon(m.damaged_mm[0]).equals(Polygon(DAMAGE))


@pytest.mark.parametrize("outline, message", [
    ([[0, 0], [100, 100], [100, 0], [0, 100]], "crosses itself"),
    ([[0, 0], [0.5, 0], [0.5, 0.5], [0, 0.5]], "no area"),
])
def test_invalid_outline_is_rejected_by_the_api(outline, message):
    r = client.post("/api/v2/placement", json={"design_id": "phone-stand",
                                              "materials": [mat_json(outline_mm=outline)]})
    assert r.status_code == 422
    body = r.json()
    assert "detail" in body and message in body["detail"][0]["msg"]
    assert "Traceback" not in r.text


def test_too_many_damaged_regions_is_rejected():
    square = [[1, 1], [2, 1], [2, 2], [1, 2]]
    r = client.post("/api/v2/placement", json={"design_id": "phone-stand",
                                              "materials": [mat_json(damaged_mm=[square] * 21)]})
    assert r.status_code == 422


# --- placement on irregular and damaged sheets ------------------------------

def test_parts_avoid_a_damaged_region_by_at_least_the_margin():
    r = place_design(PHONE_STAND, [mat(damaged_mm=[DAMAGE])], SETTINGS)
    assert r.status == "complete" and r.success
    bad = Polygon(DAMAGE)
    sheet = box(0, 0, 300, 200)
    for s in solids(r):
        assert s.intersection(bad).area == 0.0
        assert s.distance(bad) >= M - TOL
        assert s.distance(sheet.exterior) >= M - TOL
    # The layout really differs from the undamaged one (the damage is in the way)
    plain = place_design(PHONE_STAND, [mat()], SETTINGS)
    assert any(s.intersection(bad).area > 0 for s in solids(plain))


def test_parts_stay_inside_an_l_shaped_outline():
    r = place_design(PHONE_STAND, [mat(outline_mm=L_SHAPE)], SETTINGS)
    assert r.status == "complete"
    outline = Polygon(L_SHAPE)
    for s in solids(r):
        assert outline.contains(s)
        assert s.intersection(NOTCH).area == 0.0
        assert s.distance(outline.exterior) >= M - TOL


def test_parts_keep_clearance_on_irregular_sheets():
    r = place_design(PHONE_STAND, [mat(outline_mm=L_SHAPE, damaged_mm=[[(20, 120), (60, 120), (60, 160), (20, 160)]])],
                     SETTINGS)
    ss = solids(r)
    for i in range(len(ss)):
        for j in range(i + 1, len(ss)):
            if r.placed[i].sheet_index == r.placed[j].sheet_index:
                assert ss[i].distance(ss[j]) >= C - TOL


def test_damage_that_leaves_too_little_material_gives_an_incomplete_layout():
    # Damage covers everything except a 100 x 200 strip. Usable: 90 x 190 mm. The two
    # 80 x 100 side panels need 203 mm stacked or 163 mm side by side (3 mm clearance),
    # and 100 mm across when rotated, so both cannot fit by any layout.
    r = place_design(PHONE_STAND, [mat(damaged_mm=[[(100, 0), (300, 0), (300, 200), (100, 200)]])], SETTINGS)
    assert r.unplaced
    assert r.status == "incomplete" and not r.success
    for s in solids(r):
        assert s.bounds[2] <= 100 - M + TOL


# --- the independent validator on irregular sheets --------------------------

def test_validator_rejects_a_part_moved_onto_damage():
    r = place_design(PHONE_STAND, [mat(damaged_mm=[DAMAGE])], SETTINGS)
    p0 = r.placed[0]
    s0 = solid_from_placed(p0)
    cx, cy = Polygon(DAMAGE).centroid.coords[0]
    moved = shifted(p0, cx - s0.centroid.x, cy - s0.centroid.y)
    report = revalidate(r, [moved, *r.placed[1:]])
    assert "CONTAINMENT" in failed(report)
    assert "damaged region 1" in "; ".join(report.violations)


def test_validator_rejects_a_part_closer_than_the_margin_to_damage():
    r = place_design(PHONE_STAND, [mat(damaged_mm=[DAMAGE])], SETTINGS)
    bad = Polygon(DAMAGE)
    # Move the part nearest the damage halfway into its margin, without touching it
    i = min(range(len(r.placed)), key=lambda k: solid_from_placed(r.placed[k]).distance(bad))
    p = r.placed[i]
    s = solid_from_placed(p)
    d = s.distance(bad)
    # Direction from the part toward the damage along the axis of separation
    dx = dy = 0.0
    if s.bounds[2] <= bad.bounds[0]:
        dx = d - M / 2
    elif s.bounds[0] >= bad.bounds[2]:
        dx = -(d - M / 2)
    elif s.bounds[3] <= bad.bounds[1]:
        dy = d - M / 2
    else:
        dy = -(d - M / 2)
    moved = shifted(p, dx, dy)
    dist = solid_from_placed(moved).distance(bad)
    assert 0 < dist < M
    report = revalidate(r, [*r.placed[:i], moved, *r.placed[i + 1:]])
    assert "CONTAINMENT" in failed(report)


def test_validator_rejects_a_part_moved_into_the_notch_of_an_l():
    r = place_design(PHONE_STAND, [mat(outline_mm=L_SHAPE)], SETTINGS)
    p0 = r.placed[0]
    s0 = solid_from_placed(p0)
    moved = shifted(p0, 200 - s0.bounds[0], 120 - s0.bounds[1])
    assert solid_from_placed(moved).intersection(NOTCH).area > 0
    report = revalidate(r, [moved, *r.placed[1:]])
    assert "CONTAINMENT" in failed(report)
    assert "outside" in "; ".join(report.violations) or "not inside" in "; ".join(report.violations)


# --- flute direction ---------------------------------------------------------

@pytest.mark.parametrize("deg, axis, flute, expected", [
    (0, "u", "length", True), (180, "u", "length", True), (90, "u", "length", False),
    (90, "u", "width", True), (0, "v", "width", True), (0, "v", "length", False),
    (0, None, "length", True), (90, "u", None, True),
])
def test_allowed_for_flute(deg, axis, flute, expected):
    assert allowed_for_flute(deg, axis, flute) is expected


def test_validator_flags_a_part_against_the_flutes():
    r = place_design(PHONE_STAND, [mat(flute_dir="length")], SETTINGS)
    p0 = r.placed[0]
    axis = "u" if p0.rotation_deg % 180 == 90 else "v"   # the axis that is across the flutes
    report = revalidate(r, list(r.placed), flute_axis={p0.instance_id: axis})
    assert "FLUTE_DIRECTION" in failed(report)
    ok_axis = "v" if axis == "u" else "u"
    report_ok = revalidate(r, list(r.placed), flute_axis={p0.instance_id: ok_axis})
    assert "FLUTE_DIRECTION" not in failed(report_ok)


# --- offcut suggestions -------------------------------------------------------

@pytest.mark.parametrize("extra", [{}, {"damaged_mm": [DAMAGE]}, {"outline_mm": L_SHAPE}])
def test_offcuts_are_real_material_clear_of_parts_and_damage(extra):
    m = mat(**extra)
    r = place_design(PHONE_STAND, [m], SETTINGS)
    sheet = r.sheets[0]
    assert sheet.offcuts, "expected at least one offcut suggestion"
    material = Polygon(m.outline_mm) if m.outline_mm else box(0, 0, 300, 200)
    damage = [Polygon(d) for d in m.damaged_mm]
    rects = []
    for o in sheet.offcuts:
        rect = box(o.x_mm, o.y_mm, o.x_mm + o.length_mm, o.y_mm + o.width_mm)
        assert material.buffer(TOL).contains(rect)
        for d in damage:
            assert rect.intersection(d).area <= TOL
        for s in solids(r):
            assert rect.distance(s) >= min(C, 1.0) - TOL
        for other in rects:
            assert rect.intersection(other).area <= TOL
        rects.append(rect)


# --- status: an incomplete layout is never reported as ready ----------------

def test_complete_layout_status():
    r = place_design(PHONE_STAND, [mat()], SETTINGS)
    assert (r.status, r.success, r.validation.passed, r.validation.all_parts_placed) == \
        ("complete", True, True, True)


def test_incomplete_layout_is_not_reported_as_ready():
    r = place_design(PHONE_STAND, [mat(length_mm=60, width_mm=60)], SETTINGS)
    assert len(r.unplaced) == 4
    # The placed parts (none) are valid, but the design is not complete
    assert r.validation.passed is True
    assert r.validation.all_parts_placed is False
    assert r.status == "incomplete" and r.success is False
    assert r.message.startswith("Incomplete, not ready to cut")
    completeness = next(c for c in r.validation.checks if c.id == "COMPLETENESS")
    assert "incomplete" in completeness.detail
    assert "unplaced" in r.validation.scope


def test_partially_placed_layout_is_incomplete():
    r = place_design(PHONE_STAND, [mat(length_mm=120, width_mm=90)], SETTINGS)
    assert r.placed and r.unplaced
    assert r.status == "incomplete" and not r.success and not r.validation.all_parts_placed


def test_invalid_layout_status_from_validator():
    r = place_design(PHONE_STAND, [mat()], SETTINGS)
    overlap = shifted(r.placed[1], r.placed[0].x_mm - r.placed[1].x_mm, r.placed[0].y_mm - r.placed[1].y_mm)
    report = revalidate(r, [r.placed[0], overlap, *r.placed[2:]])
    assert not report.passed and "NO_OVERLAP" in failed(report)


def test_api_reports_status_and_refuses_a_cutting_sheet_when_incomplete():
    body = {"design_id": "phone-stand", "materials": [mat_json(length_mm=120, width_mm=90)]}
    j = client.post("/api/v2/placement", json=body).json()
    assert j["status"] == "incomplete" and j["success"] is False
    assert j["validation"]["all_parts_placed"] is False
    r = client.post("/api/v2/sheet.svg?sheet=0", json=body)
    assert r.status_code == 409 and "error" in r.json()


def test_api_complete_status_on_rectangle_and_irregular_sheets():
    for extra in ({}, {"outline_mm": [list(p) for p in L_SHAPE]}, {"damaged_mm": [[list(p) for p in DAMAGE]]}):
        j = client.post("/api/v2/placement", json={"design_id": "phone-stand",
                                                  "materials": [mat_json(**extra)]}).json()
        assert j["status"] == "complete" and j["success"] is True
        assert j["validation"]["passed"] is True and j["validation"]["all_parts_placed"] is True


def test_compatibility_verdict_for_incomplete_layout_is_partial():
    j = client.post("/api/v2/compatibility", json={
        "design_id": "phone-stand", "materials": [mat_json(length_mm=120, width_mm=90)]}).json()
    assert j["verdict"] in ("partially_compatible", "incompatible")
    assert j["verdict"] != "compatible"
    if j["placement"] is not None:
        assert j["placement"]["status"] == "incomplete"
