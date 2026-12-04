"""One product cut from several pieces: per-part ``sources`` in flat-sheet/2, the placer honouring them, and the independent
validator re-checking them (SOURCE_MATCH) from the output coordinates.

Everything runs through the real compiler, placer, validator and allocation engine. Nothing is mocked and no AI reply is used:
the proposals are the repository's sample divider (written during development with the Kiro coding assistant) and small
variations of it, with hand-worked geometry in the comments.

The divider has two 120 x 50 mm panels, each with one 4.2 x 25 mm slot, so each panel's solid area is 6000 - 105 = 5895 mm2.
A 140 x 70 mm piece leaves 130 x 60 mm inside the 5 mm edge margin: one panel fits (at 5, 5), two never do
(stacked they need 50 + 3 + 50 = 103 mm, side by side 243 mm).
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest
from shapely.geometry import Polygon, box
from starlette.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication")]

import main                                                       # noqa: E402
from offcut.ai_api import piece_use                               # noqa: E402
from offcut.ai_discovery import response_schema_v3, system_prompt_v3  # noqa: E402
from offcut.models import PlanSettings                            # noqa: E402
from offcut.placement_shape import _placed_from, orient           # noqa: E402
from offcut.proposal_schema_v2 import ProposalV2                  # noqa: E402
from offcut.proposals_v2 import compile_v2                        # noqa: E402
from offcut.stock_groups import stock_class_id                    # noqa: E402
from offcut.validation import validate_layout                     # noqa: E402

client = TestClient(main.app)
SC = stock_class_id("corrugated_cardboard", 4.0)
DIVIDER = json.loads((_ROOT / "prototype" / "pen-brush-divider" / "proposal.json").read_text(encoding="utf-8"))
PANEL_AREA = 120 * 50 - 4.2 * 25                                  # 5895 mm2
A, B, C = "SCR-AAAAAA#1", "SCR-BBBBBB#1", "SCR-CCCCCC#1"
REM = "RMN-0000000000000a"
# A saved remnant: an L, 200 x 150 bounding box, whose upright leg holds an excluded region (the hole it inherited)
REM_OUTLINE = [[0, 0], [200, 0], [200, 70], [70, 70], [70, 150], [0, 150]]
REM_HOLE = [[20, 90], [50, 90], [50, 130], [20, 130]]


def mat(mid, w=140, h=70, t=4.0, category="corrugated_cardboard", **kw):
    return {"id": mid, "name": mid, "category": category, "length_mm": w, "width_mm": h, "thickness_mm": t, "quantity": 1, **kw}


def remnant():
    return mat(REM, 200, 150, outline_mm=REM_OUTLINE, damaged_mm=[REM_HOLE])


def divider(src_a=None, src_b=None):
    p = copy.deepcopy(DIVIDER)
    if src_a is not None:
        p["parts"][0]["sources"] = src_a
    if src_b is not None:
        p["parts"][1]["sources"] = src_b
    return p


def strips(qty, sources):
    """One part kind, ``qty`` flat 120 x 50 strips stacked into a pad, every copy from one of ``sources``."""
    return {"schema": "flat-sheet/2", "name": "Strip pad", "purpose": "A stacked pad of strips.", "stock_group": SC,
            "parts": [{"id": "STRIP", "label": "Strip", "quantity": qty, "outline_mm": [[0, 0], [120, 0], [120, 50], [0, 50]],
                       "sources": sources}],
            "assembly": [{"instance": f"STRIP#{n}", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 4.0 * (n - 1)}
                         for n in range(1, qty + 1)]}


def evaluate(proposal, materials):
    r = client.post("/api/v2/proposals/evaluate", json={"proposals": [proposal], "materials": materials})
    assert r.status_code == 200, r.text
    return r.json()["results"][0]


def solid(pl):
    g = Polygon(pl["outline"])
    for c in pl.get("cutouts", []):
        g = g.difference(Polygon(c))
    return g


def usable(m, margin=5.0):
    """The region a part may occupy: the real outline shrunk by the margin, minus every excluded region grown by it."""
    outline = Polygon(m["outline_mm"]) if m.get("outline_mm") else box(0, 0, m["length_mm"], m["width_mm"])
    g = outline.buffer(-margin, join_style=2)
    for d in m.get("damaged_mm", []):
        g = g.difference(Polygon(d).buffer(margin, join_style=2))
    return g


def where(result):
    """instance id -> (material id the engine put it on, its real solid)."""
    pl = result["compatibility"]["placement"]
    sheet = {s["index"]: s for s in pl["sheets"]}
    return {p["instance_id"]: (sheet[p["sheet_index"]]["material_id"], solid(p)) for p in pl["placed"]}


def checks(result):
    return {c["id"]: c for c in result["compatibility"]["placement"]["validation"]["checks"]}


def errors(result):
    return [f["code"] for f in result["findings"] if f["severity"] == "error"]


# --- 1. one product from two separate cardboard pieces --------------------------------------------------

def test_one_product_from_two_cardboard_pieces_each_part_on_its_declared_piece():
    mats = [mat(A), mat(B)]
    r = evaluate(divider([A], [B]), mats)
    assert r["status"] == "verified" and r["verification"]["stage"] == "joints_verified", errors(r)
    got = where(r)
    assert {k: v[0] for k, v in got.items()} == {"PANEL_A": A, "PANEL_B": B}
    for iid, (mid, g) in got.items():
        assert g.area == pytest.approx(PANEL_AREA, abs=1e-6)
        assert usable(next(m for m in mats if m["id"] == mid)).buffer(1e-6).contains(g)
        assert g.bounds == pytest.approx((5.0, 5.0, 125.0, 55.0), abs=1e-6)     # lowest, leftmost: the margin corner
    c = checks(r)
    assert c["SOURCE_MATCH"]["passed"] and c["COMPLETENESS"]["passed"] and c["CONTAINMENT"]["passed"]
    sheets = r["compatibility"]["placement"]["sheets"]
    assert [(s["material_id"], s["parts_placed"]) for s in sheets] == [(A, 1), (B, 1)]
    assert sum(s["part_area_mm2"] for s in sheets) == pytest.approx(2 * PANEL_AREA, abs=0.01)


def test_the_declared_sources_are_obeyed_even_when_the_engine_would_choose_differently():
    # three pieces; the proposal binds panel A to C and panel B to A; B is left unused
    r = evaluate(divider([C], [A]), [mat(A), mat(B), mat(C)])
    assert r["status"] == "verified", errors(r)
    assert {k: v[0] for k, v in where(r).items()} == {"PANEL_A": C, "PANEL_B": A}
    used = {s["material_id"] for s in r["compatibility"]["placement"]["sheets"] if s["parts_placed"]}
    assert used == {A, C}


def test_without_sources_the_design_id_is_unchanged_and_the_engine_still_spreads_the_parts():
    plain = evaluate(divider(), [mat(A), mat(B)])
    bound = evaluate(divider([A], [B]), [mat(A), mat(B)])
    assert plain["status"] == "verified" and "SOURCE_MATCH" not in checks(plain)
    assert plain["design_id"] != bound["design_id"]                # sources are part of what was checked
    again = evaluate(copy.deepcopy(DIVIDER), [mat(A), mat(B)])
    assert again["design_id"] == plain["design_id"]
    assert sorted(v[0] for v in where(plain).values()) == [A, B]


# --- 2. an original scrap piece and a saved remnant -----------------------------------------------------

def test_one_product_from_an_original_piece_and_a_saved_remnant_with_its_real_outline_and_hole():
    mats = [mat(A), remnant()]
    r = evaluate(divider([A], [REM]), mats)
    assert r["status"] == "verified", errors(r)
    got = where(r)
    assert got["PANEL_A"][0] == A and got["PANEL_B"][0] == REM
    rem_ok = usable(remnant())
    g = got["PANEL_B"][1]
    assert rem_ok.buffer(1e-6).contains(g)
    assert g.intersection(Polygon(REM_HOLE)).area == 0
    assert g.distance(Polygon(REM_HOLE)) >= 5.0 - 1e-6
    # the 120 x 50 panel can only lie in the 200 x 70 foot of the L (the leg is 70 wide, 60 inside the margins)
    assert g.bounds[3] <= 65.0 + 1e-6


def test_production_plan_cuts_one_product_from_both_pieces_and_keeps_each_piece_lineage():
    r = client.post("/api/v2/allocation/plan", json={"materials": [mat(A), remnant(), mat(C)], "proposals": [divider([A], [REM])],
                                                     "search": "given_order"})
    assert r.status_code == 200, r.text
    d = r.json()
    prod = d["products"][0]
    assert prod["allocated"] is True and sorted(prod["piece_ids"]) == sorted([A, REM])
    assert d["check"]["passed"] is True
    ops = {o["piece_id"]: o for o in d["operations"]}
    assert set(ops) == {A, REM}
    assert [p["instance_id"] for p in ops[A]["placed"]] == ["PANEL_A"] and [p["instance_id"] for p in ops[REM]["placed"]] == ["PANEL_B"]
    status = {p["id"]: p["status"] for p in d["pieces"] if p["parent_id"] is None}
    assert status == {A: "consumed", REM: "consumed", C: "available"}            # the unused piece stays stock
    for leftover in (p for p in d["pieces"] if p["parent_id"] is not None):
        assert leftover["parent_id"] in (A, REM)                                  # every leftover names the piece it came from


# --- 3. several pieces of the same material -------------------------------------------------------------

def test_three_copies_of_one_component_from_three_pieces_of_the_same_material():
    mats = [mat(A), mat(B), mat(C)]
    r = evaluate(strips(3, [A, B, C]), mats)
    assert r["status"] == "verified", errors(r)
    got = where(r)
    assert sorted(v[0] for v in got.values()) == [A, B, C]                       # one copy on each piece, none twice
    assert all(v[1].area == pytest.approx(120 * 50, abs=1e-6) for v in got.values())
    assert checks(r)["SOURCE_MATCH"]["passed"]


# --- 4. more material than the selection holds ----------------------------------------------------------

def test_a_product_that_needs_more_pieces_than_were_chosen_is_not_verified():
    r = evaluate(strips(4, [A, B, C]), [mat(A), mat(B), mat(C)])
    assert r["status"] == "rejected" and r["failed_at"] == "material"
    assert r["verification"]["stage"] not in ("layout_verified", "joints_verified")
    assert "C9" in r["verification"]["failed_checks"]
    assert any(f["code"] == "QUANTITY_INSUFFICIENT" for f in r["findings"]), [f["code"] for f in r["findings"]]


def test_a_part_bound_to_one_piece_cannot_borrow_another_even_when_it_would_fit():
    # both panels bound to A, which holds only one; B is free and would hold the other, but is not a declared source
    r = evaluate(divider([A], [A]), [mat(A), mat(B)])
    assert r["status"] == "rejected" and r["failed_at"] == "material"
    assert "C9" in r["verification"]["failed_checks"]


# --- 5. mixed materials ---------------------------------------------------------------------------------

def test_a_mixed_material_product_is_refused_because_no_joining_method_is_validated():
    ply = "SCR-PLYWOD#1"
    r = evaluate(divider([A], [ply]), [mat(A), mat(ply, t=6.0, category="plywood")])
    assert r["status"] == "rejected" and r["failed_at"] == "material"
    f = next(f for f in r["findings"] if f["code"] == "SOURCE_CLASS_MISMATCH")
    assert f["part_id"] == "PANEL_B" and "no joining method" in f["message"]
    assert r["compatibility"] is None                                            # nothing was placed


# --- 6. consumed stock ----------------------------------------------------------------------------------

def test_a_source_that_is_not_in_the_available_stock_is_refused():
    # the client never sends a piece cut by a saved plan; a proposal that names one is refused, not placed elsewhere
    r = evaluate(divider([A], [B]), [mat(A)])
    assert r["status"] == "rejected" and errors(r) == ["SOURCE_UNKNOWN"]
    assert r["compatibility"] is None


# --- 7. holes and damaged regions -----------------------------------------------------------------------

def test_a_component_that_could_only_lie_across_a_damaged_region_is_not_placed():
    damaged = mat(A, damaged_mm=[[[60, 20], [80, 20], [80, 50], [60, 50]]])    # in the middle of the only position
    r = evaluate(divider([A], [B]), [damaged, mat(B)])
    assert r["status"] == "rejected" and r["failed_at"] == "material"
    assert "C9" in r["verification"]["failed_checks"]


def _compiled_divider(src_a, src_b):
    return compile_v2(ProposalV2.model_validate(divider(src_a, src_b)), 4.0, stock_class_id=SC).template


def _forged(template, instance, x, y, sheet_index):
    """A placement record written by hand (not by the placer), with the part's true geometry at rotation 0."""
    part = dict(template.instances())[instance]
    return _placed_from(instance, part, orient(part, 0), sheet_index, x, y)


