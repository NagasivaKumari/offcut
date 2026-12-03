"""
Offcut domain package (v2 engine)
=================================
Wraps the fixed geometry in ``fabrication/parts.py`` with:

  templates.py       design template registry (phone stand is the only entry)
  compatibility.py   material compatibility engine
  placement_shape.py shape-aware placement heuristic (real Shapely outlines)
  validation.py      independent placement validator
  sheet_svg.py       combined cutting-sheet SVG from validated coordinates
  api.py             Starlette routes under /api/v2

The fabrication directory is added to ``sys.path`` here because the existing
modules (``parts``, ``svg_export``) are flat imports.
"""
from __future__ import annotations

import sys
from pathlib import Path

_FAB_DIR = Path(__file__).resolve().parents[2] / "fabrication"
if str(_FAB_DIR) not in sys.path:
    sys.path.insert(0, str(_FAB_DIR))
