"""Tests for the flat-sheet/1 proposal schema and compiler. All assertions use real geometry."""
from __future__ import annotations

import copy
import random
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from offcut.compatibility import check_compatibility  # noqa: E402
from offcut.models import MaterialIn, PlanSettings  # noqa: E402
from offcut.proposal_schema import Proposal  # noqa: E402
from offcut.proposals import canonical_design_id, compile_proposal  # noqa: E402


def cross_raw() -> dict:
    """Two 100 x 40 mm strips that interlock at their centres (a half-lap cross), 4 mm material.

    A (thickness along z, z in 48..52) has a top slot at x = 50; B (thickness along x, x in 48..52,
    its length along z) has a bottom slot at its centre. Slot width 4.2, depth 20 = half the height.
    """
    return {
        "schema": "flat-sheet/1",
        "name": "Test cross",
        "summary": "Two interlocking strips.",
        "thickness_mm": 4.0,
        "parts": [
            {"id": "A", "label": "Strip A", "width_mm": 100, "height_mm": 40,
             "slots": [{"x_mm": 50, "edge": "top", "width_mm": 4.2, "depth_mm": 20}]},
            {"id": "B", "label": "Strip B", "width_mm": 100, "height_mm": 40,
             "slots": [{"x_mm": 50, "edge": "bottom", "width_mm": 4.2, "depth_mm": 20}]},
        ],
        "placements": [
            {"instance": "A", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 48},
            {"instance": "B", "u_axis": "z", "v_axis": "y", "n_axis": "x", "n_offset_mm": 48},
        ],
    }


def compile_raw(raw: dict):
    return compile_proposal(Proposal.model_validate(raw))


def codes(outcome) -> list:
    return [f.code for f in outcome.findings]


def test_valid_cross_compiles_with_exact_geometry():
    out = compile_raw(cross_raw())
    assert out.ok, [f.message for f in out.findings]
    t = out.template
    assert t.id.startswith("imported:") and len(t.id) == len("imported:") + 16
    assert t.source == "imported"
    a = t.part_map()["A"]
    assert a.bbox_width == 100 and a.bbox_height == 40
    assert a.solid_area == pytest.approx(100 * 40 - 4.2 * 20)         # 3916
    slot = a.cutouts[0]
    assert (slot.x_lo, slot.x_hi, slot.y_lo, slot.y_hi) == (47.9, 52.1, 20.0, 40.0)
    b = t.part_map()["B"].cutouts[0]
    assert (b.y_lo, b.y_hi) == (0.0, 20.0)
    # z: B's length (100); x: A's length (100); y: shared height (40)
    assert t.assembled_size_mm() == {"width": 100.0, "depth": 100.0, "height": 40.0}


def test_id_is_stable_and_changes_with_content():
    p1 = Proposal.model_validate(cross_raw())
    p2 = Proposal.model_validate(cross_raw())
    assert canonical_design_id(p1) == canonical_design_id(p2)
    raw = cross_raw()
    raw["name"] = "Another name"
    assert canonical_design_id(Proposal.model_validate(raw)) != canonical_design_id(p1)


def test_unknown_fields_and_bad_schema_are_rejected():
    raw = cross_raw()
    raw["source"] = "gemini"
    with pytest.raises(ValidationError):
        Proposal.model_validate(raw)
    raw = cross_raw()
    raw["schema"] = "flat-sheet/2"
    with pytest.raises(ValidationError):
        Proposal.model_validate(raw)
    raw = cross_raw()
    raw["thickness_mm"] = float("nan")
    with pytest.raises(ValidationError):
        Proposal.model_validate(raw)
    raw = cross_raw()
    raw["name"] = "bad\x00name"
    with pytest.raises(ValidationError):
        Proposal.model_validate(raw)


def test_slot_width_rejected_with_numbers():
    raw = cross_raw()
    raw["parts"][0]["slots"][0]["width_mm"] = 3.0
    out = compile_raw(raw)
    assert not out.ok and out.template is None
    f = next(f for f in out.findings if f.code == "SLOT_WIDTH")
    assert f.data["proposed_mm"] == 3.0 and f.data["required_mm"] == pytest.approx(4.2)
    assert "3 mm" in f.message and "4.2 mm" in f.message


def test_slot_width_within_tolerance_is_accepted():
    raw = cross_raw()
    raw["parts"][0]["slots"][0]["width_mm"] = 4.25
    raw["parts"][1]["slots"][0]["width_mm"] = 4.15
    assert compile_raw(raw).ok