def test_the_validator_independently_refuses_a_forged_layout_over_a_hole_and_on_an_undeclared_piece():
    t = _compiled_divider([A], [B])
    parts = dict(t.instances())
    hole = [(60.0, 20.0), (80.0, 20.0), (80.0, 50.0), (60.0, 50.0)]
    sheets = [(140.0, 70.0, None, [hole], None), (140.0, 70.0, None, [], None)]
    sources = {iid: frozenset(t.part_sources[p.part_id]) for iid, p in parts.items()}
    # PANEL_A at (5, 5) on A covers the damaged region; PANEL_B at (5, 5) on A instead of its declared piece B
    placed = [_forged(t, "PANEL_A", 5.0, 5.0, 0), _forged(t, "PANEL_B", 5.0, 5.0, 0)]
    rep = validate_layout(parts, placed, [], sheets, PlanSettings(), sheet_material_ids=[A, B], sources=sources)
    bad = {c.id: c for c in rep.checks if not c.passed}
    assert not rep.passed
    assert "PANEL_A" in bad["CONTAINMENT"].detail
    assert "PANEL_B is on SCR-AAAAAA#1" in bad["SOURCE_MATCH"].detail
    assert "NO_OVERLAP" in bad                                                   # both forged at the same spot
    # the same parts where they belong pass every check
    ok = [_forged(t, "PANEL_A", 5.0, 5.0, 0), _forged(t, "PANEL_B", 5.0, 5.0, 1)]
    clean = [(140.0, 70.0, None, [], None), (140.0, 70.0, None, [], None)]
    assert validate_layout(parts, ok, [], clean, PlanSettings(), sheet_material_ids=[A, B], sources=sources).passed


