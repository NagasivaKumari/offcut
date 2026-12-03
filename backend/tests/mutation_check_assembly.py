"""Inject bugs into offcut.assembly in memory and confirm the geometry tests notice. Nothing on disk is changed.

Run from the repository root:  python backend/tests/mutation_check_assembly.py
Every mutation should print CAUGHT; every baseline line should print "all tests pass".
"""
import contextlib, io, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "fabrication"), str(ROOT)]
import pytest
import offcut.assembly as asm
from shapely.geometry import Polygon

TESTS = str(ROOT / "backend" / "tests" / "test_assembly_geometry.py")


def run(label):
    """A line starting 'baseline' must report 'all tests pass'; every other line must report 'CAUGHT'."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = pytest.main([TESTS, "-q", "-p", "no:cacheprovider", "-x", "--no-header", "--tb=no"])
    last = [l for l in buf.getvalue().splitlines() if l.strip()][-1]
    if label.startswith("baseline"):
        verdict = "all tests pass" if code == 0 else "UNEXPECTED FAILURE"
    else:
        verdict = "CAUGHT" if code != 0 else "MISSED: the tests did not notice this bug"
    print(f"{label:46s} -> {verdict}  ({last.strip()})")


run("baseline (no mutation)")

orig_slice = asm._slice_length
asm._slice_length = lambda region, w, lo, hi: orig_slice(region, w, lo, hi) * 1.05
run("slice lengths 5% too long")
asm._slice_length = orig_slice

orig_polygon_in = asm.Prism.polygon_in
asm.Prism.polygon_in = lambda self, axes: Polygon(orig_polygon_in(self, axes).convex_hull)
run("concave polygons replaced by convex hulls")
asm.Prism.polygon_in = orig_polygon_in

def patch_everywhere(name, new):
    """Rebind ``name`` in every loaded module that imported it, and return the originals."""
    saved = []
    for mod in list(sys.modules.values()):
        if mod is not None and getattr(mod, name, None) is orig[name]:
            saved.append((mod, getattr(mod, name)))
            setattr(mod, name, new)
    return saved


def restore(saved, name):
    for mod, val in saved:
        setattr(mod, name, val)


orig = {"shared_volume": asm.shared_volume, "touching": asm.touching}
run("baseline with name-patching harness")

saved = patch_everywhere("shared_volume", lambda a, b: orig["shared_volume"](a, b) * (0.5 if a.n_axis == b.n_axis else 1.0))
run("same-normal volume halved")
restore(saved, "shared_volume")

saved = patch_everywhere("touching", lambda a, b, grow=asm.CONTACT_GROW_MM: orig["touching"](a, b, grow * 0.5))
run("touch distance halved")
restore(saved, "touching")

saved = patch_everywhere("touching", lambda a, b, grow=asm.CONTACT_GROW_MM: orig["touching"](a, b, grow * 2))
run("touch distance doubled")
restore(saved, "touching")

run("baseline again, mutations undone")
