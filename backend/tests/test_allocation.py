"""
Shared-stock allocation and remnant lineage, through the real API with real geometry.

Every geometric assertion recomputes areas and overlaps with Shapely from the response coordinates. The independent
checker (``allocation_check.py``) is also attacked: corrupted copies of a valid plan must be reported.
"""
from __future__ import annotations

import copy
import itertools
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from shapely import affinity
from shapely.geometry import Polygon, box
from shapely.ops import unary_union
from starlette.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication")]

import main                                                       # noqa: E402
from offcut.allocation_check import check_allocation              # noqa: E402
from offcut.stock_groups import stock_class_id                    # noqa: E402

client = TestClient(main.app)
SC = stock_class_id("corrugated_cardboard", 4.0)
DIVIDER = json.loads((_ROOT / "prototype" / "pen-brush-divider" / "proposal.json").read_text(encoding="utf-8"))
STAND = json.loads((_ROOT / "backend" / "tests" / "data" / "phone_stand.flat-sheet-2.json").read_text(encoding="utf-8"))
STAND = {**STAND, "stock_group": SC}
DIVIDER_NET_AREA = 2 * (120 * 50 - 4.2 * 25)                      # 11790 mm2, from the proposal's numbers


def box_mat(mid="box", length=420, width=297, qty=1, category="corrugated_cardboard", thickness=4.0, **extra):
    return {"id": mid, "name": f"Piece {mid}", "category": category, "length_mm": length, "width_mm": width,
            "thickness_mm": thickness, "quantity": qty, **extra}


def plan(materials, proposals, **extra):
    r = client.post("/api/v2/allocation/plan", json={"materials": materials, "proposals": proposals, **extra})
    return r


def ok(materials, proposals, **extra):
    r = plan(materials, proposals, **extra)
    assert r.status_code == 200, r.text
    return r.json()


def solid(placed):
    g = Polygon(placed["outline"])
    for c in placed.get("cutouts", []):
        g = g.difference(Polygon(c))
    return g


def piece_poly(p):
    g = Polygon(p["outline_mm"]) if p["outline_mm"] else box(0, 0, p["length_mm"], p["width_mm"])
    for r in p["excluded_regions_mm"]:
        g = g.difference(Polygon(r))
    return g


def in_root(g, piece):
    return affinity.translate(g, xoff=piece["origin_in_root_mm"][0], yoff=piece["origin_in_root_mm"][1])


@pytest.fixture(scope="module")
def two_products():
    return ok([box_mat()], [DIVIDER, STAND])


# --- two products from one sheet, no material used twice ----------------------------------------------

def test_two_products_are_both_allocated_from_one_sheet(two_products):
    d = two_products
    assert [p["allocated"] for p in d["products"]] == [True, True]
    assert [p["verification"]["stage"] for p in d["products"]] == ["joints_verified", "layout_verified"]
    assert d["products"][0]["parts_placed"] == 2 and d["products"][1]["parts_placed"] == 4
    assert d["check"] == {"passed": True, "violations": [], "checks": d["check"]["checks"]}


def test_the_second_product_is_cut_from_a_remnant_of_the_first_not_from_the_original(two_products):
    d = two_products
    pieces = {p["id"]: p for p in d["pieces"]}
    first, second = d["products"][0], d["products"][1]
    assert first["piece_ids"] == ["box"] and second["piece_ids"] == ["box/op1.1"]
    rem = pieces["box/op1.1"]
    assert rem["parent_id"] == "box" and rem["produced_by"] == "op1" and rem["status"] == "consumed"
    assert rem["consumed_by"] == "op2" and pieces["box"]["status"] == "consumed" and pieces["box"]["consumed_by"] == "op1"
    assert "not measured" in rem["measurement_source"] and pieces["box"]["measurement_source"] == "user_entered"
    assert rem["category"] == "corrugated_cardboard" and rem["thickness_mm"] == 4.0


def test_no_two_parts_overlap_in_the_frame_of_the_original_piece(two_products):
    d = two_products
    pieces = {p["id"]: p for p in d["pieces"]}
    solids = [(op["id"], pl["instance_id"], in_root(solid(pl), pieces[op["piece_id"]])) for op in d["operations"] for pl in op["placed"]]
    assert len(solids) == 6
    for (oa, ia, ga), (ob, ib, gb) in itertools.combinations(solids, 2):
        assert ga.intersection(gb).area < 1e-6, f"{oa}:{ia} overlaps {ob}:{ib}"
        assert ga.distance(gb) >= 3.0 - 1e-3, "parts closer than the 3 mm cutting clearance"
    root = piece_poly(pieces["box"])
    assert unary_union([g for _, _, g in solids]).difference(root.buffer(1e-6)).area == 0


