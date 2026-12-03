"""Property-based tests (Hypothesis) for the allocation engine, through the real HTTP endpoint.

Hypothesis generates random stock (rectangles and L-shapes of random size, with random rectangular holes or damaged
regions strictly inside the piece) and a random choice and order of the two repository products. Every response is
then checked by geometry recomputed HERE with Shapely from the returned coordinates. The engine's own checker
(`check["passed"]`) is asserted too, but no property depends on it.

Properties, for every generated input:
  P1  the request is accepted (valid stock never makes the engine fail);
  P2  every placed part lies on real material of the original piece: inside the outline, outside every hole and damage;
  P3  every part keeps the 5 mm edge margin from the outline and from every excluded region;
  P4  no two parts overlap and every pair keeps the 3 mm cutting clearance;
  P5  every remnant lies on real material and does not overlap any part cut before it was produced;
  P6  the engine's independent plan check agrees (passed);
  P7  the same request gives the same plan (determinism);
  P8  parts are cut only from stock of the product's class (4 mm corrugated), never from a decoy of another material.
Each example also chooses the search mode (the given order, or every order of the products) and may add a large decoy
piece of 6 mm plywood that no product may use.

Limitations: rectangular holes only, at most two; two products only (the divider and the phone stand); examples are
derandomized and capped so the suite stays within the save-hook time budget. A passing run shows these properties held
for the examples Hypothesis tried, not for every possible input. Nothing here says anything about a physical object.
"""
from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st
from shapely import affinity
from shapely.geometry import Polygon, box
from shapely.ops import unary_union
from starlette.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication")]

import main                                                       # noqa: E402
from offcut.stock_groups import stock_class_id                    # noqa: E402

client = TestClient(main.app)
SC = stock_class_id("corrugated_cardboard", 4.0)
DIVIDER = json.loads((_ROOT / "prototype" / "pen-brush-divider" / "proposal.json").read_text(encoding="utf-8"))
STAND = {**json.loads((_ROOT / "backend" / "tests" / "data" / "phone_stand.flat-sheet-2.json").read_text(encoding="utf-8")),
         "stock_group": SC}
PRODUCTS = {"divider": DIVIDER, "stand": STAND}
CLEARANCE, MARGIN, EPS = 3.0, 5.0, 1e-3
COMMON = settings(max_examples=20, deadline=None, derandomize=True, suppress_health_check=[HealthCheck.too_slow])


@st.composite
def stock(draw):
    """A rectangle or an L-shape, with 0 to 2 rectangular exclusions strictly inside it, not touching each other."""
    length = draw(st.integers(140, 420))
    width = draw(st.integers(110, 297))
    if draw(st.booleans()):
        nx, ny = draw(st.integers(20, length - 60)), draw(st.integers(20, width - 60))
        outline = [[0, 0], [length, 0], [length, width - ny], [length - nx, width - ny], [length - nx, width], [0, width]]
    else:
        outline = [[0, 0], [length, 0], [length, width], [0, width]]
    shape = Polygon(outline)
    regions = []
    for _ in range(draw(st.integers(0, 2))):
        w, h = draw(st.integers(5, 40)), draw(st.integers(5, 40))
        x, y = draw(st.integers(1, length - w - 1)), draw(st.integers(1, width - h - 1))
        r = box(x, y, x + w, y + h)
        if not shape.buffer(-0.5).contains(r) or any(r.buffer(0.5).intersects(Polygon(q)) for q in regions):
            continue                                              # keep only exclusions strictly inside, apart
        regions.append([[x, y], [x + w, y], [x + w, y + h], [x, y + h]])
    mat = {"id": "stk", "name": "Generated stock", "category": "corrugated_cardboard", "length_mm": length,
           "width_mm": width, "thickness_mm": 4.0, "quantity": 1}
    if len(outline) > 4:
        mat["outline_mm"] = outline
    if regions:
        mat["damaged_mm"] = regions
    return mat


products = st.sampled_from([["divider"], ["stand"], ["divider", "stand"], ["stand", "divider"]])
modes = st.sampled_from(["given_order", "all_orders"])
DECOY = {"id": "decoy", "name": "Plywood decoy", "category": "plywood", "length_mm": 600, "width_mm": 400,
         "thickness_mm": 6.0, "quantity": 1}


def request(mat, names, mode="given_order", decoy=False):
    mats = [DECOY, mat] if decoy else [mat]          # decoy FIRST: first-fit reaches it before the real stock
    return client.post("/api/v2/allocation/plan", json={"materials": mats, "proposals": [PRODUCTS[n] for n in names],
                                                        "search": mode})


def material_of(mat):
    """The usable material of the ORIGINAL piece, built here from the request (not from the response)."""
    g = Polygon(mat["outline_mm"]) if "outline_mm" in mat else box(0, 0, mat["length_mm"], mat["width_mm"])
    for r in mat.get("damaged_mm", []):
        g = g.difference(Polygon(r))
    return g


