"""
Mutation check for the allocation engine and its independent checker: break one rule at a time and confirm the tests fail.
Run from the repository root (no other writer active): python submission/capture/mutation_check_allocation.py
Every source file touched is restored in a ``finally`` block.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ENGINE = Path("backend/offcut/allocation.py")
CHECK = Path("backend/offcut/allocation_check.py")
MUTANTS = {
    "M1 consumed piece stays available": (ENGINE, 'piece.status, piece.consumed_by = "consumed", op_id', "piece.consumed_by = op_id"),
    "M2 zero kerf in remnants": (ENGINE, "derive_remnants(piece, solids, settings.clearance_mm, op_id)", "derive_remnants(piece, solids, 0.0, op_id)"),
    "M3 remnant offset dropped": (ENGINE, "origin_in_root=(round(piece.origin_in_root[0] + minx, 4), round(piece.origin_in_root[1] + miny, 4))",
                                  "origin_in_root=piece.origin_in_root"),
    "M4 damage ignored when deriving": (ENGINE, "g = g.difference(unary_union([Polygon(r) for r in self.excluded]))", "pass"),
    "M5 class filter removed": (ENGINE, "p.material_id in product.allowed_material_ids", "True"),
    "M6 shared prefix state is mutated, not copied": (ENGINE, "pieces = copy.deepcopy(state.pieces)", "pieces = state.pieces"),
    "M7 checker ignores root damage": (CHECK, "if mine.symmetric_difference(theirs).area > TOL_AREA:", "if False:"),
    "M8 checker ignores cross-operation clearance": (CHECK, "if dist < clearance_mm - TOL_MM:", "if False:"),
    "M9 checker ignores the edge margin": (CHECK, "if gap < edge_margin_mm - TOL_MM:", "if False:"),
    "M10 checker accepts a piece cut twice": (CHECK, "if pid in consumed_by:", "if False:"),
    "M11 remnant clearance check removed": (CHECK, "if d < clearance_mm - TOL_MM:", "if False:"),
}
TESTS = ["backend/tests/test_allocation.py"]


def run() -> str:
    r = subprocess.run([sys.executable, "-m", "pytest", *TESTS, "-q", "-p", "no:cacheprovider"], capture_output=True, text=True)
    return r.stdout.strip().splitlines()[-1]


def main() -> int:
    originals = {p: p.read_text(encoding="utf-8") for p in {m[0] for m in MUTANTS.values()}}
    for name, (path, a, _) in MUTANTS.items():
        assert originals[path].count(a) == 1, f"pattern for {name} not found exactly once in {path}"
    survived = []
    try:
        for name, (path, a, b) in MUTANTS.items():
            path.write_text(originals[path].replace(a, b), encoding="utf-8", newline="\n")
            line = run()
            path.write_text(originals[path], encoding="utf-8", newline="\n")
            print(f"{name}: {line}")
            if " failed" not in line:
                survived.append(name)
    finally:
        for p, text in originals.items():
            p.write_text(text, encoding="utf-8", newline="\n")
    print("restored:", run())
    print("SURVIVING MUTANTS:", survived or "none")
    return 1 if survived else 0


if __name__ == "__main__":
    raise SystemExit(main())
