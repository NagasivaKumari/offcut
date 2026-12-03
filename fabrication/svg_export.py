"""
OFFCUT SVG export
=================
Generates:
  preview.svg      — all four parts on one page, labeled, not to fabrication scale
  S1_fab.svg       — full-scale fabrication file, 1 SVG unit = 1 mm
  S2_fab.svg
  B1_fab.svg
  K1_fab.svg

Every export carries:
  "Experimental prototype — physical performance unverified."

Every fabrication file carries:
  "Print at 100% / Actual size. Disable Fit to page.
   Measure the calibration line before cutting."

A 50 mm calibration line is included in every fabrication file.
"""

from __future__ import annotations
import os
from typing import List, Tuple
from parts import Part, all_parts, Cutout

# ---------------------------------------------------------------------------
# SVG helpers
# ---------------------------------------------------------------------------

MARGIN_MM = 10.0          # margin around parts in fabrication files
CAL_LINE_MM = 50.0        # calibration line length
PREVIEW_SCALE = 2.0       # px per mm in the preview SVG
LABEL_DISCLAIMER = "Experimental prototype — physical performance unverified."
LABEL_PRINT = (
    "Print at 100% / Actual size. Disable Fit to page. "
    "Measure the calibration line before cutting."
)

# Cut-line and annotation colours
COL_OUTLINE   = "#000000"   # through-cut / perimeter
COL_SLOT      = "#0000ff"   # slot cut (blue)
COL_LABEL     = "#555555"
COL_CALIB     = "#ff0000"
COL_DIM       = "#888888"
BG             = "#ffffff"


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _poly_pts(vertices: List[Tuple[float, float]],
              ox: float = 0.0, oy_flip: float = 0.0,
              scale: float = 1.0) -> str:
    """
    Convert mm vertices to SVG point string.
    ox, oy_flip: SVG origin offset for this part.
    oy_flip: the SVG y-coordinate that corresponds to y_mm=0 (table surface).
    SVG y increases downward; real y increases upward → svg_y = oy_flip - y_mm*scale.
    """
    pts = []
    for x_mm, y_mm in vertices:
        sx = ox + x_mm * scale
        sy = oy_flip - y_mm * scale
        pts.append(f"{sx:.4f},{sy:.4f}")
    return " ".join(pts)


def _rect_svg(x_lo: float, x_hi: float, y_lo: float, y_hi: float,
              ox: float, oy_flip: float, scale: float,
              stroke: str, stroke_w: float, fill: str = "none",
              dasharray: str = "") -> str:
    sx = ox + x_lo * scale
    sw = (x_hi - x_lo) * scale
    # In SVG: top of rect is the lower y_mm value flipped
    sy = oy_flip - y_hi * scale
    sh = (y_hi - y_lo) * scale
    da = f' stroke-dasharray="{dasharray}"' if dasharray else ""
    return (f'<rect x="{sx:.4f}" y="{sy:.4f}" width="{sw:.4f}" height="{sh:.4f}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{stroke_w:.2f}"{da}/>')


def _text_svg(x: float, y: float, text: str,
              size: float = 3.5, colour: str = COL_LABEL,
              anchor: str = "start") -> str:
    return (f'<text x="{x:.3f}" y="{y:.3f}" font-size="{size}" '
            f'fill="{colour}" text-anchor="{anchor}" '
            f'font-family="Arial,sans-serif">{_esc(text)}</text>')


def _svg_header(width_mm: float, height_mm: float, scale: float = 1.0) -> str:
    w = width_mm * scale
    h = height_mm * scale
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg"\n'
        f'     viewBox="0 0 {w:.4f} {h:.4f}"\n'
        f'     width="{w:.4f}" height="{h:.4f}"\n'
        f'     xmlns:xlink="http://www.w3.org/1999/xlink">\n'
        f'<rect width="{w:.4f}" height="{h:.4f}" fill="{BG}"/>\n'
    )


# ---------------------------------------------------------------------------
# Single-part fabrication SVG
# ---------------------------------------------------------------------------

