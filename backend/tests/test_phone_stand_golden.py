"""
Golden regression test for the original phone stand.

Pins the exact layouts the shape-aware placer produces today for a set of
sheets. Any change to placement (including irregular-sheet support) that moves
a phone-stand part fails here. Coordinates were captured on 2026-11-29 from
the implementation that passed the full suite. If a deliberate placer change
alters them, review the new layouts and update this file in a separate,
explained commit; never update it to make an unrelated change pass.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent))

from offcut.models import MaterialIn, PlanSettings  # noqa: E402
from offcut.placement_shape import place_design  # noqa: E402
from offcut.templates import PHONE_STAND  # noqa: E402

GOLDEN = {
    (300, 200, 1): (True, [], [("S1", 0, 0, 5.0, 5.0), ("S2", 0, 180, 47.0, 5.0), ("B1", 0, 0, 130.0001, 5.0), ("K1", 0, 0, 204.0002, 5.0)]),
    (190, 110, 1): (True, [], [("S1", 0, 0, 5.0, 5.0), ("S2", 0, 180, 46.8, 5.0), ("B1", 0, 90, 129.8001, 5.0), ("K1", 0, 90, 156.8002, 5.0)]),
    (180, 150, 1): (True, [], [("S1", 0, 0, 5.0, 5.0), ("S2", 0, 180, 46.4, 5.0), ("B1", 0, 90, 129.4001, 5.0), ("K1", 0, 0, 5.0, 108.0001)]),
    (100, 110, 4): (True, [], [("S1", 0, 0, 5.0, 5.0), ("S2", 1, 0, 5.0, 5.0), ("B1", 2, 0, 5.0, 5.0), ("K1", 2, 90, 63.3, 28.1)]),
    (140, 140, 1): (False, ["K1"], [("S1", 0, 0, 5.0, 5.0), ("S2", 0, 180, 47.0, 5.0), ("B1", 0, 0, 5.0, 108.0001)]),
}


@pytest.mark.parametrize("sheet", list(GOLDEN), ids=lambda s: f"{s[0]}x{s[1]}x{s[2]}")
def test_phone_stand_layout_unchanged(sheet):
    length, width, qty = sheet
    success, unplaced, placed = GOLDEN[sheet]
    r = place_design(
        PHONE_STAND,
        [MaterialIn(id="a", name="A", category="cardboard", length_mm=length, width_mm=width, thickness_mm=4, quantity=qty)],
        PlanSettings(),
    )
    assert r.success is success
    assert r.unplaced == unplaced
    assert r.validation.passed
    got = [(p.instance_id, p.sheet_index, p.rotation_deg, p.x_mm, p.y_mm) for p in r.placed]
    assert [g[:3] for g in got] == [p[:3] for p in placed]
    for (_, _, _, gx, gy), (_, _, _, ex, ey) in zip(got, placed):
        assert gx == pytest.approx(ex, abs=1e-3) and gy == pytest.approx(ey, abs=1e-3)