def test_area_accounting_matches_geometry_recomputed_here(two_products):
    d = two_products
    pieces = {p["id"]: p for p in d["pieces"]}
    op1 = next(o for o in d["operations"] if o["id"] == "op1")
    assert op1["parts_area_mm2"] == pytest.approx(DIVIDER_NET_AREA, abs=0.01)
    for op in d["operations"]:
        parts = sum(solid(pl).area for pl in op["placed"])
        rem = sum(pieces[r]["usable_area_mm2"] for r in op["remnant_ids"]) + sum(x["area_mm2"] for x in op["discarded"])
        assert op["parts_area_mm2"] == pytest.approx(parts, abs=0.01)
        assert op["usable_area_mm2"] == pytest.approx(op["parts_area_mm2"] + op["kerf_area_mm2"] + rem, abs=0.01)
        assert op["kerf_area_mm2"] > 0
    s = d["summary"][0]
    assert s["usable_area_mm2"] == 420 * 297
    available = sum(p["usable_area_mm2"] for p in d["pieces"] if p["status"] == "available")
    assert s["available_area_mm2"] == pytest.approx(available, abs=0.01)
    # parts + kerf of both operations + what is available never exceeds the original piece
    assert s["parts_area_mm2"] + s["kerf_area_mm2"] + s["available_area_mm2"] + s["ineligible_area_mm2"] == pytest.approx(420 * 297, abs=0.05)


def test_only_available_pieces_are_offered_as_unused_stock(two_products):
    d = two_products
    assert [u["id"] for u in d["unused_stock"]] == ["box/op2.1"]
    assert all(p["status"] != "available" for p in d["pieces"] if p["id"] in ("box", "box/op1.1"))


def test_a_remnant_is_derived_from_the_real_leftover_not_from_a_bounding_box(two_products):
    d = two_products
    pieces = {p["id"]: p for p in d["pieces"]}
    leftover = pieces["box/op2.1"]
    bbox_area = leftover["length_mm"] * leftover["width_mm"]
    assert leftover["usable_area_mm2"] < bbox_area            # an L-shaped or holed region, not a rectangle
    assert leftover["outline_mm"] is not None or leftover["excluded_regions_mm"]
    g = in_root(piece_poly(leftover), leftover)
    for op in d["operations"]:
        for pl in op["placed"]:
            assert g.intersection(in_root(solid(pl), pieces[op["piece_id"]])).area < 1e-6


# --- refusals: nothing is allocated twice, and nothing unverified is allocated -------------------------------

def test_a_second_product_that_does_not_fit_the_remaining_stock_is_reported_not_squeezed_in():
    d = ok([box_mat("small", 150, 130)], [DIVIDER, DIVIDER | {"name": "Second divider"}])
    a, b = d["products"]
    assert a["allocated"] is True and b["allocated"] is False
    assert "does not fit the remaining stock" in b["reason"]
    assert d["check"]["passed"] is True
    # the strips of the first divider are the only parts cut
    assert sum(len(o["placed"]) for o in d["operations"]) == 2
    assert d["products"][0]["piece_ids"] == ["small"] and b["piece_ids"] == []


def test_two_pieces_in_stock_give_each_product_its_own_physical_piece():
    d = ok([box_mat("small", 150, 130, qty=2)], [DIVIDER, DIVIDER | {"name": "Second divider"}])
    assert [p["allocated"] for p in d["products"]] == [True, True]
    assert {p["piece_ids"][0] for p in d["products"]} == {"small#1", "small#2"}
    assert d["check"]["passed"] is True


def test_a_proposal_that_fails_verification_is_never_allocated():
    bad = copy.deepcopy(DIVIDER)
    bad["name"] = "Divider with colliding strips (deliberately infeasible)"
    bad["assembly"][1]["n_offset_mm"] = 61.0
    d = ok([box_mat()], [bad, STAND])
    assert d["products"][0]["allocated"] is False and d["products"][0]["verification"]["stage"] == "compiled"
    assert "ASSEMBLY_COLLISION" in d["products"][0]["reason"]
    assert d["products"][0]["piece_ids"] == [] and d["products"][1]["allocated"] is True


