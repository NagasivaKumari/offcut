"""
Combined cutting-sheet SVG
==========================
Builds one SVG per sheet from a *validated* placement result.

Coordinate system: 1 SVG unit = 1 mm. ``width``/``height`` carry ``mm`` units,
so the file prints at true size. Sheet coordinates (x right, y up, origin at
the lower-left corner of the sheet) are mapped to SVG with ``svg_y = sheet_height - y``.
The sheet occupies ``0..W`` x ``0..H``; a footer strip below holds notes and a
50 mm calibration line.

Strokes: black = through-cut outline, blue = cutout, grey dashed = sheet edge
and edge-margin limit. The SVG is refused (ValueError) unless the placement is
successful and its independent validation passed.
"""
from __future__ import annotations

from typing import List, Sequence, Tuple
from xml.sax.saxutils import escape

from .models import PlacementResultV2

FOOTER_MM = 24.0
CAL_LINE_MM = 50.0
COL_CUT = "#000000"
COL_CUTOUT = "#0000ff"
COL_SHEET = "#777777"
COL_CAL = "#ff0000"
PROTOTYPE = "Experimental prototype - physical performance unverified."
PRINT_NOTE = "Print at 100% / Actual size. Disable Fit to page. Measure the calibration line before cutting."


def _pts(points: Sequence[Tuple[float, float]], h: float) -> str:
    return " ".join(f"{x:.4f},{h - y:.4f}" for x, y in points)


def sheet_svg(result: PlacementResultV2, sheet_index: int) -> str:
    if not (result.success and result.validation.passed):
        raise ValueError("Placement is not valid; refusing to generate a cutting sheet.")
    if sheet_index < 0 or sheet_index >= len(result.sheets):
        raise ValueError(f"Sheet index {sheet_index} does not exist.")
    sheet = result.sheets[sheet_index]
    W, H = sheet.width_mm, sheet.height_mm
    total_h = H + FOOTER_MM
    m = result.edge_margin_mm
    here = [p for p in result.placed if p.sheet_index == sheet_index]

    out: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.4f}mm" height="{total_h:.4f}mm" '
        f'viewBox="0 0 {W:.4f} {total_h:.4f}" data-units="mm" data-sheet-width="{W:.4f}" '
        f'data-sheet-height="{H:.4f}" data-sheet-index="{sheet_index}">',
        f'<title>Offcut cutting sheet {sheet_index + 1}: {escape(sheet.material_name)}</title>',
        f'<rect width="{W:.4f}" height="{total_h:.4f}" fill="#ffffff"/>',
        f'<rect id="sheet-boundary" x="0" y="0" width="{W:.4f}" height="{H:.4f}" fill="none" '
        f'stroke="{COL_SHEET}" stroke-width="0.4" stroke-dasharray="4 2"/>',
    ]
    if W > 2 * m and H > 2 * m and m > 0:
        out.append(
            f'<rect id="margin-limit" x="{m:.4f}" y="{m:.4f}" width="{W - 2 * m:.4f}" '
            f'height="{H - 2 * m:.4f}" fill="none" stroke="{COL_SHEET}" stroke-width="0.15" '
            f'stroke-dasharray="1 2"/>'
        )
    for p in here:
        out.append(
            f'<g id="part-{escape(p.instance_id)}" data-part-id="{escape(p.part_id)}" '
            f'data-rotation="{p.rotation_deg}" data-x="{p.x_mm:.4f}" data-y="{p.y_mm:.4f}">'
        )
        out.append(
            f'<polygon class="cut" points="{_pts(p.outline, H)}" fill="none" '
            f'stroke="{COL_CUT}" stroke-width="0.3"/>'
        )
        for c in p.cutouts:
            out.append(
                f'<polygon class="cutout" points="{_pts(c, H)}" fill="none" '
                f'stroke="{COL_CUTOUT}" stroke-width="0.3"/>'
            )
        cx = p.x_mm + p.width_mm / 2
        cy = p.y_mm + p.height_mm / 2
        out.append(
            f'<text x="{cx:.3f}" y="{H - cy:.3f}" font-size="6" fill="#999999" text-anchor="middle" '
            f'font-family="Arial,sans-serif">{escape(p.instance_id)}</text>'
        )
        out.append("</g>")

    fy = H + 6
    out.append(f'<text x="3" y="{fy:.2f}" font-size="2.6" fill="#cc0000" font-family="Arial,sans-serif">{escape(PROTOTYPE)}</text>')
    out.append(f'<text x="3" y="{fy + 4:.2f}" font-size="2.6" fill="#333333" font-family="Arial,sans-serif">{escape(PRINT_NOTE)}</text>')
    out.append(
        f'<text x="3" y="{fy + 8:.2f}" font-size="2.6" fill="#333333" font-family="Arial,sans-serif">'
        f'Sheet {sheet_index + 1}: {escape(sheet.material_name)} {W:g} x {H:g} x {sheet.thickness_mm:g} mm. '
        f'Edge margin {result.edge_margin_mm:g} mm, part clearance {result.clearance_mm:g} mm. '
        f'Rotations are counter-clockwise.</text>'
    )
    cal_y = H + FOOTER_MM - 4
    out.append(
        f'<line id="calibration" x1="3" y1="{cal_y:.2f}" x2="{3 + CAL_LINE_MM:.2f}" y2="{cal_y:.2f}" '
        f'stroke="{COL_CAL}" stroke-width="0.4"/>'
    )
    out.append(
        f'<text x="{3 + CAL_LINE_MM + 3:.2f}" y="{cal_y + 1:.2f}" font-size="2.6" fill="{COL_CAL}" '
        f'font-family="Arial,sans-serif">{CAL_LINE_MM:g} mm calibration line</text>'
    )
    out.append("</svg>")
    return "\n".join(out)
