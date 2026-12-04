"""Writes frontend/test/fixtures/proposals-evaluate-multi-piece.json from the REAL engine (in process), so frontend tests assert
real geometry. One check of the sample divider (written during development with the Kiro coding assistant) with each panel bound
to its own source piece: panel A to an original scrap piece, panel B to a saved remnant with an L outline and an excluded region.
A third piece is sent and left unused. Run from the repository root: python submission/capture/make_multi_piece_fixture.py"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "fabrication")]

from starlette.testclient import TestClient  # noqa: E402
import main                                   # noqa: E402

client = TestClient(main.app)
divider = json.loads((ROOT / "prototype/pen-brush-divider/proposal.json").read_text(encoding="utf-8"))
proposal = copy.deepcopy(divider)
proposal["parts"][0]["sources"] = ["SCR-AAAAAA#1"]
proposal["parts"][1]["sources"] = ["RMN-0000000000000a"]


def mat(mid, name, w, h, **kw):
    return {"id": mid, "name": name, "category": "corrugated_cardboard", "length_mm": w, "width_mm": h, "thickness_mm": 4.0, "quantity": 1, **kw}


materials = [
    mat("SCR-AAAAAA#1", "Box flap", 140, 70),
    mat("RMN-0000000000000a", "Remnant of SCR-CCCCCC (op1, plan aaaaaa)", 200, 150,
        outline_mm=[[0, 0], [200, 0], [200, 70], [70, 70], [70, 150], [0, 150]], damaged_mm=[[[20, 90], [50, 90], [50, 130], [20, 130]]]),
    mat("SCR-BBBBBB#1", "Spare lid", 140, 70),
]
req = {"materials": materials, "proposals": [proposal], "settings": {"clearance_mm": 3.0, "edge_margin_mm": 5.0, "rotations": [0, 90, 180, 270]}}
resp = client.post("/api/v2/proposals/evaluate", json=req)
assert resp.status_code == 200, resp.text
body = resp.json()
r = body["results"][0]
assert r["status"] == "verified", r["findings"]
out = ROOT / "frontend" / "test" / "fixtures" / "proposals-evaluate-multi-piece.json"
out.write_text(json.dumps({"request": req, "response": body}, indent=1) + "\n", encoding="utf-8", newline="\n")
print("wrote", out, "stage:", r["verification"]["stage"], "sheets:",
      [(s["material_id"], s["parts_placed"]) for s in r["compatibility"]["placement"]["sheets"]], "bytes:", out.stat().st_size)