def test_nothing_is_allocated_when_no_proposal_is_verified():
    bad = {"schema": "flat-sheet/2", "name": "Broken"}
    d = ok([box_mat()], [bad])
    # (changed 2026-12-03: the ledger of the user's untouched pieces is returned instead of an empty list)
    assert d["products"][0]["allocated"] is False and d["operations"] == []
    assert [(p["id"], p["status"]) for p in d["pieces"]] == [("box", "available")] and [u["id"] for u in d["unused_stock"]] == ["box"]


def test_a_design_is_never_cut_from_another_stock_class():
    d = ok([box_mat("ply", 420, 297, category="plywood", thickness=6.0), box_mat("card")], [DIVIDER])
    assert d["products"][0]["piece_ids"] == ["card"]
    ply = [p for p in d["pieces"] if p["id"] == "ply"][0]
    assert ply["status"] == "available"


def test_a_same_thickness_piece_of_another_category_is_not_used_even_when_it_comes_first():
    """The divider is bound to 4 mm corrugated cardboard. A larger 4 mm 'cardboard' piece listed first must stay untouched."""
    d = ok([box_mat("card", 420, 297, category="cardboard"), box_mat("corr", 150, 130)], [DIVIDER])
    assert d["products"][0]["allocated"] is True and d["products"][0]["piece_ids"] == ["corr"]
    assert {p["id"]: p["status"] for p in d["pieces"] if p["parent_id"] is None} == {"card": "available", "corr": "consumed"}
    assert d["check"]["passed"] is True


def test_stock_of_the_wrong_class_only_gives_no_allocation():
    d = ok([box_mat("card", category="cardboard")], [DIVIDER])
    assert d["products"][0]["allocated"] is False and d["operations"] == []


# --- irregular stock: excluded regions are respected and carried into remnants ---------------------------

def test_a_damaged_region_stays_out_of_every_part_and_every_remnant():
    damage = [[100, 100], [160, 100], [160, 160], [100, 160]]
    d = ok([box_mat("dam", 420, 297, damaged_mm=[damage])], [DIVIDER, STAND])
    assert [p["allocated"] for p in d["products"]] == [True, True]
    assert d["check"]["passed"] is True
    pieces = {p["id"]: p for p in d["pieces"]}
    bad = Polygon(damage)
    for op in d["operations"]:
        for pl in op["placed"]:
            assert in_root(solid(pl), pieces[op["piece_id"]]).intersection(bad).area == 0
    for p in d["pieces"]:
        if p["parent_id"] is not None:
            assert in_root(piece_poly(p), p).intersection(bad).area < 1e-6
    assert d["summary"][0]["usable_area_mm2"] == pytest.approx(420 * 297 - 3600, abs=0.01)


def test_a_remnant_that_does_not_start_at_the_origin_records_where_it_came_from():
    """A damaged strip splits a 300 x 130 sheet. The divider is cut from the left part; the right part is a separate remnant."""
    strip = [[200, 0], [210, 0], [210, 130], [200, 130]]
    d = ok([box_mat("split", 300, 130, damaged_mm=[strip])], [DIVIDER])
    assert d["products"][0]["allocated"] is True and d["check"]["passed"] is True
    right = [p for p in d["pieces"] if p["parent_id"] == "split" and p["origin_in_parent_mm"][0] >= 209.99]
    assert len(right) == 1, [p["id"] for p in d["pieces"]]
    r = right[0]
    assert r["origin_in_parent_mm"] == [210.0, 0.0] and r["origin_in_root_mm"] == [210.0, 0.0]
    assert (r["length_mm"], r["width_mm"]) == (90.0, 130.0) and r["usable_area_mm2"] == 90 * 130
    # its local frame starts at 0, and translating it by the recorded offset lands exactly on the right-hand material
    g = in_root(piece_poly(r), r)
    assert g.bounds == (210.0, 0.0, 300.0, 130.0)
    left = [p for p in d["pieces"] if p["parent_id"] == "split" and p is not r]
    assert all(in_root(piece_poly(p), p).intersection(Polygon(strip)).area == 0 for p in left)


