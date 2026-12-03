"""W1d milestone 2: joint engagement (C6), notch and cross-lap.

Test-plan IDs (N-a ... X8, Q1, Q2) are from .kiro/specs/proposal-pipeline/w1d-design.md section 8. The fixtures are built
here from polygons, independently of the compiler, and every expected number is worked out by hand in the comment next to
it. End-to-end cases at the bottom run the same geometry through the compiler and the API.

Common values: thickness 4.0 mm, slot width 4.2 mm (4.0 + 0.2 total clearance), seat tolerance 0.5 mm.
"""
from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from shapely.geometry import Polygon, box
from starlette.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "backend"))
sys.path.insert(0, str(_ROOT / "fabrication"))

import main                                                      # noqa: E402
import offcut.joints as J                                        # noqa: E402
from offcut.assembly import COLLISION_VOLUME_MM3, Prism, shared_volume  # noqa: E402
from offcut.joints import Face, Member, Slot, make_slot          # noqa: E402
from offcut.proposal_schema_v2 import ProposalV2                 # noqa: E402
from offcut.proposals_v2 import compile_v2                       # noqa: E402
from offcut.stock_groups import stock_class_id                   # noqa: E402

client = TestClient(main.app)
T = 4.0
W = 4.2
SC = stock_class_id("corrugated_cardboard", 4.0)


# --- fixture builders (no compiler) ----------------------------------------------------------------

def member(iid, outline, axes, offsets, slots=(), t=T):
    """A member from its outline in part coordinates, with slots (edge, at, width, depth) cut from it."""
    poly = Polygon(outline)
    frame = (*axes, *offsets, t)
    bare = Member(iid, Prism(iid, poly, *frame), Prism(f"{iid} outline", poly, *frame))
    cut = [make_slot(f"{iid}/s{k + 1}", bare, *s) for k, s in enumerate(slots)]
    solid = poly
    for s in cut:
        solid = solid.difference(s.void.solid)
    m = Member(iid, Prism(iid, solid, *frame), bare.outline)
    return m, [make_slot(s.ref, m, s.edge, *_spec(slots[k])) for k, s in enumerate(cut)]


def _spec(s):
    return s[1:]


def joint(**kw):
    return SimpleNamespace(**kw)


def run(declared, members, slots):
    return J.evaluate_joints(declared, {m.iid: m for m in members}, {s.ref: s for s in slots})


def codes(rec):
    return [f["code"] for f in rec["findings"]]


def rule(rec, name):
    return next(r for r in rec["rules"] if r["rule"] == name)


RECT_100x60 = [(0, 0), (100, 0), (100, 60), (0, 60)]


# --- notch fixture ---------------------------------------------------------------------------------
# Host H lies flat: u = x, v = y, n = z, z in [0, 4]. Slot s1 on v_max at x = 50, depth 20: x in [47.9, 52.1], y in [40, 60].
# Guest G stands in the slot: u = y, v = z, n = x. Its thickness x in [48 + dx, 52 + dx] is centred in the 4.2 mm slot when
# dx = 0. Its outline is y in [40 + dy, 40 + dy + length], z in [-10, 14], so it spans the host's 4 mm thickness.
# It slides in along -y, from the open end of the slot (the mouth faces +y).

def notch(dy=0.0, dx=0.0, length=60.0, guest_outline=None, slot_width=W, guest_axes=("y", "z", "x")):
    host, (s,) = member("H", RECT_100x60, ("x", "y", "z"), (0, 0, 0), [("v_max", 50, slot_width, 20)])
    outline = guest_outline or [(0, 0), (length, 0), (length, 24), (0, 24)]
    if guest_axes == ("y", "z", "x"):
        offsets = (40 + dy, -10, 48 + dx)
    else:
        offsets = (48 + dx, 40 + dy, -10)
    guest, _ = member("G", outline, guest_axes, offsets)
    return host, s, guest


def notch_result(insert="-y", **kw):
    host, s, guest = notch(**kw)
    return run([joint(id="j1", type="notch", host="H/s1", guest="G", insert=insert)], [host, guest], [s])["joints"][0]


def test_na_a_seated_guest_passes_with_the_hand_computed_seat():
    r = notch_result()
    assert r["passed"] is True and codes(r) == []
    seat = r["seat"]
    # reference: the slot bottom y = 40, outward normal +y (toward the mouth); bottom region 4.2 (x) by 4.0 (host thickness)
    assert seat["reference"]["plane"] == "y = 40" and seat["reference"]["normal"] == "+y"
    # the guest's face at y = 40 faces -y and covers x in [48, 52] by z in [-10, 14]: overlap 4.0 x 4.0 = 16 mm²
    assert seat["g_min_mm"] == 0.0 and seat["contact_area_mm2"] == pytest.approx(16.0, abs=1e-9)
    assert rule(r, "N4 engagement")["measured"] == pytest.approx(4 * 20 * 4, abs=1e-6)   # 4 wide, 20 deep, 4 thick
    assert rule(r, "N1 play")["measured"] == pytest.approx(0.2, abs=1e-12)
    ins = r["insertion"]
    # pairwise: the guest's lowest y is 40, the host's highest 60: it starts 60 - 40 + 1 = 21 mm out
    assert ins["pairwise"]["insert"]["start_distance_mm"] == pytest.approx(21.0)
    assert ins["pairwise"]["insert"]["passed"] and ins["scene"]["insert"]["passed"]


