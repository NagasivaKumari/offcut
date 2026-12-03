"""
OFFCUT fabrication geometry tests
==================================
Run from the fabrication/ directory:
    python -m pytest test_parts.py -v

Tests check:
  - Exact vertex coordinates (no formula drift)
  - Exact cutout coordinates
  - Bounding-box dimensions
  - Part IDs and labels for all four parts
  - Shapely solid validity
  - Solid area vs perimeter area (cutouts reduce area)
  - Expected solid areas computed from first principles
  - SVG files are written and contain required strings
"""

import os
import math
import pytest
from parts import (
    Part, Cutout,
    make_side_panel, make_connector, all_parts,
    SIDE_PANEL_PERIMETER, CONNECTOR_PERIMETER,
    SIDE_PANEL_BSLOT, SIDE_PANEL_KSLOT,
    MATERIAL_THICKNESS_MM, SHAPELY_OK,
)

TOL = 1e-6

THIS_DIR = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------------------
# Side panel — exact geometry
# ---------------------------------------------------------------------------

class TestSidePanelGeometry:

    def setup_method(self):
        self.part = make_side_panel("S1", "Side panel S1")

    def test_part_id(self):
        assert self.part.part_id == "S1"

    def test_perimeter_vertex_count(self):
        assert len(self.part.perimeter) == 6

    def test_perimeter_exact_vertices(self):
        # INDEPENDENT EXPECTED VALUES — taken directly from the specification
        expected = [
            (0.0,   0.0),
            (80.0,  0.0),
            (80.0,  10.0),
            (75.34, 10.0),
            (33.4,  100.0),
            (0.0,   100.0),
        ]
        for i, (ex, ey) in enumerate(expected):
            ax, ay = self.part.perimeter[i]
            assert abs(ax - ex) < TOL, f"vertex {i} x: got {ax}, expected {ex}"
            assert abs(ay - ey) < TOL, f"vertex {i} y: got {ay}, expected {ey}"

    def test_bounding_box_width(self):
        # max_x - min_x = 80.0 - 0.0 = 80.0 mm
        assert abs(self.part.bbox_width - 80.0) < TOL

    def test_bounding_box_height(self):
        # max_y - min_y = 100.0 - 0.0 = 100.0 mm
        assert abs(self.part.bbox_height - 100.0) < TOL

    def test_cutout_count(self):
        assert len(self.part.cutouts) == 2

    def test_bslot_exact_dimensions(self):
        # B-slot: x=[37.9,42.1], y=[0,12]
        bslot = self.part.cutouts[0]
        assert abs(bslot.x_lo - 37.9) < TOL
        assert abs(bslot.x_hi - 42.1) < TOL
        assert abs(bslot.y_lo -  0.0) < TOL
        assert abs(bslot.y_hi - 12.0) < TOL

    def test_bslot_width(self):
        # 42.1 - 37.9 = 4.2 mm
        bslot = self.part.cutouts[0]
        assert abs(bslot.width - 4.2) < TOL

    def test_bslot_depth(self):
        assert abs(self.part.cutouts[0].height - 12.0) < TOL

    def test_kslot_exact_dimensions(self):
        # K-slot: x=[0,12], y=[47.9,52.1]
        kslot = self.part.cutouts[1]
        assert abs(kslot.x_lo -  0.0) < TOL
        assert abs(kslot.x_hi - 12.0) < TOL
        assert abs(kslot.y_lo - 47.9) < TOL
        assert abs(kslot.y_hi - 52.1) < TOL

    def test_kslot_width(self):
        # 52.1 - 47.9 = 4.2 mm
        kslot = self.part.cutouts[1]
        assert abs(kslot.height - 4.2) < TOL

    def test_kslot_depth(self):
        assert abs(self.part.cutouts[1].width - 12.0) < TOL

    @pytest.mark.skipif(not SHAPELY_OK, reason="Shapely not installed")
    def test_solid_is_valid(self):
        assert self.part.is_valid(), "Side panel solid geometry is invalid"

    @pytest.mark.skipif(not SHAPELY_OK, reason="Shapely not installed")
    def test_solid_area_less_than_perimeter_area(self):
        # Both cutouts remove material, so solid area < perimeter area.
        assert self.part.solid_area < self.part.perimeter_area

    @pytest.mark.skipif(not SHAPELY_OK, reason="Shapely not installed")
    def test_solid_area_independent(self):
        """
        INDEPENDENT EXPECTED VALUE:
        Perimeter area of the side panel polygon (trapezoid-like shape):
          Using the shoelace formula on the 6 vertices:
          Vertices: (0,0),(80,0),(80,10),(75.34,10),(33.4,100),(0,100)
          Signed area = 0.5 * |sum of (x_i*(y_{i+1}-y_{i-1}))|
          or equivalently:
          = 0.5 * |(x0(y1-y5) + x1(y2-y0) + x2(y3-y1) + x3(y4-y2) + x4(y5-y3) + x5(y0-y4))|
          = 0.5 * |(0*(0-100) + 80*(10-0) + 80*(10-0) + 75.34*(100-10) + 33.4*(100-10) + 0*(0-100))|
          Let me use the standard shoelace:
          Sum of x_i * y_{i+1} - x_{i+1} * y_i:
          i=0: 0*0 - 80*0       =   0
          i=1: 80*10 - 80*0     = 800
          i=2: 80*10 - 75.34*10 =  46.6
          i=3: 75.34*100 - 33.4*10 = 7534 - 334 = 7200
          i=4: 33.4*100 - 0*100   = 3340
          i=5: 0*0 - 0*100        =   0
          Sum = 0 + 800 + 46.6 + 7200 + 3340 + 0 = 11386.6
          Area = 0.5 * |11386.6| = 5693.3 mm²

        B-slot area: (42.1-37.9) * (12-0) = 4.2 * 12 = 50.4 mm²
        K-slot area: (12-0) * (52.1-47.9) = 12 * 4.2 = 50.4 mm²
        Total cutout area: 50.4 + 50.4 = 100.8 mm²

        Expected solid area = 5693.3 - 100.8 = 5592.5 mm²
        """
        expected_perimeter_area = 5693.3
        expected_cutout_area = 4.2 * 12.0 + 12.0 * 4.2  # 100.8
        expected_solid = expected_perimeter_area - expected_cutout_area

        actual = self.part.solid_area
        # Allow 0.1 mm² tolerance for floating-point in shoelace
        assert abs(actual - expected_solid) < 0.1, (
            f"Solid area {actual:.4f} != expected {expected_solid:.4f}")