def test_a_remnant_of_a_remnant_keeps_the_chain_back_to_the_original_piece():
    strip = [[200, 0], [210, 0], [210, 130], [200, 130]]
    d = ok([box_mat("split", 300, 130, damaged_mm=[strip])], [DIVIDER, DIVIDER | {"name": "Second divider"}])
    assert d["check"]["passed"] is True
    pieces = {p["id"]: p for p in d["pieces"]}
    for p in d["pieces"]:
        chain, cur = [], p
        while cur["parent_id"] is not None:
            chain.append(cur)
            cur = pieces[cur["parent_id"]]
        assert cur["id"] == p["root_id"] == "split"
        assert sum(c["origin_in_parent_mm"][0] for c in chain) == pytest.approx(p["origin_in_root_mm"][0], abs=1e-3)
        assert sum(c["origin_in_parent_mm"][1] for c in chain) == pytest.approx(p["origin_in_root_mm"][1], abs=1e-3)


def test_flute_direction_is_inherited_by_remnants():
    d = ok([box_mat("fl", flute_dir="length")], [DIVIDER, STAND])
    assert {p["flute_dir"] for p in d["pieces"]} == {"length"}


# --- the independent checker catches corruption --------------------------------------------------------------

def _parts(d):
    return d["pieces"], d["operations"], [box_mat()], d["settings"]["clearance_mm"]


def test_the_checker_accepts_the_real_plan(two_products):
    pieces, ops, inv, clr = _parts(two_products)
    assert check_allocation(inv, pieces, ops, clr) == []


def test_the_checker_reports_two_operations_cutting_the_same_material(two_products):
    pieces, ops, inv, clr = _parts(two_products)
    ops = copy.deepcopy(ops)
    ops[1]["piece_id"] = "box"                                   # the second product claims the original piece again
    v = check_allocation(inv, pieces, ops, clr)
    assert any(x.startswith("A3") and "is consumed by both op1 and op2" in x for x in v), v


def test_the_checker_reports_a_part_that_is_moved_onto_another(two_products):
    pieces, ops, inv, clr = _parts(two_products)
    ops = copy.deepcopy(ops)
    first = ops[0]["placed"][0]
    ops[0]["placed"][1] = copy.deepcopy(first) | {"instance_id": "CLONE"}
    v = check_allocation(inv, pieces, ops, clr)
    assert any(x.startswith("A5") and "CLONE" in x for x in v)


def test_the_checker_reports_a_part_outside_the_material(two_products):
    pieces, ops, inv, clr = _parts(two_products)
    ops = copy.deepcopy(ops)
    ops[0]["placed"][0]["outline"] = [[x + 500, y] for x, y in ops[0]["placed"][0]["outline"]]
    ops[0]["placed"][0]["cutouts"] = [[[x + 500, y] for x, y in c] for c in ops[0]["placed"][0]["cutouts"]]
    assert any(x.startswith("A4") for x in check_allocation(inv, pieces, ops, clr))


def test_the_checker_reports_a_consumed_parent_that_is_also_offered_as_available(two_products):
    pieces, ops, inv, clr = _parts(two_products)
    pieces = copy.deepcopy(pieces)
    for p in pieces:
        if p["id"] == "box":
            p["status"] = "available"
    v = check_allocation(inv, pieces, ops, clr)
    assert any(x.startswith("A3") for x in v) and any(x.startswith("A9") for x in v)


def test_the_checker_reports_a_remnant_whose_offset_is_wrong(two_products):
    pieces, ops, inv, clr = _parts(two_products)
    pieces = copy.deepcopy(pieces)
    for p in pieces:
        if p["id"] == "box/op1.1":
            p["origin_in_root_mm"] = [10.0, 0.0]
    assert any(x.startswith("A2") for x in check_allocation(inv, pieces, ops, clr))


def test_the_checker_reports_a_remnant_that_ignores_the_cutting_clearance(two_products):
    pieces, ops, inv, clr = _parts(two_products)
    v = check_allocation(inv, pieces, ops, 8.0)                    # claims an 8 mm clearance the plan did not keep
    assert any(x.startswith("A6") and "clearance" in x for x in v)


def test_the_checker_reports_a_root_that_is_not_the_users_piece(two_products):
    pieces, ops, _, clr = _parts(two_products)
    v = check_allocation([box_mat(length=500)], pieces, ops, clr)
    assert any(x.startswith("A1") for x in v)


