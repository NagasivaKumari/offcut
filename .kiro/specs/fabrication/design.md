# Fabrication: design

- Placer `backend/offcut/placement_shape.py`: bottom-left first fit, largest part first. Candidate positions come from a grid (1 to 10 mm, scaled to the sheet) plus positions next to edges and vertices of placed parts. Each row of candidates is tested with vectorised Shapely `dwithin` against placed cut outlines (perimeter minus slots), so the clearance is an exact distance, not a bounding box.
- Validator `backend/offcut/validation.py`: rebuilds each placed solid from its output outline and cutouts, compares it with the true part rotated by the claimed angle (symmetric difference), and re-checks containment, pairwise overlap, clearance and completeness.
- Sheet SVG `backend/offcut/sheet_svg.py`: generated from the validated result only.
- Frontend: `components/fabrication/*`, `components/geometry/SvgViewer.tsx` (SVG shown via a blob URL in `<img>`, never injected as markup), `components/geometry/LayoutCanvas.tsx` (draws backend coordinates only).