def part_fab_svg(part: Part) -> str:
    """
    Full-scale SVG for one part. 1 SVG unit = 1 mm.
    Canvas size = part bounding box + MARGIN_MM on all sides.
    Origin placed so part lower-left aligns with (MARGIN_MM, MARGIN_MM+part_height).
    """
    scale = 1.0
    pw = part.bbox_width
    ph = part.bbox_height
    canvas_w = pw + 2 * MARGIN_MM
    canvas_h = (
        ph
        + 2 * MARGIN_MM
        + 20   # space for calibration line + labels below the part
    )

    # SVG y_flip: y_mm=0 maps to SVG y = MARGIN_MM + ph (bottom of the part region)
    ox     = MARGIN_MM - part.bbox_x[0] * scale
    oy_flip = MARGIN_MM + ph * scale   # SVG y for y_mm=0

    lines: List[str] = [_svg_header(canvas_w, canvas_h, scale)]

    # -- Part outline --
    pts = _poly_pts(part.perimeter, ox=ox, oy_flip=oy_flip, scale=scale)
    lines.append(
        f'<polygon points="{pts}" fill="none" '
        f'stroke="{COL_OUTLINE}" stroke-width="0.3"/>'
    )

    # -- Cutouts --
    for cut in part.cutouts:
        lines.append(_rect_svg(
            cut.x_lo, cut.x_hi, cut.y_lo, cut.y_hi,
            ox=ox, oy_flip=oy_flip, scale=scale,
            stroke=COL_SLOT, stroke_w=0.3,
        ))

    # -- Part ID and label --
    lx = MARGIN_MM + pw / 2
    ly = MARGIN_MM + ph / 2 + 2
    lines.append(_text_svg(lx, ly - 5, part.part_id,
                           size=8, colour="#aaaaaa", anchor="middle"))
    lines.append(_text_svg(lx, ly + 3, part.label,
                           size=3.5, colour="#aaaaaa", anchor="middle"))

    # -- Disclaimer --
    lines.append(_text_svg(MARGIN_MM, canvas_h - 17,
                           LABEL_DISCLAIMER, size=2.5, colour="#cc0000"))

    # -- Print instruction --
    lines.append(_text_svg(MARGIN_MM, canvas_h - 12,
                           LABEL_PRINT, size=2.5, colour="#333333"))

    # -- Calibration line --
    cal_y = canvas_h - 6
    cal_x0 = MARGIN_MM
    cal_x1 = cal_x0 + CAL_LINE_MM
    lines.append(
        f'<line x1="{cal_x0:.3f}" y1="{cal_y:.3f}" '
        f'x2="{cal_x1:.3f}" y2="{cal_y:.3f}" '
        f'stroke="{COL_CALIB}" stroke-width="0.4"/>'
    )
    # tick marks
    for xc in (cal_x0, cal_x1):
        lines.append(
            f'<line x1="{xc:.3f}" y1="{cal_y-2:.3f}" '
            f'x2="{xc:.3f}" y2="{cal_y+2:.3f}" '
            f'stroke="{COL_CALIB}" stroke-width="0.4"/>'
        )
    lines.append(_text_svg(
        (cal_x0 + cal_x1) / 2, cal_y - 3,
        f"← {CAL_LINE_MM:.0f} mm calibration line →",
        size=2.5, colour=COL_CALIB, anchor="middle",
    ))

    # -- Legend --
    leg_x = MARGIN_MM
    leg_y = canvas_h - 22
    lines.append(_text_svg(leg_x, leg_y, "─── outline (through-cut)",
                           size=2.3, colour=COL_OUTLINE))
    lines.append(_text_svg(leg_x + 55, leg_y, "─── slot cut",
                           size=2.3, colour=COL_SLOT))

    # -- Bounding-box dimensions --
    # Width arrow below part
    arr_y = oy_flip + 6
    lines.append(
        f'<line x1="{ox:.3f}" y1="{arr_y:.3f}" '
        f'x2="{ox + pw:.3f}" y2="{arr_y:.3f}" '
        f'stroke="{COL_DIM}" stroke-width="0.2"/>'
    )
    lines.append(_text_svg(ox + pw / 2, arr_y + 3.5,
                           f"{pw:.2f} mm", size=2.5, colour=COL_DIM, anchor="middle"))
    # Height arrow left of part
    arr_x = ox - 6
    lines.append(
        f'<line x1="{arr_x:.3f}" y1="{oy_flip:.3f}" '
        f'x2="{arr_x:.3f}" y2="{oy_flip - ph:.3f}" '
        f'stroke="{COL_DIM}" stroke-width="0.2"/>'
    )
    lines.append(_text_svg(arr_x - 1, oy_flip - ph / 2,
                           f"{ph:.2f} mm", size=2.5, colour=COL_DIM, anchor="end"))

    lines.append("</svg>")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Preview SVG — all four parts on one page
# ---------------------------------------------------------------------------

