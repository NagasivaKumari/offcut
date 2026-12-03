"""W1d milestone 1: derived slot widths, slot ids, slot clearance, stock classes and the legacy "T" equivalence.

Test-plan IDs from .kiro/specs/proposal-pipeline/w1d-design.md section 8 are in the test names. Expected numbers are
worked out by hand in the comments; nothing is mocked.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest
from shapely.geometry import Polygon
from starlette.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "backend"))
sys.path.insert(0, str(_ROOT / "fabrication"))

import main                                                       # noqa: E402
from offcut.models import MaterialIn                              # noqa: E402
from offcut.proposal_schema_v2 import ProposalV2                  # noqa: E402
from offcut.proposals import ID_VERSION                           # noqa: E402
from offcut.proposals_v2 import ID_VERSION_V2, canonical_design_id_v2, compile_v2  # noqa: E402
from offcut.stock_groups import stock_class_id, stock_groups      # noqa: E402
from svg_export import part_fab_svg                               # noqa: E402

client = TestClient(main.app)
DATA = Path(__file__).parent / "data"
PHONE = json.loads((DATA / "phone_stand.flat-sheet-2.json").read_text(encoding="utf-8"))
GOLDEN = json.loads((DATA / "legacy_t_golden.json").read_text(encoding="utf-8"))
BOX = stock_class_id("corrugated_cardboard", 4.0)


def mat(mid, category="corrugated_cardboard", t=4.0, w=420, h=297, q=1, **kw):
    return {"id": mid, "name": mid, "category": category, "length_mm": w, "width_mm": h, "thickness_mm": t, "quantity": q, **kw}


def phone(group=BOX):
    p = copy.deepcopy(PHONE)
    p["stock_group"] = group
    return p


def groups_of(materials):
    return stock_groups([MaterialIn.model_validate(m) for m in materials])


# --- slots and clearance (S) -----------------------------------------------------------------------

def test_s1_the_derived_width_and_the_slot_record():
    r = client.post("/api/v2/proposals/compile", json={"proposal": phone(), "materials": [mat("box")]}).json()
    assert r["status"] == "compiled"
    slots = {s["slot"]: s for s in r["slots"]}
    assert set(slots) == {"S1/s1", "S1/s2", "S2/s1", "S2/s2"}
    for s in slots.values():
        # 4.0 mm class thickness + 0.2 mm total clearance; no joints are declared, so the basis is the class thickness
        assert (s["nominal_width_mm"], s["mate_thickness_mm"], s["slot_clearance_total_mm"]) == (4.2, 4.0, 0.2)
        assert (s["slot_clearance_basis"], s["process"], s["width_basis"], s["mate"]) == (
            "process_default", "knife", "stock_class_thickness", None)
    # S1/s1: v_min at 40, depth 12, fully inside the outline: the void is the whole 4.2 x 12 rectangle
    assert slots["S1/s1"]["depth_mm"] == 12 and slots["S1/s1"]["void_area_mm2"] == pytest.approx(4.2 * 12, abs=1e-9)
    unjoined = [f for f in r["findings"] if f["code"] == "SLOT_UNJOINED"]
    assert sorted(f["data"]["slot"] for f in unjoined) == ["S1/s1", "S1/s2", "S2/s1", "S2/s2"]
    assert all(f["severity"] == "warning" for f in unjoined)
    # the cut geometry uses exactly the recorded width
    cut = {g["part_id"]: g for g in r["design"]["geometry"]}["S1"]["cutouts"]
    assert sorted(round(min(c["x_hi"] - c["x_lo"], c["y_hi"] - c["y_lo"]), 9) for c in cut) == [4.2, 4.2]


def test_s2_a_width_key_is_refused_with_its_own_code():
    p = phone()
    p["parts"][0]["slots"][0]["width"] = "T"
    r = client.post("/api/v2/proposals/compile", json={"proposal": p, "materials": [mat("box")]}).json()
    assert r["status"] == "rejected" and r["failed_at"] == "schema"
    assert [(f["code"], f["path"], f["check"]) for f in r["findings"]] == [
        ("SLOT_WIDTH_NOT_ALLOWED", "/parts/0/slots/0/width", "C1")]


def test_s3_fit_clearance_mm_is_ignored_and_reported():
    plain, measured = mat("box"), mat("box", fit_clearance_mm=0.5)
    assert groups_of([plain]).classes[0].stock_class_id == groups_of([measured]).classes[0].stock_class_id == BOX
    r = client.post("/api/v2/proposals/compile", json={"proposal": phone(), "materials": [measured]}).json()
    assert r["status"] == "compiled"
    assert {s["nominal_width_mm"] for s in r["slots"]} == {4.2}                 # not 4.5
    note = [f for f in r["findings"] if f["code"] == "FIT_CLEARANCE_IGNORED"]
    assert len(note) == 1 and note[0]["data"] == {"material_id": "box"} and note[0]["severity"] == "info"
    assert "records no cutting process" in note[0]["message"]
    same = client.post("/api/v2/proposals/compile", json={"proposal": phone(), "materials": [plain]}).json()
    assert same["design_id"] == r["design_id"]                                  # the ignored field changes nothing


def test_s4_the_design_id_covers_clearance_basis_and_class():
    p = ProposalV2.model_validate(phone())
    base = canonical_design_id_v2(p, 4.0, 0.2, None, BOX, "process_default")
    assert canonical_design_id_v2(p, 4.0, 0.3, None, BOX, "process_default") != base
    assert canonical_design_id_v2(p, 4.0, 0.2, None, BOX, "measured_test_fit") != base
    assert canonical_design_id_v2(p, 4.0, 0.2, None, stock_class_id("cardboard", 4.0), "process_default") != base
    # naming the class by label or by ID is the same design: stock_group is replaced by the bound class
    by_label = ProposalV2.model_validate(phone("G1"))
    assert canonical_design_id_v2(by_label, 4.0, 0.2, None, BOX, "process_default") == base


def test_s5_the_v2_id_version_is_incremented_and_w1c_ids_are_not_reproduced():
    assert ID_VERSION == 1 and ID_VERSION_V2 == 2                                # v1 IDs are unchanged
    stand = GOLDEN["cases"][0]
    assert stand["name"] == "phone_stand.flat-sheet-2.json" and stand["w1c_design_id"].startswith("imported:")
    r = client.post("/api/v2/proposals/compile", json={"proposal": phone(), "materials": [mat("box")]}).json()
    assert r["design_id"].startswith("imported:") and r["design_id"] != stand["w1c_design_id"]


def test_s6_duplicate_slot_ids_are_refused():
    p = phone()
    p["parts"][0]["slots"][1]["id"] = "s1"
    r = client.post("/api/v2/proposals/compile", json={"proposal": p, "materials": [mat("box")]}).json()
    assert [(f["code"], f["path"]) for f in r["findings"]] == [("SLOT_ID_DUPLICATE", "/parts/0/slots")]
    bad = phone()
    bad["parts"][0]["slots"][0]["id"] = "S1"                                    # must start with a lower-case letter
    r = client.post("/api/v2/proposals/compile", json={"proposal": bad, "materials": [mat("box")]}).json()
    assert [f["code"] for f in r["findings"]] == ["SLOT_ID_INVALID"]


def test_s7_reordering_slots_keeps_references_and_geometry():
    a = compile_v2(ProposalV2.model_validate(phone()), 4.0, stock_class_id=BOX)
    swapped = phone()
    for part in swapped["parts"]:
        part["slots"] = list(reversed(part.get("slots", [])))
    b = compile_v2(ProposalV2.model_validate(swapped), 4.0, stock_class_id=BOX)
    assert a.ok and b.ok
    for pa, pb in zip(a.template.build_parts(), b.template.build_parts()):
        sa, sb = pa.shapely_solid(), pb.shapely_solid()
        assert sa.symmetric_difference(sb).area == pytest.approx(0.0, abs=1e-9)
    key = lambda r: r["slot"]                                                     # noqa: E731
    assert sorted(a.records["slots"], key=key) == sorted(b.records["slots"], key=key)


# --- stock classes (K) -----------------------------------------------------------------------------

INVENTORY = [mat("box"), mat("lids", "cardboard", 4.0, 200, 150, 2), mat("ply", "plywood", 6.0, 300, 200)]


def test_k1_identity_is_stable_when_scraps_are_reordered():
    a, b = groups_of(INVENTORY), groups_of(list(reversed(INVENTORY)))
    assert [c.stock_class_id for c in a.classes] == [c.stock_class_id for c in b.classes]
    assert a.inventory_revision == b.inventory_revision and a.inventory_revision.startswith("inv-")
    assert len(a.inventory_revision) == 4 + 12 and all(len(c.stock_class_id) == 3 + 12 for c in a.classes)
    # any change to a scrap's geometry or quantity is a new revision; its class does not change
    moved = copy.deepcopy(INVENTORY)
    moved[0]["quantity"] = 2
    assert groups_of(moved).inventory_revision != a.inventory_revision
    assert groups_of(moved).classes[1].stock_class_id == a.classes[1].stock_class_id


def test_k2_same_thickness_different_category_is_a_different_class():
    ids = {stock_class_id(c, 4.0) for c in ("cardboard", "corrugated_cardboard", "plywood")}
    assert len(ids) == 3
    assert stock_class_id("plywood", 4.0) != stock_class_id("plywood", 4.01)
    assert stock_class_id("plywood", 4.0) == stock_class_id("plywood", 4.004)    # 0.01 mm rounding


def test_k3_placement_ignores_another_category_of_the_same_thickness():
    """A cardboard-bound phone stand with only a small cardboard scrap and a large 4 mm plywood sheet: no layout is found,
    and the plywood is listed, never used."""
    mats = [mat("small", "cardboard", 4.0, 120, 90), mat("bigply", "plywood", 4.0, 600, 400)]
    r = client.post("/api/v2/proposals/verify", json={"proposal": phone(stock_class_id("cardboard", 4.0)), "materials": mats}).json()
    assert r["status"] == "rejected" and r["failed_at"] == "material"
    assert r["excluded_stock"] == [{"material_id": "bigply", "stock_class_id": stock_class_id("plywood", 4.0),
                                    "reason": "STOCK_CLASS_MISMATCH"}]
    assert "bigply" not in json.dumps(r["compatibility"]["usable_material_ids"])
    # the same design bound to plywood is placed on the plywood
    r2 = client.post("/api/v2/proposals/verify", json={"proposal": phone(stock_class_id("plywood", 4.0)), "materials": mats}).json()
    assert r2["status"] == "verified"
    used = {s["material_id"] for s in r2["compatibility"]["placement"]["sheets"] if s["parts_placed"]}
    assert used == {"bigply"}


def test_k3_compatibility_and_cutting_sheet_use_only_the_bound_class():
    ev = client.post("/api/v2/proposals/verify", json={"proposal": phone(), "materials": INVENTORY}).json()
    assert ev["status"] == "verified"
    body = {"design_id": ev["design_id"], "materials": INVENTORY, "proposal": ev["proposal"]}
    compat = client.post("/api/v2/compatibility", json=body).json()
    assert set(compat["usable_material_ids"]) == {"box"}
    assert {s["material_id"] for s in compat["placement"]["sheets"]} == {"box"}
    assert client.post("/api/v2/sheet.svg?sheet=0", json=body).status_code == 200
    assert client.post("/api/v2/sheet.svg?sheet=1", json=body).status_code == 404       # one sheet: the box


def test_k4_a_class_with_no_stock_fails_c4_with_no_fallback():
    absent = stock_class_id("acrylic", 4.0)
    r = client.post("/api/v2/proposals/verify", json={"proposal": phone(absent), "materials": INVENTORY}).json()
    assert r["status"] == "rejected" and r["failed_at"] == "material" and r["verification"]["stage"] == "rejected"
    f = r["findings"]
    assert [(x["code"], x["check"], x["measured"], x["unit"]) for x in f] == [("NO_STOCK_IN_CLASS", "C4", 0, "pieces")]
    assert r["compatibility"] is None


def test_a_label_needs_the_revision_it_was_read_from():
    r = client.post("/api/v2/proposals/compile", json={"proposal": phone("G2"), "materials": INVENTORY}).json()
    assert r["status"] == "rejected" and [f["code"] for f in r["findings"]] == ["INVENTORY_REVISION_REQUIRED"]
    rev = groups_of(INVENTORY).inventory_revision
    assert r["findings"][0]["data"]["inventory_revision"] == rev
    ok = client.post("/api/v2/proposals/compile", json={"proposal": phone("G2"), "materials": INVENTORY,
                                                   "compile_options": {"inventory_revision": rev}}).json()
    by_id = client.post("/api/v2/proposals/compile", json={"proposal": phone(BOX), "materials": INVENTORY}).json()
    assert ok["status"] == by_id["status"] == "compiled"
    assert ok["compile_options"]["stock_class_id"] == BOX and ok["design_id"] == by_id["design_id"]
    stale = client.post("/api/v2/compatibility", json={"design_id": ok["design_id"], "materials": INVENTORY, "proposal": phone("G2"),
                                                  "compile_options": {"inventory_revision": "inv-000000000000"}})
    assert stale.status_code == 409 and stale.json()["code"] == "INVENTORY_STALE"
    assert client.post("/api/v2/proposals/compile", json={"proposal": phone(), "materials": INVENTORY,
                                                     "compile_options": {"inventory_revision": "inv-xyz"}}).status_code == 422


# --- legacy "T" (L1) -----------------------------------------------------------------------------

def _legacy_convert(raw):
    """The approved legacy rule (design 2.5): every slot has width exactly "T" and no id -> drop width, ids s1.. in order."""
    out = copy.deepcopy(raw)
    for part in out.get("parts", []):
        for i, s in enumerate(part.get("slots", [])):
            assert s.get("width") == "T" and "id" not in s
            del s["width"]
            part["slots"][i] = {"id": f"s{i + 1}", **s}
    return out


def flat(rows):
    return [float(v) for row in rows for v in row]


def _ring(coords):
    """Vertex list with the closing point removed, rotated to start at the smallest vertex (order normalised)."""
    pts = [tuple(p) for p in coords]
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    k = pts.index(min(pts))
    return pts[k:] + pts[:k]


@pytest.mark.parametrize("case", GOLDEN["cases"], ids=[c["name"] for c in GOLDEN["cases"]])
def test_l1_legacy_t_proposals_compile_to_the_pinned_w1c_geometry(case):
    if "schema_error" in case:                       # refused by W1c's schema (a hole); still refused, for the same field
        with pytest.raises(Exception, match="interior holes are not supported yet"):
            ProposalV2.model_validate(_legacy_convert(case["proposal"]))
        return
    out = compile_v2(ProposalV2.model_validate(_legacy_convert(case["proposal"])), case["thickness_mm"],
                     case["slot_clearance_mm"], stock_class_id=BOX)
    assert out.ok == case["compiled"]
    assert sorted(f.code for f in out.findings if f.code != "SLOT_UNJOINED") == case["finding_codes"]
    if not case["compiled"]:
        assert sorted(out.checks_failed) == case["checks_failed"]
        return
    assert sorted(out.checks_passed) == case["checks_passed"]
    built = {p.part_id: p for p in out.template.build_parts()}
    assert list(built) == [p["part_id"] for p in case["parts"]]
    for ref in case["parts"]:
        part = built[ref["part_id"]]
        assert flat(_ring(part.perimeter)) == pytest.approx(flat(_ring(ref["perimeter"])), abs=1e-9)
        assert flat([c.x_lo, c.x_hi, c.y_lo, c.y_hi] for c in part.cutouts) == pytest.approx(flat(ref["cutouts"]), abs=1e-9)
        solid = part.shapely_solid()
        assert solid.area == pytest.approx(ref["solid_area_mm2"], abs=1e-9)
        assert solid.symmetric_difference(Polygon(ref["solid_exterior"])).area == pytest.approx(0.0, abs=1e-9)
        assert part_fab_svg(part) == ref["fab_svg"]
    widths = {r["nominal_width_mm"] for r in out.records["slots"]}
    assert widths <= {4.2} and sorted({w for p in case["parts"] for w in p["slot_widths_mm"]}) == sorted(widths)


def test_l1_the_new_width_formula_equals_the_old_t_rule_on_every_class_thickness():
    """W1c cut "T" as round(t + 0.2, 4). W1d cuts round(round(t, 2) + round(0.2, 2), 2). Stock classes hold thickness to
    0.01 mm, so every thickness the API can compile with is on that grid: 0.50 to 12.00 mm, 1151 values, all equal."""
    from offcut.proposals import MAX_THICKNESS_MM, MIN_THICKNESS_MM
    from offcut.proposals_v2 import nominal_slot_width
    n = round((MAX_THICKNESS_MM - MIN_THICKNESS_MM) / 0.01) + 1
    grid = [round(MIN_THICKNESS_MM + i * 0.01, 2) for i in range(n)]
    assert n == 1151 and [t for t in grid if nominal_slot_width(t, 0.2) != round(t + 0.2, 4)] == []
    # Off the grid the two rules differ (4.005 -> 4.205 old, 4.2 new). Only a direct compile_v2 call can pass such a value:
    # the API rounds class thickness to 0.01 mm, and the migration refuses it (THICKNESS_PRECISION).
    assert (round(4.005 + 0.2, 4), nominal_slot_width(4.005, 0.2)) == (4.205, 4.2)


_PLACEMENT_STOCK = {
    "one 420 x 297 sheet": [mat("box")],
    "two 200 x 150 sheets": [mat("lids", w=200, h=150, q=2)],
    "one 120 x 90 sheet (does not fit)": [mat("small", w=120, h=90)],
}


def _placement_key(compat):
    p = compat.placement
    if p is None:
        return (compat.verdict, None)
    return (compat.verdict, p.status, p.validation.passed, tuple(p.unplaced),
            tuple((q.instance_id, q.sheet_index, q.rotation_deg, q.x_mm, q.y_mm,
                   tuple(map(tuple, q.outline)), tuple(tuple(map(tuple, ring)) for ring in q.cutouts)) for q in p.placed))


@pytest.mark.parametrize("case", [c for c in GOLDEN["cases"] if c.get("compiled")], ids=lambda c: c["name"])
@pytest.mark.parametrize("stock", list(_PLACEMENT_STOCK), ids=list(_PLACEMENT_STOCK))
def test_l1_placement_of_the_pinned_w1c_parts_equals_placement_of_the_w1d_parts(case, stock):
    """The W1c parts are rebuilt from the golden file (nothing recomputed) and placed by the same placer, on the same
    stock and settings, as the W1d parts. Every placed coordinate must be equal, not approximately equal."""
    import dataclasses
    from offcut.compatibility import check_compatibility
    from offcut.models import PlanSettings
    from parts import Cutout, Part
    new = compile_v2(ProposalV2.model_validate(_legacy_convert(case["proposal"])), 4.0, 0.2, stock_class_id=BOX).template
    old_parts = [Part(part_id=p["part_id"], label=p["part_id"], perimeter=[tuple(v) for v in p["perimeter"]],
                      cutouts=[Cutout(*c) for c in p["cutouts"]]) for p in case["parts"]]
    old = dataclasses.replace(new, build_parts=lambda: old_parts)
    materials = [MaterialIn.model_validate(m) for m in _PLACEMENT_STOCK[stock]]
    a, b = check_compatibility(old, materials, PlanSettings()), check_compatibility(new, materials, PlanSettings())
    assert _placement_key(a) == _placement_key(b)
    expected = {"one 420 x 297 sheet": "complete", "two 200 x 150 sheets": "complete",
                "one 120 x 90 sheet (does not fit)": "incomplete"}[stock]
    assert b.placement is not None and b.placement.status == expected
