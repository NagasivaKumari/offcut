"""Writes frontend/test/fixtures/allocation-plan.json from the REAL engine (in process), so frontend tests assert real geometry.
Run from the repository root: python submission/capture/make_allocation_fixture.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "fabrication")]

from starlette.testclient import TestClient  # noqa: E402
import main                                   # noqa: E402
from offcut.stock_groups import stock_class_id  # noqa: E402

client = TestClient(main.app)
sc = stock_class_id("corrugated_cardboard", 4.0)
divider = json.loads((ROOT / "prototype/pen-brush-divider/proposal.json").read_text(encoding="utf-8"))
stand = {**json.loads((ROOT / "backend/tests/data/phone_stand.flat-sheet-2.json").read_text(encoding="utf-8")), "stock_group": sc}
materials = [{"id": "SCR-DEMO01#1", "name": "Moving-box corrugated", "category": "corrugated_cardboard", "length_mm": 420, "width_mm": 297,
              "thickness_mm": 4.0, "quantity": 1, "damaged_mm": [[[300, 200], [340, 200], [340, 240], [300, 240]]], "flute_dir": "length"}]
req = {"materials": materials, "proposals": [divider, stand], "settings": {"clearance_mm": 3.0, "edge_margin_mm": 5.0, "rotations": [0, 90, 180, 270]},
       "search": "all_orders", "max_seconds": 30}
resp = client.post("/api/v2/allocation/plan", json=req)
assert resp.status_code == 200, resp.text
body = resp.json()
body["search"]["seconds"] = 0.0                                  # wall-clock time is not part of the fixture
out = ROOT / "frontend" / "test" / "fixtures" / "allocation-plan.json"
out.write_text(json.dumps({"request": req, "response": body}, indent=1) + "\n", encoding="utf-8", newline="\n")
print("wrote", out, "check:", body["check"]["passed"], "ops:", [o["id"] for o in body["operations"]], "bytes:", out.stat().st_size)