def test_the_checker_reports_a_remnant_that_changed_thickness(two_products):
    pieces, ops, inv, clr = _parts(two_products)
    pieces = copy.deepcopy(pieces)
    next(p for p in pieces if p["id"] == "box/op1.1")["thickness_mm"] = 6.0
    assert any(x.startswith("A2") and "thickness_mm" in x for x in check_allocation(inv, pieces, ops, clr))


# --- search, determinism, fabrication hand-off, API errors ---------------------------------------------------

def test_every_order_is_reported_and_the_chosen_one_is_marked(two_products):
    rep = two_products["orders_evaluated"]
    assert len(rep) == 2 and sum(1 for r in rep if r["chosen"]) == 1
    assert {tuple(r["order"]) for r in rep} == {("Pen and brush cross divider", "Cardboard phone stand"),
                                                ("Cardboard phone stand", "Pen and brush cross divider")}
    best = max(rep, key=lambda r: (r["products_allocated"], r["eligible_remnant_area_mm2"]))
    assert next(r for r in rep if r["chosen"]) == best
    assert "not a proven optimum" in two_products["method"]
    assert any("optimality" in s for s in two_products["not_claimed"])


def test_three_products_evaluate_six_orders():
    third = DIVIDER | {"name": "Third divider"}
    d = ok([box_mat(qty=2)], [DIVIDER, DIVIDER | {"name": "Second divider"}, third])
    assert len(d["orders_evaluated"]) == 6 and d["check"]["passed"] is True


def test_the_same_request_gives_the_same_plan(two_products):
    again = ok([box_mat()], [DIVIDER, STAND])
    # the wall-clock time of the search is the one field that legitimately differs between runs
    for x in (again, two_products):
        x["search"].pop("seconds")
    assert json.dumps(again, sort_keys=True) == json.dumps(two_products, sort_keys=True)


def test_each_allocated_product_can_get_its_cutting_sheet_from_the_stock_it_was_allocated(two_products):
    d = two_products
    pieces = {p["id"]: p for p in d["pieces"]}
    for prod in d["products"]:
        r = client.post("/api/v2/sheet.svg?sheet=0", json=prod["sheet_request"])
        assert r.status_code == 200, r.text
        root = ET.fromstring(r.text.encode("utf-8"))
        used = pieces[prod["piece_ids"][0]]
        assert float(root.get("data-sheet-width")) == pytest.approx(used["length_mm"], abs=1e-3)
        assert float(root.get("data-sheet-height")) == pytest.approx(used["width_mm"], abs=1e-3)
        ids = {g.get("data-part-id") for g in root.iter("{http://www.w3.org/2000/svg}g") if g.get("data-part-id")}
        assert ids == {pl["part_id"] for op in d["operations"] if op["piece_id"] == used["id"] for pl in op["placed"]}


def test_unallocated_products_get_no_sheet_request():
    d = ok([box_mat("small", 150, 130)], [DIVIDER, DIVIDER | {"name": "Second divider"}])
    assert "sheet_request" in d["products"][0] and "sheet_request" not in d["products"][1]


def test_api_validation():
    assert plan([box_mat()], []).status_code == 422
    assert plan([box_mat()], [DIVIDER] * 5).status_code == 422
    assert plan([], [DIVIDER]).status_code == 422
    assert client.post("/api/v2/allocation/plan", content=b"not json").status_code == 400
    assert plan([box_mat()], [DIVIDER], surprise=1).status_code == 422
    r = plan([box_mat()], [DIVIDER], compile_options={"inventory_revision": "inv-000000000000"})
    assert r.status_code == 409


def test_no_stack_trace_or_internal_path_leaks_on_bad_input():
    r = plan([box_mat(thickness=-1)], [DIVIDER])
    assert r.status_code == 422 and "Traceback" not in r.text and "backend" not in r.text.replace("backend/", "")


# --- attacks on the checks added after the adversarial audit (2026-12-03) -----------------------------------

DAMAGE = [[100, 100], [160, 100], [160, 160], [100, 160]]


@pytest.fixture(scope="module")
def damaged_plan():
    inv = [box_mat("dam", 420, 297, damaged_mm=[DAMAGE])]
    return inv, ok(inv, [DIVIDER, STAND])


