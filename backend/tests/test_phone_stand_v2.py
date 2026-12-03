"""
The phone stand written as an ordinary flat-sheet/2 proposal, compiled by the general compiler.

The point is to show the polygon support is general: the compiler has no phone-stand code (checked below), and the
phone stand still comes out as exactly the geometry in fabrication/parts.py, places the same way, and passes the same
assembly checks. Then the assembly checks are tested against independent results and against mutations whose overlap
volumes were worked out by hand.
"""
from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication")]

import parts as fab                                                    # noqa: E402  (fabrication/parts.py, unchanged)
from offcut.assembly import Prism, contact_graph, shared_volume          # noqa: E402
from offcut.compatibility import check_compatibility                     # noqa: E402
from offcut.models import MaterialIn, PlanSettings                        # noqa: E402
from offcut.placement_shape import place_design                           # noqa: E402
from offcut.proposal_schema_v2 import ProposalV2                          # noqa: E402
from offcut.proposals_v2 import compile_v2, instance_ids_v2               # noqa: E402
from offcut.stages import resolve_stage                                   # noqa: E402
from offcut.templates import PHONE_STAND, _phone_stand_assembly          # noqa: E402

from .geometry_oracles import grid_error_bound_for_box, grid_volume       # noqa: E402

DATA = Path(__file__).parent / "data" / "phone_stand.flat-sheet-2.json"
T = 4.0


def raw() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


def compiled(r=None):
    out = compile_v2(ProposalV2.model_validate(r or raw()), T)
    assert out.ok, [f.message for f in out.findings if f.severity == "error"]
    return out


def sheet(mid="m", length=300, width=200, t=4.0, qty=1):
    return MaterialIn(id=mid, name=f"Board {mid}", category="cardboard", length_mm=length, width_mm=width, thickness_mm=t, quantity=qty)


# --- no special case ---------------------------------------------------------------------------------

def test_the_compiler_contains_no_phone_stand_special_case():
    forbidden = [r"phone", r"\b[SBK]1\b", r"\bS2\b", r"75\.34", r"33\.4", r"SIDE_PANEL", r"CONNECTOR", r"37\.9", r"47\.9"]
    for name in ("assembly.py", "polygons.py", "proposal_schema_v2.py", "proposals_v2.py"):
        text = (_ROOT / "backend" / "offcut" / name).read_text(encoding="utf-8")
        for pattern in forbidden:
            hit = re.search(pattern, text, flags=re.IGNORECASE if pattern == "phone" else 0)
            assert hit is None, f"{name} mentions {pattern!r}: {text[max(0, hit.start() - 40):hit.end() + 40]!r}"


# --- geometry ---------------------------------------------------------------------------------------

def test_every_part_is_vertex_for_vertex_the_geometry_in_fabrication_parts():
    built = compiled().template.part_map()
    reference = {p.part_id: p for p in fab.all_parts()}
    assert set(built) == set(reference) == {"S1", "S2", "B1", "K1"}
    for pid, ref in reference.items():
        got = built[pid]
        assert len(got.perimeter) == len(ref.perimeter), pid
        for (gx, gy), (rx, ry) in zip(got.perimeter, ref.perimeter):
            assert (gx, gy) == pytest.approx((rx, ry), abs=1e-9), pid
        assert len(got.cutouts) == len(ref.cutouts), pid
        for g, r in zip(got.cutouts, ref.cutouts):
            assert (g.x_lo, g.x_hi, g.y_lo, g.y_hi) == pytest.approx((r.x_lo, r.x_hi, r.y_lo, r.y_hi), abs=1e-9), pid
        assert got.solid_area == pytest.approx(ref.solid_area, abs=1e-9), pid
        assert got.shapely_solid().symmetric_difference(ref.shapely_solid()).area == pytest.approx(0.0, abs=1e-9), pid


def test_the_slot_coordinates_are_the_ones_in_the_golden_geometry():
    """B-slot 37.9..42.1 x 0..12 and K-slot 0..12 x 47.9..52.1, from literal numbers, not from the fabrication constants."""
    s1 = compiled().template.part_map()["S1"]
    cuts = sorted((c.x_lo, c.x_hi, c.y_lo, c.y_hi) for c in s1.cutouts)
    assert cuts == pytest.approx([(0.0, 12.0, 47.9, 52.1), (37.9, 42.1, 0.0, 12.0)], abs=1e-9)
    assert (fab.SIDE_PANEL_BSLOT, fab.SIDE_PANEL_KSLOT) == ((37.9, 42.1, 0.0, 12.0), (0.0, 12.0, 47.9, 52.1))