@pytest.mark.parametrize("dy, ok", [(0.3, True), (0.5, True), (0.5001, False)])
def test_nb_seat_gap_boundary(dy, ok):
    r = notch_result(dy=dy)
    assert r["seat"]["g_min_mm"] == pytest.approx(dy, abs=1e-12)
    assert ("SEAT_GAP" in codes(r)) is (not ok)
    if not ok:
        f = next(f for f in r["findings"] if f["code"] == "SEAT_GAP")
        assert (f["measured"], f["limit"], f["unit"]) == (pytest.approx(0.5001, abs=1e-12), 0.5, "mm")


def test_nc_penetration_fails_c6_although_c5_would_pass():
    r = notch_result(dy=-0.01)
    assert r["seat"]["g_min_mm"] == pytest.approx(-0.01, abs=1e-12) and "SEAT_GAP" in codes(r)
    # 4.0 (x) x 4.0 (z, host thickness) x 0.01 (y, below the slot bottom) = 0.16 mm³: below C5's 1 mm³, above C6's 1e-6
    v = rule(r, "N2 interference")["measured"]
    assert v == pytest.approx(0.16, abs=1e-9) and v < COLLISION_VOLUME_MM3 and "JOINT_INTERFERENCE" in codes(r)


def test_nd_a_slanted_bearing_edge_never_seats():
    """The guest's leading edge is slanted (it rises 2 mm over 24 mm): no guest face is parallel to the slot bottom."""
    slanted = [(0, 0), (60, 0), (60, 24), (2, 24)]          # edge from (0, 0) to (2, 24): about 4.8 degrees off
    r = notch_result(guest_outline=slanted)
    assert r["seat"]["code"] == "SEAT_NO_BEARING_FACE" and "SEAT_NO_BEARING_FACE" in codes(r)


@pytest.mark.parametrize("dx, ok, outside", [(0.1, True, 0.0), (0.2, False, 0.1 * 20 * 4)])
def test_ne_offset_across_the_slot(dx, ok, outside):
    """4.0 mm guest in a 4.2 mm slot: 0.1 mm free each side. At 0.1 it touches the wall; at 0.2 it is 0.1 mm into the host
    over the 20 mm depth and the 4 mm thickness: 8 mm³."""
    r = notch_result(dx=dx)
    assert rule(r, "N3 occupancy")["measured"] == pytest.approx(outside, abs=1e-6)
    assert rule(r, "N2 interference")["measured"] == pytest.approx(outside, abs=1e-6)
    assert r["passed"] is ok


def test_nf_a_guest_far_from_the_slot_is_not_engaged():
    r = notch_result(dy=30.0)                                # y in [70, 130]: beyond the host's y = 60
    assert "JOINT_NOT_ENGAGED" in codes(r) and rule(r, "N4 engagement")["measured"] == 0.0
    assert rule(r, "N2 interference")["passed"] and rule(r, "N3 occupancy")["passed"]


def test_ng_host_edge_seat_has_zero_area_under_the_common_rule():
    """Why host_edge is deferred (design 4.4): the host edge beside the mouth and the guest's facing side do not overlap."""
    host_edge = Face("H", "y", 60.0, +1, box(0, 0, 47.9, 4).union(box(52.1, 0, 100, 4)), "host edge")   # (x, z)
    guest_side = Face("G", "y", 60.0, -1, box(48, -10, 52, 14), "guest side")
    assert J.seat_rule(host_edge, [guest_side])["code"] == "SEAT_NO_BEARING_FACE"
    no_play_edge = Face("H", "y", 60.0, +1, box(0, 0, 48, 4).union(box(52, 0, 100, 4)), "host edge, play 0")
    assert J.seat_rule(no_play_edge, [guest_side])["code"] == "SEAT_NO_BEARING_FACE"   # a line, area 0


def test_nh_an_insertion_path_through_another_feature_of_the_host_is_blocked():
    """The host has an arm over the slot's mouth (x in [40, 90], y in [70, 74]). The guest (y in [40, 65]) is clear of it
    where it sits, but sliding in from +y it passes through the arm: x 4 (its thickness) x y 4 x z 4 (host) = 64 mm³."""
    outline = Polygon([(0, 0), (100, 0), (100, 74), (40, 74), (40, 70), (90, 70), (90, 60), (0, 60)])
    frame = ("x", "y", "z", 0, 0, 0, T)
    void = Prism("H/s1 void", box(47.9, 40, 52.1, 60), *frame)
    host = Member("H", Prism("H", outline.difference(void.solid), *frame), Prism("H outline", outline, *frame))
    s = Slot("H/s1", "H", "v_max", W, 20, void, 40.0)
    guest, _ = member("G", [(0, 0), (25, 0), (25, 24), (0, 24)], ("y", "z", "x"), (40, -10, 48))
    r = run([joint(id="j1", type="notch", host="H/s1", guest="G", insert="-y")], [host, guest], [s])["joints"][0]
    assert rule(r, "N2 interference")["passed"]                                       # nothing collides where it sits
    pair = r["insertion"]["pairwise"]["insert"]
    assert pair["start_distance_mm"] == pytest.approx(74 - 40 + 1)
    assert [(b["instance"], round(b["swept_mm3"], 6)) for b in pair["blocked_by"]] == [("H", 64.0)]
    assert "INSERTION_BLOCKED_PAIRWISE" in codes(r) and r["passed"] is False