# ---------------------------------------------------------------------------
# Connector — exact geometry
# ---------------------------------------------------------------------------

class TestConnectorGeometry:

    def setup_method(self):
        self.part = make_connector("B1", "Base rail B1")

    def test_part_id(self):
        assert self.part.part_id == "B1"

    def test_perimeter_vertex_count(self):
        assert len(self.part.perimeter) == 8

    def test_perimeter_exact_vertices(self):
        # INDEPENDENT EXPECTED VALUES — from the specification
        expected = [
            (0.0,  0.0),
            (71.0, 0.0),
            (71.0, 12.0),
            (66.8, 12.0),
            (66.8, 24.0),
            (4.2,  24.0),
            (4.2,  12.0),
            (0.0,  12.0),
        ]
        for i, (ex, ey) in enumerate(expected):
            ax, ay = self.part.perimeter[i]
            assert abs(ax - ex) < TOL, f"vertex {i} x: got {ax}, expected {ex}"
            assert abs(ay - ey) < TOL, f"vertex {i} y: got {ay}, expected {ey}"

    def test_no_cutouts(self):
        assert len(self.part.cutouts) == 0

    def test_bounding_box_width(self):
        # 71.0 - 0.0 = 71.0 mm
        assert abs(self.part.bbox_width - 71.0) < TOL

    def test_bounding_box_height(self):
        # 24.0 - 0.0 = 24.0 mm
        assert abs(self.part.bbox_height - 24.0) < TOL

    def test_tab_width_left(self):
        # Left tab: x from 0 to 4.2 → width = 4.2 mm
        # Vertices (4.2,12.0) and (0,12.0) define the shoulder
        p = self.part.perimeter
        shoulder_x = p[6][0]   # (4.2, 12.0)
        assert abs(shoulder_x - 4.2) < TOL

    def test_tab_width_right(self):
        # Right tab: x from 66.8 to 71 → width = 4.2 mm
        p = self.part.perimeter
        shoulder_x = p[3][0]   # (66.8, 12.0)
        assert abs(71.0 - shoulder_x - 4.2) < TOL

    def test_bottom_bar_height(self):
        # Bottom bar extends from y=0 to y=12 → height 12 mm
        p = self.part.perimeter
        assert abs(p[2][1] - 12.0) < TOL  # (71, 12)

    def test_full_height(self):
        # Tabs extend to y=24 mm
        p = self.part.perimeter
        assert abs(p[4][1] - 24.0) < TOL  # (66.8, 24)
        assert abs(p[5][1] - 24.0) < TOL  # (4.2, 24)

    @pytest.mark.skipif(not SHAPELY_OK, reason="Shapely not installed")
    def test_solid_is_valid(self):
        assert self.part.is_valid(), "Connector solid geometry is invalid"

    @pytest.mark.skipif(not SHAPELY_OK, reason="Shapely not installed")
    def test_solid_area_independent(self):
        """
        INDEPENDENT EXPECTED VALUE (corrected):

        Tracing the connector polygon winding:
          (0,0)→(71,0)→(71,12): bottom bar right edge
          (71,12)→(66.8,12): step left along y=12 (cuts off right corner)
          (66.8,12)→(66.8,24)→(4.2,24)→(4.2,12): up, across, down — central bridge
          (4.2,12)→(0,12)→(0,0): step left along y=12 to left edge, down

        The polygon encloses:
          - Bottom bar: x=[0,71], y=[0,12]      →  71.0 × 12.0 = 852.0 mm²
          - Central bridge: x=[4.2,66.8], y=[12,24]  →  62.6 × 12.0 = 751.2 mm²

        The two end corners x=[0,4.2],y=[12,24] and x=[66.8,71],y=[12,24]
        are NOT enclosed — the path steps inward at y=12 excluding them.
        These open corners are the half-lap notches that accept the side panels.

        Total solid area = 852.0 + 751.2 = 1603.2 mm²
        """
        expected = 71.0 * 12.0 + (66.8 - 4.2) * 12.0  # 852.0 + 751.2 = 1603.2
        actual = self.part.solid_area
        assert abs(actual - expected) < 0.01, (
            f"Connector solid area {actual:.4f} != expected {expected:.4f}")


