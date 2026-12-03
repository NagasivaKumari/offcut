"""W1d milestone 4: the verification stage through the compiler and the API.

rejected -> compiled -> parts_fit_stock -> layout_verified -> joints_verified. C6 promotes only on complete evidence for
every declared joint. C8 is reported on its own and never changes the stage. structural is always not_assessed and
assembly_sequence always not_checked. Geometry is the W1d fixtures, whose numbers are worked out in test_w1d_joints.py
and test_w1d_objectfit.py; here the tests are about which stage each case reaches and why.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "backend"))
sys.path.insert(0, str(_ROOT / "fabrication"))

import main                                                       # noqa: E402
import offcut.proposals_v2 as PV2                                 # noqa: E402
from offcut.stock_groups import stock_class_id                    # noqa: E402

from .test_proposals import cross_raw                             # noqa: E402

client = TestClient(main.app)
SC = stock_class_id("corrugated_cardboard", 4.0)
MATS = [{"id": "box", "name": "box", "category": "corrugated_cardboard", "length_mm": 420, "width_mm": 297,
         "thickness_mm": 4.0, "quantity": 2}]
RECT = [[0, 0], [100, 0], [100, 60], [0, 60]]


def slot(sid, edge, at, depth):
    return {"id": sid, "edge": edge, "at_mm": at, "depth_mm": depth}


def place(iid, u, v, n, uo=0.0, vo=0.0, no=0.0):
    return {"instance": iid, "u_axis": u, "v_axis": v, "n_axis": n, "u_offset_mm": uo, "v_offset_mm": vo, "n_offset_mm": no}


def cross(joints=True, functional_checks=None, insert="-z"):
    """X1: A (x-z plane, y in [48, 52]) slot from below, B (y-z plane, x in [48, 52]) slot from above."""
    raw = {"schema": "flat-sheet/2", "name": "Cross", "purpose": "A cross.", "stock_group": SC,
           "parts": [{"id": "A", "label": "A", "outline_mm": RECT, "slots": [slot("s1", "v_min", 50, 30)]},
                     {"id": "B", "label": "B", "outline_mm": RECT, "slots": [slot("s1", "v_max", 50, 30)]}],
           "assembly": [place("A", "x", "z", "y", no=48), place("B", "y", "z", "x", no=48)]}
    if joints:
        raw["joints"] = [{"id": "j1", "type": "cross_lap", "a": "A/s1", "b": "B/s1", "seat": "mutual_bottoms", "insert": insert}]
    if functional_checks is not None:
        raw["functional_checks"] = functional_checks
    return raw


def grid(second_insert="-z"):
    """Three pieces, two cross-laps. A (x-z plane, y in [48, 52]) has slots from below at x = 25 and x = 75. B and C
    stand in the y-z plane at x in [23, 27] and [73, 77], each with a slot from above at y = 50. j1 (A/s1 with B) is
    inserted along -z and passes. j2 (A/s2 with C) is inserted along ``second_insert``: -z passes, +z fails (both slots
    open the wrong way for it and each member's sweep passes through the other: 4 x 4 x 30 = 480 mm³)."""
    return {"schema": "flat-sheet/2", "name": "Grid", "purpose": "A divider.", "stock_group": SC,
            "parts": [{"id": "A", "label": "A", "outline_mm": RECT, "slots": [slot("s1", "v_min", 25, 30), slot("s2", "v_min", 75, 30)]},
                      {"id": "B", "label": "B", "outline_mm": RECT, "slots": [slot("s1", "v_max", 50, 30)]},
                      {"id": "C", "label": "C", "outline_mm": RECT, "slots": [slot("s1", "v_max", 50, 30)]}],
            "assembly": [place("A", "x", "z", "y", no=48), place("B", "y", "z", "x", no=23), place("C", "y", "z", "x", no=73)],
            "joints": [{"id": "j1", "type": "cross_lap", "a": "A/s1", "b": "B/s1", "seat": "mutual_bottoms", "insert": "-z"},
                       {"id": "j2", "type": "cross_lap", "a": "A/s2", "b": "C/s1", "seat": "mutual_bottoms", "insert": second_insert}]}


def fit(**kw):
    d = {"id": "f1", "kind": "object_fits", "object": "card", "box_mm": [10, 10, 10], "at_mm": [200, 200, 0],
         "up_axis": "+z", "support": "none", "clearance_mm": 0.2}
    d.update(kw)
    return d


def verify(raw, materials=MATS):
    r = client.post("/api/v2/proposals/verify", json={"proposal": raw, "materials": materials})
    assert r.status_code == 200, r.text
    return r.json()


def stage(r):
    return r["verification"]["stage"]


def not_run(r):
    return {x["check"]: x["reason"] for x in r["verification"]["checks_not_run"]}


# --- the top rung ------------------------------------------------------------------------------------

def test_all_joints_passing_reaches_joints_verified():
    r = verify(cross())
    assert stage(r) == "joints_verified" and r["status"] == "verified" and r["failed_at"] is None
    v = r["verification"]
    assert v["label"] == "Joints verified (each joint on its own)" and v["verified"] is True
    assert v["checks_run"] == ["C1", "C2", "C3", "C4", "C5", "C6", "C7", "C9"] and v["failed_checks"] == []
    assert [t["passed"] for t in v["transitions"]] == [True, True, True, True]
    assert r["joints"]["status"] == "verified" and r["joints_evidence"] == "complete"
    assert "No assembly order was searched" in v["meaning"]


def test_two_joints_both_passing_reach_joints_verified():
    r = verify(grid("-z"))
    assert stage(r) == "joints_verified" and [j["passed"] for j in r["joints"]["joints"]] == [True, True]


def test_one_of_two_joints_failing_stays_at_layout_verified():
    r = verify(grid("+z"))
    assert stage(r) == "layout_verified" and r["status"] == "verified" and r["failed_at"] is None
    assert r["verification"]["failed_checks"] == ["C6"]
    assert r["verification"]["transitions"][-1] == {"from": "layout_verified", "to": "joints_verified",
                                                    "requires": ["C6"], "passed": False, "missing": ["C6"]}
    j1, j2 = r["joints"]["joints"]
    assert (j1["id"], j1["passed"], j2["id"], j2["passed"]) == ("j1", True, "j2", False)
    blocked = [b["swept_mm3"] for f in j2["findings"] if f["code"] == "INSERTION_BLOCKED_PAIRWISE"
               for b in f["data"]["blocked_by"]]
    assert blocked == [pytest.approx(480.0, abs=1e-6)] * 2
    assert r["joints"]["status"] == "failed" and r["joints_evidence"] == "complete"
    assert r["design"] is not None and r["compatibility"]["placement"] is not None   # the layout is still verified


def test_joints_passing_but_the_layout_not_verified_never_reaches_joints_verified():
    small = [{**MATS[0], "length_mm": 80, "width_mm": 50, "quantity": 1}]
    r = verify(cross(), small)
    assert r["joints"]["status"] == "verified"
    assert stage(r) == "compiled" and r["status"] == "rejected" and r["failed_at"] == "material"
    assert "joints_verified" not in [t["to"] for t in r["verification"]["transitions"] if t["passed"]]


def test_compile_only_never_reaches_joints_verified():
    r = client.post("/api/v2/proposals/compile", json={"proposal": cross(), "materials": MATS}).json()
    assert r["status"] == "compiled" and stage(r) == "compiled" and r["joints"]["status"] == "verified"
    assert "C6" in r["verification"]["checks_run"]


# --- not declared, not applicable, skipped, unsupported ----------------------------------------------

def test_no_declared_joints_is_not_declared_and_stops_at_layout_verified():
    r = verify(cross(joints=False))
    assert stage(r) == "layout_verified" and r["status"] == "verified"
    assert r["joints"]["status"] == "not_declared" and "joints_evidence" not in r
    assert not_run(r)["C6"] == "No joints declared; joint engagement was not checked."


def test_a_single_piece_is_not_applicable_which_takes_precedence_over_not_declared():
    one = {"schema": "flat-sheet/2", "name": "Coaster", "purpose": "A coaster.", "stock_group": SC,
           "parts": [{"id": "P", "label": "P", "outline_mm": [[0, 0], [90, 0], [90, 90], [0, 90]]}],
           "assembly": [place("P", "x", "y", "z")]}
    r = verify(one)
    assert r["joints"]["status"] == "not_applicable"
    assert r["joints"]["message"] == "Single-piece design: there is no joint to check."
    assert stage(r) == "layout_verified" and not_run(r)["C6"] == "Single-piece design: there is no joint to check."
    # one part with quantity 2 is two pieces: not_declared, not not_applicable
    two = copy.deepcopy(one)
    two["parts"][0]["quantity"] = 2
    two["assembly"] = [place("P#1", "x", "y", "z"), place("P#2", "x", "y", "z", no=4)]
    assert verify(two)["joints"]["status"] == "not_declared"


def test_a_single_piece_cannot_declare_a_joint():
    one = {"schema": "flat-sheet/2", "name": "One", "purpose": "One part.", "stock_group": SC,
           "parts": [{"id": "P", "label": "P", "outline_mm": RECT, "slots": [slot("s1", "v_min", 50, 30)]}],
           "assembly": [place("P", "x", "z", "y")],
           "joints": [{"id": "j1", "type": "notch", "host": "P/s1", "guest": "P", "seat": "slot_bottom", "insert": "-z"}]}
    r = verify(one)
    assert r["status"] == "rejected" and r["failed_at"] == "compile" and stage(r) == "rejected"
    assert "JOINT_MEMBERS_SAME" in [f["code"] for f in r["findings"]]


@pytest.mark.parametrize("raw, code, failed_at", [
    ({**cross(), "joints": [{"id": "j1", "type": "tab_in_hole", "a": "A/s1", "b": "B/s1", "seat": "mutual_bottoms",
                             "insert": "-z"}]}, "JOINT_TYPE_UNSUPPORTED", "schema"),
    ({**cross(), "joints": [{"id": "j1", "type": "notch", "host": "A/s1", "guest": "B", "seat": "host_edge",
                             "insert": "-z"}]}, "SEAT_TYPE_DEFERRED", "schema"),
    ({**cross(), "joints": [{"id": "j1", "type": "cross_lap", "a": "A/s1", "b": "B/s9", "seat": "mutual_bottoms",
                             "insert": "-z"}]}, "JOINT_REF_UNKNOWN", "compile"),
], ids=["unsupported type", "deferred seat", "unknown slot"])
def test_unsupported_or_unresolvable_joints_never_reach_a_verified_stage(raw, code, failed_at):
    r = verify(raw)
    assert r["status"] == "rejected" and r["failed_at"] == failed_at and code in [f["code"] for f in r["findings"]]
    assert stage(r) in ("rejected", "compiled") and "joints" not in r
    assert "C6" not in r["verification"]["checks_run"]


def test_a_proposal_that_does_not_compile_lists_c6_and_c8_as_not_run():
    bad = cross(joints=False)
    bad["parts"][1]["slots"] = []                                  # B without its slot: A and B collide (C5)
    r = verify(bad)
    assert r["failed_at"] == "compile" and stage(r) == "compiled" and r["verification"]["failed_checks"] == ["C5"]
    reasons = not_run(r)
    assert reasons["C6"] == "Not run because the proposal did not compile." == reasons["C8"]


def test_incomplete_joint_evidence_is_a_failed_c6_not_a_promotion(monkeypatch):
    """Inject a joints record that says "verified" but lacks one scene-wide insertion check. The evaluator must not trust
    the status: C6 fails, the evidence is reported incomplete, and the stage stays at layout_verified."""
    orig = PV2.evaluate_joints

    def missing_scene_check(declared, members, slots):
        rec = orig(declared, members, slots)
        for j in rec["joints"]:
            j["insertion"]["scene"].pop("insert_b", None)
        return rec

    monkeypatch.setattr(PV2, "evaluate_joints", missing_scene_check)
    r = verify(cross())
    assert r["joints"]["status"] == "verified"                    # what the (broken) record claims
    assert stage(r) == "layout_verified" and r["verification"]["failed_checks"] == ["C6"]
    assert r["joints_evidence"] == "incomplete" and r["status"] == "verified"


def test_a_record_with_fewer_joints_than_declared_is_not_promoted(monkeypatch):
    orig = PV2.evaluate_joints

    def drops_one(declared, members, slots):
        rec = orig(declared, members, slots)
        rec["joints"] = rec["joints"][:1]
        return rec

    monkeypatch.setattr(PV2, "evaluate_joints", drops_one)
    r = verify(grid("-z"))
    assert stage(r) == "layout_verified" and r["joints_evidence"] == "incomplete"


# --- C8 independence -----------------------------------------------------------------------------------

def test_c8_failure_does_not_lower_joints_verified():
    """The box overlaps A and B (it sits at the crossing): OBJECT_COLLIDES. The joint still verifies."""
    r = verify(cross(functional_checks=[fit(at_mm=[45, 45, 10], support="none")]))
    assert r["object_fit"]["status"] == "failed"
    assert stage(r) == "joints_verified" and r["status"] == "verified" and r["verification"]["failed_checks"] == ["C8"]


def test_c8_success_does_not_promote_a_design_without_joints():
    r = verify(cross(joints=False, functional_checks=[fit()]))
    assert r["object_fit"]["status"] == "verified" and "C8" in r["verification"]["checks_run"]
    assert stage(r) == "layout_verified"


def test_c8_success_does_not_promote_a_failed_joint():
    r = verify(cross(insert="+z", functional_checks=[fit()]))
    assert r["object_fit"]["status"] == "verified" and r["joints"]["status"] == "failed"
    assert stage(r) == "layout_verified" and r["verification"]["failed_checks"] == ["C6"]


def test_c8_not_declared_is_a_reason_not_a_pass():
    r = verify(cross())
    assert not_run(r)["C8"] == "No functional checks declared; object fit was not checked."


# --- what is never checked -------------------------------------------------------------------------------

@pytest.mark.parametrize("raw", [cross(), cross(joints=False), grid("+z"), cross(functional_checks=[fit()])],
                         ids=["joints verified", "no joints", "a joint failed", "support none"])
def test_every_result_lists_what_is_never_checked(raw):
    r = verify(raw)
    assert r["structural"] == "not_assessed" and r["assembly_sequence"] == "not_checked"
    items = [x["item"] for x in r["not_checked"]]
    assert items[:2] == ["assembly_sequence", "structural"]
    support_none = [c for c in raw.get("functional_checks", []) if c["support"] == "none"]
    assert items[2:] == [f"support of {c['id']} ({c['object']})" for c in support_none]
    assert "assembly_checked" not in json.dumps(r) and "Assembly checked" not in json.dumps(r)


def test_a_rejected_result_also_lists_what_is_never_checked():
    r = verify({**cross(), "parts": "not a list"})
    assert r["status"] == "rejected" and r["structural"] == "not_assessed" and r["assembly_sequence"] == "not_checked"


def test_the_design_constraints_say_what_was_declared():
    """The compiled design's constraint text must not say joints or object fit are unchecked when they were checked,
    nor claim a check for a design that declared nothing."""
    with_both = verify(cross(functional_checks=[fit()]))["design"]["constraints"]
    neither = verify(cross(joints=False))["design"]["constraints"]
    assert "Declared joints are checked each on its own (engagement, seat, insertion); the assembly order is not searched." in with_both
    assert "Declared objects are checked as boxes for free space and, where declared, support." in with_both
    assert "No joints are declared, so joint engagement is not checked." in neither
    assert "No object is declared, so the fit of the intended object is not checked." in neither
    for text in (with_both, neither):
        assert "Touching parts are not proof of a strong joint, and strength is not assessed." in text


# --- counts and v1 -----------------------------------------------------------------------------------------

def test_batch_counts_use_the_new_rung_and_never_name_assembly_checked():
    body = {"materials": MATS, "proposals": [cross(), cross(joints=False), grid("+z"), cross_raw()]}
    out = client.post("/api/v2/proposals/evaluate", json=body).json()
    by = out["counts"]["by_stage"]
    assert by == {"rejected": 0, "compiled": 0, "parts_fit_stock": 0, "layout_verified": 3, "joints_verified": 1}
    assert out["counts"]["verified"] == 4 and "assembly_checked" not in json.dumps(out)


def test_v1_proposals_are_unchanged_apart_from_the_c6_and_c8_reasons():
    r = verify(cross_raw())
    assert r["schema"] == "flat-sheet/1" and stage(r) == "layout_verified" and r["status"] == "verified"
    assert r["verification"]["checks_run"] == ["C1", "C2", "C3", "C4", "C5", "C7", "C9"]
    assert not_run(r) == {"C6": "flat-sheet/1 proposals cannot declare joints, so joint engagement was not checked.",
                          "C8": "flat-sheet/1 proposals cannot declare functional checks, so object fit was not checked."}
    assert "joints" not in r and "object_fit" not in r
