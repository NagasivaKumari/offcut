"""Writes frontend/test/fixtures/proposals-evidence.json from the REAL engine (in process), so frontend tests assert real geometry
and real stage values for proposals checked against IRREGULAR scraps. Nothing in the output is edited after the engine answers.
Run from the repository root: python submission/capture/make_proposal_evidence_fixture.py

Cases
  l_scrap  : the seven bundled sample proposals plus three flat-sheet/2 proposals, on an L-shaped corrugated scrap (one hole, one
             damaged corner, flutes along the length) next to the demo lids and plywood.
  u_scrap  : the pen-and-brush divider on a U-shaped scrap only. Its bounding box would hold the design; the polygon does not.
The sample proposals were written during development with the Kiro coding assistant. They are not output of the app.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "fabrication")]
from starlette.testclient import TestClient  # noqa: E402
import main                                   # noqa: E402

client = TestClient(main.app)
scenario = json.loads((ROOT / "frontend/lib/proposals/demo-scenario.json").read_text(encoding="utf-8"))
three = json.loads((ROOT / "submission/demo/three-proposals.json").read_text(encoding="utf-8"))["proposals"]
settings = {"clearance_mm": 3.0, "edge_margin_mm": 5.0, "rotations": [0, 90, 180, 270]}

L_OUTLINE = [[0, 0], [420, 0], [420, 150], [200, 150], [200, 297], [0, 297]]
L_HOLE = [[30, 30], [60, 30], [60, 60], [30, 60]]
L_DAMAGE = [[380, 0], [420, 0], [420, 30], [380, 30]]
U_OUTLINE = [[0, 0], [200, 0], [200, 200], [160, 200], [160, 40], [40, 40], [40, 200], [0, 200]]


def evaluate(materials, proposals, note):
    req = {"materials": materials, "settings": settings, "origin_note": note, "proposals": proposals,
           "compile_options": {"min_feature_mm": None, "inventory_revision": None}}
    resp = client.post("/api/v2/proposals/evaluate", json=req)
    assert resp.status_code == 200, resp.text
    return {"request": req, "response": resp.json()}


demo = scenario["materials"]
l_box = {**demo[0], "id": "scrap-L", "name": "Moving-box offcut (L, damaged)", "outline_mm": L_OUTLINE,
         "damaged_mm": [L_HOLE, L_DAMAGE], "flute_dir": "length"}
l_materials = [l_box, *demo[1:]]
u_material = {"id": "scrap-U", "name": "U offcut", "category": "corrugated_cardboard", "length_mm": 200, "width_mm": 200,
              "thickness_mm": 4.0, "quantity": 1, "outline_mm": U_OUTLINE}
divider_v1 = next(p for p in scenario["proposals"] if p["name"] == "Pen and brush cross divider")

# the three flat-sheet/2 proposals name a stock class: ask the engine for the class of the L scrap's category and thickness
sg = client.post("/api/v2/proposals/stock-groups", json={"materials": l_materials})
assert sg.status_code == 200, sg.text
groups = sg.json()["groups"]
g_l = next(g for g in groups if g.get("category") == "corrugated_cardboard" and g["thickness_mm"] == 4.0)
three_bound = [{**p, "stock_group": g_l["stock_class_id"]} for p in three[:2]]      # divider and phone stand (the engine takes at most 10 proposals)
# a label without the inventory revision it was read from: the engine refuses it (INVENTORY_REVISION_REQUIRED)
label_only = {**three[1], "name": "Phone stand naming stock class by label only", "stock_group": g_l["label"]}

out = {
    "note": "Real engine output, written by submission/capture/make_proposal_evidence_fixture.py. Sample proposals were written during "
            "development with the Kiro coding assistant; they are not output of the app.",
    "cases": {
        "l_scrap": evaluate(l_materials, [*scenario["proposals"], *three_bound, label_only], scenario["origin_note"]),
        "u_scrap": evaluate([u_material], [divider_v1], scenario["origin_note"]),
    },
}
path = ROOT / "frontend" / "test" / "fixtures" / "proposals-evidence.json"
path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
for name, case in out["cases"].items():
    print(name)
    for r in case["response"]["results"]:
        print("  ", r["status"], r["verification"]["stage"], r["failed_at"], r["verification"]["failed_checks"], "|", r["name"])
print("wrote", path, path.stat().st_size, "bytes")