def preview_svg(parts: List[Part]) -> str:
    """
    All four parts tiled horizontally. Scale = PREVIEW_SCALE px/mm.
    Not a fabrication file — no calibration line, no print instruction.
    """
    scale = PREVIEW_SCALE
    margin = 15 * scale          # px
    gap    = 20 * scale          # px between parts

    # Compute layout: parts side by side
    widths  = [p.bbox_width  * scale for p in parts]
    heights = [p.bbox_height * scale for p in parts]

    total_w = sum(widths) + gap * (len(parts) - 1) + 2 * margin
    total_h = max(heights) + 2 * margin + 50 * scale  # extra for labels

    lines: List[str] = []
    lines.append(
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg"\n'
        f'     viewBox="0 0 {total_w:.2f} {total_h:.2f}"\n'
        f'     width="{total_w:.2f}" height="{total_h:.2f}">\n'
        f'<rect width="{total_w:.2f}" height="{total_h:.2f}" fill="#1a1510"/>\n'
    )

    lines.append(
        f'<text x="{total_w/2:.1f}" y="{margin/2:.1f}" '
        f'font-size="{10}" fill="#c8a96e" text-anchor="middle" '
        f'font-family="Arial,sans-serif">OFFCUT — four parts preview (not to fabrication scale)</text>'
    )
    lines.append(
        f'<text x="{total_w/2:.1f}" y="{margin/2 + 14:.1f}" '
        f'font-size="{8}" fill="#888" text-anchor="middle" '
        f'font-family="Arial,sans-serif">{_esc(LABEL_DISCLAIMER)}</text>'
    )

    cur_x = margin
    for part in parts:
        pw = part.bbox_width  * scale
        ph = part.bbox_height * scale
        # Place part so its bottom aligns with the tallest part's bottom
        ox      = cur_x - part.bbox_x[0] * scale
        oy_flip = margin + max(heights) + 20 * scale  # y_mm=0 maps here

        # Outline
        pts = _poly_pts(part.perimeter, ox=ox, oy_flip=oy_flip, scale=scale)
        lines.append(
            f'<polygon points="{pts}" fill="#b8864e" fill-opacity="0.25" '
            f'stroke="#c8a96e" stroke-width="1.0"/>'
        )

        # Cutouts
        for cut in part.cutouts:
            lines.append(_rect_svg(
                cut.x_lo, cut.x_hi, cut.y_lo, cut.y_hi,
                ox=ox, oy_flip=oy_flip, scale=scale,
                stroke="#8ecf8e", stroke_w=0.8,
                fill="#1a1510",
            ))

        # Part ID label centred on bounding box
        label_x = ox + part.bbox_x[0] * scale + pw / 2
        label_y = oy_flip - ph / 2
        lines.append(
            f'<text x="{label_x:.1f}" y="{label_y:.1f}" '
            f'font-size="{9*scale/PREVIEW_SCALE:.1f}" fill="#c8a96e" '
            f'text-anchor="middle" font-family="Arial,sans-serif" '
            f'font-weight="bold">{part.part_id}</text>'
        )
        lines.append(
            f'<text x="{label_x:.1f}" y="{label_y + 12:.1f}" '
            f'font-size="{7*scale/PREVIEW_SCALE:.1f}" fill="#aaa" '
            f'text-anchor="middle" font-family="Arial,sans-serif">'
            f'{_esc(part.label)}</text>'
        )

        # Bounding-box dimension annotation
        dim_y = oy_flip + 10 * scale
        lines.append(
            f'<text x="{label_x:.1f}" y="{dim_y:.1f}" '
            f'font-size="{6*scale/PREVIEW_SCALE:.1f}" fill="#666" '
            f'text-anchor="middle" font-family="Arial,sans-serif">'
            f'{part.bbox_width:.1f} × {part.bbox_height:.1f} mm</text>'
        )

        cur_x += pw + gap

    lines.append("</svg>")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Write all files
# ---------------------------------------------------------------------------

def write_all(out_dir: str = ".") -> List[str]:
    """
    Generate and write all SVG files. Returns list of written paths.
    out_dir must already exist.
    """
    parts = all_parts()
    written = []

    # Preview
    preview_path = os.path.join(out_dir, "preview.svg")
    with open(preview_path, "w", encoding="utf-8") as f:
        f.write(preview_svg(parts))
    written.append(preview_path)

    # Individual fabrication files
    for part in parts:
        fname = f"{part.part_id}_fab.svg"
        fpath = os.path.join(out_dir, fname)
        with open(fpath, "w", encoding="utf-8") as f:
            f.write(part_fab_svg(part))
        written.append(fpath)

    return written


if __name__ == "__main__":
    out = os.path.join(os.path.dirname(__file__))
    paths = write_all(out)
    for p in paths:
        print(f"Written: {p}")