def test_notch_inserted_from_the_wrong_side_fails_mouth_and_volume():
    """insert = +y: the guest would come from below and pass through the host under the slot: 4 x 40 x 4 = 640 mm³."""
    r = notch_result(insert="+y")
    pair = r["insertion"]["pairwise"]["insert"]
    assert pair["mouth_ok"] is False and pair["blocked_by"][0]["swept_mm3"] == pytest.approx(640.0, abs=1e-6)
    assert {"INSERTION_MOUTH", "INSERTION_BLOCKED_PAIRWISE"} <= set(codes(r))
    assert r["insertion"]["scene"]["insert"]["passed"] is False                     # invariant: pairwise fail => scene fail


@pytest.mark.parametrize("width, ok", [(4.0, True), (4.5, True), (4.5001, False), (3.9999, False)])
def test_n1_play_boundaries(width, ok):
    r = notch_result(slot_width=width)
    play = rule(r, "N1 play")
    assert play["measured"] == pytest.approx(width - 4.0, abs=1e-12) and play["passed"] is ok


def test_n0_a_guest_lying_the_wrong_way_fails_orientation():
    r = notch_result(guest_axes=("x", "y", "z"), guest_outline=[(0, 0), (4, 0), (4, 60), (0, 60)])
    assert "JOINT_ORIENTATION" in codes(r)


# --- cross-lap fixture -----------------------------------------------------------------------------
# A stands in the x-z plane (u = x, v = z, n = y, y in [48, 52]); its slot s1 opens downward (v_min) at x = 50, 30 deep.
# B stands in the y-z plane (u = y, v = z, n = x, x in [48, 52]); its slot s1 opens upward (v_max) at y = 50, 30 deep.
# insert = -z: A comes down from above; B, in the opposite direction, comes up from below.

def cross(a_dz=0.0, b_outline=None, b_slot=("v_max", 50, W, 30)):
    a, (sa,) = member("A", RECT_100x60, ("x", "z", "y"), (0, a_dz, 48), [("v_min", 50, W, 30)])
    b, (sb,) = member("B", b_outline or RECT_100x60, ("y", "z", "x"), (0, 0, 48), [b_slot])
    return a, sa, b, sb


def flat(iid, z):
    m, _ = member(iid, [(0, 0), (100, 0), (100, 100), (0, 100)], ("x", "y", "z"), (0, 0, z))
    return m


def cross_result(insert="-z", extra=(), **kw):
    a, sa, b, sb = cross(**kw)
    out = run([joint(id="j1", type="cross_lap", a="A/s1", b="B/s1", insert=insert)], [a, b, *extra], [sa, sb])
    return out, out["joints"][0]


def ins(r, scope, name):
    return r["insertion"][scope][name]


def test_x1_matched_slots_pass_all_four_insertion_checks_and_the_seat():
    out, r = cross_result()
    assert out["status"] == "verified" and r["passed"] and codes(r) == []
    for scope in ("pairwise", "scene"):
        for name in ("insert_a", "insert_b"):
            assert ins(r, scope, name)["passed"] and ins(r, scope, name)["blocked_by"] == []
    assert (ins(r, "pairwise", "insert_a")["direction"], ins(r, "pairwise", "insert_b")["direction"]) == ("-z", "+z")
    seat = r["seat"]
    # A's slot bottom at z = 30, normal -z; B's at z = 30, normal +z. g = s (c_b - c_a) = -1 x 0 = 0.
    # Overlap: x in A's slot [47.9, 52.1] and B's thickness [48, 52]; y in A's thickness [48, 52] and B's slot: 4 x 4
    assert seat["reference"] == {"owner": "A", "plane": "z = 30", "normal": "-z", "face": "bottom of A/s1"}
    assert seat["g_min_mm"] == 0.0 and seat["contact_area_mm2"] == pytest.approx(16.0, abs=1e-9)
    # B inside A's slot: x 4 x y 4 x z 30 = 480 mm³, and the same for A in B's slot
    assert [r_["measured"] for r_ in r["rules"] if r_["rule"] == "N4 engagement"] == [pytest.approx(480.0, abs=1e-6)] * 2
    assert out["assembly_sequence"]["status"] == "not_checked" and "No assembly order was searched" in out["assembly_sequence"]["reason"]


