---
inclusion: fileMatch
fileMatchPattern: "fabrication/**/*.py|backend/placement.py|geometry_check/**/*.py"
---
# Geometry preservation rules

- `fabrication/parts.py` is the source of truth. Do not change any vertex, cutout, or `MATERIAL_THICKNESS_MM` unless the user explicitly asks for a geometry change.
- Never edit `fabrication/test_parts.py`, `fabrication/test_integration.py`, or `geometry_check/test_geometry.py` to make a failing test pass. If a test fails, fix the code or ask the user.
- `geometry_check/` is an independent checker. Do not make it import from new modules.
- `svg_export.py` per-part output must remain byte-compatible in geometry (same points, 1 unit = 1 mm). Add new functions rather than altering old ones.
- `/api/placement` response shape is frozen. Additive fields only.
- After any change here run: `python -m pytest fabrication/test_parts.py fabrication/test_integration.py backend/tests/test_api.py geometry_check/test_geometry.py -q` and expect 176 passed.
- Do not claim true-shape nesting for the old bounding-box placer.