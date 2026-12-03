"""
Tests for designs generated from the user's scraps (backend/offcut/generators.py).

Geometry is re-derived in the tests with Shapely: slot sizes, slot positions,
interlocking of crossing walls in the assembled object, the base footprint and
the overall size. Suggestions are checked against the independent validator.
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
from offcut import generators as g  # noqa: E402
from offcut.models import MaterialIn, PlanSettings  # noqa: E402
from offcut.templates import get_template  # noqa: E402

client = TestClient(app)
TRAY = "grid:t=4;a=200;b=150;h=40;na=2;nb=2;base=1"
ORGANIZER = "grid:t=4;a=200;b=150;h=50;na=3;nb=3;base=1"
DIVIDER = "grid:t=3;a=240;b=160;h=40;na=3;nb=4;base=0"


def mat(mid, length, width, thickness=4.0, quantity=1, name=None):
    return MaterialIn(id=mid, name=name or mid, category="cardboard", length_mm=length,
                      width_mm=width, thickness_mm=thickness, quantity=quantity)


# ---------------------------------------------------------------------------
# IDs
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("design_id", [TRAY, ORGANIZER, DIVIDER, "coasters:t=4;s=90;n=6"])
def test_ids_round_trip(design_id):
    t = get_template(design_id)
    assert t is not None and t.id == design_id


@pytest.mark.parametrize("design_id", [
    "grid:t=4;a=200;b=150;h=40;na=2;nb=2",                 # missing field
    "grid:t=4;a=200;b=150;h=40;na=2;nb=2;base=1;x=1",      # extra field
    "grid:t=4;a=9999;b=150;h=40;na=2;nb=2;base=1",         # too long
    "grid:t=20;a=200;b=150;h=40;na=2;nb=2;base=1",         # too thick
    "grid:t=4;a=60;b=150;h=40;na=2;nb=6;base=1",           # compartments too narrow
    "grid:t=4;a=200;b=150;h=12;na=2;nb=2;base=1",          # walls too low
    "coasters:t=4;s=20;n=6",                               # too small
    "coasters:t=4;s=90;n=50",                              # too many
    "grid:t=4;a=200;b=150;h=40;na=2;nb=2;base=1 OR 1=1",
    "../../etc/passwd",
])
def test_invalid_ids_are_rejected(design_id):
    assert get_template(design_id) is None


# ---------------------------------------------------------------------------
# Part geometry
# ---------------------------------------------------------------------------

def _parts(design_id):
    return {p.part_id: p for p in get_template(design_id).build_parts()}


@pytest.mark.parametrize("design_id", [TRAY, ORGANIZER, DIVIDER])
def test_slots_match_material_and_crossings(design_id):
    p = g.parse(design_id)
    parts = _parts(design_id)
    a, b = parts["A"], parts["B"]
    sw = p.t + g.CLEARANCE_MM
    for part, crossings, from_top in ((a, p.x_cross, True), (b, p.z_cross, False)):
        assert len(part.cutouts) == len(crossings)
        for cut, x in zip(part.cutouts, crossings):
            assert cut.width == pytest.approx(sw)
            assert cut.height == pytest.approx(p.h / 2)
            assert (cut.x_lo + cut.x_hi) / 2 == pytest.approx(x)
            assert (cut.y_lo, cut.y_hi) == ((p.h / 2, p.h) if from_top else (0.0, p.h / 2))
        assert part.shapely_solid().is_valid
        assert part.solid_area == pytest.approx(part.bbox_width * part.bbox_height - len(crossings) * sw * p.h / 2)


def test_crossings_are_evenly_spaced_with_ends():
    p = g.parse(ORGANIZER)
    assert p.x_cross == [10.0, 100.0, 190.0]
    assert p.z_cross == [10.0, 75.0, 140.0]


# ---------------------------------------------------------------------------
# Assembly: crossing walls interlock without overlapping
# ---------------------------------------------------------------------------

def _world_y_interval(part, assembly, lo, hi):
    """y-range of the part's material between u = lo and u = hi (its length axis)."""
    sliced = part.shapely_solid().intersection(box(lo, -1e6, hi, 1e6))
    assert not sliced.is_empty
    return (sliced.bounds[1] + assembly.v_offset, sliced.bounds[3] + assembly.v_offset)


@pytest.mark.parametrize("design_id", [TRAY, ORGANIZER, DIVIDER])
def test_crossing_walls_interlock(design_id):
    t = get_template(design_id)
    p = g.parse(design_id)
    parts = _parts(design_id)
    pos = {a.instance_id: a for a in t.assembly}
    crossings = 0
    for j, z in enumerate(p.z_cross):
        a_inst = pos[f"A#{j + 1}"]
        assert (a_inst.n_offset, a_inst.n_offset + p.t) == pytest.approx((z - p.t / 2, z + p.t / 2))
        for i, x in enumerate(p.x_cross):
            b_inst = pos[f"B#{i + 1}"]
            assert (b_inst.n_offset, b_inst.n_offset + p.t) == pytest.approx((x - p.t / 2, x + p.t / 2))
            # Where they cross: A's material in x-range of B's thickness, B's in z-range of A's
            a_y = _world_y_interval(parts["A"], a_inst, x - p.t / 2, x + p.t / 2)
            b_y = _world_y_interval(parts["B"], b_inst, z - p.t / 2, z + p.t / 2)
            assert a_y[1] <= b_y[0] + 1e-9 or b_y[1] <= a_y[0] + 1e-9, (design_id, i, j, a_y, b_y)
            # Flush: together they fill the full wall height
            assert min(a_y[0], b_y[0]) == pytest.approx(a_y[0] if a_y[0] < b_y[0] else b_y[0])
            assert max(a_y[1], b_y[1]) - min(a_y[0], b_y[0]) == pytest.approx(p.h)
            crossings += 1
    assert crossings == p.na * p.nb


