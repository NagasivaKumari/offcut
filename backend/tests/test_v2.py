"""
OFFCUT v2 engine and API tests
==============================
Run from d:/offcut:
    python -m pytest backend/tests/test_v2.py -v

Covers: template loading, orientation, shape-aware placement (success,
failure, rotation nesting, rotation limits), the independent validator
(containment, overlap, clearance, shape match, completeness), compatibility
verdicts, combined-sheet SVG dimensions and viewBox, per-part SVG, API
validation and error responses.

Geometry is re-checked with Shapely inside the tests. The engine's own
validation flag is never the only evidence.
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from shapely import affinity
from shapely.geometry import Polygon, box

sys.path.insert(0, str(Path(__file__).parent.parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.main import app  # noqa: E402
from offcut.models import MaterialIn, PlacedPartV2, PlanSettings  # noqa: E402
from offcut.placement_shape import orient, place_design  # noqa: E402
from offcut.templates import PHONE_STAND, get_template, list_templates  # noqa: E402
from offcut.validation import validate_layout  # noqa: E402
import parts as fab  # noqa: E402
from placement import PlacementRequest, Scrap, place_parts  # noqa: E402

client = TestClient(app)
SVG_NS = "{http://www.w3.org/2000/svg}"
DESIGN = "phone-stand"
PARTS = {p.part_id: p for p in fab.all_parts()}
SOLID_AREA = {pid: p.solid_area for pid, p in PARTS.items()}


def mat(length, width, thickness=4.0, quantity=1, category="cardboard", mid="m1", name="Test piece"):
    return {
        "id": mid, "name": name, "category": category, "length_mm": length,
        "width_mm": width, "thickness_mm": thickness, "quantity": quantity,
    }


def body(*materials, **settings):
    return {"design_id": DESIGN, "materials": list(materials), "settings": settings}


def layout_for(length, width, quantity=1, **settings):
    return place_design(
        PHONE_STAND,
        [MaterialIn(id="a", name="A", category="cardboard", length_mm=length, width_mm=width,
                    thickness_mm=4.0, quantity=quantity)],
        PlanSettings(**settings),
    )


def solid(p):
    """Cut outline rebuilt in the test from output coordinates."""
    poly = Polygon(p.outline)
    for c in p.cutouts:
        poly = poly.difference(Polygon(c))
    return poly


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------

def test_registry_lists_only_phone_stand():
    assert [t.id for t in list_templates()] == [DESIGN]
    assert get_template("missing") is None


def test_phone_stand_vertices_equal_parts_py():
    built = PHONE_STAND.part_map()
    assert list(built) == ["S1", "S2", "B1", "K1"]
    for pid in ("S1", "S2"):
        assert built[pid].perimeter == fab.SIDE_PANEL_PERIMETER
        assert [(c.x_lo, c.x_hi, c.y_lo, c.y_hi) for c in built[pid].cutouts] == [
            fab.SIDE_PANEL_BSLOT, fab.SIDE_PANEL_KSLOT,
        ]
    for pid in ("B1", "K1"):
        assert built[pid].perimeter == fab.CONNECTOR_PERIMETER
    assert PHONE_STAND.thickness_mm == fab.MATERIAL_THICKNESS_MM == 4.0


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_orient_preserves_area_and_normalises(rotation):
    for part in fab.all_parts():
        o = orient(part, rotation)
        assert o.solid.area == pytest.approx(part.solid_area, abs=1e-9)
        min_x, min_y, _, _ = o.polygon.bounds
        assert (min_x, min_y) == pytest.approx((0.0, 0.0), abs=1e-9)
        expected = (part.bbox_height, part.bbox_width) if rotation in (90, 270) else (part.bbox_width, part.bbox_height)
        assert (o.width, o.height) == pytest.approx(expected, abs=1e-9)
        # Same shape as an independent trigonometric rotation of parts.py
        ref = affinity.rotate(part.shapely_solid(), rotation, origin=(0, 0))
        ref = affinity.translate(ref, -ref.bounds[0], -ref.bounds[1])
        assert o.solid.symmetric_difference(ref).area < 1e-6


def test_orient_rejects_other_angles():
    with pytest.raises(ValueError):
        orient(fab.all_parts()[0], 45)


# ---------------------------------------------------------------------------
# Shape-aware placement
# ---------------------------------------------------------------------------

def _assert_geometry(result, clearance, margin):
    """Independent check written in the test, not using validation.py."""
    for p in result.placed:
        poly = solid(p)
        assert poly.is_valid
        assert poly.area == pytest.approx(SOLID_AREA[p.part_id], abs=1e-3)
        s = result.sheets[p.sheet_index]
        inset = box(margin, margin, s.width_mm - margin, s.height_mm - margin)
        assert poly.within(inset.buffer(1e-6)), p.part_id
    for i, a in enumerate(result.placed):
        for b in result.placed[i + 1:]:
            if a.sheet_index == b.sheet_index:
                assert solid(a).distance(solid(b)) >= clearance - 1e-6, (a.part_id, b.part_id)


def test_all_parts_fit_300x200():
    r = layout_for(300, 200)
    assert r.success and r.validation.passed and r.unplaced == []
    assert sorted(p.part_id for p in r.placed) == ["B1", "K1", "S1", "S2"]
    _assert_geometry(r, 3.0, 5.0)
    s1 = next(p for p in r.placed if p.part_id == "S1")
    assert (s1.x_mm, s1.y_mm, s1.rotation_deg) == (5.0, 5.0, 0)


def test_s2_nests_against_s1_using_180_rotation():
    r = layout_for(300, 200)
    s2 = next(p for p in r.placed if p.part_id == "S2")
    assert s2.rotation_deg == 180
    # A bounding-box placer would need x >= 5 + 80 + 3 = 88 mm
    assert s2.x_mm < 88.0
    assert s2.x_mm == pytest.approx(47.0)


def test_shape_aware_fits_where_bounding_box_fails():
    assert place_parts(PlacementRequest(scraps=[Scrap(width_mm=190, height_mm=110)])).success is False
    r = layout_for(190, 110)
    assert r.success
    _assert_geometry(r, 3.0, 5.0)


def test_used_and_unused_area_are_real():
    r = layout_for(300, 200)
    s = r.sheets[0]
    assert s.part_area_mm2 == pytest.approx(sum(SOLID_AREA.values()), abs=0.01)
    assert s.utilization == pytest.approx(s.part_area_mm2 / 60000, abs=1e-5)
    unused = sum(Polygon(g.exterior, g.holes).area for g in s.unused_regions)
    assert unused == pytest.approx((300 - 10) * (200 - 10) - s.part_area_mm2, abs=0.5)


def test_placement_failure_too_small():
    r = layout_for(60, 60)
    assert not r.success
    assert r.placed == []
    assert sorted(r.unplaced) == ["B1", "K1", "S1", "S2"]
    assert r.validation.passed  # nothing invalid was produced


def test_partial_placement_reports_unplaced_part():
    r = layout_for(140, 140)
    assert not r.success
    assert r.unplaced == ["K1"]
    _assert_geometry(r, 3.0, 5.0)


def test_quantity_spreads_parts_over_copies():
    r = layout_for(100, 110, quantity=4)
    assert r.success
    assert len(r.sheets) == 4
    assert len({p.sheet_index for p in r.placed}) == 3
    _assert_geometry(r, 3.0, 5.0)


def test_larger_clearance_is_respected():
    r = layout_for(400, 300, clearance_mm=12.0, edge_margin_mm=10.0)
    assert r.success
    _assert_geometry(r, 12.0, 10.0)


def test_rotation_restriction_is_respected():
    r = layout_for(300, 200, rotations=[0])
    assert r.placed and all(p.rotation_deg == 0 for p in r.placed)


# ---------------------------------------------------------------------------
# Independent validator
# ---------------------------------------------------------------------------

S1 = PARTS["S1"]
INSTANCES = dict(PHONE_STAND.instances())


def _placed(iid, dx, dy, sheet=0, scale_x=1.0, mirror=False):
    """A rotation-0 placement of S1/S2 built directly from parts.py."""
    def tf(x, y):
        x = (80 - x) if mirror else x
        return (x * scale_x + dx, y + dy)
    outline = [tf(x, y) for x, y in S1.perimeter]
    cutouts = [[tf(x, y) for x, y in ((c.x_lo, c.y_lo), (c.x_hi, c.y_lo), (c.x_hi, c.y_hi), (c.x_lo, c.y_hi))]
               for c in S1.cutouts]
    return PlacedPartV2(
        instance_id=iid, part_id=iid, label=iid, sheet_index=sheet, rotation_deg=0,
        x_mm=dx, y_mm=dy, width_mm=80 * scale_x, height_mm=100, outline=outline, cutouts=cutouts,
    )


def _validate(placed, unplaced=("B1", "K1"), sheets=((300, 200),)):
    return validate_layout(INSTANCES, placed, list(unplaced), list(sheets), PlanSettings())


def _failed(report):
    return {c.id for c in report.checks if not c.passed}


def test_validator_accepts_separated_parts():
    r = _validate([_placed("S1", 5, 5), _placed("S2", 100, 5)])
    assert r.passed and r.violations == []


def test_validator_detects_overlap():
    r = _validate([_placed("S1", 5, 5), _placed("S2", 40, 5)])
    assert not r.passed and "NO_OVERLAP" in _failed(r)
    assert any("overlap" in v for v in r.violations)


def test_validator_detects_clearance_violation():
    # S1 right edge is x=85; S2 left edge at x=86 gives a 1 mm gap
    r = _validate([_placed("S1", 5, 5), _placed("S2", 86, 5)])
    assert not r.passed and _failed(r) == {"CLEARANCE"}
    assert any("1.000 mm apart" in v for v in r.violations)


def test_validator_detects_margin_and_containment():
    r = _validate([_placed("S1", 2, 5), _placed("S2", 100, 5)])
    assert not r.passed and _failed(r) == {"CONTAINMENT"}
    r = _validate([_placed("S1", 250, 5), _placed("S2", 100, 5)])
    assert not r.passed and "CONTAINMENT" in _failed(r)


def test_validator_detects_distorted_outline():
    r = _validate([_placed("S1", 5, 5, scale_x=1.1), _placed("S2", 120, 5)])
    assert not r.passed and "SHAPE_MATCH" in _failed(r)
    assert any("differs from true part" in v for v in r.violations)


def test_validator_detects_mirrored_outline():
    # Mirroring keeps area and bounding box, but the cut part would be wrong
    r = _validate([_placed("S1", 5, 5, mirror=True), _placed("S2", 100, 5)])
    assert not r.passed and _failed(r) == {"SHAPE_MATCH"}


def test_validator_detects_duplicates_and_bad_sheet():
    r = _validate([_placed("S1", 5, 5), _placed("S1", 150, 5), _placed("S2", 5, 5, sheet=3)], unplaced=("B1", "K1"))
    assert not r.passed
    assert any("placed 2 times" in v for v in r.violations)
    assert any("does not exist" in v for v in r.violations)


def test_validator_detects_missing_part():
    r = _validate([_placed("S1", 5, 5)], unplaced=("B1", "K1"))
    assert not r.passed and _failed(r) == {"COMPLETENESS"}


# ---------------------------------------------------------------------------
# Compatibility
# ---------------------------------------------------------------------------

def _codes(j):
    return {f["code"] for f in j["findings"]}


def test_compatibility_pass():
    j = client.post("/api/v2/compatibility", json=body(mat(300, 200))).json()
    assert j["verdict"] == "compatible"
    assert "FITS" in _codes(j)
    assert j["placement"]["success"] is True


def test_compatibility_thickness_mismatch():
    j = client.post("/api/v2/compatibility", json=body(mat(300, 200, thickness=6.0))).json()
    assert j["verdict"] == "incompatible"
    f = next(f for f in j["findings"] if f["code"] == "THICKNESS_TOO_THICK")
    assert "6 mm" in f["message"] and "4.2 mm" in f["message"]
    assert j["placement"] is None


def test_compatibility_thickness_within_tolerance_is_noted():
    j = client.post("/api/v2/compatibility", json=body(mat(300, 200, thickness=3.8))).json()
    assert j["verdict"] == "compatible_with_warnings"
    assert "THICKNESS_OFF_NOMINAL" in _codes(j)


def test_compatibility_thickness_unknown_needs_info():
    j = client.post("/api/v2/compatibility", json=body(mat(300, 200, thickness=None))).json()
    assert j["verdict"] == "needs_information"
    assert "THICKNESS_UNKNOWN" in _codes(j)
    assert j["placement"] is None


def test_compatibility_unknown_thickness_is_never_placed():
    j = client.post("/api/v2/compatibility", json=body(
        mat(300, 200, thickness=None, mid="unknown"), mat(300, 200, mid="known"))).json()
    assert j["verdict"] == "compatible_with_warnings"
    assert j["excluded_material_ids"] == ["unknown"]
    assert {s["material_id"] for s in j["placement"]["sheets"]} == {"known"}


def test_compatibility_too_small():
    j = client.post("/api/v2/compatibility", json=body(mat(60, 60))).json()
    assert j["verdict"] == "incompatible"
    too_large = {f["part_id"] for f in j["findings"] if f["code"] == "PART_TOO_LARGE"}
    assert too_large == {"S1", "S2", "B1", "K1"}
    assert "AREA_INSUFFICIENT" in _codes(j)


def test_compatibility_quantity_insufficient_is_partial():
    j = client.post("/api/v2/compatibility", json=body(mat(100, 110, quantity=1))).json()
    assert j["verdict"] == "partially_compatible"
    assert "QUANTITY_INSUFFICIENT" in _codes(j)
    assert j["placement"]["validation"]["passed"] is True
    assert len(j["placement"]["placed"]) == 1
    j4 = client.post("/api/v2/compatibility", json=body(mat(100, 110, quantity=4))).json()
    assert j4["verdict"] == "compatible"


def test_compatibility_untested_category_warns_but_geometry_applies():
    # Category is a warning, not an exclusion: geometry and thickness still decide.
    j = client.post(
        "/api/v2/compatibility",
        json=body(mat(300, 200, category="plywood", mid="ply"), mat(300, 200, mid="card")),
    ).json()
    assert j["verdict"] == "compatible_with_warnings"
    assert any(f["code"] == "CATEGORY_UNTESTED" and f["material_id"] == "ply" for f in j["findings"])
    assert sorted(j["usable_material_ids"]) == ["card", "ply"]


def test_discover_returns_every_design():
    j = client.post("/api/v2/discover", json={"materials": [mat(300, 200)]}).json()
    assert [r["design_id"] for r in j["results"]] == [DESIGN]
    assert j["results"][0]["verdict"] == "compatible"


# ---------------------------------------------------------------------------
# SVG output
# ---------------------------------------------------------------------------

def test_combined_sheet_svg_dimensions_and_geometry():
    r = client.post("/api/v2/sheet.svg?sheet=0&download=1", json=body(mat(300, 200)))
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/svg+xml")
    assert "attachment" in r.headers["content-disposition"]
    root = ET.fromstring(r.content)
    vb = [float(v) for v in root.attrib["viewBox"].split()]
    assert vb[:2] == [0, 0]
    assert root.attrib["width"] == f"{vb[2]:.4f}mm"
    assert root.attrib["height"] == f"{vb[3]:.4f}mm"
    assert vb[2] == pytest.approx(300.0)

    rect = root.find(f"{SVG_NS}rect[@id='sheet-boundary']")
    assert (float(rect.attrib["width"]), float(rect.attrib["height"])) == (300.0, 200.0)

    groups = root.findall(f"{SVG_NS}g")
    assert sorted(g.attrib["data-part-id"] for g in groups) == ["B1", "K1", "S1", "S2"]
    for g in groups:
        def pts(el):
            return [tuple(map(float, p.split(","))) for p in el.attrib["points"].split()]
        cut = Polygon(pts(g.find(f"{SVG_NS}polygon[@class='cut']")))
        for c in g.findall(f"{SVG_NS}polygon[@class='cutout']"):
            cut = cut.difference(Polygon(pts(c)))
        assert cut.area == pytest.approx(SOLID_AREA[g.attrib["data-part-id"]], abs=0.05)
        assert cut.within(box(0, 0, 300, 200).buffer(1e-6))

    cal = root.find(f"{SVG_NS}line[@id='calibration']")
    assert float(cal.attrib["x2"]) - float(cal.attrib["x1"]) == pytest.approx(50.0)


def test_combined_sheet_refused_when_nothing_fits():
    r = client.post("/api/v2/sheet.svg", json=body(mat(60, 60)))
    assert r.status_code == 409
    assert "error" in r.json()


def test_combined_sheet_refused_for_partial_layout():
    r = client.post("/api/v2/sheet.svg", json=body(mat(140, 140)))
    assert r.status_code == 409


def test_combined_sheet_unknown_sheet_index_404():
    r = client.post("/api/v2/sheet.svg?sheet=5", json=body(mat(300, 200)))
    assert r.status_code == 404


def test_part_svg_generated_in_memory():
    r = client.get(f"/api/v2/designs/{DESIGN}/parts/B1/svg")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert "content-disposition" not in r.headers
    ET.fromstring(r.content)
    d = client.get(f"/api/v2/designs/{DESIGN}/parts/B1/svg?download=1")
    assert 'filename="B1_fab.svg"' in d.headers["content-disposition"]


# ---------------------------------------------------------------------------
# Designs API and errors
# ---------------------------------------------------------------------------

def test_designs_list_and_detail():
    j = client.get("/api/v2/designs").json()
    assert len(j["designs"]) == 1
    d = j["designs"][0]
    assert d["id"] == DESIGN and d["part_count"] == 4
    assert d["total_part_area_mm2"] == pytest.approx(sum(SOLID_AREA.values()), abs=0.01)
    detail = client.get(f"/api/v2/designs/{DESIGN}").json()
    assert len(detail["assembly_steps"]) == 4
    s1 = next(p for p in detail["geometry"] if p["part_id"] == "S1")
    assert [tuple(v) for v in s1["perimeter"]] == fab.SIDE_PANEL_PERIMETER


def test_assembly_matches_collision_checked_model():
    """Assembly positions must equal the model that test_integration.py checks for collisions."""
    sys.path.insert(0, str(Path(__file__).parent.parent.parent / "geometry_check"))
    import validate_integration as vi
    pos = {a.instance_id: a for a in PHONE_STAND.assembly}
    t = PHONE_STAND.thickness_mm
    assert set(pos) == {"S1", "S2", "B1", "K1"}
    assert (pos["S1"].n_axis, pos["S1"].n_offset, pos["S1"].n_offset + t) == ("z", *vi.S1_Z)
    assert (pos["S2"].n_axis, pos["S2"].n_offset, pos["S2"].n_offset + t) == ("z", *vi.S2_Z)
    assert (pos["B1"].n_axis, pos["B1"].n_offset, pos["B1"].n_offset + t) == ("x", *vi.B1_X)
    assert (pos["K1"].n_axis, pos["K1"].n_offset, pos["K1"].n_offset + t) == ("y", *vi.K1_Y)
    # Mapping of part axes used by validate_integration: B1 z=u, y=v; K1 z=u, x=v
    assert (pos["B1"].u_axis, pos["B1"].v_axis) == ("z", "y")
    assert (pos["K1"].u_axis, pos["K1"].v_axis) == ("z", "x")


def test_assembled_size_from_geometry():
    assert PHONE_STAND.assembled_size_mm() == {"width": 71.0, "depth": 80.0, "height": 100.0}


def test_assembly_api_uses_real_cut_outlines():
    d = client.get(f"/api/v2/designs/{DESIGN}").json()
    assert d["assembled_size_mm"] == {"width": 71.0, "depth": 80.0, "height": 100.0}
    for a in d["assembly"]:
        assert Polygon(a["outline"]).area == pytest.approx(SOLID_AREA[a["instance_id"]], abs=1e-6)
        assert a["n_range"][1] - a["n_range"][0] == pytest.approx(4.0)


@pytest.mark.parametrize("url", [
    "/api/v2/designs/nope",
    "/api/v2/designs/nope/parts/S1/svg",
    f"/api/v2/designs/{DESIGN}/parts/Z9/svg",
])
def test_unknown_ids_404(url):
    r = client.get(url)
    assert r.status_code == 404 and "error" in r.json()


def test_unknown_design_in_post_404():
    r = client.post("/api/v2/placement", json={**body(mat(300, 200)), "design_id": "nope"})
    assert r.status_code == 404


@pytest.mark.parametrize("payload", [
    {"design_id": DESIGN, "materials": []},
    {"design_id": DESIGN},
    body(mat(0, 200)),
    body(mat(300, 2001)),
    body(mat(300, 200, quantity=0)),
    body(mat(300, 200, thickness=0)),
    body(mat(300, 200), rotations=[45]),
    body(mat(300, 200), rotations=[]),
    body(mat(300, 200), clearance_mm=-1),
])
@pytest.mark.parametrize("endpoint", ["/api/v2/placement", "/api/v2/compatibility", "/api/v2/sheet.svg"])
def test_invalid_requests_422(endpoint, payload):
    r = client.post(endpoint, json=payload)
    assert r.status_code == 422
    assert "detail" in r.json()


def test_invalid_json_400():
    r = client.post("/api/v2/placement", content=b"{not json", headers={"content-type": "application/json"})
    assert r.status_code == 400 and r.json() == {"error": "Invalid JSON body"}


def test_v1_placement_unchanged():
    r = client.post("/api/placement", json={"scraps": [{"width_mm": 300, "height_mm": 200}]}).json()
    assert set(r) >= {"success", "placed", "unplaced", "message", "edge_margin_mm", "part_spacing_mm", "scraps"}
    assert r["success"] is True
