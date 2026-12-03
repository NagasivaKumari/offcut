"""
Generate the cutting sheet for the "Pen and brush cross divider" prototype with the real Offcut engine.

This calls the application's own endpoints in-process (the same code the web app uses):
  POST /api/v2/proposals/evaluate   compile and verify the proposal against your piece
  POST /api/v2/sheet.svg            the cutting sheet, produced only from a complete validated layout

Nothing here designs anything. The proposal is the imported sample in proposal.json (written during
development with the Kiro coding assistant; no AI service is called). If the engine does not verify the
layout on your piece, no cutting sheet is written.

Usage (from the repository root):
  python prototype/pen-brush-divider/generate_sheet.py
  python prototype/pen-brush-divider/generate_sheet.py --length 200 --width 140 --thickness 3.9 --out my-sheet

The sample is built for 4.0 mm material and accepts 3.7 to 4.2 mm. Measure your board first.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "fabrication")]

from starlette.testclient import TestClient  # noqa: E402

import main  # noqa: E402

DEFAULT = {"length_mm": 150.0, "width_mm": 130.0, "thickness_mm": 4.0, "name": "Cardboard piece 150 x 130"}


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def piece_payload(length: float, width: float, thickness: float, name: str) -> dict:
    return {"id": "proto-card", "name": name, "category": "corrugated_cardboard",
            "length_mm": length, "width_mm": width, "thickness_mm": thickness, "quantity": 1}


def generate(piece: dict, proposal: dict) -> dict:
    """Returns {"result", "svg"}. ``svg`` is None unless the layout is verified and complete."""
    client = TestClient(main.app)
    ev = client.post("/api/v2/proposals/evaluate", json={"materials": [piece], "proposals": [proposal]})
    ev.raise_for_status()
    result = ev.json()["results"][0]
    if result["status"] != "verified":
        return {"result": result, "svg": None}
    body = {"design_id": result["design_id"], "materials": [piece], "proposal": result["proposal"]}
    sheet = client.post("/api/v2/sheet.svg?sheet=0", json=body)
    sheet.raise_for_status()
    return {"result": result, "svg": sheet.text}


def main_cli() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--length", type=float, default=DEFAULT["length_mm"], help="piece length in mm")
    ap.add_argument("--width", type=float, default=DEFAULT["width_mm"], help="piece width in mm")
    ap.add_argument("--thickness", type=float, default=DEFAULT["thickness_mm"], help="measured thickness in mm")
    ap.add_argument("--name", default=None, help="label printed on the sheet")
    ap.add_argument("--out", default=str(HERE), help="output directory (default: this folder)")
    ap.add_argument("--stamp", default=None, help="UTC timestamp to record (default: now)")
    args = ap.parse_args()

    name = args.name or f"Cardboard piece {args.length:g} x {args.width:g}"
    proposal_text = (HERE / "proposal.json").read_text(encoding="utf-8")
    proposal = json.loads(proposal_text)
    piece = piece_payload(args.length, args.width, args.thickness, name)
    out = generate(piece, proposal)
    result = out["result"]
    v = result["verification"]
    print(f"stage: {v['label']} ({v['stage']}); status: {result['status']}")
    if out["svg"] is None:
        for f in result["findings"]:
            if f["severity"] != "info":
                print(f"  {f['severity']} {f['check']} {f['code']}: {f['message']}")
        print("No cutting sheet written: the engine did not verify a complete layout on this piece.")
        return 1

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    svg = out["svg"]
    inventory_text = json.dumps(piece, indent=2) + "\n"
    record = {
        "generated_utc": args.stamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "design_id": result["design_id"],
        "stage": v["stage"],
        "stage_label": v["label"],
        "stage_meaning": v["meaning"],
        "checks_not_run": [f"{c['check']} {c['name']}: {c['reason']}" for c in v["checks_not_run"]],
        "proposal": {
            "file": "proposal.json", "sha256": _sha256(proposal_text), "source": "imported",
            "authorship": ("Written during development with the Kiro coding assistant. Not produced by Offcut's "
                           "engine, and no AI service was called."),
        },
        "inventory": {"file": "inventory.json", "sha256": _sha256(inventory_text)},
        "settings": {"clearance_mm": 3, "edge_margin_mm": 5, "rotations": [0, 90, 180, 270]},
        "cutting_sheet": {"file": "cutting-sheet.svg", "sha256": _sha256(svg),
                          "generated_by": "Offcut engine, POST /api/v2/sheet.svg (validated layout only)"},
        "physical_status": "NOT BUILT. See physical-test-log.md.",
    }
    (outdir / "inventory.json").write_text(inventory_text, encoding="utf-8", newline="\n")
    (outdir / "cutting-sheet.svg").write_text(svg, encoding="utf-8", newline="\n")
    (outdir / "generation-record.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote inventory.json, cutting-sheet.svg and generation-record.json to {outdir}")
    print(f"design id {result['design_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main_cli())