def test_x2_a_raised_5_mm_fails_the_seat_only():
    """A's slot bottom at z = 35, B's at z = 30: g = -1 x (30 - 35) = 5."""
    _, r = cross_result(a_dz=5.0)
    assert r["seat"]["g_min_mm"] == pytest.approx(5.0, abs=1e-12)
    f = next(f for f in r["findings"] if f["code"] == "SEAT_GAP")
    assert (f["measured"], f["limit"]) == (pytest.approx(5.0), 0.5)
    assert codes(r) == ["SEAT_GAP"] and rule(r, "N2 interference")["measured"] == 0.0
    assert all(ins(r, s, n)["passed"] for s in ("pairwise", "scene") for n in ("insert_a", "insert_b"))


def test_x3_asymmetric_pairwise_one_direction_passes_the_other_fails_and_the_joint_fails():
    """B's outline has an open notch from the top (y in [47.9, 52.1], z in [30, 60]) drawn into the polygon, so A passes
    through it. B's declared slot s1 is a different one: on u_max at z = 10, 5 deep, opening toward +y, not +z."""
    b_outline = [(0, 0), (100, 0), (100, 60), (52.1, 60), (52.1, 30), (47.9, 30), (47.9, 60), (0, 60)]
    out, r = cross_result(b_outline=b_outline, b_slot=("u_max", 10, W, 5))
    assert ins(r, "pairwise", "insert_a")["passed"] is True
    pb = ins(r, "pairwise", "insert_b")
    assert pb["passed"] is False and pb["mouth_ok"] is False and pb["volume_ok"] is True
    assert ins(r, "scene", "insert_a")["volume_ok"] and ins(r, "scene", "insert_b")["volume_ok"]     # 0 mm³ both ways
    assert {"INSERTION_MOUTH", "JOINT_NOT_ENGAGED", "SEAT_NOT_COMPUTED"} <= set(codes(r))
    mouth = next(f for f in r["findings"] if f["code"] == "INSERTION_MOUTH")
    assert mouth["data"]["check_name"] == "insert_b" and mouth["data"]["slot"] == "B/s1"
    assert r["seat"]["status"] == "not_computed"
    assert r["passed"] is False and out["status"] == "failed"


def test_x4_a_lid_blocks_one_scene_direction_and_the_joint_fails():
    """LID lies flat at z in [60, 64]. A comes from above through it: footprint x 100 x y 4 = 400 mm², A reaches z = 60 at
    every x, so the sweep covers the lid's 4 mm: 1600 mm³. B comes from below and only touches the lid (0 mm³)."""
    out, r = cross_result(extra=[flat("LID", 60.0)])
    assert ins(r, "pairwise", "insert_a")["passed"] and ins(r, "pairwise", "insert_b")["passed"]
    sa, sb = ins(r, "scene", "insert_a"), ins(r, "scene", "insert_b")
    assert sa["obstacles"] == ["B", "LID"] and sb["obstacles"] == ["A", "LID"]          # everything but the mover
    assert sa["start_distance_mm"] == pytest.approx(64 - 0 + 1)                          # clear of the lid's top
    assert [(b["instance"], round(b["swept_mm3"], 6)) for b in sa["blocked_by"]] == [("LID", 1600.0)]
    assert sb["passed"] and sb["blocked_by"] == []
    assert codes(r) == ["INSERTION_BLOCKED_SCENE"] and r["passed"] is False and out["status"] == "failed"
    assert "INSERTION_INCONSISTENT" not in codes(r)                                    # differing directions are expected


def test_x4b_a_piece_far_out_on_the_path_blocks_although_nothing_collides_in_place():
    """Acceptance condition 1: the sweep runs from fully outside every other piece to the final pose. FAR sits at
    z in [300, 304], 240 mm above everything; A must start above it (s = 304 + 1) and so passes through it: 1600 mm³.
    A piece beside the path (x in [200, 300]) does not block."""
    far = flat("FAR", 300.0)
    beside, _ = member("BESIDE", [(0, 0), (100, 0), (100, 100), (0, 100)], ("x", "y", "z"), (200, 0, 20))
    out, r = cross_result(extra=[far, beside])
    a, _, b, _ = cross()
    for m in (far, beside):
        assert shared_volume(m.solid, a.solid) == 0 and shared_volume(m.solid, b.solid) == 0   # final poses are clear
    sa = ins(r, "scene", "insert_a")
    assert sa["start_distance_mm"] == pytest.approx(305.0)
    assert [(b_["instance"], round(b_["swept_mm3"], 6)) for b_ in sa["blocked_by"]] == [("FAR", 1600.0)]
    assert ins(r, "scene", "insert_b")["passed"] and "INSERTION_BLOCKED_SCENE" in codes(r)


def test_x5_an_injected_one_sided_sweep_error_is_an_internal_error_never_a_pass(monkeypatch):
    orig = J.blocked

    def wrong(p, axis, sign, obstacles):
        flip = p.iid == "B" and [o.iid for o in obstacles] == ["A"]
        return orig(p, axis, -sign if flip else sign, obstacles)

    monkeypatch.setattr(J, "blocked", wrong)
    a, sa, b, sb = cross()
    with pytest.raises(J.InsertionInconsistent):
        J.check_cross_lap(0, "j1", a, sa, b, sb, "-z", [a, b])
    out, r = cross_result()
    assert r["passed"] is False and codes(r) == ["INSERTION_INCONSISTENT"] and out["status"] == "failed"