def test_the_checker_reports_a_root_whose_damage_was_silently_dropped(damaged_plan):
    inv, d = damaged_plan
    assert check_allocation(inv, d["pieces"], d["operations"], 3.0, edge_margin_mm=5.0) == []
    pieces = copy.deepcopy(d["pieces"])
    next(p for p in pieces if p["id"] == "dam")["excluded_regions_mm"] = []
    v = check_allocation(inv, pieces, d["operations"], 3.0, edge_margin_mm=5.0)
    assert any(x.startswith("A1") and "differs from inventory record" in x for x in v), v


def test_the_checker_reports_a_root_whose_outline_was_changed(damaged_plan):
    inv, d = damaged_plan
    pieces = copy.deepcopy(d["pieces"])
    next(p for p in pieces if p["id"] == "dam")["outline_mm"] = [[0, 0], [420, 0], [420, 200], [0, 200]]
    v = check_allocation(inv, pieces, d["operations"], 3.0, edge_margin_mm=5.0)
    assert any(x.startswith("A1") for x in v), v


def test_the_checker_reports_a_part_cut_too_close_to_the_material_edge(two_products):
    pieces, ops, inv, clr = _parts(two_products)
    assert check_allocation(inv, pieces, ops, clr, edge_margin_mm=5.0) == []
    ops = copy.deepcopy(ops)
    pl = ops[0]["placed"][0]
    dx = 1.0 - min(x for x, _ in pl["outline"])                      # now 1 mm from the left edge of the sheet
    pl["outline"] = [[x + dx, y] for x, y in pl["outline"]]
    pl["cutouts"] = [[[x + dx, y] for x, y in c] for c in pl["cutouts"]]
    v = check_allocation(inv, pieces, ops, clr, edge_margin_mm=5.0)
    assert any(x.startswith("A4") and "margin" in x for x in v), v
    assert not any("margin" in x for x in check_allocation(inv, pieces, ops, clr)), "without a margin given, only containment is checked"


def test_the_checker_reports_parts_of_different_operations_that_are_too_close(two_products):
    pieces, ops, inv, clr = _parts(two_products)
    ops = copy.deepcopy(ops)
    pl = copy.deepcopy(ops[0]["placed"][0])
    w = max(x for x, _ in pl["outline"]) - min(x for x, _ in pl["outline"])
    dx = w + 1.0                                                     # a copy of a part of op1, 1 mm beside it
    pl["instance_id"] = "NEAR"
    pl["outline"] = [[x + dx, y] for x, y in pl["outline"]]
    pl["cutouts"] = [[[x + dx, y] for x, y in c] for c in pl["cutouts"]]
    ops[1]["placed"].append(pl)
    v = check_allocation(inv, pieces, ops, clr, edge_margin_mm=5.0)
    assert any(x.startswith("A5") and "different operations" in x and "NEAR" in x for x in v), v


def test_the_api_passes_the_margin_so_a_real_plan_is_checked_against_it(damaged_plan):
    inv, d = damaged_plan
    assert d["check"]["passed"] is True and "A1 to A9" in d["check"]["checks"]
    # the plan keeps every part at least 5 mm from the damaged region, measured here directly
    pieces = {p["id"]: p for p in d["pieces"]}
    bad = Polygon(DAMAGE)
    for op in d["operations"]:
        for pl in op["placed"]:
            assert in_root(solid(pl), pieces[op["piece_id"]]).distance(bad) >= 5.0 - 1e-3


def test_search_modes_and_the_time_limit_are_reported_honestly():
    inv = [box_mat("small", 150, 130, qty=3)]
    props = [DIVIDER, DIVIDER | {"name": "Second"}, DIVIDER | {"name": "Third"}]
    full = ok(inv, props)
    assert full["search"]["mode"] == "all_orders" and full["search"]["orders_possible"] == 6 and full["search"]["orders_evaluated"] == 6
    assert full["search"]["stopped_by_time_limit"] is False and len(full["orders_evaluated"]) == 6
    one = ok(inv, props, search="given_order")
    assert one["search"]["orders_evaluated"] == 1 and len(one["orders_evaluated"]) == 1
    assert [o["order"] for o in one["orders_evaluated"]] == [["Pen and brush cross divider", "Second", "Third"]]
    assert plan(inv, props, search="best_possible").status_code == 422
    assert plan(inv, props, max_seconds=0).status_code == 422
    assert plan(inv, props, max_seconds=1000).status_code == 422


