"""Where does allocation time go? Times every placement attempt for one random world of the adversarial audit.
Run from the repository root: python submission/capture/profile_allocation.py 33"""
from __future__ import annotations

import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "fabrication"), str(ROOT)]

from backend.tests.test_allocation_adversarial import random_inventory, random_products  # noqa: E402
import offcut.allocation as A                                                                # noqa: E402

seed = int(sys.argv[1]) if len(sys.argv) > 1 else 33
rng = random.Random(seed)
inv, props = random_inventory(rng), random_products(rng)
print("inventory:", [(m["id"], m["length_mm"], m["width_mm"], m["quantity"], "outline" if m.get("outline_mm") else "", "damage" if m.get("damaged_mm") else "") for m in inv])
print("products:", [p["name"] for p in props])
orig = A._try_place
rows = []


def timed(product, pieces, settings):
    t0 = time.time()
    out = orig(product, pieces, settings)
    cands = [p for p in pieces if p.status == "available" and p.material_id in product.allowed_material_ids]
    rows.append((time.time() - t0, product.label, len(cands), sum(1 for p in cands if p.outline or p.excluded), out[0] is not None))
    return out


A._try_place = timed
from starlette.testclient import TestClient  # noqa: E402
import main                                   # noqa: E402

t0 = time.time()
TestClient(main.app).post("/api/v2/allocation/plan", json={"materials": inv, "proposals": props})
print(f"total {time.time() - t0:.1f} s, {len(rows)} placement attempts, in placer {sum(r[0] for r in rows):.1f} s")
for r in sorted(rows, reverse=True)[:8]:
    print(f"  {r[0]:6.1f} s  {r[1]:<28} candidates {r[2]:2d} (irregular {r[3]:2d})  placed={r[4]}")
fails = [r for r in rows if not r[4]]
print(f"failed attempts: {len(fails)} taking {sum(r[0] for r in fails):.1f} s")