def test_the_panel_is_concave_and_the_connector_is_concave():
    """Both outlines have reflex vertices, so this exercises more than convex shapes."""
    for pid in ("S1", "B1"):
        solid = compiled().template.part_map()[pid].shapely_solid()
        assert solid.convex_hull.area > solid.area + 1.0, pid


def test_the_assembly_equals_the_built_in_phone_stand_assembly():
    out = compiled().template
    assert tuple(out.assembly) == tuple(_phone_stand_assembly())
    assert out.thickness_mm == PHONE_STAND.thickness_mm == 4.0
    assert out.assembled_size_mm() == PHONE_STAND.assembled_size_mm()


# --- placement ---------------------------------------------------------------------------------------

def _placement_signature(result):
    d = result.model_dump(mode="json")
    d.pop("design_id")
    d.pop("message")
    return d


@pytest.mark.parametrize("label, sheets", [
    ("300 x 200", [sheet("a", 300, 200)]),
    ("190 x 110 (needs nesting by true outline)", [sheet("a", 190, 110)]),
    ("150 x 150 (only some parts fit)", [sheet("a", 150, 150)]),
    ("two small sheets", [sheet("a", 160, 120), sheet("b", 160, 120)]),
    ("3.8 mm board", [sheet("a", 300, 200, t=3.8)]),
])
def test_placement_is_identical_to_the_built_in_design(label, sheets):
    v2 = compiled().template
    settings = PlanSettings()
    a = place_design(PHONE_STAND, sheets, settings)
    b = place_design(v2, sheets, settings)
    assert _placement_signature(a) == _placement_signature(b), label
    assert a.status == b.status and a.success == b.success


def test_the_nesting_result_is_real_geometry_and_not_a_trivial_agreement():
    """Guard against two empty results agreeing: on 300 x 200 all four parts are placed, and on 190 x 110 the true-outline nesting fits."""
    v2 = compiled().template
    big = place_design(v2, [sheet("a", 300, 200)], PlanSettings())
    assert big.success and len(big.placed) == 4 and big.validation.passed
    nested = place_design(v2, [sheet("a", 190, 110)], PlanSettings())
    assert nested.success and len(nested.placed) == 4
    partial = place_design(v2, [sheet("a", 150, 150)], PlanSettings())
    assert not partial.success and 0 < len(partial.placed) < 4 and partial.status == "incomplete"


def test_compatibility_verdicts_match():
    v2 = compiled().template
    for sheets in ([sheet("a", 300, 200)], [sheet("a", 190, 110)], [sheet("a", 300, 200, t=6.0)], [sheet("a", 300, 200, t=3.0)]):
        a = check_compatibility(PHONE_STAND, sheets, PlanSettings())
        b = check_compatibility(v2, sheets, PlanSettings())
        assert a.verdict == b.verdict, sheets
        assert sorted(f.code for f in a.findings) == sorted(f.code for f in b.findings), sheets


# --- the whole ladder ---------------------------------------------------------------------------------

def test_the_phone_stand_passes_exactly_the_checks_that_exist_and_stops_at_layout_verified():
    out = compile_v2(ProposalV2.model_validate(raw()), T)
    assert out.checks_failed == set() and out.checks_passed == {"C1", "C2", "C3", "C5", "C7"}
    compat = check_compatibility(out.template, [sheet("a", 300, 200)], PlanSettings())
    assert compat.verdict in ("compatible", "compatible_with_warnings")
    passed = set(out.checks_passed) | {"C4", "C9"}
    stage = resolve_stage(passed)
    assert stage.stage == "layout_verified" and [c["check"] for c in stage.checks_not_run] == ["C6", "C8"]


# --- independent assembly evidence ----------------------------------------------------------------------