def test_x6_each_scene_direction_names_only_its_own_blocker():
    """Add a base at z in [-4, 0]: B comes up through it. B's footprint x 4 x y 100 = 400 mm², and B reaches z = 0 at
    every y: 1600 mm³. A is still blocked by the lid only."""
    out, r = cross_result(extra=[flat("LID", 60.0), flat("BASE", -4.0)])
    assert [b["instance"] for b in ins(r, "scene", "insert_a")["blocked_by"]] == ["LID"]
    assert [(b["instance"], round(b["swept_mm3"], 6)) for b in ins(r, "scene", "insert_b")["blocked_by"]] == [("BASE", 1600.0)]
    assert ins(r, "pairwise", "insert_a")["passed"] and ins(r, "pairwise", "insert_b")["passed"]
    assert codes(r) == ["INSERTION_BLOCKED_SCENE", "INSERTION_BLOCKED_SCENE"]


def test_x7_the_wrong_insertion_direction_fails_pairwise_and_therefore_scene():
    """insert = +z: A comes up from below. Its material over B (z in [30, 60]) passes through B's material (z in [0, 30])
    where the two thicknesses cross: 4 x 4 x 30 = 480 mm³. B, from above, by the same argument: 480 mm³."""
    _, r = cross_result(insert="+z")
    for name in ("insert_a", "insert_b"):
        p = ins(r, "pairwise", name)
        assert p["mouth_ok"] is False and p["blocked_by"][0]["swept_mm3"] == pytest.approx(480.0, abs=1e-6)
        assert ins(r, "scene", name)["passed"] is False
    assert sorted(codes(r)) == sorted(["INSERTION_MOUTH", "INSERTION_BLOCKED_PAIRWISE"] * 2 + ["SEAT_NOT_COMPUTED"])


def test_x8_a_scene_check_that_leaves_out_the_partner_is_caught_by_the_invariant(monkeypatch):
    monkeypatch.setattr(J, "scene_obstacles", lambda scene, moving: [])
    a, sa, b, sb = cross()
    with pytest.raises(J.InsertionInconsistent):
        J.check_cross_lap(0, "j1", a, sa, b, sb, "+z", [a, b])


def test_q1_q2_passing_joints_never_claim_an_assembly_order_or_strength():
    out, _ = cross_result()
    text = json.dumps(out)
    assert out["assembly_sequence"] == J.ASSEMBLY_SEQUENCE and "not assessed" in out["structural"]
    for word in ("assembly order verified", "can be assembled", "strong", "safe"):
        assert word not in text.replace("cannot be assembled", "")
    _, blocked = cross_result(extra=[flat("LID", 60.0)])
    msg = next(f["message"] for f in blocked["findings"] if f["code"] == "INSERTION_BLOCKED_SCENE")
    assert "not insertable last along -z with all other pieces in place" in msg
    assert "does not mean the object cannot be assembled" in msg


def test_no_declared_joints_is_not_declared():
    out = J.evaluate_joints([], {}, {})
    assert out["status"] == "not_declared" and "joint engagement was not checked" in out["message"]


def test_the_sweep_is_the_exact_minkowski_sum():
    """An L-shaped polygon swept 10 mm along its u axis: area = L area + the area swept by its width across that axis.
    L: 20 x 20 square minus a 10 x 10 corner = 300 mm². Its extent across u (along v) is 20, so the sum adds 20 x 10 = 200."""
    l_shape = Polygon([(0, 0), (20, 0), (20, 10), (10, 10), (10, 20), (0, 20)])
    p = Prism("L", l_shape, "x", "y", "z", 0, 0, 0, T)
    sw = J.sweep(p, "x", +1, 10.0)
    assert sw.solid.area == pytest.approx(500.0, abs=1e-9)
    assert sw.solid.bounds == (-10.0, 0.0, 20.0, 20.0)
    assert J.sweep(p, "z", -1, 5.0).slab == (0.0, 9.0)                                 # along the thickness: slab grows


# --- refusals and references (schema and C1) -------------------------------------------------------

def _cross_raw(joints=None, extra_parts=(), extra_assembly=()):
    a = {"id": "A", "label": "A", "outline_mm": [[0, 0], [100, 0], [100, 60], [0, 60]],
         "slots": [{"id": "s1", "edge": "v_min", "at_mm": 50, "depth_mm": 30}]}
    b = {"id": "B", "label": "B", "outline_mm": [[0, 0], [100, 0], [100, 60], [0, 60]],
         "slots": [{"id": "s1", "edge": "v_max", "at_mm": 50, "depth_mm": 30}]}
    raw = {"schema": "flat-sheet/2", "name": "Cross", "purpose": "A cross.", "stock_group": SC, "parts": [a, b, *extra_parts],
           "assembly": [{"instance": "A", "u_axis": "x", "v_axis": "z", "n_axis": "y", "n_offset_mm": 48},
                        {"instance": "B", "u_axis": "y", "v_axis": "z", "n_axis": "x", "n_offset_mm": 48}, *extra_assembly]}
    if joints is not None:
        raw["joints"] = joints
    return raw