def solid(placed):
    g = Polygon(placed["outline"])
    for c in placed.get("cutouts", []):
        g = g.difference(Polygon(c))
    return g


def in_root(g, piece):
    return affinity.translate(g, xoff=piece["origin_in_root_mm"][0], yoff=piece["origin_in_root_mm"][1])


def piece_poly(p):
    g = Polygon(p["outline_mm"]) if p["outline_mm"] else box(0, 0, p["length_mm"], p["width_mm"])
    for r in p["excluded_regions_mm"]:
        g = g.difference(Polygon(r))
    return g


def root_of(pieces, pid):
    while pieces[pid]["parent_id"] is not None:
        pid = pieces[pid]["parent_id"]
    return pid


@COMMON
@given(stock(), products, modes, st.booleans())
def test_every_plan_places_parts_only_on_real_material_with_margin_and_clearance(mat, names, mode, decoy):
    r = request(mat, names, mode, decoy)
    assert r.status_code == 200, r.text                                               # P1
    d = r.json()
    pieces = {p["id"]: p for p in d["pieces"]}
    for op in d["operations"]:                                                        # P8
        assert root_of(pieces, op["piece_id"]) == "stk", f"{op['id']} cut from {op['piece_id']}, not 4 mm corrugated stock"
    material = material_of(mat)
    forbidden = box(-1e4, -1e4, 1e4, 1e4).difference(material)                       # outside the piece, holes, damage
    parts = []
    for op in d["operations"]:
        for pl in op["placed"]:
            g = in_root(solid(pl), pieces[op["piece_id"]])
            parts.append((op["id"], pl["instance_id"], g))
            assert g.difference(material.buffer(EPS)).area < 1e-6, f"{op['id']}:{pl['instance_id']} is off the material"  # P2
            assert g.distance(forbidden) >= MARGIN - EPS, f"{op['id']}:{pl['instance_id']} is within {MARGIN} mm of an edge"  # P3
    for (oa, ia, ga), (ob, ib, gb) in itertools.combinations(parts, 2):
        assert ga.intersection(gb).area < 1e-6, f"{oa}:{ia} overlaps {ob}:{ib}"                       # P4
        assert ga.distance(gb) >= CLEARANCE - EPS, f"{oa}:{ia} and {ob}:{ib} are closer than {CLEARANCE} mm"
    assert d["check"]["passed"] is True, d["check"]["violations"]                                      # P6


@COMMON
@given(stock(), products, modes)
def test_every_remnant_is_real_material_never_cut_before_it_existed(mat, names, mode):
    d = request(mat, names, mode).json()
    pieces = {p["id"]: p for p in d["pieces"]}
    material = material_of(mat)
    ops = {op["id"]: op for op in d["operations"]}
    order = [op["id"] for op in d["operations"]]
    for p in d["pieces"]:
        if p["parent_id"] is None or root_of(pieces, p["id"]) != "stk":
            continue
        g = in_root(piece_poly(p), p)
        assert g.difference(material.buffer(EPS)).area < 1e-6, f"remnant {p['id']} is off the material"    # P5
        made_at = order.index(p["produced_by"])
        earlier = [in_root(solid(pl), pieces[ops[o]["piece_id"]]) for o in order[:made_at + 1] for pl in ops[o]["placed"]]
        if earlier:
            assert g.intersection(unary_union(earlier)).area < 1e-6, f"remnant {p['id']} overlaps a part already cut"


@settings(max_examples=6, deadline=None, derandomize=True, suppress_health_check=[HealthCheck.too_slow])
@given(stock(), products, modes)
def test_the_same_request_gives_the_same_plan(mat, names, mode):
    a, b = request(mat, names, mode).json(), request(mat, names, mode).json()                                      # P7
    for k in ("products", "pieces", "operations", "check", "summary"):
        assert a.get(k) == b.get(k), f"{k} differs between two identical requests"


def test_the_generator_produces_valid_inputs_the_properties_rely_on():
    """Guard for the generator itself: a hand-made L with one hole is accepted and its material area is exact."""
    mat = {"id": "stk", "name": "L", "category": "corrugated_cardboard", "length_mm": 420, "width_mm": 297,
           "thickness_mm": 4.0, "quantity": 1,
           "outline_mm": [[0, 0], [420, 0], [420, 150], [200, 150], [200, 297], [0, 297]],
           "damaged_mm": [[[30, 30], [60, 30], [60, 60], [30, 60]]]}
    assert abs(material_of(mat).area - (420 * 297 - 220 * 147 - 900)) < 1e-9          # 90300 mm2 = 903.0 cm2
    assert request(mat, ["divider"]).status_code == 200