def test_the_time_limit_stops_the_search_but_always_evaluates_the_given_order(monkeypatch):
    import offcut.allocation as A
    ticks = iter(range(0, 10000, 100))                               # every clock read jumps 100 s
    monkeypatch.setattr(A.time, "monotonic", lambda: next(ticks))
    inv = [box_mat("small", 150, 130, qty=3)]
    props = [DIVIDER, DIVIDER | {"name": "Second"}, DIVIDER | {"name": "Third"}]
    d = ok(inv, props, max_seconds=5)
    assert d["search"]["stopped_by_time_limit"] is True and d["search"]["orders_evaluated"] == 1
    assert d["products"][0]["allocated"] is True and d["check"]["passed"] is True


def test_shared_prefix_work_does_not_change_the_answer():
    """Sharing the placement of common prefixes between orders must give exactly what evaluating each order alone gives."""
    import offcut.allocation as A
    from offcut.models import MaterialIn, PlanSettings
    inv = [MaterialIn(**box_mat("a", 420, 297)), MaterialIn(**box_mat("b", 200, 150, qty=2))]
    d = ok([m.model_dump(mode="json") for m in inv], [DIVIDER, STAND, DIVIDER | {"name": "Third"}], search="all_orders")
    by_order = {tuple(o["order"]): (o["products_allocated"], o["eligible_remnant_area_mm2"]) for o in d["orders_evaluated"]}
    for order, got in by_order.items():
        alone = ok([m.model_dump(mode="json") for m in inv],
                   [{"Pen and brush cross divider": DIVIDER, "Cardboard phone stand": STAND, "Third": DIVIDER | {"name": "Third"}}[n] for n in order],
                   search="given_order")["orders_evaluated"][0]
        assert (alone["products_allocated"], alone["eligible_remnant_area_mm2"]) == pytest.approx(got, abs=1e-6), order

def test_the_downloaded_sheet_has_exactly_the_coordinates_of_the_allocation(two_products):
    """The sheet route re-places the design on the pieces named in sheet_request. It must land every part where the plan says."""
    d = two_products
    pieces = {p["id"]: p for p in d["pieces"]}
    for prod in d["products"]:
        r = client.post("/api/v2/sheet.svg?sheet=0", json=prod["sheet_request"])
        assert r.status_code == 200
        root = ET.fromstring(r.text.encode("utf-8"))
        sheet_h = float(root.get("data-sheet-height"))
        piece = pieces[prod["piece_ids"][0]]
        planned = {pl["part_id"]: pl for op in d["operations"] if op["piece_id"] == piece["id"] for pl in op["placed"]}
        for g in root.iter("{http://www.w3.org/2000/svg}g"):
            pid = g.get("data-part-id")
            if not pid:
                continue
            def ring(p):
                return Polygon([(x, sheet_h - y) for x, y in (tuple(map(float, xy.split(","))) for xy in p.get("points").split())])   # SVG y points down
            polys = g.findall("{http://www.w3.org/2000/svg}polygon")
            cut = ring(next(p for p in polys if p.get("class") == "cut"))
            cutouts = [ring(p) for p in polys if p.get("class") == "cutout"]
            assert cut.symmetric_difference(Polygon(planned[pid]["outline"])).area < 0.01, (prod["label"], pid)
            want = [Polygon(c) for c in planned[pid]["cutouts"]]
            assert len(cutouts) == len(want) and all(any(a.symmetric_difference(b).area < 0.01 for b in want) for a in cutouts), (prod["label"], pid)
    assert all(p["sheet_request"]["settings"] == d["settings"] for p in d["products"])

# --- successive reuse across SEPARATE plans (the way the web app does it) ---------------------------------------

def remnant_as_material(piece: dict, new_id: str) -> dict:
    """What the web app sends for a saved remnant: its own geometry in its own frame, nothing from the engine's ledger."""
    m = {"id": new_id, "name": f"saved {new_id}", "category": piece["category"], "length_mm": piece["length_mm"], "width_mm": piece["width_mm"],
         "thickness_mm": piece["thickness_mm"], "quantity": 1}
    if piece["outline_mm"]:
        m["outline_mm"] = piece["outline_mm"]
    if piece["excluded_regions_mm"]:
        m["damaged_mm"] = piece["excluded_regions_mm"]
    if piece["flute_dir"]:
        m["flute_dir"] = piece["flute_dir"]
    return m


