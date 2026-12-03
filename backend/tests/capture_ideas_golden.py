"""
Writes backend/tests/data/ideas_golden.json: the full /api/v2/ideas response for a fixed set of inventories.

    python backend/tests/capture_ideas_golden.py

Run once, before a change to the ideas search, so that test_ideas_golden.py can prove the change leaves every
response identical. Not collected by pytest. Never run it to make a failing golden test pass: a difference is
a behaviour change, to be reported, not re-captured.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from starlette.testclient import TestClient  # noqa: E402

from backend.main import app  # noqa: E402

OUT = Path(__file__).resolve().parent / "data" / "ideas_golden.json"


def _mat(mid, name, cat, length, width, t, **extra):
    return {"id": mid, "name": name, "category": cat, "length_mm": length, "width_mm": width,
            "thickness_mm": t, "quantity": extra.pop("quantity", 1), **extra}


CASES = {
    # The pieces workflow.spec.ts:343 has when it opens Discover Designs
    "workflow_343": [
        _mat("desk", "Old desk offcut", "cardboard", 400, 300, 4.0),
        _mat("cereal", "Cereal box side", "cardboard", 140, 140, 4.0),
        _mat("tray", "Small tray", "cardboard", 90, 60, 4.0),
        _mat("ply", "Plywood strip", "plywood", 400, 200, 6.0),
    ],
    "two_cardboard": [
        _mat("lid", "Shoebox lid", "cardboard", 300, 200, 4.0),
        _mat("box", "Box side", "cardboard", 350, 250, 4.0),
    ],
    "single_lid": [_mat("lid", "Shoebox lid", "cardboard", 300, 200, 4.0)],
    "irregular_damaged_fluted": [
        _mat("odd", "Cut-corner sheet", "cardboard", 320, 260, 4.0,
             outline_mm=[[0, 0], [320, 0], [320, 200], [260, 260], [0, 260]],
             damaged_mm=[[[100, 100], [140, 100], [140, 140], [100, 140]]], flute_dir="length"),
        _mat("strip", "Long strip", "cardboard", 420, 90, 4.0, quantity=3),
    ],
    "too_small_and_unmeasured": [
        _mat("tiny", "Tiny piece", "cardboard", 60, 40, 4.0),
        {"id": "unk", "name": "Unmeasured", "category": "cardboard", "length_mm": 300, "width_mm": 200,
         "thickness_mm": None, "quantity": 1},
    ],
}


def responses() -> dict:
    client = TestClient(app)
    out = {}
    for name, materials in CASES.items():
        r = client.post("/api/v2/ideas", json={"materials": materials})
        out[name] = {"request": {"materials": materials}, "status": r.status_code, "response": r.json()}
    return out


if __name__ == "__main__":
    data = responses()
    OUT.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({len(data)} cases)")