XJ = {"id": "j1", "type": "cross_lap", "a": "A/s1", "b": "B/s1", "seat": "mutual_bottoms", "insert": "-z"}
MATS = [{"id": "box", "name": "box", "category": "corrugated_cardboard", "length_mm": 420, "width_mm": 297,
         "thickness_mm": 4.0, "quantity": 2}]


def compile_post(raw):
    r = client.post("/api/v2/proposals/compile", json={"proposal": raw, "materials": MATS})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("change, code", [
    ({"type": "slot_interlock"}, "JOINT_TYPE_UNSUPPORTED"),
    ({"type": "tab_in_hole"}, "JOINT_TYPE_UNSUPPORTED"),
    ({"seat": "host_edge"}, "SEAT_TYPE_DEFERRED"),
    ({"seat": "slot_bottom"}, "SEAT_TYPE_INVALID"),
    ({"id": "J1"}, "JOINT_ID_INVALID"),
    ({"insert": "z"}, "SCHEMA_INVALID"),
    ({"host": "A/s1"}, "SCHEMA_INVALID"),                    # a cross-lap has no host
])
def test_unsupported_or_malformed_joints_are_refused_with_their_code(change, code):
    r = compile_post(_cross_raw([{**XJ, **change}]))
    assert r["status"] == "rejected" and r["failed_at"] == "schema"
    f = next(f for f in r["findings"] if f["code"] == code)
    assert not re.search(r"\{[a-z_]+(![rs])?\}", f["message"])       # every message template is filled in
    if code == "JOINT_TYPE_UNSUPPORTED":
        assert f"joint type '{change['type']}' is not supported. Supported: notch, cross_lap" in f["message"]
    if code == "SEAT_TYPE_INVALID":
        assert "a cross_lap joint uses seat 'mutual_bottoms'" in f["message"]


def test_a_notch_with_host_edge_is_refused_as_deferred():
    j = {"id": "j1", "type": "notch", "host": "A/s1", "guest": "B", "seat": "host_edge", "insert": "-z"}
    r = compile_post(_cross_raw([j]))
    f = [f for f in r["findings"] if f["code"] == "SEAT_TYPE_DEFERRED"]
    assert len(f) == 1 and "deferred" in f[0]["message"] and f[0]["path"] == "/joints/0/seat"


def test_duplicate_joint_ids_are_refused():
    r = compile_post(_cross_raw([XJ, {**XJ, "a": "A/s1"}]))
    assert "JOINT_ID_DUPLICATE" in [f["code"] for f in r["findings"]]


@pytest.mark.parametrize("joints, code, path", [
    ([{**XJ, "a": "C/s1"}], "JOINT_REF_UNKNOWN", "/joints/0/a"),                         # no instance C
    ([{**XJ, "b": "B/s9"}], "JOINT_REF_UNKNOWN", "/joints/0/b"),                         # S6: B has no slot s9
    ([{**XJ, "b": "A/s1"}], "JOINT_MEMBERS_SAME", "/joints/0"),
    ([XJ, {**XJ, "id": "j2"}], "SLOT_IN_TWO_JOINTS", "/joints/1/a"),
])
def test_references_are_checked_before_any_geometry(joints, code, path):
    r = compile_post(_cross_raw(joints))
    assert r["status"] == "rejected" and r["failed_at"] == "compile"
    f = next(f for f in r["findings"] if f["code"] == code)
    assert (f["path"], f["check"]) == (path, "C1")
    assert "joints" not in r                                                            # C6 did not run


# --- end to end: the compiler and the API ----------------------------------------------------------

def test_x1_through_the_compiler_records_mates_and_verifies_the_joint():
    out = compile_v2(ProposalV2.model_validate(_cross_raw([XJ])), 4.0, stock_class_id=SC)
    assert out.ok and out.records["joints"]["status"] == "verified"
    rec = out.records["joints"]["joints"][0]
    assert rec["seat"]["contact_area_mm2"] == pytest.approx(16.0, abs=1e-9)
    slots = {s["slot"]: s for s in out.records["slots"]}
    assert (slots["A/s1"]["mate"], slots["A/s1"]["width_basis"], slots["A/s1"]["nominal_width_mm"]) == ("B", "mate_thickness", 4.2)
    assert (slots["B/s1"]["mate"], slots["B/s1"]["width_basis"]) == ("A", "mate_thickness")
    assert "SLOT_UNJOINED" not in [f.code for f in out.findings]


