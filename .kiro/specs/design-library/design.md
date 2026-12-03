# Design library: design

- Registry: `backend/offcut/templates.py`. `DesignTemplate { id, name, summary, description, status, complexity, thickness_mm, slot_clearance_mm, min_thickness_mm, recommended_categories, parts[PartSpec], build_parts(), assembly_steps, constraints }`. `max_thickness_mm` is derived (thickness + slot clearance).
- `phone-stand` calls `fabrication.parts.all_parts()`. No coordinates are copied; a test asserts every vertex equals `parts.py`.
- API: `GET /api/v2/designs` (summary with geometry), `GET /api/v2/designs/{id}` (detail), `GET /api/v2/designs/{id}/parts/{part_id}/svg` (generated in memory, `?download=1` for attachment).
- Verdicts against inventory: `POST /api/v2/discover` runs the compatibility engine for every registered design.
- UI: `app/designs/page.tsx`, `app/designs/[id]/page.tsx`, `components/geometry/PartsDrawing.tsx` (draws backend perimeters only).
