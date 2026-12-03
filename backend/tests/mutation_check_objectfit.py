"""Inject bugs into offcut.objectfit in memory and confirm the C8 tests notice. Nothing on disk is changed.

Run from the repository root:  python backend/tests/mutation_check_objectfit.py
Every mutation should print CAUGHT; every baseline line should print "all tests pass".
"""
import contextlib
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "fabrication"), str(ROOT)]
import pytest                                     # noqa: E402
import offcut.joints as J                         # noqa: E402
import offcut.objectfit as F                      # noqa: E402
from offcut.assembly import COLLISION_VOLUME_MM3, Prism, _polygonal  # noqa: E402
from offcut.stock_groups import SLOT_CLEARANCE_TOTAL_MM  # noqa: E402

TESTS = str(ROOT / "backend" / "tests" / "test_w1d_objectfit.py")


def run(label):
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
def patched(module, name, value):
    old = getattr(module, name)
    setattr(module, name, value)
    try:
        yield
    finally:
        setattr(module, name, old)


run("baseline (no mutation)")

orig_seat = F.seat_rule


def summed_seat(reference, candidates, tolerance=None):
    """Bug: contact area as the sum of the overlaps, so overlapping supports count twice."""
    rec = orig_seat(reference, candidates, tolerance)
    if rec["g_min_mm"] is None:
        return rec
    total = 0.0
    for f in candidates:
        if f.axis == reference.axis and f.normal == -reference.normal:
            g = reference.normal * (f.coord - reference.coord)
            o = _polygonal(reference.region.intersection(f.region))
            if o.area > J.EPS_AREA and g <= rec["g_min_mm"] + J.EPS_LEN:
                total += o.area
    rec["contact_area_mm2"] = total
    return rec


with patched(F, "seat_rule", summed_seat):
    run("union support area counted twice (sum of overlaps)")

with patched(F, "object_clearance", lambda check: (SLOT_CLEARANCE_TOTAL_MM, "declared")):
    run("slot clearance used as the object clearance")

orig_env = F.envelope_bounds


def grown_bottom(check):
    lo, hi = orig_env(check)
    k, s = J.parse_direction(check.up_axis)
    c, _ = F.object_clearance(check)
    lo, hi = dict(lo), dict(hi)
    if s > 0:
        lo[k] -= c
    else:
        hi[k] += c
    return lo, hi


with patched(F, "envelope_bounds", grown_bottom):
    run("envelope also grown at the bottom face")

with patched(F, "envelope_bounds", F.box_bounds):
    run("clearance envelope ignored (box only)")

orig_faces = F.faces
with patched(F, "faces", lambda q: orig_faces(Prism(q.iid, q.solid.convex_hull, q.u_axis, q.v_axis, q.n_axis,
                                                        q.u_offset, q.v_offset, q.n_offset, q.thickness))):
    run("slot voids counted as support (filled outline)")

with patched(F, "bottom_coordinate", lambda check: F.box_bounds(check)[0][J.parse_direction(check.up_axis)[0]]):
    run("up sign ignored for the bottom face")

with patched(F, "EPS_VOL", COLLISION_VOLUME_MM3):
    run("C5's 1 mm3 collision threshold used inside C8")

orig_check = F.check_object


def support_always_below(index, check, pieces):
    return orig_check(index, check.model_copy(update={"support": "below"}), pieces)


with patched(F, "check_object", support_always_below):
    run("support none treated as below")

with patched(F, "world_range", lambda: (-1e9, 1e9)):
    run("input range not derived from the schema")

with patched(J, "SEAT_TOLERANCE_MM", 1.0):
    run("seat tolerance widened to 1 mm")

run("baseline again, mutations undone")
