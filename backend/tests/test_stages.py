"""Verification stage ladder: explicit transitions, no skipping, nothing promoted without evidence.

W1d milestone 4: the ladder ends at joints_verified (C6). C8 is implemented but is not a rung. The W1a tests that pinned
C6 and C8 as unimplemented are rewritten here against the approved ladder with the same intent: no promotion without the
required checks, no skipped rung, no stage claimed on a check that did not run completely.
"""
from __future__ import annotations

import copy
import itertools
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from offcut import stages  # noqa: E402
from offcut.stages import (  # noqa: E402
    ALL_CHECKS, COMPILED, CORE_CHECKS, IMPLEMENTED_CHECKS, JOINTS_VERIFIED, LABELS, LADDER, LAYOUT_VERIFIED,
    PARTS_FIT_STOCK, REJECTED, is_verified, joint_evidence_complete, rank, resolve_stage,
)

CORE = set(CORE_CHECKS)


def _cross_joint():
    """A complete, passing cross-lap record with the shape joints.py produces (9 rules, seat, 4 insertion checks)."""
    rules = [{"rule": r, "passed": True} for r in
             ("N0 orientation", "N0 orientation", "N1 play", "N3 occupancy", "N4 engagement", "N1 play", "N3 occupancy",
              "N4 engagement", "N2 interference")]
    ok = {"passed": True, "blocked_by": []}
    return {"id": "j1", "type": "cross_lap", "passed": True, "findings": [], "rules": rules, "seat": {"status": "passed"},
            "insertion": {"pairwise": {"insert_a": dict(ok), "insert_b": dict(ok)},
                          "scene": {"insert_a": dict(ok), "insert_b": dict(ok)}}}


def _notch_joint():
    rules = [{"rule": r, "passed": True} for r in ("N0 orientation", "N1 play", "N3 occupancy", "N4 engagement", "N2 interference")]
    ok = {"passed": True, "blocked_by": []}
    return {"id": "j2", "type": "notch", "passed": True, "findings": [], "rules": rules, "seat": {"status": "passed"},
            "insertion": {"pairwise": {"insert": dict(ok)}, "scene": {"insert": dict(ok)}}}


def joints_record(*records, status="verified"):
    return {"status": status, "joints": list(records)}


def test_ladder_order_and_labels_match_the_product_vocabulary():
    assert LADDER == (COMPILED, PARTS_FIT_STOCK, LAYOUT_VERIFIED, JOINTS_VERIFIED)
    assert LABELS[PARTS_FIT_STOCK] == "Parts fit stock"
    assert LABELS[LAYOUT_VERIFIED] == "Layout verified"
    assert LABELS[JOINTS_VERIFIED] == "Joints verified (each joint on its own)"
    assert "Accepted" not in LABELS.values() and "Assembly checked" not in LABELS.values()
    assert "assembly_checked" not in (REJECTED, *LADDER) and not hasattr(stages, "ASSEMBLY_CHECKED")


def test_every_check_is_implemented_and_c8_is_not_a_rung():
    assert IMPLEMENTED_CHECKS == frozenset(ALL_CHECKS)
    assert stages.REQUIRES[JOINTS_VERIFIED] == ("C6",)
    assert all("C8" not in req for req in stages.REQUIRES.values())
    assert CORE == {"C1", "C2", "C3", "C4", "C5", "C7", "C9"}


def test_every_core_check_passing_stops_at_layout_verified():
    r = resolve_stage(CORE)
    assert r.stage == LAYOUT_VERIFIED and r.label == "Layout verified"
    assert is_verified(r.stage) and r.status_verified and not r.rejected
    assert [t.to_stage for t in r.transitions] == [COMPILED, PARTS_FIT_STOCK, LAYOUT_VERIFIED, JOINTS_VERIFIED]
    assert [t.passed for t in r.transitions] == [True, True, True, False]
    last = r.transitions[-1]
    assert last.missing == ("C6",) and last.requires == ("C6",)


