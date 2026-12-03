"""Inject stage bugs (premature promotion, skipped checks, C6/C8 leaking into the status) in memory and confirm the stage
tests notice. Nothing on disk is changed.

Run from the repository root:  python backend/tests/mutation_check_stages.py
Every mutation should print CAUGHT; every baseline line should print "all tests pass".
"""
import contextlib
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "fabrication"), str(ROOT)]
import pytest                                    # noqa: E402
import offcut.proposal_eval as E                 # noqa: E402
import offcut.stages as S                        # noqa: E402

TESTS = [str(ROOT / "backend" / "tests" / "test_stages.py"), str(ROOT / "backend" / "tests" / "test_w1d_stages_api.py")]


def run(label):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = pytest.main([*TESTS, "-q", "-p", "no:cacheprovider", "--no-header", "--tb=no"])
    last = [ln for ln in buf.getvalue().splitlines() if ln.strip()][-1]
    if label.startswith("baseline"):
        verdict = "all tests pass" if code == 0 else "UNEXPECTED FAILURE"
    elif label.startswith("equivalent"):
        verdict = "equivalent: tests pass, as proved" if code == 0 else "UNEXPECTED FAILURE (not equivalent after all)"
    else:
        verdict = "CAUGHT" if code != 0 else "MISSED: the tests did not notice this bug"
    print(f"{label:62s} -> {verdict}  ({last.strip()})")


@contextlib.contextmanager
def patched(pairs):
    """``pairs``: (module, name, value). Every pair is applied, then undone."""
    saved = [(m, n, getattr(m, n)) for m, n, _ in pairs]
    for m, n, v in pairs:
        setattr(m, n, v)
    try:
        yield
    finally:
        for m, n, v in saved:
            setattr(m, n, v)


run("baseline (no mutation)")

always = lambda joints, declared: True                       # noqa: E731
with patched([(S, "joint_evidence_complete", always), (E, "joint_evidence_complete", always)]):
    run("C6 evidence never checked (any 'verified' record promotes)")

with patched([(S, "REQUIRES", {**S.REQUIRES, S.JOINTS_VERIFIED: ()})]):
    run("joints_verified needs no check (promotion after layout_verified)")

with patched([(S, "REQUIRES", {**S.REQUIRES, S.JOINTS_VERIFIED: ("C6", "C8")})]):
    run("C8 made part of the joints_verified rung")

with patched([(S, "CORE_CHECKS", S.CORE_CHECKS | {"C6"})]):
    run("a failed joint rejects the whole result")

with patched([(S, "CORE_CHECKS", S.CORE_CHECKS | {"C8"})]):
    run("a failed object fit rejects the whole result")

with patched([(S.StageResult, "status_verified", property(lambda self: S.is_verified(self.stage)))]):
    # Equivalent by construction, so no test can catch it: layout_verified is reached only when every CORE check passed,
    # and resolve_stage refuses a check that both passes and fails. So at layout_verified or above no CORE check can be in
    # failed_checks, and dropping that condition from status_verified changes nothing. It stays in the code as a guard.
    run("equivalent: status ignores failed core checks")

orig_of = E._Independent.of.__func__


def skipped_as_passed(cls, records, declared, schema):
    ind = orig_of(cls, records, declared, schema)
    joints = records.get("joints") or {}
    if joints.get("status") in ("not_declared", "not_applicable") and "C6" in ind.skipped:
        ind.skipped.pop("C6")
        ind.passed.add("C6")
        ind.joints = {"status": "verified", "joints": []}
    return ind


with patched([(E._Independent, "of", classmethod(skipped_as_passed)),
              (S, "joint_evidence_complete", always), (E, "joint_evidence_complete", always)]):
    run("no declared joints treated as C6 passed")

orig_independent = E._independent


def count_from_record(result, outcome, raw):
    """Bug: the declared count is taken from the record, so a record that drops a joint still looks complete."""
    n = len((outcome.records.get("joints") or {}).get("joints") or [])
    ind = E._Independent.of(outcome.records, n, result.get("schema"))
    if ind.evidence is not None and result.get("joints") is not None:
        result["joints_evidence"] = ind.evidence
    return ind


with patched([(E, "_independent", count_from_record)]):
    run("declared joint count read from the record, not the input")


def incomplete_counts_as_pass(cls, records, declared, schema):
    ind = orig_of(cls, records, declared, schema)
    if "C6" in ind.failed and (records.get("joints") or {}).get("status") == "verified":
        ind.failed.discard("C6")
        ind.skipped["C6"] = "incomplete evidence ignored"
    return ind


with patched([(E._Independent, "of", classmethod(incomplete_counts_as_pass))]):
    run("incomplete joint evidence reported as not run instead of failed")

orig_check = S.joint_evidence_complete


def scene_not_required(joints, declared):
    if not joints or joints.get("status") != "verified":
        return False
    trimmed = {**joints, "joints": [{**j, "insertion": {"pairwise": j.get("insertion", {}).get("pairwise", {}),
                                                        "scene": {n: {"passed": True, "blocked_by": []}
                                                                  for n in ("insert", "insert_a", "insert_b")}}}
                                    for j in joints.get("joints", [])]}
    return orig_check(trimmed, declared)


with patched([(S, "joint_evidence_complete", scene_not_required), (E, "joint_evidence_complete", scene_not_required)]):
    run("scene-wide insertion not required for promotion")

run("baseline again, mutations undone")
