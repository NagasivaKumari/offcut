"""
Real scrap geometry through the allocation engine, with the payload the web app sends for a stored scrap.

Expected outcomes are worked out WITHOUT the placer: by arithmetic on the shapes (arm widths, frame widths, margins) and by the
independent oracle in ``test_allocation_adversarial`` (which re-measures every part against the user's own outline, holes and damage).
The point of every test here: the placement respects the actual shape, not its bounding box.

Margins: parts keep 5 mm from the piece's edge and from every hole and damage region, and 3 mm from each other.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from shapely.geometry import Polygon, box
from shapely.ops import unary_union
from starlette.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication")]

import main                                                       # noqa: E402
from .test_allocation_adversarial import cross, oracle, solid     # noqa: E402

client = TestClient(main.app)

L = [[0, 0], [200, 0], [200, 80], [80, 80], [80, 200], [0, 200]]
U = [[0, 0], [200, 0], [200, 200], [160, 200], [160, 40], [40, 40], [40, 200], [0, 200]]
DUMBBELL = [[0, 0], [60, 0], [60, 49], [140, 49], [140, 0], [200, 0], [200, 100], [140, 100], [140, 51], [60, 51], [60, 100], [0, 100]]


def sq(x, y, w, h):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


def piece(pid, length, width, *, outline=None, holes=(), damage=(), flute=None, qty=1, cat="corrugated_cardboard"):
    """What the web app sends for a stored scrap: the real outline, then every hole and damage region as excluded material."""
    m = {"id": pid, "name": pid, "category": cat, "length_mm": length, "width_mm": width, "thickness_mm": 4.0, "quantity": qty}
    if outline:
        m["outline_mm"] = outline
    if list(holes) + list(damage):
        m["damaged_mm"] = [*holes, *damage]
    if flute:
        m["flute_dir"] = flute
    return m


def plan(materials, proposals, **extra):
    r = client.post("/api/v2/allocation/plan", json={"materials": materials, "proposals": proposals, "search": "given_order", **extra})
    assert r.status_code == 200, r.text
    return r.json()


STRIP = cross("Strip cross", 120, 50)          # two 120 x 50 strips: needs a free area at least 130 x 60 with margins
SMALL = cross("Small cross", 40, 30)           # two 40 x 30 strips


def placed_union(d):
    pieces = {p["id"]: p for p in d["pieces"]}
    return [(op["piece_id"], solid(pl)) for op in d["operations"] for pl in op["placed"]], pieces


# --- the shape decides, not the bounding box -------------------------------------------------------------------------

def test_the_strips_fit_in_the_arm_of_an_l_and_stay_inside_it():
    inv = [piece("L#1", 200, 200, outline=L)]
    d = plan(inv, [STRIP])
    assert d["products"][0]["allocated"] and d["check"]["passed"]
    assert oracle(inv, [STRIP], d) == []
    shape = Polygon(L)
    for _, g in placed_union(d)[0]:
        assert shape.contains(g) and g.distance(shape.exterior) >= 5.0 - 1e-3
    # hand arithmetic: the bottom arm is 200 x 80, so with 5 mm margins 190 x 70 is free: a 120 x 50 strip fits, lengthways


def test_a_u_shape_whose_bounding_box_holds_the_strips_does_not_hold_them():
    """Base 40 mm high and arms 40 mm wide: after the 5 mm margins every free band is 30 mm across, narrower than a 50 mm strip."""
    on_u = plan([piece("U#1", 200, 200, outline=U)], [STRIP])
    assert on_u["products"][0]["allocated"] is False and on_u["operations"] == []
    # the verification ladder itself refuses the proposal on this stock (C9: nothing can be placed), so it never reaches allocation
    assert "NOTHING_PLACED" in on_u["products"][0]["reason"] and on_u["products"][0]["verification"]["stage"] == "compiled"
    on_box = plan([piece("BOX#1", 200, 200)], [STRIP])                    # the same bounding box, no cut-out: it fits
    assert on_box["products"][0]["allocated"] is True


def test_a_frame_around_a_big_hole_cannot_hold_what_its_bounding_box_could():
    """150 x 130 with a 90 x 70 hole in the middle: every side of the frame is 30 mm wide, so a 50 mm strip cannot lie in it."""
    hole = sq(30, 30, 90, 70)
    framed = plan([piece("F#1", 150, 130, holes=[hole])], [STRIP])
    assert framed["products"][0]["allocated"] is False
    assert plan([piece("F#1", 150, 130)], [STRIP])["products"][0]["allocated"] is True


def test_holes_near_the_boundary_and_several_holes_are_kept_clear():
    holes = [sq(0.5 + 5, 5.5, 8, 8), sq(70, 40, 10, 10), sq(120, 10, 25, 25)]
    inv = [piece("H#1", 300, 150, holes=holes)]
    d = plan(inv, [SMALL, cross("Another", 60, 30)])
    assert all(p["allocated"] for p in d["products"]) and d["check"]["passed"]
    assert oracle(inv, [SMALL, cross("Another", 60, 30)], d) == []
    free = box(0, 0, 300, 150).difference(unary_union([Polygon(h) for h in holes]))
    for _, g in placed_union(d)[0]:
        assert free.contains(g)
        assert all(g.distance(Polygon(h)) >= 5.0 - 1e-3 for h in holes)


def test_damage_touching_an_edge_is_kept_clear_of_every_part():
    damage = [sq(0, 0, 60, 40), sq(240, 110, 60, 40)]
    inv = [piece("D#1", 300, 150, damage=damage)]
    d = plan(inv, [STRIP])
    assert d["products"][0]["allocated"] and oracle(inv, [STRIP], d) == []
    for _, g in placed_union(d)[0]:
        assert all(g.distance(Polygon(r)) >= 5.0 - 1e-3 for r in damage)


def test_damage_that_nearly_fills_the_piece_leaves_nothing_to_cut():
    """A 100 x 70 piece with a 100 x 40 damaged band along the edge: the free strip is 30 mm wide, less than the 50 mm a strip needs."""
    d = plan([piece("N#1", 100, 70, damage=[sq(0, 30, 100, 40)])], [STRIP])
    assert d["products"][0]["allocated"] is False


def test_a_two_millimetre_neck_is_never_used_and_parts_sit_wholly_in_one_end():
    inv = [piece("B#1", 200, 100, outline=DUMBBELL)]
    d = plan(inv, [SMALL])
    assert d["products"][0]["allocated"] and oracle(inv, [SMALL], d) == []
    ends = [box(0, 0, 60, 100), box(140, 0, 200, 100)]
    for _, g in placed_union(d)[0]:
        assert any(e.contains(g) for e in ends), "a part reaches into the neck"


def test_irregular_pieces_with_a_quantity_are_separate_physical_pieces():
    inv = [piece("L#1", 200, 200, outline=L), piece("L#2", 200, 200, outline=L)]
    props = [STRIP, cross("Second strip cross", 120, 50)]
    d = plan(inv, props)
    assert [p["allocated"] for p in d["products"]] == [True, True] and oracle(inv, props, d) == []
    # each product has its own physical piece: the second is not squeezed into the first one's leftover
    assert {p["piece_ids"][0] for p in d["products"]} == {"L#1", "L#2"}


# --- grain -----------------------------------------------------------------------------------------------------------

def test_a_part_whose_grain_cannot_be_kept_is_not_placed_on_a_sheet_with_flutes_the_other_way():
    """Two 100 x 40 strips, grain along their length, on a 110 x 95 sheet. Free area after the 5 mm margins: 100 x 85.
    Flutes along x: the strips lie as they are, stacked: 40 + 3 + 40 = 83 <= 85. Fits.
    Flutes along y: each strip must be turned to 40 x 100, and 100 > 85. Cannot fit.  Unknown flutes: no constraint, fits."""
    strip = cross("Grain strip", 100, 40, grain="along_u")
    assert plan([piece("G#1", 110, 95, flute="width")], [strip])["products"][0]["allocated"] is False
    flute_x = plan([piece("G#1", 110, 95, flute="length")], [strip])
    assert flute_x["products"][0]["allocated"] is True
    assert {pl["rotation_deg"] for op in flute_x["operations"] for pl in op["placed"]} <= {0, 180}
    assert plan([piece("G#1", 110, 95)], [strip])["products"][0]["allocated"] is True


def test_grain_is_kept_on_an_irregular_piece_too():
    """Flutes along y on an L: two 60 x 30 strips with grain along their length must stand upright (30 x 60) in the 80 mm wide arm:
    free width 70, and 30 + 3 + 30 = 63 <= 70, free height 190 >= 60. They fit only turned."""
    strip = cross("Grain strip", 60, 30, grain="along_u")
    inv = [piece("GL#1", 200, 200, outline=L, flute="width")]
    d = plan(inv, [strip])
    assert d["products"][0]["allocated"] is True and oracle(inv, [strip], d) == []
    assert {pl["rotation_deg"] for op in d["operations"] for pl in op["placed"]} <= {90, 270}


# --- remnants of irregular stock -------------------------------------------------------------------------------------

def test_remnants_of_an_irregular_piece_with_holes_are_real_material_and_never_include_the_holes():
    inv = [piece("R#1", 200, 200, outline=L, holes=[sq(20, 100, 30, 30)], damage=[sq(150, 0, 50, 30)])]
    d = plan(inv, [SMALL])
    assert d["check"]["passed"] and oracle(inv, [SMALL], d) == []
    usable = Polygon(L).difference(Polygon(sq(20, 100, 30, 30))).difference(Polygon(sq(150, 0, 50, 30)))
    for p in d["pieces"]:
        if p["parent_id"] and p["status"] == "available":
            g = Polygon(p["outline_mm"]) if p["outline_mm"] else box(0, 0, p["length_mm"], p["width_mm"])
            for h in p["excluded_regions_mm"]:
                g = g.difference(Polygon(h))
            from shapely import affinity
            g = affinity.translate(g, xoff=p["origin_in_root_mm"][0], yoff=p["origin_in_root_mm"][1])
            assert usable.buffer(1e-3).contains(g)


# --- refusals at the engine, so the client's earlier refusals are not the only line ----------------------------------

@pytest.mark.parametrize("why,material", [
    ("a self-crossing outline", piece("X#1", 100, 100, outline=[[0, 0], [100, 100], [100, 0], [0, 100]])),
    ("a region under 1 mm2", piece("X#1", 100, 100, holes=[sq(40, 40, 0.9, 1)])),
    ("a damage ring that crosses itself", piece("X#1", 100, 100, damage=[[[20, 20], [40, 40], [40, 20], [20, 40]]])),
    ("an outline with two points", piece("X#1", 100, 100, outline=[[0, 0], [100, 100]])),
    ("more than 20 excluded regions", piece("X#1", 300, 100, holes=[sq(10 * i + 5, 10, 2, 2) for i in range(21)])),
])
def test_the_engine_refuses_geometry_it_cannot_use(why, material):
    r = client.post("/api/v2/allocation/plan", json={"materials": [material], "proposals": [SMALL]})
    assert r.status_code == 422, why
    assert "Traceback" not in r.text


def test_valid_tiny_regions_are_accepted_by_the_engine_and_avoided():
    inv = [piece("T#1", 100, 100, holes=[sq(50, 50, 1.5, 1)], damage=[sq(10, 10, 1, 1)])]
    d = plan(inv, [SMALL])
    assert d["products"][0]["allocated"] and oracle(inv, [SMALL], d) == []


def test_what_the_engine_does_not_check_is_why_the_form_must():
    """Documented, not endorsed: the engine takes damage that lies outside the outline without complaint (it only subtracts it).
    The scrap form therefore refuses such geometry itself (lib/geometry/scrapGeometry.ts, checked against Shapely)."""
    r = client.post("/api/v2/allocation/plan", json={"materials": [piece("O#1", 100, 100, damage=[sq(90, 90, 40, 40)])], "proposals": [SMALL]})
    assert r.status_code == 200


# --- the oracle's own agreement with the committed fixture ----------------------------------------------------------

def test_the_committed_geometry_corpus_is_exactly_what_the_oracle_produces():
    spec = importlib.util.spec_from_file_location("geometry_oracle", _ROOT / "submission" / "capture" / "geometry_oracle.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["geometry_oracle"] = mod
    spec.loader.exec_module(mod)
    committed = json.loads((_ROOT / "frontend" / "test" / "fixtures" / "geometry-corpus.json").read_text(encoding="utf-8"))
    fresh = json.loads(json.dumps(mod.make_corpus()))
    assert committed == fresh, "regenerate with: python submission/capture/geometry_oracle.py"
    assert len(fresh["cases"]) >= 250
