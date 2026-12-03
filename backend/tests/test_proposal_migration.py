"""
flat-sheet/1 -> flat-sheet/2 migration.

Claim tested: for every v1 proposal that migrates, compiling the v2 result gives the same parts (vertex for vertex), the
same cutouts, the same assembly and the same placement as compiling the v1 original, and the same verdict. For every v1
proposal that does not migrate, the record says exactly why. Nothing is snapped, rounded or reinterpreted silently.
"""
from __future__ import annotations

import copy
import json
import random
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication")]

from offcut.compatibility import check_compatibility          # noqa: E402
from offcut.models import MaterialIn, PlanSettings             # noqa: E402
from offcut.placement_shape import place_design                # noqa: E402
from offcut.proposal_migration import migrate_v1_to_v2         # noqa: E402
from offcut.proposal_schema import Proposal                    # noqa: E402
from offcut.proposals import compile_proposal                  # noqa: E402
from offcut.proposals_v2 import compile_v2                     # noqa: E402

from .test_proposals import cross_raw                          # noqa: E402

DEMO = json.loads((_ROOT / "frontend" / "lib" / "proposals" / "demo-scenario.json").read_text(encoding="utf-8"))
# The prototype's live proposal.json is flat-sheet/2 since 2026-12-03. Its flat-sheet/1 original is kept unchanged in the
# backup folder, and it is that v1 proposal this corpus migrates (same content as before the regeneration).
PROTO = json.loads((_ROOT / "prototype" / "pen-brush-divider" / "backup-flat-sheet-1" / "proposal.json").read_text(encoding="utf-8"))


def v1_corpus():
    """Every v1 proposal in the repository: the bundled samples, the prototype, and the test fixtures."""
    out = [(p["name"], p) for p in DEMO["proposals"]]
    out.append(("prototype: " + PROTO["name"], PROTO))
    out.append(("test cross", cross_raw()))
    for t in (3.0, 6.0, 8.5):
        raw = cross_raw()
        raw["name"] = f"cross {t:g} mm"
        raw["thickness_mm"] = t
        for part in raw["parts"]:
            part["slots"][0]["width_mm"] = round(t + 0.2, 4)
            part["slots"][0]["depth_mm"] = 20
        raw["placements"][0]["n_offset_mm"] = 50 - t / 2
        raw["placements"][1]["n_offset_mm"] = 50 - t / 2
        out.append((raw["name"], raw))
    return out


def sheets_for(t):
    return [MaterialIn(id="big", name="Big", category="cardboard", length_mm=420, width_mm=297, thickness_mm=t, quantity=1),
            MaterialIn(id="small", name="Small", category="cardboard", length_mm=200, width_mm=150, thickness_mm=t, quantity=2)]


def placement_signature(result):
    d = result.model_dump(mode="json")
    d.pop("design_id")
    d.pop("message")
    return d


def assert_same_geometry(t1, t2):
    m1, m2 = t1.part_map(), t2.part_map()
    assert list(m1) == list(m2)
    for pid in m1:
        a, b = m1[pid], m2[pid]
        assert a.perimeter == pytest.approx(b.perimeter, abs=1e-12), pid
        assert [(c.x_lo, c.x_hi, c.y_lo, c.y_hi) for c in a.cutouts] == pytest.approx(
            [(c.x_lo, c.x_hi, c.y_lo, c.y_hi) for c in b.cutouts], abs=1e-12), pid
        assert a.shapely_solid().symmetric_difference(b.shapely_solid()).area == pytest.approx(0.0, abs=1e-12), pid
    assert t1.parts == t2.parts
    assert t1.assembly == t2.assembly
    assert t1.thickness_mm == t2.thickness_mm and t1.slot_clearance_mm == t2.slot_clearance_mm
    assert t1.assembled_size_mm() == t2.assembled_size_mm()


@pytest.mark.parametrize("label, raw", v1_corpus(), ids=[c[0] for c in v1_corpus()])
def test_every_bundled_v1_proposal_migrates_to_the_same_design_or_says_why_not(label, raw):
    v1 = Proposal.model_validate(raw)
    v2, record = migrate_v1_to_v2(v1)
    c1 = compile_proposal(v1)
    if v2 is None:
        # The only refusal the bundled samples can hit is a slot width that v1 accepted but v2 cannot cut.
        assert [i.code for i in record.issues] and all(i.code == "SLOT_WIDTH_NOT_EXACT" for i in record.issues), label
        for issue in record.issues:
            assert issue.measured != issue.limit and issue.unit == "mm" and issue.path.endswith("/width_mm")
        return
    c2 = compile_v2(v2, record.stock_groups["G1"])
    assert c1.ok == c2.ok, (label, [f.code for f in c1.findings], [f.code for f in c2.findings])
    errors1 = sorted({f.code for f in c1.findings if f.severity == "error"})
    errors2 = sorted({f.code for f in c2.findings if f.severity == "error"})
    assert errors1 == errors2, label
    if not c1.ok:
        return
    assert_same_geometry(c1.template, c2.template)
    t = v1.thickness_mm
    a = place_design(c1.template, sheets_for(t), PlanSettings())
    b = place_design(c2.template, sheets_for(t), PlanSettings())
    assert placement_signature(a) == placement_signature(b), label
    v1c = check_compatibility(c1.template, sheets_for(t), PlanSettings())
    v2c = check_compatibility(c2.template, sheets_for(t), PlanSettings())
    assert v1c.verdict == v2c.verdict, label