# ---------------------------------------------------------------------------
# All four parts
# ---------------------------------------------------------------------------

class TestAllParts:

    def setup_method(self):
        self.parts = all_parts()

    def test_count(self):
        assert len(self.parts) == 4

    def test_ids_in_order(self):
        ids = [p.part_id for p in self.parts]
        assert ids == ["S1", "S2", "B1", "K1"]

    def test_s1_s2_identical_geometry(self):
        s1 = self.parts[0]
        s2 = self.parts[1]
        assert s1.perimeter == s2.perimeter
        assert len(s1.cutouts) == len(s2.cutouts)
        for c1, c2 in zip(s1.cutouts, s2.cutouts):
            assert c1.x_lo == c2.x_lo
            assert c1.x_hi == c2.x_hi
            assert c1.y_lo == c2.y_lo
            assert c1.y_hi == c2.y_hi

    def test_b1_k1_identical_geometry(self):
        b1 = self.parts[2]
        k1 = self.parts[3]
        assert b1.perimeter == k1.perimeter
        assert b1.cutouts == k1.cutouts

    def test_s_panels_different_id_from_connectors(self):
        ids = [p.part_id for p in self.parts]
        assert "S1" in ids and "S2" in ids
        assert "B1" in ids and "K1" in ids

    @pytest.mark.skipif(not SHAPELY_OK, reason="Shapely not installed")
    def test_all_parts_valid(self):
        for part in self.parts:
            assert part.is_valid(), f"{part.part_id} solid is invalid"

    def test_material_thickness(self):
        assert abs(MATERIAL_THICKNESS_MM - 4.0) < TOL


