"""
flat-sheet/2 compiler: concave and invalid polygons, slots on concave outlines, numbers in every rejection, stage
bookkeeping, and the evaluator's handling of v2. Every expected number is worked out by hand in the comment beside it.
"""
from __future__ import annotations

import copy
import json
import random
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError
from shapely.geometry import Polygon

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication")]

from offcut.polygons import thin_features                   # noqa: E402
from offcut.proposal_eval import EvaluateRequest, evaluate_batch   # noqa: E402
from offcut.proposal_schema_v2 import ProposalV2             # noqa: E402
from offcut.proposals_v2 import canonical_design_id_v2, compile_v2  # noqa: E402
from offcut.stages import resolve_stage                      # noqa: E402

T = 4.0


def part(pid, outline, slots=(), **kw):
    """Slots without an id get s1, s2, ... in order (W1d: slots have ids and no width)."""
    slots = [s if "id" in s else {"id": f"s{i + 1}", **s} for i, s in enumerate(slots)]
    return {"id": pid, "label": pid, "outline_mm": [list(p) for p in outline], "slots": slots, **kw}


def slot(edge, at, depth):
    return {"edge": edge, "at_mm": at, "depth_mm": depth}


def proposal(parts, assembly=None, **kw):
    if assembly is None:
        assembly = [{"instance": p["id"], "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 4 * i}
                    for i, p in enumerate(parts)]
    return {"schema": "flat-sheet/2", "name": "Test", "purpose": "A test part.", "stock_group": "G1",
            "parts": parts, "assembly": assembly, **kw}


def compile_raw(raw, t=T):
    return compile_v2(ProposalV2.model_validate(raw), t)


def codes(out):
    return [f.code for f in out.findings if f.severity == "error"]


def one(out, code):
    hits = [f for f in out.findings if f.code == code]
    assert hits, codes(out)
    return hits[0]


L_SHAPE = [(0, 0), (60, 0), (60, 20), (20, 20), (20, 60), (0, 60)]           # area 60*20 + 20*40 = 2000
U_SHAPE = [(0, 0), (60, 0), (60, 60), (45, 60), (45, 12), (15, 12), (15, 60), (0, 60)]   # a 12 mm bridge at the bottom
RECT = [(0, 0), (100, 0), (100, 40), (0, 40)]


# --- valid concave parts --------------------------------------------------------------------------

def test_a_concave_l_compiles_with_its_exact_area():
    out = compile_raw(proposal([part("L", L_SHAPE)]))
    assert out.ok
    assert out.template.part_map()["L"].solid_area == pytest.approx(2000.0, abs=1e-9)


def test_a_slot_on_a_concave_outline_is_cut_where_the_outline_really_is():
    """Slot on the bottom edge of the L at x = 40, 10 deep: x 37.9..42.1, y 0..10, inside the 20 mm leg."""
    out = compile_raw(proposal([part("L", L_SHAPE, [slot("v_min", 40, 10)])]))
    assert out.ok, codes(out)
    c = out.template.part_map()["L"].cutouts[0]
    assert (c.x_lo, c.x_hi, c.y_lo, c.y_hi) == pytest.approx((37.9, 42.1, 0.0, 10.0), abs=1e-9)
    assert out.template.part_map()["L"].solid_area == pytest.approx(2000 - 4.2 * 10, abs=1e-9)


def test_clockwise_and_counter_clockwise_outlines_give_the_same_part():
    a = compile_raw(proposal([part("L", L_SHAPE, [slot("v_min", 40, 10)])]))
    b = compile_raw(proposal([part("L", list(reversed(L_SHAPE)), [slot("v_min", 40, 10)])]))
    assert a.ok and b.ok
    pa, pb = a.template.part_map()["L"], b.template.part_map()["L"]
    assert pa.shapely_solid().symmetric_difference(pb.shapely_solid()).area == pytest.approx(0.0, abs=1e-12)
    assert Polygon(pb.perimeter).exterior.is_ccw                # stored counter-clockwise either way


def test_slots_on_every_edge():
    raw = proposal([part("R", RECT, [slot("v_min", 30, 10), slot("v_max", 70, 10), slot("u_min", 20, 10), slot("u_max", 20, 10)])])
    out = compile_raw(raw)
    assert out.ok, codes(out)
    cuts = sorted((c.x_lo, c.x_hi, c.y_lo, c.y_hi) for c in out.template.part_map()["R"].cutouts)
    assert cuts == pytest.approx(sorted([
        (27.9, 32.1, 0.0, 10.0),        # v_min at 30
        (67.9, 72.1, 30.0, 40.0),       # v_max at 70
        (0.0, 10.0, 17.9, 22.1),        # u_min at 20
        (90.0, 100.0, 17.9, 22.1),      # u_max at 20
    ]), abs=1e-9)


# --- invalid polygons ----------------------------------------------------------------------------

def test_a_self_crossing_outline_is_refused_and_its_slots_are_not_examined():
    bow_tie = [(0, 0), (40, 40), (40, 0), (0, 40)]
    out = compile_raw(proposal([part("X", bow_tie, [slot("v_min", 20, 10)])]))
    f = one(out, "OUTLINE_SELF_INTERSECTS")
    assert (f.check, f.path) == ("C2", "/parts/0/outline_mm") and "Self-intersection" in f.data["reason"]
    assert not out.ok and "C2" in out.checks_failed
    assert "C3" not in out.checks_passed and "C3" not in out.checks_failed   # did not run, so neither passed nor failed
    assert "SLOT_MOUTH_NOT_ON_EDGE" not in codes(out)


def test_an_outline_that_touches_itself_at_a_point_is_refused():
    """A figure eight: two squares sharing the vertex (20, 20). Not a simple polygon."""
    pinched = [(0, 0), (20, 0), (20, 20), (40, 20), (40, 40), (20, 40), (20, 20), (0, 20)]
    out = compile_raw(proposal([part("P", pinched)]))
    assert "OUTLINE_SELF_INTERSECTS" in codes(out) or "OUTLINE_DUPLICATE_POINT" in codes(out)
    assert not out.ok and "C2" in out.checks_failed


def test_a_repeated_point_and_a_closing_repeat_are_refused_with_their_index():
    out = compile_raw(proposal([part("R", [(0, 0), (100, 0), (100, 0), (100, 40), (0, 40)])]))
    f = one(out, "OUTLINE_DUPLICATE_POINT")
    assert (f.path, f.measured) == ("/parts/0/outline_mm/1", 0.0)
    out = compile_raw(proposal([part("R", [(0, 0), (100, 0), (100, 40), (0, 40), (0, 0)])]))
    f = one(out, "OUTLINE_DUPLICATE_POINT")
    assert f.path == "/parts/0/outline_mm/4" and "do not close the ring" in f.message


def test_collinear_points_have_no_area():
    out = compile_raw(proposal([part("Z", [(0, 0), (50, 0), (100, 0)])]))
    f = one(out, "OUTLINE_NO_AREA")
    assert (f.check, f.measured, f.limit, f.unit) == ("C2", 0.0, 1.0, "mm²")


def test_a_part_too_small_or_too_large_is_refused_with_its_size():
    out = compile_raw(proposal([part("S", [(0, 0), (8, 0), (8, 30), (0, 30)])]))
    f = one(out, "DIMENSION_RANGE")
    assert (f.measured, f.limit, f.unit) == (8.0, 10.0, "mm")


def test_coordinates_outside_the_allowed_box_and_non_numbers_are_schema_errors():
    for bad in ([(-1, 0), (10, 0), (10, 10)], [(0, 0), (2001, 0), (0, 10)]):
        with pytest.raises(ValidationError, match="outside 0 to 2000"):
            ProposalV2.model_validate(proposal([part("A", bad)]))
    with pytest.raises(ValidationError):
        ProposalV2.model_validate(proposal([part("A", [(0, 0), (float("nan"), 0), (0, 10)])]))
    with pytest.raises(ValidationError):
        ProposalV2.model_validate(proposal([part("A", [(0, 0), (10, 0)])]))          # two points


def test_a_slot_that_cuts_a_part_in_two_is_refused():
    """The U has a 12 mm bridge between x 15 and 45. A 12 mm deep slot at x = 30 cuts straight through it."""
    out = compile_raw(proposal([part("U", U_SHAPE, [slot("v_min", 30, 12)])]))
    f = one(out, "SOLID_SPLIT_OR_HOLED")
    assert (f.check, f.measured, f.limit) == ("C2", 2, 1)
    # one millimetre shallower leaves a 1 mm bridge, which is too thin to cut rather than split
    out = compile_raw(proposal([part("U", U_SHAPE, [slot("v_min", 30, 11)])]))
    assert "SOLID_SPLIT_OR_HOLED" not in codes(out) and "FEATURE_TOO_THIN" in codes(out)


# --- minimum feature width ---------------------------------------------------------------------------

def test_a_thin_tab_is_refused_with_its_measured_width():
    """A 2 mm wide, 20 mm long tab on a 60 x 40 plate, with 4 mm material: the tab is half the minimum width."""
    tab = [(0, 0), (60, 0), (60, 40), (31, 40), (31, 60), (29, 60), (29, 40), (0, 40)]
    out = compile_raw(proposal([part("T", tab)]))
    f = one(out, "FEATURE_TOO_THIN")
    assert f.check == "C2" and f.limit == 4.0 and f.unit == "mm"
    assert f.measured == pytest.approx(2.0, abs=0.05)
    assert f.data["at"][0] == pytest.approx(30.0, abs=0.5) and 40 < f.data["at"][1] < 60


@pytest.mark.parametrize("width, thin", [(4.0, False), (4.2, False), (6.0, False), (3.99, True), (3.0, True), (1.0, True)])
def test_the_minimum_feature_boundary_is_exact(width, thin):
    half = width / 2
    tab = [(0, 0), (60, 0), (60, 40), (30 + half, 40), (30 + half, 70), (30 - half, 70), (30 - half, 40), (0, 40)]
    out = compile_raw(proposal([part("T", tab)]))
    assert ("FEATURE_TOO_THIN" in codes(out)) is thin, width


def test_wide_parts_with_sharp_but_ordinary_corners_are_not_flagged():
    """Square corners, a 45 degree chamfer and the 65 degree corner of a trapezoid are all ordinary features."""
    for outline in (RECT, [(0, 0), (80, 0), (80, 30), (50, 60), (0, 60)], [(0, 0), (100, 0), (70, 60), (30, 60)], L_SHAPE):
        assert thin_features(Polygon(outline), 4.0) == [], outline


def test_thin_feature_detection_against_an_inscribed_width_computed_by_hand():
    """A plate with three tabs of known widths 1, 2.5 and 3.5 mm. Each is found, and its width is measured."""
    # the outline in order: along the top from right to left, adding each tab
    top = [(100, 40)]
    for x, w in ((80, 3.5), (50, 2.5), (20, 1.0)):
        top += [(x + w / 2, 40), (x + w / 2, 70), (x - w / 2, 70), (x - w / 2, 40)]
    poly = Polygon([(0, 0), (100, 0)] + top + [(0, 40)])
    assert poly.is_valid
    found = thin_features(poly, 4.0)
    widths = sorted(round(f.width_mm, 1) for f in found)
    assert widths == [1.0, 2.5, 3.5]


# --- slots on concave outlines -----------------------------------------------------------------------

def test_a_slot_whose_mouth_is_not_on_the_outline_is_refused():
    """On the L, the top of the bounding box (y = 60) is outline only for x 0..20. A top slot at x = 40 opens into air."""
    out = compile_raw(proposal([part("L", L_SHAPE, [slot("v_max", 40, 10)])]))
    f = one(out, "SLOT_MOUTH_NOT_ON_EDGE")
    assert (f.check, f.path, f.unit) == ("C3", "/parts/0/slots/0/at_mm", "mm")
    assert f.measured == pytest.approx(4.2, abs=1e-6)          # all of the 4.2 mm opening is off the outline
    g = one(out, "SLOT_OUTSIDE_PART")
    assert g.measured == pytest.approx(4.2 * 10, abs=1e-6)     # and the whole 4.2 x 10 slot is in air


def test_a_slot_that_runs_past_a_slanted_edge_is_refused_with_the_area_outside():
    """Trapezoid (0,0) (100,0) (60,40) (0,40). Its right side is x = 100 - y. A bottom slot at x = 80, 20 deep spans
    x 77.9..82.1; it leaves the part where 100 - y < 82.1, that is y > 17.9. Outside area: the triangle with legs 2.1 and
    2.1 (y 17.9..20 against the 45 degree edge) is 0.5 x 2.1 x 2.1 = 2.205 mm2."""
    trap = [(0, 0), (100, 0), (60, 40), (0, 40)]
    out = compile_raw(proposal([part("T", trap, [slot("v_min", 80, 20)])]))
    f = one(out, "SLOT_OUTSIDE_PART")
    assert f.measured == pytest.approx(2.205, abs=1e-3)
    assert "SLOT_MOUTH_NOT_ON_EDGE" not in codes(out)          # the opening itself is on the bottom edge


def test_slot_depth_limits_use_the_extent_of_the_polygon():
    out = compile_raw(proposal([part("L", L_SHAPE, [slot("v_min", 40, 31)])]))      # extent 60: max 30
    f = one(out, "SLOT_DEPTH")
    assert (f.measured, f.limit) == (31, 30.0)
    out = compile_raw(proposal([part("L", L_SHAPE, [slot("v_min", 40, 7)])]))       # minimum 2 x 4 = 8
    assert one(out, "SLOT_DEPTH").limit == 8.0


def test_slot_margin_spacing_and_overlap():
    out = compile_raw(proposal([part("R", RECT, [slot("v_min", 6, 10)])]))         # 3.9 mm from the left end, 8 needed
    f = one(out, "SLOT_BOUNDS")
    assert (f.measured, f.limit) == (pytest.approx(3.9), 8.0)
    out = compile_raw(proposal([part("R", RECT, [slot("v_min", 40, 10), slot("v_min", 46, 10)])]))   # gap 1.8 mm
    f = one(out, "SLOT_SPACING")
    assert (f.measured, f.limit) == (pytest.approx(1.8), 8.0)
    out = compile_raw(proposal([part("R", RECT, [slot("v_min", 40, 10), slot("v_min", 42, 10)])]))   # overlap 2.2 x 10
    f = one(out, "SLOTS_OVERLAP")
    assert f.measured == pytest.approx(22.0, abs=1e-6) and f.unit == "mm²"


def test_slots_on_different_edges_that_meet_at_a_corner_overlap():
    """A bottom slot at x = 9 (6.9..11.1, y 0..10) and a left slot at y = 8 (x 0..10, 5.9..10.1) share 3.1 x 4.1."""
    out = compile_raw(proposal([part("R", [(0, 0), (100, 0), (100, 100), (0, 100)], [slot("v_min", 9, 10), slot("u_min", 8, 10)])]))
    f = one(out, "SLOTS_OVERLAP")
    assert f.measured == pytest.approx(3.1 * 4.1, abs=1e-6)                 # x 6.9..10, y 5.9..10 (the bottom slot's top)


@pytest.mark.parametrize("width", [4.2, "T", "t", 0, None])
def test_a_stated_slot_width_is_refused(width):
    """W1d (S2): the width is derived, never stated. W1c's literal "T" is refused like a number. ``None`` is the absent key."""
    raw = proposal([part("R", RECT, [{"edge": "v_min", "at_mm": 50, "width": width, "depth_mm": 10}])])
    if width is None:
        assert ProposalV2.model_validate(raw).parts[0].slots[0].width is None
        return
    with pytest.raises(ValidationError) as e:
        ProposalV2.model_validate(raw)
    errs = e.value.errors()
    assert [(x["type"], x["loc"]) for x in errs] == [("slot_width_not_allowed", ("parts", 0, "slots", 0, "width"))]
    assert "derived from the mating thickness" in errs[0]["msg"]


# --- fields that are planned are refused, not ignored ------------------------------------------------

@pytest.mark.parametrize("key, value, message", [
    # W1d: joints are implemented for notch and cross_lap only; any other type is refused, not ignored
    ("joints", [{"id": "j1", "type": "slot_interlock", "a": "R/s1", "b": "R/s2", "seat": "mutual_bottoms", "insert": "-z"}],
     "joint type 'slot_interlock' is not supported. Supported: notch, cross_lap"),
    # W1d: object_fits is implemented; any other kind is refused, not ignored
    ("functional_checks", [{"id": "f1", "kind": "shelf_load", "object": "book", "box_mm": [10, 10, 10], "at_mm": [0, 0, 0],
                            "up_axis": "+z", "support": "below"}],
     "functional check kind 'shelf_load' is not supported. Supported: object_fits"),
    ("thickness_mm", 4.0, "measured from the user's stock"),
    ("source", "gemini", "Extra inputs are not permitted"),
])
def test_planned_or_forbidden_top_level_fields_are_refused(key, value, message):
    raw = proposal([part("R", RECT)])
    raw[key] = value
    with pytest.raises(ValidationError, match=message):
        ProposalV2.model_validate(raw)


def test_holes_are_refused_until_they_are_implemented():
    with pytest.raises(ValidationError, match="interior holes are not supported yet"):
        ProposalV2.model_validate(proposal([part("R", RECT, holes=[{"x": 10, "y": 10, "w": 5, "h": 5}])]))


# --- thickness comes from the stock group ------------------------------------------------------------

def test_thickness_out_of_range_for_the_group():
    out = compile_raw(proposal([part("R", RECT)]), t=20.0)
    f = one(out, "THICKNESS_RANGE")
    assert (f.path, f.measured, f.limit) == ("/stock_group", 20.0, 12.0)
    assert out.checks_failed == {"C2"} and out.checks_passed == set()


def test_slot_width_follows_the_group_thickness():
    raw = proposal([part("R", RECT, [slot("v_min", 50, 15)])])     # 15 mm deep: at least 2 x 6 = 12 for the thickest board
    for t, w in ((3.0, 3.2), (4.0, 4.2), (6.0, 6.2)):
        out = compile_raw(raw, t)
        assert out.ok, (t, codes(out))
        c = out.template.part_map()["R"].cutouts[0]
        assert c.x_hi - c.x_lo == pytest.approx(w)
    # the same 15 mm slot is too shallow for 8 mm board, and the compiler says so
    f = one(compile_raw(raw, 8.0), "SLOT_DEPTH")
    assert (f.measured, f.limit) == (15, 16.0)


# --- IDs ----------------------------------------------------------------------------------------------

def test_ids_are_deterministic_namespaced_and_depend_on_thickness_and_clearance():
    p = ProposalV2.model_validate(proposal([part("R", RECT, [slot("v_min", 50, 10)])]))
    a = canonical_design_id_v2(p, 4.0)
    assert a == canonical_design_id_v2(ProposalV2.model_validate(proposal([part("R", RECT, [slot("v_min", 50, 10)])])), 4.0)
    assert a.startswith("imported:") and len(a) == len("imported:") + 16
    assert a != canonical_design_id_v2(p, 4.5) and a != canonical_design_id_v2(p, 4.0, clearance_mm=0.3)
    shuffled = proposal([part("R", RECT, [slot("v_min", 50, 10)])])
    shuffled = dict(reversed(list(shuffled.items())))
    assert canonical_design_id_v2(ProposalV2.model_validate(shuffled), 4.0) == a


# --- stage bookkeeping ---------------------------------------------------------------------------------

def test_checks_that_did_not_run_are_never_reported_as_passed():
    # invalid outline: C2 failed, C3 never ran, assembly never ran
    out = compile_raw(proposal([part("X", [(0, 0), (40, 40), (40, 0), (0, 40)])]))
    assert out.checks_failed == {"C2"} and out.checks_passed == {"C1"}
    stage = resolve_stage(out.checks_passed, out.checks_failed)
    assert stage.stage == "rejected"
    reasons = {c["check"]: c["reason"] for c in stage.checks_not_run}
    assert set(reasons) == {"C3", "C4", "C5", "C6", "C7", "C8", "C9"}
    # a slot problem: C3 failed, C2 did not finish (the cut solid was not examined)
    out = compile_raw(proposal([part("R", RECT, [slot("v_min", 6, 10)])]))
    assert out.checks_failed == {"C3"} and "C2" not in out.checks_passed


def test_a_valid_design_passes_exactly_the_implemented_compile_checks():
    a = {"id": "A", "label": "A", "outline_mm": [[0, 0], [100, 0], [100, 40], [0, 40]], "slots": [{"id": "s1", **slot("v_max", 50, 20)}]}
    b = {"id": "B", "label": "B", "outline_mm": [[0, 0], [100, 0], [100, 40], [0, 40]], "slots": [{"id": "s1", **slot("v_min", 50, 20)}]}
    raw = proposal([a, b], [{"instance": "A", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 48},
                            {"instance": "B", "u_axis": "z", "v_axis": "y", "n_axis": "x", "n_offset_mm": 48}])
    out = compile_raw(raw)
    assert out.ok and out.checks_passed == {"C1", "C2", "C3", "C5", "C7"} and out.checks_failed == set()
    assert "C4" not in out.checks_passed and "C9" not in out.checks_passed     # stock checks are not the compiler's


def test_the_compiler_is_deterministic():
    raw = proposal([part("L", L_SHAPE, [slot("v_min", 40, 10)])])
    a, b = compile_raw(raw), compile_raw(copy.deepcopy(raw))
    assert [f.to_json() for f in a.findings] == [f.to_json() for f in b.findings]
    assert a.template.id == b.template.id
    assert a.template.part_map()["L"].perimeter == b.template.part_map()["L"].perimeter


# --- random concave polygons -----------------------------------------------------------------------

def _star(rng, n, r_min, r_max):
    import math
    while True:
        angles = sorted(rng.uniform(0, 2 * math.pi) for _ in range(n))
        gaps = [b - a for a, b in zip(angles, angles[1:] + [angles[0] + 2 * math.pi])]
        if min(gaps) > 0.25 and max(gaps) < 2.5:
            break
    pts = [(math.cos(a) * r, math.sin(a) * r) for a, r in zip(angles, (rng.uniform(r_min, r_max) for _ in angles))]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return [(round(x - min(xs), 3), round(y - min(ys), 3)) for x, y in pts]


def test_random_concave_outlines_compile_to_their_own_area_or_say_why_not():
    rng = random.Random(4242)
    ok = refused = 0
    for _ in range(60):
        outline = _star(rng, rng.randint(5, 10), 25, 60)
        out = compile_raw(proposal([part("P", outline)]))
        if out.ok:
            assert out.template.part_map()["P"].solid_area == pytest.approx(Polygon(outline).area, abs=1e-6)
            ok += 1
        else:
            assert set(codes(out)) <= {"FEATURE_TOO_THIN", "DIMENSION_RANGE"}, codes(out)
            refused += 1
    assert ok >= 30, (ok, refused)


# --- the evaluator --------------------------------------------------------------------------------------

_CARD = [{"id": "c", "name": "Card", "category": "cardboard", "length_mm": 300, "width_mm": 200, "thickness_mm": 4.0,
          "quantity": 1}]


def _request(proposals):
    """Labels such as G1 are sent with the inventory revision they were read from (W1d design, 3.2)."""
    from offcut.models import MaterialIn
    from offcut.stock_groups import stock_groups
    rev = stock_groups([MaterialIn.model_validate(m) for m in _CARD]).inventory_revision
    return EvaluateRequest.model_validate({"materials": _CARD, "proposals": proposals,
                                           "compile_options": {"inventory_revision": rev}})


def test_the_server_derives_the_stock_groups_from_the_inventory():
    """Since W1c the evaluator accepts v2: G1 is the 4 mm card in the request, derived on the server."""
    from offcut.api import _detail
    out = evaluate_batch(_request([proposal([part("L", L_SHAPE)])]), _detail)
    from offcut.stock_groups import stock_class_id
    assert out["stock_groups"]["groups"] == [{
        "stock_class_id": stock_class_id("cardboard", 4.0), "label": "G1", "group": "G1", "category": "cardboard",
        "thickness_mm": 4.0, "process": {"kind": "knife", "slot_clearance_total_mm": 0.2, "slot_clearance_basis": "process_default"},
        "material_ids": ["c"], "pieces": 1, "thickness_provenance": "measured", "fit_clearance_ignored": []}]
    r = out["results"][0]
    assert r["schema"] == "flat-sheet/2" and r["status"] == "verified"
    assert r["compile_options"]["thickness_mm"] == 4.0 and r["compile_options"]["min_feature_mm"] == 4.0
    assert "provisional" in r["compile_options"]["min_feature_source"]


def test_v2_goes_through_the_whole_ladder_and_an_unknown_group_is_refused():
    from offcut.api import _detail
    a = {"id": "A", "label": "A", "outline_mm": [[0, 0], [100, 0], [100, 40], [0, 40]], "slots": [{"id": "s1", **slot("v_max", 50, 20)}]}
    b = {"id": "B", "label": "B", "outline_mm": [[0, 0], [100, 0], [100, 40], [0, 40]], "slots": [{"id": "s1", **slot("v_min", 50, 20)}]}
    raw = proposal([a, b], [{"instance": "A", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 48},
                            {"instance": "B", "u_axis": "z", "v_axis": "y", "n_axis": "x", "n_offset_mm": 48}])
    out = evaluate_batch(_request([raw, {**raw, "stock_group": "G7"}]), _detail)
    good, unknown = out["results"]
    assert good["status"] == "verified" and good["verification"]["stage"] == "layout_verified"
    assert [c["check"] for c in good["verification"]["checks_not_run"]] == ["C6", "C8"]
    assert good["design"]["source"] == "imported" and good["design_id"].startswith("imported:")
    assert unknown["status"] == "rejected" and unknown["findings"][0]["code"] == "STOCK_GROUP_UNKNOWN"
    assert unknown["findings"][0]["data"]["known"] == ["G1"]
