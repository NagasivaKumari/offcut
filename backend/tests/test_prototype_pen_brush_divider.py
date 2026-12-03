"""
Prototype package for the "Pen and brush cross divider".

Two kinds of check, so the physical build starts from a sheet that is known to be right:
  1. PROVENANCE: the committed cutting sheet is byte-for-byte what the engine produces now from the committed
     proposal and piece, the hashes in the record match the files, and the proposal is the bundled sample unchanged.
  2. GEOMETRY: the SVG is read back with a plain XML parser and measured. These checks do not use the engine's
     objects, so they would catch the engine and its own output disagreeing with the physical dimensions.

Nothing here says the object has been built. The physical status is "NOT BUILT" until the log is filled in.

Revision 2 (2026-12-03): the package was regenerated from a ``flat-sheet/2`` proposal with the W1d compiler and verifier.
Deliberate changes to this file, and why:
  - the proposal test now pins the v2 proposal, and a new test pins the ``flat-sheet/1`` backup against the bundled sample;
  - the record test expects stage ``joints_verified`` with C1 to C9 all run (C6 and C8 exist now), instead of
    ``layout_verified`` with C6 and C8 not run;
  - the cross-lap test follows the v2 slot edges. Panel A's slot opens on its lower edge (v_min) and Panel B's on its
    upper edge (v_max), the reverse of the v1 package. The assertion that the slots open on opposite edges and that their
    depths add up to the strip height is unchanged;
  - new tests: the v1 backup is intact, the stock group is rebound only in ``stock_group``, and the log stays NOT BUILT.
Nothing was loosened: every geometry assertion on the SVG (sizes, 4.2 mm slots, margins, clearance, calibration line) is as before.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Tuple

import pytest
from shapely.geometry import Polygon

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication")]

ART = _ROOT / "prototype" / "pen-brush-divider"
NS = {"s": "http://www.w3.org/2000/svg"}
TOL = 1e-3

_spec = importlib.util.spec_from_file_location("generate_sheet", ART / "generate_sheet.py")
gen = importlib.util.module_from_spec(_spec)
sys.modules["generate_sheet"] = gen
_spec.loader.exec_module(gen)


def read(name: str) -> str:
    return (ART / name).read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def record() -> dict:
    return json.loads(read("generation-record.json"))


@pytest.fixture(scope="module")
def svg_text() -> str:
    return read("cutting-sheet.svg")


@pytest.fixture(scope="module")
def root(svg_text):
    return ET.fromstring(svg_text.encode("utf-8"))


def pts(attr: str) -> List[Tuple[float, float]]:
    return [(float(a), float(b)) for a, b in (p.split(",") for p in attr.split())]


def mm(attr: str) -> float:
    m = re.fullmatch(r"([0-9.]+)mm", attr)
    assert m, f"not a millimetre length: {attr!r}"
    return float(m.group(1))


@pytest.fixture(scope="module")
def parts(root) -> Dict[str, dict]:
    out = {}
    for g in root.findall("s:g", NS):
        gid = g.get("id", "")
        if not gid.startswith("part-"):
            continue
        cut = [Polygon(pts(p.get("points"))) for p in g.findall("s:polygon", NS) if p.get("class") == "cut"]
        slots = [Polygon(pts(p.get("points"))) for p in g.findall("s:polygon", NS) if p.get("class") == "cutout"]
        assert len(cut) == 1, gid
        out[gid[len("part-"):]] = {"cut": cut[0], "slots": slots}
    return out


# --- provenance ------------------------------------------------------------------------------------

def test_the_committed_sheet_is_exactly_what_the_engine_produces_now(record, svg_text):
    proposal = json.loads(read("proposal.json"))
    piece = json.loads(read("inventory.json"))
    out = gen.generate(piece, proposal)
    assert out["result"]["status"] == "verified"
    assert out["result"]["design_id"] == record["design_id"]
    assert out["svg"] == svg_text


def test_hashes_in_the_record_match_the_files(record):
    for key, name in (("proposal", "proposal.json"), ("inventory", "inventory.json"), ("cutting_sheet", "cutting-sheet.svg")):
        assert record[key]["file"] == name
        assert record[key]["sha256"] == hashlib.sha256(read(name).encode("utf-8")).hexdigest(), name


def test_the_v1_backup_is_the_bundled_sample_unchanged():
    """The flat-sheet/1 package from before the regeneration is kept as it was."""
    scenario = json.loads((_ROOT / "frontend" / "lib" / "proposals" / "demo-scenario.json").read_text(encoding="utf-8"))
    sample = next(p for p in scenario["proposals"] if p["name"] == "Pen and brush cross divider")
    backup = json.loads((ART / "backup-flat-sheet-1" / "proposal.json").read_text(encoding="utf-8"))
    assert backup == sample and backup["schema"] == "flat-sheet/1"
    old_record = json.loads((ART / "backup-flat-sheet-1" / "generation-record.json").read_text(encoding="utf-8"))
    assert old_record["stage"] == "layout_verified" and old_record["design_id"] == "imported:94845234a86d0239"
    old_svg = (ART / "backup-flat-sheet-1" / "cutting-sheet.svg").read_bytes()
    assert hashlib.sha256(old_svg).hexdigest() == old_record["cutting_sheet"]["sha256"]
def test_the_proposal_is_flat_sheet_2_and_names_a_stock_class_not_a_thickness():
    p = json.loads(read("proposal.json"))
    assert p["schema"] == "flat-sheet/2" and "thickness_mm" not in p
    assert p["stock_group"] == gen.stock_class_id("corrugated_cardboard", 4.0)
    assert [j["type"] for j in p["joints"]] == ["cross_lap"]
    assert "Kiro coding assistant" in p["rationale"] and "no AI service was called" in p["rationale"]


def test_the_record_states_where_everything_came_from_and_that_nothing_is_built(record):
    assert record["stage"] == "joints_verified" and record["stage_label"] == "Joints verified (each joint on its own)"
    assert record["proposal"]["schema"] == "flat-sheet/2" and record["proposal"]["stock_group_rebound"] is False
    assert record["proposal"]["source"] == "imported"
    assert "Kiro coding assistant" in record["proposal"]["authorship"]
    assert "no AI service was called" in record["proposal"]["authorship"]
    assert "Offcut engine" in record["cutting_sheet"]["generated_by"]
    assert record["physical_status"].startswith("NOT BUILT")
    assert record["checks_run"] == ["C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9"] and record["checks_not_run"] == []
    # what a "Joints verified" result still does not say must stay in the record
    not_checked = " ".join(record["not_checked"])
    assert "assembly_sequence (not_checked)" in not_checked and "structural (not_assessed)" in not_checked
    assert record["slot_clearance_total_mm"] == 0.2 and record["slot_clearance_basis"] == "process_default"
    assert record["stock_class_id"] == gen.stock_class_id("corrugated_cardboard", 4.0)
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", record["generated_utc"])
    text = json.dumps(record).lower()
    assert "gemini" not in text and "ai-generated" not in text and "generated by ai" not in text


def test_nothing_is_written_when_the_layout_is_not_verified(tmp_path):
    proposal = json.loads(read("proposal.json"))
    too_small = gen.piece_payload(100, 60, 4.0, "Too small")
    out = gen.generate(too_small, proposal)
    assert out["svg"] is None and out["result"]["status"] == "rejected"
    wrong_thickness = gen.piece_payload(150, 130, 6.0, "Plywood")
    assert gen.generate(wrong_thickness, proposal)["svg"] is None


# --- geometry, measured from the SVG ----------------------------------------------------------------

def test_the_sheet_is_in_real_millimetres_and_the_whole_page_fits_an_a4_printer(root):
    w, h = mm(root.get("width")), mm(root.get("height"))
    vb = [float(x) for x in root.get("viewBox").split()]
    assert vb == [0, 0, w, h], "1 SVG unit must be 1 mm"
    assert root.get("data-units") == "mm"
    assert (float(root.get("data-sheet-width")), float(root.get("data-sheet-height"))) == (150.0, 130.0)
    assert (w, h) == (150.0, 154.0)                       # sheet plus a 24 mm footer for the calibration line
    assert w <= 277 and h <= 190, "must fit A4 landscape inside default 10 mm printer margins"


def test_two_strips_each_120_by_50_mm_with_one_slot_each(parts):
    assert sorted(parts) == ["PANEL_A", "PANEL_B"]
    for name, p in parts.items():
        minx, miny, maxx, maxy = p["cut"].bounds
        assert (maxx - minx, maxy - miny) == pytest.approx((120.0, 50.0), abs=TOL), name
        assert p["cut"].area == pytest.approx(6000.0, abs=0.01), name
        assert len(p["slots"]) == 1, name


def test_slots_are_4_2_wide_and_25_deep_and_open_on_the_part_edge(parts):
    for name, p in parts.items():
        slot = p["slots"][0]
        sx0, sy0, sx1, sy1 = slot.bounds
        assert (sx1 - sx0, sy1 - sy0) == pytest.approx((4.2, 25.0), abs=TOL), name       # 4.0 mm board + 0.2 mm clearance
        assert slot.area == pytest.approx(4.2 * 25.0, abs=0.01), name
        px0, py0, px1, py1 = p["cut"].bounds
        centre = (sx0 + sx1) / 2
        assert centre == pytest.approx((px0 + px1) / 2, abs=TOL), f"{name}: slot not centred"
        assert p["cut"].buffer(TOL).contains(slot), f"{name}: slot leaves the part"
        # the slot must touch the part boundary along its whole mouth (an open notch, not a hole)
        mouth_y = sy0 if abs(sy0 - py0) < TOL else sy1 if abs(sy1 - py1) < TOL else None
        assert mouth_y is not None, f"{name}: slot does not open on a part edge"


def test_the_two_slots_open_on_opposite_edges_and_add_up_to_the_full_height(parts):
    """A cross-lap joint: one strip slotted from its upper edge, the other from its lower edge, depths summing to the height."""
    a, b = parts["PANEL_A"], parts["PANEL_B"]
    # v2: PANEL_A's slot is on its v_min edge and PANEL_B's on its v_max edge. The SVG's y axis points down, so as
    # drawn A's slot opens at the bottom of its strip and B's at the top.
    a_open_bottom = abs(a["slots"][0].bounds[3] - a["cut"].bounds[3]) < TOL
    b_open_top = abs(b["slots"][0].bounds[1] - b["cut"].bounds[1]) < TOL
    assert a_open_bottom and b_open_top
    depth_a = a["slots"][0].bounds[3] - a["slots"][0].bounds[1]
    depth_b = b["slots"][0].bounds[3] - b["slots"][0].bounds[1]
    height = a["cut"].bounds[3] - a["cut"].bounds[1]
    assert depth_a + depth_b == pytest.approx(height, abs=TOL)


def test_parts_respect_the_edge_margin_and_the_cutting_clearance(parts, root):
    sheet_w, sheet_h = float(root.get("data-sheet-width")), float(root.get("data-sheet-height"))
    for name, p in parts.items():
        x0, y0, x1, y1 = p["cut"].bounds
        assert min(x0, y0, sheet_w - x1, sheet_h - y1) >= 5.0 - TOL, f"{name} is closer than 5 mm to the sheet edge"
    gap = parts["PANEL_A"]["cut"].distance(parts["PANEL_B"]["cut"])
    assert gap >= 3.0 - TOL, f"parts are {gap:.4f} mm apart; 3 mm clearance required"


def test_net_material_area_is_5895_per_strip(parts):
    for name, p in parts.items():
        net = p["cut"].area - sum(s.area for s in p["slots"])
        assert net == pytest.approx(120 * 50 - 4.2 * 25, abs=0.01), name
        assert net == pytest.approx(5895.0, abs=0.01)


def test_calibration_line_is_exactly_50_mm_and_everything_is_inside_the_page(root):
    cal = next(e for e in root.iter("{http://www.w3.org/2000/svg}line") if e.get("id") == "calibration")
    assert float(cal.get("x2")) - float(cal.get("x1")) == pytest.approx(50.0, abs=TOL)
    assert cal.get("y1") == cal.get("y2")
    w, h = mm(root.get("width")), mm(root.get("height"))
    for e in root.iter("{http://www.w3.org/2000/svg}text"):
        assert 0 <= float(e.get("x")) <= w and 0 <= float(e.get("y")) <= h
    assert float(cal.get("y1")) < h and float(cal.get("x2")) < w


def test_footer_tells_the_builder_to_print_at_100_percent_and_check_the_line(svg_text):
    assert "Print at 100% / Actual size" in svg_text
    assert "Measure the calibration line before cutting" in svg_text
    assert "Experimental prototype - physical performance unverified" in svg_text


def test_the_engine_reports_every_declared_joint_as_passed_on_this_piece():
    out = gen.generate(json.loads(read("inventory.json")), json.loads(read("proposal.json")))
    r = out["result"]
    assert r["verification"]["stage"] == "joints_verified" and r["verification"]["failed_checks"] == []
    assert [(j["id"], j["type"], j["passed"]) for j in r["joints"]["joints"]] == [("j1", "cross_lap", True)]
    engaged = [x["measured"] for x in r["joints"]["joints"][0]["rules"] if x["rule"] == "N4 engagement"]
    assert engaged == [pytest.approx(400.0, abs=1e-6)] * 2          # 4 x 4 x 25 mm of each strip inside the other's slot
    assert {n["item"]: n["status"] for n in r["not_checked"]}["assembly_sequence"] == "not_checked"
    assert {n["item"]: n["status"] for n in r["not_checked"]}["structural"] == "not_assessed"
def test_a_different_measured_thickness_changes_only_the_stock_group():
    proposal = json.loads(read("proposal.json"))
    piece = gen.piece_payload(150, 130, 3.9, "Thin board")
    bound, rebound = gen.bind_to_piece(piece, proposal)
    assert rebound is True
    assert {k: v for k, v in bound.items() if k != "stock_group"} == {k: v for k, v in proposal.items() if k != "stock_group"}
    assert bound["stock_group"] == gen.stock_class_id("corrugated_cardboard", 3.9) != proposal["stock_group"]
    # the engine still decides: a 3.9 mm board gets 4.1 mm slots (3.9 + 0.2 clearance), measured from the SVG
    out = gen.generate(piece, bound)
    assert out["result"]["status"] == "verified" and out["result"]["verification"]["stage"] == "joints_verified"
    svg_root = ET.fromstring(out["svg"].encode("utf-8"))
    widths = []
    for poly in svg_root.iter("{http://www.w3.org/2000/svg}polygon"):
        if poly.get("class") == "cutout":
            xs = [x for x, _ in pts(poly.get("points"))]
            widths.append(max(xs) - min(xs))
    assert widths == [pytest.approx(4.1, abs=TOL)] * 2
    # the same piece without rebinding is refused by the engine (stock class mismatch), and no sheet is made
    refused = gen.generate(piece, proposal)
    assert refused["svg"] is None and refused["result"]["status"] == "rejected"
@pytest.mark.parametrize("thickness,verified", [(3.7, False), (3.8, True), (3.9, True), (4.0, True), (4.1, True), (4.2, True),
                                                (4.3, False), (6.0, False)])
def test_the_engine_verdict_by_measured_thickness_after_rebinding(thickness, verified):
    """Probed 2026-12-03 in 0.1 mm steps. The assembly offsets in the proposal are fixed (strips centred at 58 to 62 mm),
    so the engine refuses boards outside roughly 3.8 to 4.2 mm with ASSEMBLY_COLLISION. This is the engine's verdict on this
    design, not a general statement about tolerance."""
    proposal = json.loads(read("proposal.json"))
    piece = gen.piece_payload(150, 130, thickness, "probe")
    bound, _ = gen.bind_to_piece(piece, proposal)
    out = gen.generate(piece, bound)
    assert (out["result"]["status"] == "verified") is verified
    assert (out["svg"] is not None) is verified
    if verified:
        assert out["result"]["verification"]["stage"] == "joints_verified"
def test_the_log_still_says_nothing_was_built(record):
    assert "**Status: NOT BUILT.**" in read("physical-test-log.md")
    assert record["physical_status"].startswith("NOT BUILT")
def test_the_engine_describes_the_same_finished_object(record):
    proposal = json.loads(read("proposal.json"))
    out = gen.generate(json.loads(read("inventory.json")), proposal)
    d = out["result"]["design"]
    assert d["assembled_size_mm"] == {"width": 120.0, "depth": 120.0, "height": 50.0}
    assert d["part_count"] == 2 and d["source"] == "imported"
    assert d["thickness_mm"] == 4.0 and d["min_thickness_mm"] == 3.7 and d["max_thickness_mm"] == pytest.approx(4.2)


def test_the_physical_log_exists_and_asks_for_the_measurements_that_matter():
    log = read("physical-test-log.md")
    for needle in ("NOT BUILT", "Thickness", "Printed calibration line", "Slot width", "Gap between the board and each slot wall",
                   "Failures", "Corrections"):
        assert needle in log, needle
