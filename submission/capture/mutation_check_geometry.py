"""
Mutation check for the scrap geometry input: break one rule at a time and confirm the unit tests fail.
Run from the repository root with no other writer active:  python submission/capture/mutation_check_geometry.py
Every source file touched is restored in a ``finally`` block.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

FE = Path("frontend")
SG = FE / "lib/geometry/scrapGeometry.ts"
PG = FE / "lib/production/geometry.ts"
ST = FE / "lib/storage/scrapTypes.ts"
SL = FE / "lib/storage/scrapLock.ts"
MA = FE / "lib/materials.ts"
MUTANTS = {
    "G1 containment tests vertices only (a region may bridge a notch)": (PG, "      if (!pointInRing([a[0] + (b[0] - a[0]) * m, a[1] + (b[1] - a[1]) * m], outer)) return false;", "      if (false) return false;"),
    "G2 a hole may touch the outline": (SG, '} else if (r.kind === "hole" && boundariesTouch(r.ring, base)) {', "} else if (false) {"),
    "G3 overlapping regions are not noticed": (SG, "if (!A.ring || !B.ring || !ringsInteract(A.ring, B.ring)) continue;", "continue;"),
    "G4 the engine's 1 mm2 minimum is relaxed": (PG, "export const MIN_RING_AREA_MM2 = 1;", "export const MIN_RING_AREA_MM2 = 0.01;"),
    "G5 damage may lie outside the piece": (SG, "      if (!ringWithin(r.ring, base)) {", "      if (false) {"),
    "G6 the outline is not moved into its own frame": (SG, "outline = move(input.outline, b.minX, b.minY);", "outline = input.outline.map((p) => [p[0], p[1]] as Pt);"),
    "G7 more than 4 decimals are accepted": (SG, "if ((p.split(\".\")[1] ?? \"\").length > MAX_DECIMALS) {", "if (false) {"),
    "G8 invalid stored geometry is read back": (ST, "if (geo.present && storedGeometryProblems(", "if (false && storedGeometryProblems("),
    "G9 an unreadable saved record does not lock a scrap": (SL, "if (unreadable > 0) {", "if (false) {"),
    "G10 grain is not part of the stock": (SL, '"quantity", "outline_mm", "holes_mm", "damage_mm", "flute_dir"] as const;', '"quantity", "outline_mm", "holes_mm", "damage_mm"] as const;'),
    "G11 damage is sent before holes": (SG, "const excluded = [...s.holes_mm, ...s.damage_mm];", "const excluded = [...s.damage_mm, ...s.holes_mm];"),
    "G12 the checker path sends a bounding box": (MA, "    ...scrapEngineGeometry(s),", ""),
    "G13 a damage region inside a hole is not recognised": (SG, 'if (second.kind === "damage" && first.kind === "hole" && ringWithin(second.ring!, first.ring!))', "if (false)"),
    "G14 the region count limit is raised": (SG, "export const MAX_REGIONS = 20;", "export const MAX_REGIONS = 40;"),
}
TESTS = ["lib/geometry", "lib/storage/scrapGeometry", "lib/storage/scrapTypes"]


def run() -> str:
    r = subprocess.run("pnpm exec vitest run " + " ".join(TESTS), cwd=FE, capture_output=True, text=True, encoding="utf-8", errors="replace", shell=True)
    lines = [ln.strip() for ln in (r.stdout + r.stderr).splitlines() if ln.strip().startswith("Tests ")]
    return lines[-1] if lines else "no result"


def main() -> int:
    originals = {p: p.read_text(encoding="utf-8") for p in {m[0] for m in MUTANTS.values()}}
    for name, (path, a, _) in MUTANTS.items():
        assert originals[path].count(a) == 1, f"pattern for {name!r} not found exactly once in {path}"
    survived = []
    try:
        for name, (path, a, b) in MUTANTS.items():
            path.write_text(originals[path].replace(a, b), encoding="utf-8", newline="\n")
            line = run()
            path.write_text(originals[path], encoding="utf-8", newline="\n")
            print(f"{name}: {line}")
            if "failed" not in line:
                survived.append(name)
    finally:
        for p, text in originals.items():
            p.write_text(text, encoding="utf-8", newline="\n")
    print("restored:", run())
    print("SURVIVING MUTANTS:", survived or "none")
    return 1 if survived else 0


if __name__ == "__main__":
    raise SystemExit(main())