def test_x3_end_to_end_a_compiler_accepted_proposal_reaches_the_asymmetric_pairwise_failure():
    """X3 through the API. The spec's slot (5 mm deep at z = 10) is refused by C3: depth below 2T = 8 (SLOT_DEPTH) and
    7.9 mm to the edge's end, below 8 (SLOT_BOUNDS). Moved to 10 mm deep at z = 20, every C1 to C7 rule holds:
    depth 10 in [8, 50], margins 17.9 and 37.9 >= 8, mouth on the u = 100 boundary. A passes through B's outline notch
    and B through A's slot, so C5 finds no collision and C7 finds them touching."""
    b_outline = [[0, 0], [100, 0], [100, 60], [52.1, 60], [52.1, 30], [47.9, 30], [47.9, 60], [0, 60]]
    raw = _cross_raw([XJ])
    raw["parts"][1]["outline_mm"] = b_outline
    raw["parts"][1]["slots"] = [{"id": "s1", "edge": "u_max", "at_mm": 20, "depth_mm": 10}]
    r = client.post("/api/v2/proposals/verify", json={"proposal": raw, "materials": MATS}).json()
    assert r["status"] == "verified" and r["verification"]["stage"] == "layout_verified"
    # milestone 4: C6 now runs and fails for this joint; the layout checks all pass and the stage stays layout_verified
    assert r["verification"]["checks_run"] == ["C1", "C2", "C3", "C4", "C5", "C6", "C7", "C9"]
    assert r["verification"]["failed_checks"] == ["C6"]
    assert not [f for f in r["findings"] if f["severity"] == "error"]
    j = r["joints"]["joints"][0]
    pa, pb = j["insertion"]["pairwise"]["insert_a"], j["insertion"]["pairwise"]["insert_b"]
    assert (pa["passed"], pa["mouth_ok"], pa["volume_ok"]) == (True, True, True)
    assert (pb["passed"], pb["mouth_ok"], pb["volume_ok"]) == (False, False, True)       # the slot opens +y, not +z
    assert pa["blocked_by"] == pb["blocked_by"] == []
    assert codes(j) == ["JOINT_ORIENTATION", "JOINT_NOT_ENGAGED", "SEAT_NOT_COMPUTED", "INSERTION_MOUTH"]
    assert j["passed"] is False and r["joints"]["status"] == "failed"
    # Revision 4, 4.5: the consistency rule compares the two pairwise VOLUME tests. Here they agree (both 0 mm³), and the
    # direction difference comes from the slot-opening (mouth) condition, which the design says is expected. So the
    # consistency finding must be absent, and the mouth finding must name insert_b only.
    assert pa["volume_ok"] == pb["volume_ok"] is True
    assert "INSERTION_INCONSISTENT" not in codes(j)
    assert [f["data"]["check_name"] for f in j["findings"] if f["code"] == "INSERTION_MOUTH"] == ["insert_b"]
    scene = j["insertion"]["scene"]
    assert scene["insert_a"]["volume_ok"] and scene["insert_b"]["volume_ok"]


def _x3_accepted_raw():
    raw = _cross_raw([XJ])
    raw["parts"][1]["outline_mm"] = [[0, 0], [100, 0], [100, 60], [52.1, 60], [52.1, 30], [47.9, 30], [47.9, 60], [0, 60]]
    raw["parts"][1]["slots"] = [{"id": "s1", "edge": "u_max", "at_mm": 20, "depth_mm": 10}]
    return raw


def test_x3_end_to_end_the_consistency_rule_still_runs_after_earlier_rules_failed(monkeypatch):
    """The same compiler-accepted X3 proposal, with a sweep error injected into B's pairwise check only. N0, N4 and the
    seat have already failed for this joint, yet the volume comparison runs and reports INSERTION_INCONSISTENT. The
    joint is failed and never passed."""
    orig = J.blocked

    def wrong(p, axis, sign, obstacles):
        flip = p.iid == "B" and [o.iid for o in obstacles] == ["A"]
        return orig(p, axis, -sign if flip else sign, obstacles)

    monkeypatch.setattr(J, "blocked", wrong)
    out = compile_v2(ProposalV2.model_validate(_x3_accepted_raw()), 4.0, stock_class_id=SC)
    assert out.ok                                                     # C1 to C5 and C7 still accept the proposal
    j = out.records["joints"]["joints"][0]
    assert codes(j) == ["INSERTION_INCONSISTENT"] and j["passed"] is False
    assert out.records["joints"]["status"] == "failed"
    assert "disagree although the relative motion is the same" in j["findings"][0]["message"]


# --- scene-sweep start positions in transformed world geometry -------------------------------------

def _world_box(p: Prism):
    """World bounds computed here from every transformed vertex: u, v, n mapped to their world axes, offsets added,
    and both thickness faces. Independent of Prism.aabb()."""
    pts = []
    for u, v in p.solid.exterior.coords:
        for n in (p.n_offset, p.n_offset + p.thickness):
            pts.append({p.u_axis: u + p.u_offset, p.v_axis: v + p.v_offset, p.n_axis: n})
    return {a: (min(q[a] for q in pts), max(q[a] for q in pts)) for a in "xyz"}


def _moved(p: Prism, axis: str, delta: float) -> Prism:
    """The prism translated by ``delta`` along a world axis, by changing the offset of whichever local axis maps to it."""
    du = delta if p.u_axis == axis else 0.0
    dv = delta if p.v_axis == axis else 0.0
    dn = delta if p.n_axis == axis else 0.0
    return Prism(p.iid, p.solid, p.u_axis, p.v_axis, p.n_axis, p.u_offset + du, p.v_offset + dv, p.n_offset + dn, p.thickness)