def test_checks_not_run_name_c6_and_c8_with_the_given_reasons():
    r = resolve_stage(CORE, skipped_reason={"C6": "No joints declared; joint engagement was not checked.",
                                            "C8": "No functional checks declared; object fit was not checked."})
    not_run = {x["check"]: x["reason"] for x in r.checks_not_run}
    assert set(not_run) == {"C6", "C8"}
    assert not_run["C6"].startswith("No joints declared") and not_run["C8"].startswith("No functional checks")


@pytest.mark.parametrize("joints, declared", [
    (None, 1),                                                    # no record at all
    (joints_record(_cross_joint()), 0),                           # nothing declared
    (joints_record(_cross_joint()), 2),                           # one record for two declared joints
    (joints_record(_cross_joint(), status="failed"), 1),          # the record says failed
    (joints_record(status="not_declared"), 0),
    (joints_record(status="not_applicable"), 0),
])
def test_claiming_c6_without_complete_evidence_raises_rather_than_promoting(joints, declared):
    """G2: resolve_stage refuses C6 as passed unless every declared joint ran completely and passed."""
    with pytest.raises(ValueError, match="C6 cannot be reported as passed"):
        resolve_stage(CORE | {"C6"}, joints=joints, declared_joints=declared)


def _without(path):
    """A passing cross-lap record with one piece of evidence removed or failed."""
    j = _cross_joint()
    *head, last = path
    node = j
    for k in head:
        node = node[k]
    if last == "DROP":
        node.pop()
    elif isinstance(last, tuple):
        node[last[0]] = last[1]
    else:
        del node[last]
    return j


@pytest.mark.parametrize("broken", [
    _without(("rules", "DROP")),                                               # a rule missing
    _without(("rules", 0, ("passed", False))),                                 # a rule failed
    _without(("seat", ("status", "not_computed"))),                            # the seat skipped
    _without(("insertion", "scene", "insert_b")),                              # one scene check missing
    _without(("insertion", "pairwise", "insert_a", ("passed", False))),        # one pairwise check failed
    _without(("insertion", "scene", "insert_a", ("blocked_by", [{"instance": "LID", "swept_mm3": 1.0}]))),
    _without(("insertion", "pairwise")),                                       # no pairwise scope at all
    _without((("findings", [{"code": "SEAT_GAP"}]),)),                            # a finding although "passed"
    _without((("passed", False),)),
    _without((("type", "tab_in_hole"),)),                                         # an unsupported joint type
], ids=["rule missing", "rule failed", "seat skipped", "scene check missing", "pairwise failed", "scene blocked",
        "no pairwise scope", "finding present", "joint not passed", "unsupported type"])
def test_incomplete_skipped_failed_or_unsupported_evidence_is_not_complete(broken):
    assert joint_evidence_complete(joints_record(_cross_joint()), 1)          # the unbroken record is complete
    assert not joint_evidence_complete(joints_record(broken), 1)
    with pytest.raises(ValueError):
        resolve_stage(CORE | {"C6"}, joints=joints_record(broken), declared_joints=1)


def test_joints_verified_needs_layout_verified_and_complete_evidence_for_every_joint():
    two = joints_record(_cross_joint(), _notch_joint())
    r = resolve_stage(CORE | {"C6"}, joints=two, declared_joints=2)
    assert r.stage == JOINTS_VERIFIED and r.label == "Joints verified (each joint on its own)" and r.status_verified
    # one of the two failed: C6 is failed, the stage stays at layout_verified, the status stays verified
    r = resolve_stage(CORE, {"C6"})
    assert r.stage == LAYOUT_VERIFIED and r.failed_checks == ["C6"] and r.status_verified
    assert r.transitions[-1].to_stage == JOINTS_VERIFIED and r.transitions[-1].missing == ("C6",)
    # complete joints but the layout not verified: no promotion past the missing rung
    r = resolve_stage((CORE - {"C9"}) | {"C6"}, {"C9"}, joints=joints_record(_cross_joint()), declared_joints=1)
    assert r.stage == COMPILED and not r.status_verified