def test_original_stock_to_product_a_to_remnant_to_product_b_to_remnant_to_product_c_across_three_plans():
    damage = [[300, 200], [340, 200], [340, 240], [300, 240]]
    original = box_mat("orig", 420, 297, damaged_mm=[damage], flute_dir="length")
    usable_root = box(0, 0, 420, 297).difference(Polygon(damage))
    third = DIVIDER | {"name": "Third divider"}

    # plan 1: product A on the original sheet; its leftover becomes saved remnants
    p1 = ok([original], [DIVIDER], search="given_order")
    assert p1["check"]["passed"] and p1["products"][0]["allocated"]
    leaves1 = [p for p in p1["pieces"] if p["parent_id"] and p["status"] == "available"]
    assert leaves1, "plan 1 left usable material"
    parts_root = [(f"plan1:{pl['instance_id']}", solid(pl)) for op in p1["operations"] for pl in op["placed"]]   # the original is the root: frame = original frame

    # plan 2: product B on the saved remnant only (the original is no longer offered). Remnants keep their place in the original frame.
    saved1 = {f"RMN-p1-{i}": (remnant_as_material(p, f"RMN-p1-{i}"), p["origin_in_root_mm"]) for i, p in enumerate(leaves1)}
    big1 = max(saved1.items(), key=lambda kv: kv[1][0]["length_mm"] * kv[1][0]["width_mm"])
    p2 = ok([big1[1][0]], [STAND], search="given_order")
    assert p2["check"]["passed"] and p2["products"][0]["allocated"], p2["products"][0]["reason"]
    off1 = big1[1][1]
    for op in p2["operations"]:
        src = next(p for p in p2["pieces"] if p["id"] == op["piece_id"])
        dx, dy = off1[0] + src["origin_in_root_mm"][0], off1[1] + src["origin_in_root_mm"][1]
        parts_root += [(f"plan2:{pl['instance_id']}", affinity.translate(solid(pl), xoff=dx, yoff=dy)) for pl in op["placed"]]
    leaves2 = [p for p in p2["pieces"] if p["parent_id"] and p["status"] == "available"]
    assert leaves2, "plan 2 left usable material"

    # plan 3: product C on a remnant of the remnant
    big2 = max(leaves2, key=lambda p: p["usable_area_mm2"])
    p3 = ok([remnant_as_material(big2, "RMN-p2-0")], [third], search="given_order")
    assert p3["check"]["passed"] and p3["products"][0]["allocated"], p3["products"][0]["reason"]
    off2 = (off1[0] + big2["origin_in_root_mm"][0], off1[1] + big2["origin_in_root_mm"][1])
    for op in p3["operations"]:
        src = next(p for p in p3["pieces"] if p["id"] == op["piece_id"])
        dx, dy = off2[0] + src["origin_in_root_mm"][0], off2[1] + src["origin_in_root_mm"][1]
        parts_root += [(f"plan3:{pl['instance_id']}", affinity.translate(solid(pl), xoff=dx, yoff=dy)) for pl in op["placed"]]

    # the claim: in the ORIGINAL sheet's frame, every part of every plan is on real material, clear of the damage and of every other part
    assert len(parts_root) == 2 + 4 + 2
    for name, g in parts_root:
        assert g.difference(usable_root.buffer(1e-3)).area == 0, f"{name} is not on real material"
        assert g.distance(Polygon(damage)) >= 5.0 - 1e-3, f"{name} is closer than the margin to the damage"
    for (na, ga), (nb, gb) in itertools.combinations(parts_root, 2):
        assert ga.intersection(gb).area < 1e-6, f"{na} overlaps {nb}"
        assert ga.distance(gb) >= 3.0 - 1e-3, f"{na} and {nb} are closer than the clearance"
    # nothing counted twice: what plan 2 and plan 3 used was a remnant of the plan before, never the original sheet
    assert p2["products"][0]["piece_ids"] == [big1[0]] and p3["products"][0]["piece_ids"] == ["RMN-p2-0"]
    # and the grain was carried through every step
    assert {p["flute_dir"] for plan in (p1, p2, p3) for p in plan["pieces"]} == {"length"}