# ---------------------------------------------------------------------------
# SVG output tests
# ---------------------------------------------------------------------------

class TestSVGOutput:

    def setup_method(self):
        """Generate SVG files into fabrication/ directory before each test class."""
        import sys
        sys.path.insert(0, THIS_DIR)
        from svg_export import write_all
        self.written = write_all(THIS_DIR)

    def test_all_files_written(self):
        expected = ["preview.svg", "S1_fab.svg", "S2_fab.svg", "B1_fab.svg", "K1_fab.svg"]
        for fname in expected:
            fpath = os.path.join(THIS_DIR, fname)
            assert os.path.exists(fpath), f"Missing: {fpath}"

    def test_fabrication_files_contain_disclaimer(self):
        for pid in ("S1", "S2", "B1", "K1"):
            fpath = os.path.join(THIS_DIR, f"{pid}_fab.svg")
            content = open(fpath, encoding="utf-8").read()
            assert "physical performance unverified" in content, (
                f"{pid}_fab.svg missing disclaimer")

    def test_fabrication_files_contain_print_instruction(self):
        for pid in ("S1", "S2", "B1", "K1"):
            fpath = os.path.join(THIS_DIR, f"{pid}_fab.svg")
            content = open(fpath, encoding="utf-8").read()
            assert "Print at 100%" in content, (
                f"{pid}_fab.svg missing print instruction")
            assert "Disable Fit to page" in content, (
                f"{pid}_fab.svg missing 'Disable Fit to page'")

    def test_fabrication_files_contain_calibration_line(self):
        for pid in ("S1", "S2", "B1", "K1"):
            fpath = os.path.join(THIS_DIR, f"{pid}_fab.svg")
            content = open(fpath, encoding="utf-8").read()
            assert "50 mm calibration" in content, (
                f"{pid}_fab.svg missing calibration line label")

    def test_fabrication_files_are_valid_svg(self):
        for pid in ("S1", "S2", "B1", "K1"):
            fpath = os.path.join(THIS_DIR, f"{pid}_fab.svg")
            content = open(fpath, encoding="utf-8").read()
            assert content.startswith("<?xml"), f"{pid}_fab.svg does not start with XML declaration"
            assert "<svg" in content, f"{pid}_fab.svg missing <svg element"
            assert "</svg>" in content, f"{pid}_fab.svg missing </svg>"

    def test_preview_contains_all_part_ids(self):
        fpath = os.path.join(THIS_DIR, "preview.svg")
        content = open(fpath, encoding="utf-8").read()
        for pid in ("S1", "S2", "B1", "K1"):
            assert pid in content, f"preview.svg missing part ID {pid}"

    def test_fabrication_svgs_use_mm_viewbox(self):
        """
        Fabrication SVGs use 1 unit = 1 mm. The viewBox width for a side-panel
        file must match the canvas width derived from the bounding box.
        Side panel bbox_width = 80 mm; canvas_width = 80 + 2*10 = 100 mm.
        """
        s1_path = os.path.join(THIS_DIR, "S1_fab.svg")
        content = open(s1_path, encoding="utf-8").read()
        # Canvas width = 80 + 2*MARGIN = 100; check viewBox starts with "0 0 100"
        assert 'viewBox="0 0 100.0000' in content or 'viewBox="0 0 100.' in content, (
            "S1_fab.svg viewBox does not start at expected width for 1:1 mm scale")
