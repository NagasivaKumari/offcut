"""
The /api/v2/ideas response is pinned for a fixed set of inventories (backend/tests/data/ideas_golden.json,
captured before the milestone 6 latency work). Any change to the ideas search must leave every response,
including verdicts, summaries, sizes and the materials used, exactly equal.

Limitation: the golden covers five inventories, not every possible one. The sheet statistics that the search
now skips (offcut suggestions and unused regions) are not part of the ideas response, so this test cannot see
them; test_layout_extras_* below checks them directly.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from backend.main import app
from backend.offcut.compatibility import check_compatibility
from backend.offcut.generators import resolve
from backend.offcut.models import MaterialIn, PlanSettings
from backend.offcut.placement_shape import place_design

GOLDEN = json.loads((Path(__file__).resolve().parent / "data" / "ideas_golden.json").read_text(encoding="utf-8"))
client = TestClient(app)


@pytest.mark.parametrize("name", sorted(GOLDEN))
def test_ideas_response_equals_golden(name: str) -> None:
    case = GOLDEN[name]
    r = client.post("/api/v2/ideas", json=case["request"])
    assert r.status_code == case["status"]
    assert r.json() == case["response"]


def test_golden_covers_found_and_unavailable_ideas() -> None:
    kinds = {i["kind"] for c in GOLDEN.values() for i in c["response"]["ideas"]}
    assert {"tray", "organizer", "divider", "coasters", "fixed"} <= kinds
    assert any(c["response"]["unavailable"] for c in GOLDEN.values())
    assert any(not c["response"]["ideas"] for c in GOLDEN.values())


MATS = [MaterialIn(id="lid", name="Shoebox lid", category="cardboard", length_mm=300, width_mm=200, thickness_mm=4.0)]
DESIGN = "grid:t=4;a=115;b=65;h=25;na=2;nb=2;base=1"


def test_layout_extras_off_keeps_placement_validation_and_verdict_identical() -> None:
    tpl = resolve(DESIGN)
    full = place_design(tpl, MATS, PlanSettings())
    lean = place_design(tpl, MATS, PlanSettings(), layout_extras=False)
    assert full.success and lean.success
    assert lean.placed == full.placed
    assert lean.unplaced == full.unplaced
    assert lean.validation == full.validation
    assert (lean.status, lean.message) == (full.status, full.message)
    for a, b in zip(full.sheets, lean.sheets):
        assert (b.parts_placed, b.part_area_mm2, b.utilization) == (a.parts_placed, a.part_area_mm2, a.utilization)
    c_full = check_compatibility(tpl, MATS, PlanSettings())
    c_lean = check_compatibility(tpl, MATS, PlanSettings(), layout_extras=False)
    assert (c_lean.verdict, c_lean.summary, c_lean.findings) == (c_full.verdict, c_full.summary, c_full.findings)


def test_layout_extras_off_omits_only_offcuts_and_unused_regions() -> None:
    tpl = resolve(DESIGN)
    full = place_design(tpl, MATS, PlanSettings())
    lean = place_design(tpl, MATS, PlanSettings(), layout_extras=False)
    assert full.sheets[0].offcuts, "the full layout reports an offcut on this sheet"
    assert full.sheets[0].unused_regions
    assert lean.sheets[0].offcuts == [] and lean.sheets[0].unused_regions == []


def test_layout_extras_default_is_on_for_every_other_caller() -> None:
    tpl = resolve(DESIGN)
    assert place_design(tpl, MATS, PlanSettings()).sheets[0].offcuts
    r = client.post("/api/v2/compatibility", json={"design_id": DESIGN, "materials": [m.model_dump() for m in MATS]})
    assert r.status_code == 200
    assert r.json()["placement"]["sheets"][0]["offcuts"], "the compatibility endpoint still reports offcuts"