_L = [(0, 0), (30, 0), (30, 12), (12, 12), (12, 25), (0, 25)]          # concave, 30 x 25
_MOVERS = [
    ("x", "y", "z", (-37.5, 12.25, 101.0), 3.0),
    ("y", "z", "x", (5.0, -60.0, 17.5), 6.0),
    ("z", "x", "y", (210.0, 3.0, -44.0), 4.0),
    ("x", "z", "y", (-1.5, 300.0, 0.25), 12.0),
]
_OBSTACLES = [
    Prism("O1", Polygon(_L), "y", "x", "z", 40.0, -20.0, 7.0, 4.0),
    Prism("O2", Polygon([(0, 0), (80, 0), (80, 10), (0, 10)]), "z", "y", "x", -90.0, 15.0, 120.0, 6.0),
]


@pytest.mark.parametrize("mover", _MOVERS, ids=lambda m: f"{m[0]}{m[1]}{m[2]}-t{m[4]:g}")
@pytest.mark.parametrize("direction", ["+x", "-x", "+y", "-y", "+z", "-z"])
def test_scene_start_positions_use_transformed_world_geometry(mover, direction):
    """For each orientation, offset and thickness, and every insertion direction: the start distance equals the gap
    between the transformed world bounds plus 1 mm; at that start the member is 1 mm clear of every obstacle along the
    axis and shares no volume with any; the sweep spans exactly from the start to the final position."""
    u, v, n, (ou, ov, on), t = mover
    p = Prism("P", Polygon(_L), u, v, n, ou, ov, on, t)
    axis, sign = J.parse_direction(direction)
    wp = _world_box(p)
    assert {a: p.aabb()[a] for a in "xyz"} == pytest.approx(wp)                       # the code's bounds are the world bounds
    lo = min(_world_box(o)[axis][0] for o in _OBSTACLES)
    hi = max(_world_box(o)[axis][1] for o in _OBSTACLES)
    gap = (wp[axis][1] - lo) if sign > 0 else (hi - wp[axis][0])
    s = J.start_distance(p, axis, sign, _OBSTACLES)
    assert s == pytest.approx(max(0.0, gap) + 1.0, abs=1e-9)
    start = _moved(p, axis, -sign * s)                                               # where the member starts
    ws = _world_box(start)
    for o in _OBSTACLES:
        wo = _world_box(o)
        clear = (wo[axis][0] - ws[axis][1]) if sign > 0 else (ws[axis][0] - wo[axis][1])
        assert clear >= 1.0 - 1e-9, (o.iid, clear)
        assert shared_volume(start, o) == 0.0
    sw = J.sweep(p, axis, sign, s)
    wsw = sw.aabb()
    assert wsw[axis] == pytest.approx((min(wp[axis][0], ws[axis][0]), max(wp[axis][1], ws[axis][1])), abs=1e-9)
    for other in "xyz":
        if other != axis:
            assert wsw[other] == pytest.approx(wp[other], abs=1e-9)                     # nothing moves sideways
    # the swept volume is the polygon area times the thickness plus the swept band, never less than the member itself
    assert shared_volume(sw, p) == pytest.approx(Polygon(_L).area * t, rel=1e-9)


def test_x4_through_the_api_a_lid_on_top_fails_the_joint_but_not_the_layout():
    lid = {"id": "LID", "label": "Lid", "outline_mm": [[0, 0], [100, 0], [100, 100], [0, 100]]}
    raw = _cross_raw([XJ], [lid], [{"instance": "LID", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 60}])
    r = client.post("/api/v2/proposals/verify", json={"proposal": raw, "materials": MATS}).json()
    assert r["status"] == "verified" and r["verification"]["stage"] == "layout_verified"
    j = r["joints"]
    assert j["status"] == "failed" and [f["code"] for f in j["joints"][0]["findings"]] == ["INSERTION_BLOCKED_SCENE"]
    blk = j["joints"][0]["insertion"]["scene"]["insert_a"]["blocked_by"]
    assert [(b["instance"], round(b["swept_mm3"], 6)) for b in blk] == [("LID", 1600.0)]
    # milestone 4: C6 ran and failed. The design stays at layout_verified and is still verified (C6 never rejects)
    assert "A failed joint keeps the design at layout_verified" in j["stage_effect"]
    assert "C6" in r["verification"]["checks_run"] and r["verification"]["failed_checks"] == ["C6"]
    assert r["verification"]["transitions"][-1] == {"from": "layout_verified", "to": "joints_verified", "requires": ["C6"],
                                                    "passed": False, "missing": ["C6"]}


def test_a_design_without_joints_reports_not_declared_through_the_api():
    raw = _cross_raw()
    r = client.post("/api/v2/proposals/verify", json={"proposal": raw, "materials": MATS}).json()
    assert r["joints"]["status"] == "not_declared"
    assert sorted(f["data"]["slot"] for f in r["findings"] if f["code"] == "SLOT_UNJOINED") == ["A/s1", "B/s1"]


def test_declaring_joints_changes_the_design_id_and_absence_keeps_it():
    without = compile_post(_cross_raw())
    with_joint = compile_post(_cross_raw([XJ]))
    again = compile_post(copy.deepcopy(_cross_raw()))
    assert without["design_id"] == again["design_id"] != with_joint["design_id"]