def test_the_corpus_is_not_trivially_all_rejected():
    outcomes = {"migrated and compiled": 0, "migrated, rejected the same way by both": 0, "refused": 0}
    for _, raw in v1_corpus():
        v1 = Proposal.model_validate(raw)
        v2, record = migrate_v1_to_v2(v1)
        if v2 is None:
            outcomes["refused"] += 1
        elif compile_v2(v2, record.stock_groups["G1"]).ok:
            outcomes["migrated and compiled"] += 1
        else:
            outcomes["migrated, rejected the same way by both"] += 1
    assert outcomes["migrated and compiled"] >= 8 and outcomes["refused"] == 1, outcomes
    assert outcomes["migrated, rejected the same way by both"] >= 1, outcomes


# --- nothing is reinterpreted silently -------------------------------------------------------------

def test_a_slot_width_v1_tolerates_is_refused_not_snapped():
    raw = cross_raw()
    raw["parts"][0]["slots"][0]["width_mm"] = 4.25            # v1 accepts this (within 0.1 mm) and cuts 4.25 mm
    v1 = Proposal.model_validate(raw)
    assert compile_proposal(v1).ok
    cut = compile_proposal(v1).template.part_map()["A"].cutouts[0]
    assert cut.x_hi - cut.x_lo == pytest.approx(4.25)
    v2, record = migrate_v1_to_v2(v1)
    assert v2 is None and not record.ok
    issue = record.issues[0]
    assert (issue.code, issue.path, issue.measured, issue.limit, issue.unit) == (
        "SLOT_WIDTH_NOT_EXACT", "/parts/0/slots/0/width_mm", 4.25, 4.2, "mm")
    assert "would change the slot" in issue.message


def test_v2_limits_that_are_tighter_than_v1_are_refused_with_numbers():
    raw = {"schema": "flat-sheet/1", "name": "Many", "summary": "Many coasters.", "thickness_mm": 4.0,
           "parts": [{"id": "C", "label": "Coaster", "quantity": 25, "width_mm": 50, "height_mm": 50}],
           "placements": [{"instance": f"C#{n}", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 4 * (n - 1)}
                          for n in range(1, 26)]}
    v2, record = migrate_v1_to_v2(Proposal.model_validate(raw))
    assert v2 is None
    assert [(i.code, i.measured, i.limit) for i in record.issues] == [("QUANTITY_OVER_V2_LIMIT", 25, 20)]
    raw = cross_raw()
    raw["parts"][0]["width_mm"] = 600
    raw["parts"][0]["slots"] = [{"x_mm": 20 + 40 * k, "edge": "top", "width_mm": 4.2, "depth_mm": 20} for k in range(10)]
    v2, record = migrate_v1_to_v2(Proposal.model_validate(raw))
    assert v2 is None and [(i.code, i.measured, i.limit) for i in record.issues] == [("TOO_MANY_SLOTS_FOR_V2", 10, 8)]


def test_the_record_lists_every_change_and_keeps_the_v1_identity():
    v1 = Proposal.model_validate(cross_raw())
    v2, record = migrate_v1_to_v2(v1)
    j = record.to_json()
    assert j["from_schema"] == "flat-sheet/1" and j["to_schema"] == "flat-sheet/2" and j["migration_version"] == 2
    assert j["from_design_id"] == compile_proposal(v1).template.id
    assert j["stock_groups"] == {"G1": 4.0} and j["clearance_mm"] == 0.2 and j["issues"] == []
    text = " ".join(j["changes"])
    for needle in ("thickness_mm 4 moved out of the proposal", "summary renamed to purpose", "slot widths removed",
                   "derives 4.2 mm", "ids s1, s2", "four-vertex outlines"):
        assert needle in text
    # W1d (L5): no width is written; the derived width of every slot is in the record, slot ids follow v1 order
    dumped = v2.model_dump(by_alias=True, exclude_none=True)
    assert all("width" not in s for p in dumped["parts"] for s in p["slots"])
    assert [[s["id"] for s in p["slots"]] for p in dumped["parts"]] == [["s1"], ["s1"]]
    assert j["slot_widths"] == [
        {"slot": "A/s1", "from_path": "/parts/0/slots/0", "nominal_width_mm": 4.2, "mate_thickness_mm": 4.0,
         "slot_clearance_total_mm": 0.2, "width_basis": "stock_class_thickness"},
        {"slot": "B/s1", "from_path": "/parts/1/slots/0", "nominal_width_mm": 4.2, "mate_thickness_mm": 4.0,
         "slot_clearance_total_mm": 0.2, "width_basis": "stock_class_thickness"}]
    assert v2.purpose == v1.summary and v2.name == v1.name and v2.stock_group == "G1"
    assert "thickness_mm" not in v2.model_dump(by_alias=True, exclude_none=True)