def test_slot_depth_too_deep_and_too_shallow():
    raw = cross_raw()
    raw["parts"][0]["slots"][0]["depth_mm"] = 30
    f = next(f for f in compile_raw(raw).findings if f.code == "SLOT_DEPTH")
    assert f.data["proposed_mm"] == 30 and f.data["max_mm"] == 20
    raw = cross_raw()
    raw["parts"][0]["slots"][0]["depth_mm"] = 5
    f = next(f for f in compile_raw(raw).findings if f.code == "SLOT_DEPTH")
    assert f.data["min_mm"] == 8.0


def test_slot_bounds_and_spacing():
    raw = cross_raw()
    raw["parts"][0]["slots"][0]["x_mm"] = 6                      # slot spans 3.9..8.1; 8 mm margin is required
    f = next(f for f in compile_raw(raw).findings if f.code == "SLOT_BOUNDS")
    assert f.data["required_margin_mm"] == 8.0 and f.data["start_mm"] == pytest.approx(3.9)
    raw = cross_raw()
    raw["parts"][0]["slots"] = [
        {"x_mm": 40, "edge": "top", "width_mm": 4.2, "depth_mm": 20},
        {"x_mm": 46, "edge": "bottom", "width_mm": 4.2, "depth_mm": 20},     # gap 1.8 mm < 8 mm
    ]
    f = next(f for f in compile_raw(raw).findings if f.code == "SLOT_SPACING")
    assert f.data["gap_mm"] == pytest.approx(1.8) and f.data["required_mm"] == 8.0


def test_dimension_and_thickness_ranges():
    raw = cross_raw()
    raw["parts"][0]["width_mm"] = 700
    f = next(f for f in compile_raw(raw).findings if f.code == "DIMENSION_RANGE")
    assert f.data["value_mm"] == 700 and f.data["max_mm"] == 600
    raw = cross_raw()
    raw["thickness_mm"] = 20
    assert "THICKNESS_RANGE" in codes(compile_raw(raw))


def test_all_problems_are_reported_together():
    raw = cross_raw()
    raw["parts"][0]["slots"][0]["width_mm"] = 3.0
    raw["parts"][1]["slots"][0]["depth_mm"] = 35
    cs = codes(compile_raw(raw))
    assert "SLOT_WIDTH" in cs and "SLOT_DEPTH" in cs and "ASSEMBLY_NOT_CHECKED" in cs


def test_placement_coverage_and_axes():
    raw = cross_raw()
    raw["placements"].pop()
    f = next(f for f in compile_raw(raw).findings if f.code == "PLACEMENT_COVERAGE")
    assert f.data["missing"] == ["B"]
    raw = cross_raw()
    raw["placements"].append({"instance": "C", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 0})
    f = next(f for f in compile_raw(raw).findings if f.code == "PLACEMENT_COVERAGE")
    assert f.data["unknown"] == ["C"]
    raw = cross_raw()
    raw["placements"][0]["v_axis"] = "x"
    assert "PLACEMENT_AXES" in codes(compile_raw(raw))


def test_quantity_instances_are_named_and_must_all_be_placed():
    raw = cross_raw()
    raw["parts"][0]["quantity"] = 2
    f = next(f for f in compile_raw(raw).findings if f.code == "PLACEMENT_COVERAGE")
    assert set(f.data["missing"]) == {"A#1", "A#2"} and f.data["unknown"] == ["A"]


def test_unslotted_crossing_collides_with_overlap_box():
    raw = cross_raw()
    for p in raw["parts"]:
        p["slots"] = []
    out = compile_raw(raw)
    f = next(f for f in out.findings if f.code == "ASSEMBLY_COLLISION")
    box = f.data["overlap_mm"]
    assert box["y"] == pytest.approx(40, abs=0.005)              # both strips are 40 mm tall
    assert box["x"] == pytest.approx(4, abs=0.02) and box["z"] == pytest.approx(4, abs=0.02)
    assert sorted(f.data["pieces"]) == ["A", "B"]


def test_slot_cut_the_wrong_way_still_collides():
    raw = cross_raw()
    raw["parts"][1]["slots"][0]["edge"] = "top"                  # both slotted from the top: material meets material
    assert "ASSEMBLY_COLLISION" in codes(compile_raw(raw))


def test_loose_piece_is_disconnected():
    raw = cross_raw()
    raw["parts"].append({"id": "C", "label": "Loose", "width_mm": 50, "height_mm": 30})
    raw["placements"].append({"instance": "C", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 300})
    f = next(f for f in compile_raw(raw).findings if f.code == "ASSEMBLY_DISCONNECTED")
    assert f.data["loose"] == ["C"]