def test_joints_verified_is_unreachable_without_c6_whatever_the_input():
    """Exhaustive over every subset of the other checks (C6 excluded): none reaches joints_verified."""
    checks = sorted(IMPLEMENTED_CHECKS - {"C6"})
    for n in range(len(checks) + 1):
        for subset in itertools.combinations(checks, n):
            assert resolve_stage(subset).stage != JOINTS_VERIFIED


def test_c8_never_changes_the_stage_or_the_status():
    for base in (CORE, CORE - {"C9"}, {"C1", "C2", "C3"}):
        plain = resolve_stage(base)
        with_pass = resolve_stage(base | {"C8"})
        with_fail = resolve_stage(base, {"C8"})
        assert plain.stage == with_pass.stage == with_fail.stage
        assert plain.status_verified == with_pass.status_verified == with_fail.status_verified
    joined = resolve_stage(CORE | {"C6"}, {"C8"}, joints=joints_record(_cross_joint()), declared_joints=1)
    assert joined.stage == JOINTS_VERIFIED and joined.failed_checks == ["C8"] and joined.status_verified


def test_no_rung_can_be_skipped():
    """Stock checks passing without a compiled design do not lift the stage."""
    r = resolve_stage({"C4", "C9", "C5", "C7"})
    assert r.stage == REJECTED
    assert [t.passed for t in r.transitions] == [False]
    assert r.transitions[0].missing == ("C1", "C2", "C3")
    # collision and connectivity without the stock checks stop at compiled
    r = resolve_stage({"C1", "C2", "C3", "C5", "C7"})
    assert r.stage == COMPILED
    assert [t.passed for t in r.transitions] == [True, False]


def test_every_stage_requires_exactly_its_checks():
    evidence = {"joints": joints_record(_cross_joint()), "declared_joints": 1}
    for stage, needs in stages.REQUIRES.items():
        below = {c for s in LADDER[:LADDER.index(stage)] for c in stages.REQUIRES[s]}
        assert resolve_stage(below | set(needs), **evidence).stage == stage
        for missing in needs:
            assert rank(resolve_stage(below | (set(needs) - {missing}), **evidence).stage) < rank(stage)


def test_a_failed_check_is_reported_and_blocks_the_rung():
    r = resolve_stage({"C1", "C2", "C3", "C5", "C7"}, {"C4"})
    assert r.stage == COMPILED and r.failed_checks == ["C4"] and r.rejected
    assert not is_verified(r.stage)


@pytest.mark.parametrize("failed", sorted(CORE_CHECKS))
def test_any_failed_core_check_makes_the_result_rejected(failed):
    r = resolve_stage(CORE - {failed}, {failed})
    assert not r.status_verified and r.rejected


def test_a_check_cannot_both_pass_and_fail_and_unknown_checks_are_refused():
    with pytest.raises(ValueError, match="both"):
        resolve_stage({"C1"}, {"C1"})
    with pytest.raises(ValueError, match="Unknown"):
        resolve_stage({"C10"})


def test_skip_reasons_are_reported_for_checks_that_did_not_run():
    r = resolve_stage(set(), {"C1"}, {"C2": "because the schema failed"})
    reasons = {x["check"]: x["reason"] for x in r.checks_not_run}
    assert reasons["C2"] == "because the schema failed"
    assert reasons["C3"].startswith("Not run because an earlier check failed")
    assert r.checks_run == ["C1"]


def test_json_shape():
    j = resolve_stage(CORE).to_json()
    assert set(j) == {"stage", "label", "meaning", "verified", "failed_checks", "transitions", "checks_run", "checks_not_run"}
    assert j["verified"] is True and "not checked" in j["meaning"]
    assert j["transitions"][0] == {"from": "rejected", "to": "compiled", "requires": ["C1", "C2", "C3"],
                                   "passed": True, "missing": []}
    top = resolve_stage(CORE | {"C6"}, joints=joints_record(copy.deepcopy(_cross_joint())), declared_joints=1).to_json()
    assert top["stage"] == "joints_verified" and top["verified"] is True
    assert "No assembly order was searched" in top["meaning"] and "not assessed" in top["meaning"]
