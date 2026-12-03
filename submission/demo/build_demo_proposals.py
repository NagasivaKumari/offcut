"""Builds submission/demo/three-proposals.json from files already in the repository (no new geometry)."""
import json, pathlib
root = pathlib.Path(__file__).resolve().parents[2]
CORRUGATED_4MM = "sc-b130f378fa26"
divider = json.loads((root / "prototype/pen-brush-divider/proposal.json").read_text(encoding="utf-8"))
stand = json.loads((root / "backend/tests/data/phone_stand.flat-sheet-2.json").read_text(encoding="utf-8"))
stand["stock_group"] = CORRUGATED_4MM
second = dict(divider, name="Second cross divider")
out = root / "submission/demo/three-proposals.json"
out.write_text(json.dumps({"proposals": [divider, stand, second]}, indent=1) + "\n", encoding="utf-8")
print("written", out.relative_to(root), len(out.read_text(encoding="utf-8")), "chars")