def test_migration_does_not_modify_the_v1_proposal():
    raw = cross_raw()
    before = copy.deepcopy(raw)
    v1 = Proposal.model_validate(raw)
    dumped = v1.model_dump(by_alias=True, mode="json")
    migrate_v1_to_v2(v1)
    assert v1.model_dump(by_alias=True, mode="json") == dumped and raw == before


def test_a_migrated_proposal_must_be_compiled_with_the_thickness_v1_declared():
    """At its declared 4 mm it compiles. At 3.5 mm the slots are 3.7 mm wide but the boards are still placed for 4 mm,
    so each board's slab (48 to 51.5) overhangs the other's slot (48.15 to 51.85) by 0.15 mm into material.

    Hand calculation: lower half (y 0..20), B is material only for z 48..48.15: 3.5 x 0.15 x 20 = 10.5 mm3.
    Upper half (y 20..40), A is material only for x 48..48.15: 10.5 mm3. Total 21 mm3. A thickness change is a
    different design, and the compiler says so rather than quietly accepting it.
    """
    v1 = Proposal.model_validate(cross_raw())
    v2, record = migrate_v1_to_v2(v1)
    same = compile_v2(v2, record.stock_groups["G1"])
    assert same.ok
    assert same.template.part_map()["A"].cutouts[0].x_hi - same.template.part_map()["A"].cutouts[0].x_lo == pytest.approx(4.2)
    other = compile_v2(v2, 3.5)
    assert not other.ok and other.checks_failed == {"C5"}
    hit = next(f for f in other.findings if f.code == "ASSEMBLY_COLLISION")
    assert hit.measured == pytest.approx(21.0, abs=1e-6) and hit.unit == "mm³"


def test_migration_is_deterministic():
    v1 = Proposal.model_validate(cross_raw())
    a, ra = migrate_v1_to_v2(v1)
    b, rb = migrate_v1_to_v2(Proposal.model_validate(cross_raw()))
    assert a.model_dump(by_alias=True) == b.model_dump(by_alias=True) and ra.to_json() == rb.to_json()
    assert compile_v2(a, 4.0).template.id == compile_v2(b, 4.0).template.id


# --- randomised equivalence ------------------------------------------------------------------------

def _random_v1(rng: random.Random) -> dict:
    """Two slotted strips crossing at a random point, at a random thickness and size. Sometimes a third loose plate."""
    t = rng.choice([2.0, 3.0, 4.0, 5.0, 6.0])
    sw = round(t + 0.2, 4)
    length = rng.randint(60, 200)
    height = rng.randint(max(20, int(4 * t) + 2), 80)
    c = rng.randint(int(max(2 * t, 5) + sw), length - int(max(2 * t, 5) + sw))
    raw = {"schema": "flat-sheet/1", "name": f"random {length} x {height}", "summary": "Randomised.", "thickness_mm": t,
           "parts": [
               {"id": "A", "label": "A", "width_mm": length, "height_mm": height,
                "slots": [{"x_mm": c, "edge": "top", "width_mm": sw, "depth_mm": height / 2}]},
               {"id": "B", "label": "B", "width_mm": length, "height_mm": height,
                "slots": [{"x_mm": c, "edge": "bottom", "width_mm": sw, "depth_mm": height / 2}]}],
           "placements": [
               {"instance": "A", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": c - t / 2},
               {"instance": "B", "u_axis": "z", "v_axis": "y", "n_axis": "x", "n_offset_mm": c - t / 2}]}
    if rng.random() < 0.3:                                      # a collision: remove the slots
        for p in raw["parts"]:
            p["slots"] = []
    if rng.random() < 0.2:                                      # a loose piece
        raw["parts"].append({"id": "C", "label": "C", "width_mm": 30, "height_mm": 30})
        raw["placements"].append({"instance": "C", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 500})
    return raw


def test_random_v1_proposals_migrate_to_identical_designs():
    rng = random.Random(1202)
    compiled = rejected = 0
    for _ in range(40):
        raw = _random_v1(rng)
        v1 = Proposal.model_validate(raw)
        v2, record = migrate_v1_to_v2(v1)
        assert v2 is not None, record.to_json()
        c1, c2 = compile_proposal(v1), compile_v2(v2, record.stock_groups["G1"])
        assert c1.ok == c2.ok, raw["name"]
        assert sorted({f.code for f in c1.findings if f.severity == "error"}) == sorted(
            {f.code for f in c2.findings if f.severity == "error"}), raw["name"]
        assert c1.checks_failed == c2.checks_failed
        if c1.ok:
            assert_same_geometry(c1.template, c2.template)
            compiled += 1
        else:
            rejected += 1
    assert compiled >= 15 and rejected >= 5, (compiled, rejected)
