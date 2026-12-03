"""Inject bugs into offcut.joints in memory and confirm the C6 tests notice. Nothing on disk is changed.

Run from the repository root:  python backend/tests/mutation_check_joints.py
Every mutation should print CAUGHT; every baseline line should print "all tests pass".
"""
import contextlib
import dataclasses
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "fabrication"), str(ROOT)]
import pytest                                    # noqa: E402
import offcut.joints as J                        # noqa: E402
from offcut.assembly import COLLISION_VOLUME_MM3  # noqa: E402

TESTS = str(ROOT / "backend" / "tests" / "test_w1d_joints.py")


def run(label):
    """A line starting 'baseline' must report 'all tests pass'; every other line must report 'CAUGHT'."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = pytest.main([TESTS, "-q", "-p", "no:cacheprovider", "--no-header", "--tb=no"])
    last = [ln for ln in buf.getvalue().splitlines() if ln.strip()][-1]
    if label.startswith("baseline"):
        verdict = "all tests pass" if code == 0 else "UNEXPECTED FAILURE"
    else:
        verdict = "CAUGHT" if code != 0 else "MISSED: the tests did not notice this bug"
    print(f"{label:58s} -> {verdict}  ({last.strip()})")


@contextlib.contextmanager
def patched(name, value):
    old = getattr(J, name)
    setattr(J, name, value)
    try:
        yield
    finally:
        setattr(J, name, old)


run("baseline (no mutation)")

orig_sweep = J.sweep
with patched("sweep", lambda p, axis, sign, d: orig_sweep(p, axis, sign, 0.0)):
    run("sweep term dropped (member tested only where it ends)")

orig_bottom = J.slot_bottom_face
with patched("slot_bottom_face", lambda m, s: dataclasses.replace(orig_bottom(m, s), normal=-orig_bottom(m, s).normal)):
    run("seat normal sigma negated")

with patched("EPS_VOL", COLLISION_VOLUME_MM3):
    run("C5's 1 mm3 collision threshold used inside C6")

orig_check = J._insertion_check
with patched("_insertion_check",
             lambda m, axis, sign, obs, mouth_ok: orig_check(m, axis, sign, obs, None if mouth_ok is None else True)):
    run("mouth condition skipped")

with patched("scene_obstacles", lambda scene, moving: [m.solid for m in scene if m.iid in ("A", "B", "H", "G") and m.iid != moving]):
    run("scene obstacles = the partner only (third pieces ignored)")

orig_cross = J.check_cross_lap


def agree(*args, **kw):
    rec = orig_cross(*args, **kw)
    scene = rec["insertion"]["scene"]
    if scene["insert_a"]["volume_ok"] != scene["insert_b"]["volume_ok"]:
        raise J.InsertionInconsistent("scene directions differ")
    return rec


with patched("check_cross_lap", agree):
    run("the two scene directions required to agree")

orig_findings = J._insertion_findings
with patched("_insertion_findings", lambda j, name, slot, pair, scene: orig_findings(j, name, slot, pair, {**scene, "volume_ok": True})):
    run("joint passed on pairwise results alone")

orig_invariant = J._check_invariant
with patched("_check_invariant", lambda pair, scene: None):
    run("pairwise-implies-scene invariant removed")

with patched("SEAT_TOLERANCE_MM", 1.0):
    run("seat tolerance widened to 1 mm")

with patched("MAX_PLAY_MM", 0.6):
    run("play limit widened to 0.6 mm")

orig_start = J.start_distance


def local_start(p, axis, sign, obstacles):
    """Bug: part coordinates (first polygon axis) instead of transformed world bounds."""
    if not obstacles:
        return J.START_CLEARANCE_MM
    lo = min(o.solid.bounds[0] for o in obstacles)
    hi = max(o.solid.bounds[2] for o in obstacles)
    p_lo, p_hi = p.solid.bounds[0], p.solid.bounds[2]
    return max(0.0, (p_hi - lo) if sign > 0 else (hi - p_lo)) + J.START_CLEARANCE_MM


with patched("start_distance", local_start):
    run("start distance from part coordinates, not world")

with patched("start_distance", lambda p, axis, sign, obstacles: orig_start(p, axis, sign, list(obstacles)[:1])):
    run("start distance from the first obstacle only")

with patched("start_distance", lambda p, axis, sign, obstacles: orig_start(p, axis, sign, obstacles) - J.START_CLEARANCE_MM):
    run("start distance without the 1 mm clearance")

run("baseline again, mutations undone")