def test_parallel_plates_collide_when_slabs_overlap_and_touch_when_close():
    def two_plates(z_b: float) -> dict:
        return {
            "schema": "flat-sheet/1", "name": "Plates", "summary": "Two plates.", "thickness_mm": 4.0,
            "parts": [{"id": "P", "label": "Plate", "quantity": 2, "width_mm": 60, "height_mm": 60}],
            "placements": [
                {"instance": "P#1", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 0},
                {"instance": "P#2", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": z_b},
            ]}
    assert "ASSEMBLY_COLLISION" in codes(compile_raw(two_plates(2.0)))         # slabs share 2 mm
    assert compile_raw(two_plates(4.0)).ok                                      # face to face: touching, no overlap
    assert compile_raw(two_plates(4.1)).ok                                      # 0.1 mm gap still counts as touching
    far = codes(compile_raw(two_plates(5.0)))                                   # 1 mm gap: not touching
    assert "ASSEMBLY_DISCONNECTED" in far


def test_butt_joint_plate_standing_on_base_is_accepted():
    raw = {
        "schema": "flat-sheet/1", "name": "L", "summary": "Wall on a base.", "thickness_mm": 4.0,
        "parts": [{"id": "BASE", "label": "Base", "width_mm": 80, "height_mm": 60},
                  {"id": "WALL", "label": "Wall", "width_mm": 80, "height_mm": 40}],
        "placements": [
            {"instance": "BASE", "u_axis": "x", "v_axis": "z", "n_axis": "y", "n_offset_mm": 0},
            {"instance": "WALL", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 0, "v_offset_mm": 4},
        ]}
    out = compile_raw(raw)
    assert out.ok, [f.message for f in out.findings]
    assert out.template.assembled_size_mm()["height"] == 44.0


def test_compiled_design_goes_through_compatibility_and_placement():
    out = compile_raw(cross_raw())
    sheet = MaterialIn(id="s1", name="Cardboard", category="cardboard", length_mm=300, width_mm=200, thickness_mm=4.0)
    r = check_compatibility(out.template, [sheet], PlanSettings())
    assert r.verdict in ("compatible", "compatible_with_warnings"), r.summary
    assert r.placement.success and r.placement.status == "complete"
    assert r.placement.validation.passed and r.placement.validation.all_parts_placed
    assert {p.part_id for p in r.placement.placed} == {"A", "B"}


def test_too_thick_material_is_rejected_by_the_existing_engine():
    out = compile_raw(cross_raw())
    ply = MaterialIn(id="p", name="Plywood", category="plywood", length_mm=300, width_mm=200, thickness_mm=6.0)
    r = check_compatibility(out.template, [ply], PlanSettings())
    assert r.verdict == "incompatible"
    assert any(f.code == "THICKNESS_TOO_THICK" for f in r.findings)


def test_translating_the_whole_assembly_never_changes_the_verdict():
    rng = random.Random(20261130)
    base_ok = compile_raw(cross_raw()).ok
    broken = cross_raw()
    for p in broken["parts"]:
        p["slots"] = []
    base_bad = codes(compile_raw(broken))
    assert base_ok and "ASSEMBLY_COLLISION" in base_bad
    for _ in range(25):
        dx, dy, dz = (rng.uniform(-500, 500) for _ in range(3))
        for raw, expect_ok in ((cross_raw(), True), (broken, False)):
            moved = copy.deepcopy(raw)
            off = {"x": dx, "y": dy, "z": dz}
            for pl in moved["placements"]:
                pl["n_offset_mm"] += off[pl["n_axis"]]
                pl["u_offset_mm"] = pl.get("u_offset_mm", 0.0) + off[pl["u_axis"]]
                pl["v_offset_mm"] = pl.get("v_offset_mm", 0.0) + off[pl["v_axis"]]
            out = compile_raw(moved)
            assert out.ok == expect_ok, (dx, dy, dz, codes(out))


def test_any_slot_width_outside_tolerance_is_always_rejected():
    rng = random.Random(7)
    for _ in range(40):
        w = rng.choice([rng.uniform(0.5, 4.05), rng.uniform(4.35, 9.0)])
        raw = cross_raw()
        raw["parts"][0]["slots"][0]["width_mm"] = round(w, 3)
        out = compile_raw(raw)
        assert "SLOT_WIDTH" in codes(out) and out.template is None, w