def _prisms(r=None):
    p = ProposalV2.model_validate(r or raw())
    parts = compile_v2(p, T)
    template = parts.template if parts.template else None
    assert template is not None, [f.message for f in parts.findings if f.severity == "error"]
    built = template.part_map()
    by = {a.instance: a for a in p.assembly}
    return {iid: Prism(iid, built[part.id].shapely_solid(), by[iid].u_axis, by[iid].v_axis, by[iid].n_axis,
                       by[iid].u_offset_mm, by[iid].v_offset_mm, by[iid].n_offset_mm, T)
            for part in p.parts for iid in instance_ids_v2(part)}


def _prisms_even_if_colliding(r):
    """Prisms for a mutated proposal, built straight from the built-in part geometry, so a collision does not hide them."""
    p = ProposalV2.model_validate(r)
    ref = {x.part_id: x for x in fab.all_parts()}
    by = {a.instance: a for a in p.assembly}
    return {iid: Prism(iid, ref[iid].shapely_solid(), by[iid].u_axis, by[iid].v_axis, by[iid].n_axis,
                       by[iid].u_offset_mm, by[iid].v_offset_mm, by[iid].n_offset_mm, T) for iid in ("S1", "S2", "B1", "K1")}


def test_no_pair_shares_volume_by_the_exact_method_the_point_counting_oracle_or_the_repository_s_own_check():
    prisms = _prisms()
    ids = list(prisms)
    for i in range(4):
        for j in range(i + 1, 4):
            a, b = prisms[ids[i]], prisms[ids[j]]
            assert shared_volume(a, b) == pytest.approx(0.0, abs=1e-9), (ids[i], ids[j])
            assert grid_volume(a, b, step=0.2) < 0.5, (ids[i], ids[j])
    # fabrication/validate_integration.py slices the assembled parts at z and measures cross-section areas: a third, older method
    import validate_integration as vi
    results, err = vi.fab_check_assembled_intersections()
    assert err is None and results
    assert not [r for r in results if r.positive_area], [(r.pair, r.z_sample, r.area) for r in results if r.positive_area]


def test_the_stand_is_one_connected_object_through_its_slots():
    g = contact_graph(list(_prisms().values()))
    assert not g.collisions and len(g.groups) == 1
    pairs = {frozenset(p) for p in g.touching_pairs}
    for panel in ("S1", "S2"):
        for rail in ("B1", "K1"):
            assert frozenset({panel, rail}) in pairs, f"{rail} should engage {panel}"


def test_moving_s2_two_millimetres_into_the_rails_shares_exactly_the_hand_computed_volume():
    """S2 at z 65..69 instead of 67..71. The rail bodies (z 4.2..66.8) now reach 1.8 mm into S2's material.

    B1: 1.8 (z) x 4 (x 38..42) x 12 (y 12..24) = 86.4 mm3. K1: 1.8 (z) x 12 (x 12..24) x 4 (y 48..52) = 86.4 mm3.
    Their tabs stay inside S2's slots, so nothing else overlaps.
    """
    r = raw()
    r["assembly"][1]["n_offset_mm"] = 65
    prisms = _prisms_even_if_colliding(r)
    assert shared_volume(prisms["S2"], prisms["B1"]) == pytest.approx(86.4, abs=1e-6)
    assert shared_volume(prisms["S2"], prisms["K1"]) == pytest.approx(86.4, abs=1e-6)
    assert shared_volume(prisms["S1"], prisms["B1"]) == pytest.approx(0.0, abs=1e-9)
    assert shared_volume(prisms["S1"], prisms["K1"]) == pytest.approx(0.0, abs=1e-9)
    assert shared_volume(prisms["B1"], prisms["K1"]) == pytest.approx(0.0, abs=1e-9)
    # the independent oracle, within its stated discretisation bound (each overlap is a 1.8 x 4 x 12 mm box)
    for step in (0.2, 0.1):
        bound = grid_error_bound_for_box((1.8, 4.0, 12.0), step)
        assert abs(grid_volume(prisms["S2"], prisms["B1"], step=step) - 86.4) <= bound, step
        assert abs(grid_volume(prisms["S2"], prisms["K1"], step=step) - 86.4) <= bound, step
    # and the compiler rejects it, naming the volumes
    out = compile_v2(ProposalV2.model_validate(r), T)
    assert not out.ok and out.checks_failed == {"C5"}
    hits = sorted((f.data["pieces"], f.measured) for f in out.findings if f.code == "ASSEMBLY_COLLISION")
    assert [h[0] for h in hits] == [["S2", "B1"], ["S2", "K1"]] or [sorted(h[0]) for h in hits] == [["B1", "S2"], ["K1", "S2"]]
    assert all(v == pytest.approx(86.4, abs=1e-4) for _, v in hits)