def test_the_validator_refuses_sources_without_material_ids():
    t = _compiled_divider([A], [B])
    parts = dict(t.instances())
    with pytest.raises(ValueError):
        validate_layout(parts, [], list(parts), [(140.0, 70.0, None, [], None)], PlanSettings(), sources={"PANEL_A": frozenset({A})})


# --- 8. every part fits, the product is not verified as assembled --------------------------------------

def test_parts_that_all_fit_but_whose_joint_fails_stop_at_layout_verified():
    p = divider([A], [B])
    p["joints"][0]["insert"] = "+y"                 # panel A cannot be lowered onto panel B from this side: the slots face away
    r = evaluate(p, [mat(A), mat(B)])
    # each component is valid and placed on its own piece, and the layout passes the independent validator ...
    assert r["compatibility"]["placement"]["validation"]["passed"] is True
    assert {k: v[0] for k, v in where(r).items()} == {"PANEL_A": A, "PANEL_B": B}
    # ... but the declared joint fails, so the product is never labelled as having verified joints
    assert r["joints"]["status"] == "failed"
    assert r["verification"]["stage"] == "layout_verified" and r["verification"]["label"] == "Layout verified"
    assert "C6" in r["verification"]["failed_checks"]


def test_parts_that_all_fit_with_no_declared_joint_are_never_labelled_joints_verified():
    p = divider([A], [B])
    del p["joints"]
    r = evaluate(p, [mat(A), mat(B)])
    assert r["status"] == "verified" and r["verification"]["stage"] == "layout_verified"
    assert r["joints"]["status"] == "not_declared"


# --- the AI contract ------------------------------------------------------------------------------------

def test_discover_v3_asks_for_sources_per_part_from_the_inventory_only():
    schema = response_schema_v3([A, B], [SC], 3)
    part = schema["properties"]["concepts"]["items"]["properties"]["proposal"]["properties"]["parts"]["items"]
    assert "sources" in part["required"] and part["properties"]["sources"]["items"]["enum"] == [A, B]
    assert "Never name a piece of another class" in system_prompt_v3(3)


def test_the_models_named_pieces_are_compared_with_the_pieces_the_layout_used():
    r = evaluate(divider([A], [B]), [mat(A), mat(B), mat(C)])
    use = piece_use([A, C], r)
    assert use == {"declared": [A, C], "used": [A, B], "declared_not_used": [C], "used_not_declared": [B]}
    rejected = evaluate(divider([A], [A]), [mat(A), mat(B)])
    assert piece_use([A], rejected)["used"] is None                               # nothing verified, nothing claimed
