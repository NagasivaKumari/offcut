"""Review point (milestone 1): is flute direction enforced in placement, or only recorded in the inventory revision?

Setup, worked by hand. Part R is a 200 x 40 mm strip with ``grain: along_u`` (flutes must run along its 200 mm side).
The scrap is 60 mm along x ("length") by 260 mm along y ("width"). With the default 5 mm edge margin the usable area is
50 x 250 mm, so R fits only rotated by 90 or 270 degrees (40 wide, 200 tall), which puts its u axis along y.
  - flutes along "length" (x): every fitting rotation has the flutes across R. It must not be placed.
  - flutes along "width"  (y): rotation 90 or 270 is allowed and the validator's FLUTE_DIRECTION check passes.
  - flutes unknown:              nothing can be enforced. R is placed, and the result must say the direction was not checked.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "backend"))
sys.path.insert(0, str(_ROOT / "fabrication"))

import main                                                       # noqa: E402
from offcut.models import PlacedPartV2, PlanSettings              # noqa: E402
from offcut.proposal_schema_v2 import ProposalV2                  # noqa: E402
from offcut.proposals_v2 import compile_v2                        # noqa: E402
from offcut.stock_groups import stock_class_id                    # noqa: E402
from offcut.validation import validate_layout                     # noqa: E402

client = TestClient(main.app)
SC = stock_class_id("corrugated_cardboard", 4.0)


def strip(grain):
    return {"schema": "flat-sheet/2", "name": "Strip", "purpose": "A strip.", "stock_group": SC,
            "parts": [{"id": "R", "label": "R", "grain": grain, "outline_mm": [[0, 0], [200, 0], [200, 40], [0, 40]]}],
            "assembly": [{"instance": "R", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 0}]}


def scrap(flute, mid="m"):
    m = {"id": mid, "name": mid, "category": "corrugated_cardboard", "length_mm": 60, "width_mm": 260, "thickness_mm": 4.0,
         "quantity": 1}
    if flute is not None:
        m["flute_dir"] = flute
    return m


def verify(grain, *materials):
    r = client.post("/api/v2/proposals/verify", json={"proposal": strip(grain), "materials": list(materials)})
    assert r.status_code == 200, r.text
    return r.json()


def checks(r):
    return {c["id"]: c["passed"] for c in r["compatibility"]["placement"]["validation"]["checks"]}


def test_an_incompatible_scrap_is_not_used():
    r = verify("along_u", scrap("length"))
    assert r["status"] == "rejected" and r["failed_at"] == "material" and "C9" in r["verification"]["failed_checks"]
    assert [f["code"] for f in r["findings"] if f["severity"] == "error"] == ["NOTHING_PLACED"]
    assert r["design"] is None and r["compatibility"]["placement"] is None       # no cutting layout for this design


def test_a_compatible_scrap_is_used_and_the_validator_checks_the_direction():
    r = verify("along_u", scrap("width"))
    assert r["status"] == "verified"
    placed = r["compatibility"]["placement"]["placed"]
    assert [(q["instance_id"], q["rotation_deg"] % 180) for q in placed] == [("R", 90)]
    assert checks(r)["FLUTE_DIRECTION"] is True
    assert "FLUTE_DIRECTION_NOT_CHECKED" not in [f["code"] for f in r["findings"]]


def test_with_both_scraps_only_the_compatible_one_is_used():
    r = verify("along_u", scrap("length", "across"), scrap("width", "along"))
    assert r["status"] == "verified"
    sheets = r["compatibility"]["placement"]["sheets"]
    assert [s["material_id"] for s in sheets if s["parts_placed"]] == ["along"]


def test_the_validator_rejects_a_flute_violation_independently_of_the_placer():
    """Take the accepted layout and hand it to the validator with the sheet's flutes along x instead: it must fail."""
    r = verify("along_u", scrap("width"))
    placed = [PlacedPartV2.model_validate(q) for q in r["compatibility"]["placement"]["placed"]]
    t = compile_v2(ProposalV2.model_validate(strip("along_u")), 4.0, stock_class_id=SC).template
    parts = {"R": t.part_map()["R"]}
    good = validate_layout(parts, placed, [], [(60, 260, None, [], "width")], PlanSettings(), flute_axis={"R": "u"})
    bad = validate_layout(parts, placed, [], [(60, 260, None, [], "length")], PlanSettings(), flute_axis={"R": "u"})
    assert good.passed and not bad.passed
    flute = next(c for c in bad.checks if c.id == "FLUTE_DIRECTION")
    assert flute.passed is False and "flutes would run across its u axis" in flute.detail


def test_an_unknown_flute_direction_is_reported_as_not_checked():
    """Unsupported case: the direction cannot be enforced, so the result says it was not checked."""
    r = verify("along_u", scrap(None))
    assert r["status"] == "verified"
    assert "FLUTE_DIRECTION" not in checks(r)                  # the validator had nothing to check
    warn = [f for f in r["findings"] if f["code"] == "FLUTE_DIRECTION_NOT_CHECKED"]
    assert len(warn) == 1 and warn[0]["severity"] == "warning"
    assert warn[0]["data"] == {"parts": ["R"], "material_ids": ["m"]} and "was not checked" in warn[0]["message"]


@pytest.mark.parametrize("flute", ["length", "width", None])
def test_a_part_without_a_declared_grain_is_never_constrained(flute):
    r = verify("any", scrap(flute))
    assert r["status"] == "verified"
    assert "FLUTE_DIRECTION" not in checks(r)
    assert "FLUTE_DIRECTION_NOT_CHECKED" not in [f["code"] for f in r["findings"]]