@pytest.mark.parametrize("design_id", [TRAY, ORGANIZER])
def test_walls_stand_on_the_base(design_id):
    t = get_template(design_id)
    p = g.parse(design_id)
    pos = {a.instance_id: a for a in t.assembly}
    base = pos["BASE"]
    part = _parts(design_id)["BASE"]
    footprint = box(base.u_offset, base.v_offset, base.u_offset + part.bbox_width, base.v_offset + part.bbox_height)
    walls = box(p.x_cross[0] - p.t / 2, p.z_cross[0] - p.t / 2, p.x_cross[-1] + p.t / 2, p.z_cross[-1] + p.t / 2)
    assert footprint.equals(walls)
    assert (base.n_axis, base.n_offset) == ("y", 0.0)
    assert all(a.v_offset == p.t for a in t.assembly if a.instance_id != "BASE")


def test_assembled_size_is_the_real_outer_size():
    p = g.parse(ORGANIZER)
    t = get_template(ORGANIZER)
    assert t.assembled_size_mm() == {"width": p.b, "depth": p.a, "height": p.h + p.t}
    # The summary quotes the same size the drawing and spec show
    assert f"{p.b} × {p.a} mm, {p.h + p.t:g} mm tall" in t.summary


# ---------------------------------------------------------------------------
# Suggestions from scraps
# ---------------------------------------------------------------------------

def _ideas(materials):
    ideas, missing = g.suggest_ideas(materials, PlanSettings())
    return {i.kind: i for i in ideas}, {m.kind: m for m in missing}


def test_every_suggestion_is_a_validated_fit():
    ideas, _ = _ideas([mat("lid", 300, 200)])
    assert set(ideas) == {"tray", "organizer", "divider", "coasters"}
    for idea in ideas.values():
        assert idea.result.verdict in ("compatible", "compatible_with_warnings")
        assert idea.result.placement.success and idea.result.placement.validation.passed
        # Re-check containment independently of the validator
        for placed in idea.result.placement.placed:
            sheet = idea.result.placement.sheets[placed.sheet_index]
            assert Polygon(placed.outline).within(box(5, 5, sheet.width_mm - 5, sheet.height_mm - 5).buffer(1e-6))


def test_sizes_come_from_the_scraps():
    small, _ = _ideas([mat("s", 220, 160)])
    large, _ = _ideas([mat("l", 500, 400)])
    def area(i):
        s = i.template.assembled_size_mm()
        return s["width"] * s["depth"]
    assert area(large["tray"]) > area(small["tray"])
    assert area(large["divider"]) > area(small["divider"])


def test_slots_follow_the_scrap_thickness():
    ideas, _ = _ideas([mat("thin", 300, 200, thickness=3.0)])
    parts = {p.part_id: p for p in ideas["tray"].template.build_parts()}
    assert parts["A"].cutouts[0].width == pytest.approx(3.2)
    assert ideas["tray"].template.thickness_mm == 3.0


def test_tiny_scrap_only_gets_coasters():
    ideas, missing = _ideas([mat("tiny", 90, 60)])
    assert set(ideas) == {"coasters"}
    assert {"tray", "organizer", "divider"} <= set(missing)


def test_unknown_thickness_gives_no_ideas():
    ideas, missing = _ideas([MaterialIn(id="u", name="u", category="cardboard", length_mm=300, width_mm=200, thickness_mm=None)])
    assert ideas == {}
    assert "Record the thickness" in missing["tray"].reason


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

def _body(*materials):
    return {"materials": [m.model_dump() for m in materials]}


def test_ideas_endpoint_and_generated_files():
    r = client.post("/api/v2/ideas", json=_body(mat("lid", 300, 200, name="Shoebox lid")))
    assert r.status_code == 200
    j = r.json()
    kinds = [i["kind"] for i in j["ideas"]]
    assert kinds[0] == "fixed" and set(kinds[1:]) == {"tray", "organizer", "divider", "coasters"}
    tray = next(i for i in j["ideas"] if i["kind"] == "tray")
    assert tray["generated"] is True and tray["uses"] == ["Shoebox lid"]
    design_id = tray["design"]["id"]
    assert tray["design"]["assembled_size_mm"]["height"] > 0
    assert len(tray["design"]["assembly"]) == tray["design"]["part_count"]

    # The generated design works everywhere a registered design does
    d = client.get(f"/api/v2/designs/{design_id}")
    assert d.status_code == 200 and d.json()["id"] == design_id
    svg = client.get(f"/api/v2/designs/{design_id}/parts/A/svg")
    assert svg.status_code == 200 and "<svg" in svg.text
    plan = {"design_id": design_id, "materials": _body(mat("lid", 300, 200))["materials"]}
    sheet = client.post("/api/v2/sheet.svg?sheet=0", json=plan)
    assert sheet.status_code == 200 and sheet.text.count('class="cut"') == tray["design"]["part_count"]


def test_ideas_are_cached_and_validated():
    body = _body(mat("c", 260, 180))
    first = client.post("/api/v2/ideas", json=body).json()
    second = client.post("/api/v2/ideas", json=body).json()
    assert first == second
    assert client.post("/api/v2/ideas", json={"materials": []}).status_code == 422
