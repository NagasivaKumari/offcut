"""
OFFCUT backend API tests
=========================
Run from d:/offcut:
    python -m pytest backend/tests/test_api.py -v

Tests cover:
  - /api/parts: component counts, IDs, geometry fields
  - /api/template: dimensions and limitations
  - /api/placement: invalid inputs, known success, known failure
  - /api/svg/{part_id}: valid SVG download, invalid part 404
  - Placement validation: non-overlap, scrap containment
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

# Allow importing backend from project root
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.main import app

client = TestClient(app)


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


# ---------------------------------------------------------------------------
# /api/parts
# ---------------------------------------------------------------------------

class TestGetParts:

    def test_status_ok(self):
        r = client.get("/api/parts")
        assert r.status_code == 200

    def test_has_four_parts(self):
        r = client.get("/api/parts")
        data = r.json()
        assert len(data["parts"]) == 4

    def test_part_ids_in_order(self):
        r = client.get("/api/parts")
        ids = [p["part_id"] for p in r.json()["parts"]]
        assert ids == ["S1", "S2", "B1", "K1"]

    def test_material_thickness(self):
        r = client.get("/api/parts")
        assert r.json()["material_thickness_mm"] == 4.0

    def test_side_panel_bbox(self):
        r = client.get("/api/parts")
        s1 = next(p for p in r.json()["parts"] if p["part_id"] == "S1")
        assert abs(s1["bbox_width"] - 80.0) < 0.001
        assert abs(s1["bbox_height"] - 100.0) < 0.001

    def test_connector_bbox(self):
        r = client.get("/api/parts")
        b1 = next(p for p in r.json()["parts"] if p["part_id"] == "B1")
        assert abs(b1["bbox_width"] - 71.0) < 0.001
        assert abs(b1["bbox_height"] - 24.0) < 0.001

    def test_side_panel_has_cutouts(self):
        r = client.get("/api/parts")
        s1 = next(p for p in r.json()["parts"] if p["part_id"] == "S1")
        assert len(s1["cutouts"]) == 2

    def test_connector_no_cutouts(self):
        r = client.get("/api/parts")
        b1 = next(p for p in r.json()["parts"] if p["part_id"] == "B1")
        assert len(b1["cutouts"]) == 0

    def test_disclaimer_present(self):
        r = client.get("/api/parts")
        assert "unverified" in r.json()["disclaimer"].lower()

    def test_perimeter_vertices_present(self):
        r = client.get("/api/parts")
        for p in r.json()["parts"]:
            assert len(p["perimeter"]) >= 6, (
                f"{p['part_id']} has fewer than 6 perimeter vertices"
            )


# ---------------------------------------------------------------------------
# /api/template
# ---------------------------------------------------------------------------

class TestGetTemplate:

    def test_status_ok(self):
        r = client.get("/api/template")
        assert r.status_code == 200

    def test_material_thickness(self):
        r = client.get("/api/template")
        assert r.json()["material_thickness_mm"] == 4.0

    def test_limitations_present(self):
        r = client.get("/api/template")
        lims = r.json()["limitations"]
        assert isinstance(lims, list)
        assert len(lims) >= 1

    def test_all_part_ids_present(self):
        r = client.get("/api/template")
        parts = r.json()["parts"]
        for pid in ("S1", "S2", "B1", "K1"):
            assert pid in parts


# ---------------------------------------------------------------------------
# /api/placement — input validation
# ---------------------------------------------------------------------------

class TestPlacementValidation:

    def test_missing_scraps_field(self):
        r = client.post("/api/placement", json={})
        assert r.status_code == 422

    def test_empty_scraps_list(self):
        r = client.post("/api/placement", json={"scraps": []})
        assert r.status_code == 422

    def test_negative_width(self):
        r = client.post("/api/placement",
                        json={"scraps": [{"width_mm": -10, "height_mm": 200}]})
        assert r.status_code == 422

    def test_zero_height(self):
        r = client.post("/api/placement",
                        json={"scraps": [{"width_mm": 200, "height_mm": 0}]})
        assert r.status_code == 422

    def test_width_too_large(self):
        r = client.post("/api/placement",
                        json={"scraps": [{"width_mm": 99999, "height_mm": 200}]})
        assert r.status_code == 422

    def test_non_numeric_dimension(self):
        r = client.post("/api/placement",
                        json={"scraps": [{"width_mm": "big", "height_mm": 200}]})
        assert r.status_code == 422

    def test_missing_height(self):
        r = client.post("/api/placement",
                        json={"scraps": [{"width_mm": 200}]})
        assert r.status_code == 422


# ---------------------------------------------------------------------------
# /api/placement — known successful placement
# ---------------------------------------------------------------------------

class TestPlacementSuccess:
    """
    A 300×200 mm scrap can fit all four parts:
      S1: 80×100  S2: 80×100  B1: 71×24  K1: 71×24
    With 5 mm margins and 3 mm spacing this requires at least:
      Width:  5 + 80 + 3 + 80 + 5 = 173 mm  (S1 and S2 side by side)
      Height: 5 + 100 + 3 + 24 + 5 = 137 mm
    300×200 comfortably exceeds both.
    """

    def setup_method(self):
        r = client.post(
            "/api/placement",
            json={"scraps": [{"width_mm": 300.0, "height_mm": 200.0}]},
        )
        assert r.status_code == 200
        self.data = r.json()

    def test_success_true(self):
        assert self.data["success"] is True

    def test_all_four_placed(self):
        assert len(self.data["placed"]) == 4

    def test_unplaced_empty(self):
        assert self.data["unplaced"] == []

    def test_part_ids_present(self):
        ids = {p["part_id"] for p in self.data["placed"]}
        assert ids == {"S1", "S2", "B1", "K1"}

    def test_no_overlap(self):
        """Independent overlap check: no two placed bounding boxes overlap."""
        placed = self.data["placed"]
        for i in range(len(placed)):
            for j in range(i + 1, len(placed)):
                a, b = placed[i], placed[j]
                if a["scrap_index"] != b["scrap_index"]:
                    continue
                ax1 = a["x_mm"] + a["width_mm"]
                ay1 = a["y_mm"] + a["height_mm"]
                bx1 = b["x_mm"] + b["width_mm"]
                by1 = b["y_mm"] + b["height_mm"]
                overlap_x = a["x_mm"] < bx1 - 1e-6 and b["x_mm"] < ax1 - 1e-6
                overlap_y = a["y_mm"] < by1 - 1e-6 and b["y_mm"] < ay1 - 1e-6
                assert not (overlap_x and overlap_y), (
                    f"Overlap between {a['part_id']} and {b['part_id']}"
                )

    def test_scrap_containment(self):
        """All placed bounding boxes lie within their scrap bounds + margin."""
        placed = self.data["placed"]
        scraps = self.data["scraps"]
        margin = self.data["edge_margin_mm"]
        for p in placed:
            scrap = scraps[p["scrap_index"]]
            assert p["x_mm"] >= margin - 1e-6, (
                f"{p['part_id']} x_mm too small"
            )
            assert p["y_mm"] >= margin - 1e-6, (
                f"{p['part_id']} y_mm too small"
            )
            assert p["x_mm"] + p["width_mm"] <= scrap["width_mm"] - margin + 1e-6, (
                f"{p['part_id']} right edge out of scrap"
            )
            assert p["y_mm"] + p["height_mm"] <= scrap["height_mm"] - margin + 1e-6, (
                f"{p['part_id']} top edge out of scrap"
            )

    def test_bounding_box_dimensions_match_parts(self):
        """
        Placed bounding box dimensions must match either the natural or
        rotated part dimensions.
        """
        from pathlib import Path
        import sys
        sys.path.insert(0, str(Path(__file__).parent.parent.parent / "fabrication"))
        from parts import all_parts
        parts_by_id = {p.part_id: p for p in all_parts()}

        for pp in self.data["placed"]:
            part = parts_by_id[pp["part_id"]]
            nat_w, nat_h = part.bbox_width, part.bbox_height
            rot_w, rot_h = nat_h, nat_w
            w, h = pp["width_mm"], pp["height_mm"]
            matches_natural = (
                abs(w - nat_w) < 0.01 and abs(h - nat_h) < 0.01
            )
            matches_rotated = (
                abs(w - rot_w) < 0.01 and abs(h - rot_h) < 0.01
            )
            assert matches_natural or matches_rotated, (
                f"{pp['part_id']}: bbox {w}×{h} doesn't match "
                f"natural {nat_w}×{nat_h} or rotated {rot_w}×{rot_h}"
            )

    def test_perimeter_returned(self):
        for pp in self.data["placed"]:
            assert len(pp["perimeter"]) >= 6, (
                f"{pp['part_id']} missing perimeter in response"
            )

    def test_method_description_mentions_bounding(self):
        assert "bounding" in self.data["method"].lower() or \
               "bounding" in self.data["disclaimer"].lower()


# ---------------------------------------------------------------------------
# /api/placement — known failed search
# ---------------------------------------------------------------------------

class TestPlacementFailure:
    """
    A 10×10 mm scrap cannot fit any part (smallest part is B1: 71×24 mm,
    bounding box always exceeds 10×10 regardless of rotation).
    With margin the usable area is 0×0 mm.
    """

    def setup_method(self):
        r = client.post(
            "/api/placement",
            json={"scraps": [{"width_mm": 10.0, "height_mm": 10.0}]},
        )
        assert r.status_code == 200
        self.data = r.json()

    def test_success_false(self):
        assert self.data["success"] is False

    def test_message_reports_failure(self):
        msg = self.data["message"].lower()
        assert "no layout found" in msg or "no layout" in msg or \
               len(self.data["unplaced"]) > 0

    def test_all_parts_unplaced(self):
        assert len(self.data["unplaced"]) == 4

    def test_placed_is_empty(self):
        assert self.data["placed"] == []


# ---------------------------------------------------------------------------
# /api/svg downloads
# ---------------------------------------------------------------------------

class TestSVGDownloads:

    def test_s1_svg_ok(self):
        r = client.get("/api/svg/S1")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("image/svg+xml")

    def test_s1_svg_is_valid_xml(self):
        r = client.get("/api/svg/S1")
        content = r.text
        assert content.strip().startswith("<?xml")
        assert "<svg" in content
        assert "</svg>" in content

    def test_s1_svg_has_disclaimer(self):
        r = client.get("/api/svg/S1")
        assert "unverified" in r.text

    def test_all_valid_ids(self):
        for pid in ("S1", "S2", "B1", "K1"):
            r = client.get(f"/api/svg/{pid}")
            assert r.status_code == 200, f"{pid} returned {r.status_code}"

    def test_invalid_part_id_404(self):
        r = client.get("/api/svg/XX")
        assert r.status_code == 404

    def test_invalid_part_id_lowercase_404(self):
        r = client.get("/api/svg/s1")
        assert r.status_code == 404

    def test_preview_svg_ok(self):
        r = client.get("/api/svg/preview/all")
        assert r.status_code == 200
        assert "S1" in r.text
        assert "S2" in r.text
        assert "B1" in r.text
        assert "K1" in r.text