def test_moving_b1_one_millimetre_sideways_shares_exactly_the_hand_computed_volume():
    """B1 at x 39..43. Its bar now overhangs each B-slot (x 37.9..42.1) by 0.9 mm into the panel's material.

    0.9 (x 42.1..43) x 12 (y 0..12) x 4 (z, the panel thickness) = 43.2 mm3 against each panel.
    """
    r = raw()
    r["assembly"][2]["n_offset_mm"] = 39
    prisms = _prisms_even_if_colliding(r)
    assert shared_volume(prisms["B1"], prisms["S1"]) == pytest.approx(43.2, abs=1e-6)
    assert shared_volume(prisms["B1"], prisms["S2"]) == pytest.approx(43.2, abs=1e-6)
    # the point-counting oracle, within its stated discretisation bound, at three grid sizes. The overlap is a box
    # 0.9 x 12 x 4 mm, so a coarse grid is far off (a 0.2 mm cell is 22 % of the 0.9 mm side): the bound says by how much.
    for step in (0.2, 0.1, 0.05):
        bound = grid_error_bound_for_box((0.9, 12.0, 4.0), step)
        assert abs(grid_volume(prisms["B1"], prisms["S1"], step=step) - 43.2) <= bound, step
    assert grid_error_bound_for_box((0.9, 12.0, 4.0), 0.05) < 7.0          # the finest check is tight enough to mean something
    out = compile_v2(ProposalV2.model_validate(r), T)
    assert not out.ok and {f.code for f in out.findings if f.severity == "error"} == {"ASSEMBLY_COLLISION"}


def test_moving_k1_away_leaves_a_loose_piece():
    r = raw()
    r["assembly"][3]["n_offset_mm"] = 200
    out = compile_v2(ProposalV2.model_validate(r), T)
    assert not out.ok and out.checks_failed == {"C7"} and out.checks_passed == {"C1", "C2", "C3", "C5"}
    f = next(f for f in out.findings if f.code == "ASSEMBLY_DISCONNECTED")
    assert f.data["loose"] == ["K1"] and (f.measured, f.limit, f.unit) == (2, 1, "groups")


def test_a_tab_clearance_of_a_tenth_of_a_millimetre_is_not_a_collision():
    """The slots are 0.1 mm wider than the board on each side. 0.1 mm gaps are touching, not overlapping."""
    prisms = _prisms()
    assert shared_volume(prisms["B1"], prisms["S1"]) == 0.0
    for panel, rail in (("S1", "B1"), ("S2", "B1"), ("S1", "K1"), ("S2", "K1")):
        assert contact_graph([prisms[panel], prisms[rail]]).touching_pairs, (panel, rail)


def test_generality_other_concave_parts_compile_through_the_same_code():
    """An L-shaped bracket with a slot in its leg, and a comb, written from scratch. Nothing here is the phone stand."""
    def proposal(parts, assembly):
        return {"schema": "flat-sheet/2", "name": "Concave test", "purpose": "A concave part.", "stock_group": "G1",
                "parts": parts, "assembly": assembly}
    l_part = {"id": "L", "label": "L bracket", "outline_mm": [[0, 0], [60, 0], [60, 20], [20, 20], [20, 60], [0, 60]],
              "slots": [{"id": "s1", "edge": "v_min", "at_mm": 40, "depth_mm": 10}]}
    comb = {"id": "COMB", "label": "Comb", "outline_mm": [[0, 0], [60, 0], [60, 40], [50, 40], [50, 15], [40, 15], [40, 40],
                                                           [30, 40], [30, 15], [20, 15], [20, 40], [10, 40], [10, 15], [0, 15]]}
    out = compile_v2(ProposalV2.model_validate(proposal(
        [l_part, comb],
        [{"instance": "L", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 0},
         {"instance": "COMB", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 4}])), T)
    assert out.ok, [f.message for f in out.findings if f.severity == "error"]
    assert out.template.part_map()["L"].shapely_solid().area == pytest.approx(60 * 20 + 20 * 40 - 4.2 * 10, abs=1e-6)
