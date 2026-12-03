# Real scrap geometry input (2026-12-04)

## What a user can do (My Scraps, "Add a scrap" / "Edit")
- Describe a piece as a plain rectangle (as before) or an **irregular outline**: one point per line, `x, y`, in millimetres.
  Points may be typed anywhere; the piece is moved so its lower-left is 0, 0 and the form says by how much. Length and width become the outline's bounding box.
- Add **holes** (fully inside the piece, not touching its edge) and **damage** (inside the piece, may touch or run along the edge). At most 20 regions in all.
- Set the **flute (corrugation) direction**: along the length, along the width, or unknown.
- See an accurately scaled drawing (one scale for x and y, scale bar, real size) while typing. Invalid input is drawn as typed, in red dashes, and every rejection says what is wrong and how to fix it.
- Save, reload, see the shape on the card and the detail page, and select the piece in Production Plan. The plan, the proposal check and the planner all receive the real outline and every excluded region.

## Rules (lib/geometry/scrapGeometry.ts), each with a message
Outline: simple polygon, 3 to 200 points, no crossing, touching, repeated or folded-back points, at least 1 mm2, 1 to 2000 mm each way.
Region: simple polygon, 3 to 100 points, at least 1 mm2 (the engine refuses smaller). Hole: strictly inside. Damage: inside, boundary contact allowed.
No two regions may overlap or touch; damage inside a hole and a hole inside damage get their own explanation. At most 4 decimals (refused, never rounded).
Containment is exact for concave outlines: a region whose every vertex is inside an L but whose edge crosses the notch is refused.

## Storage
Optional keys `outline_mm`, `holes_mm`, `damage_mm`, `flute_dir` on a scrap record, present only when the user described them: a rectangle's record is exactly what it was. Stored geometry is validated on every read; a row with invalid geometry (or not in its own frame) is skipped, counted, and shown with its reason. It is never repaired.
The engine receives `outline_mm`, then every hole and damage region as `damaged_mm`, and `flute_dir`. The engine cannot tell a hole from damage; the record keeps the difference.

## Editing and deleting without breaking lineage
A scrap that any saved plan cut, or that any saved remnant descends from, is **locked**: category, size, thickness, quantity, shape and grain are read-only and it cannot be deleted. Name, material type, condition, description and notes stay editable. The check runs inside the same IndexedDB transaction as the write, so a tab that missed the save is still refused. An unreadable plan record also locks (it could be the one that names the scrap).

## Evidence
- Independent oracle: `submission/capture/geometry_oracle.py` (Shapely predicates) writes `frontend/test/fixtures/geometry-corpus.json`: 253 cases, hand-built boundary cases with areas worked out by hand, and 220 seeded random ones. The TypeScript validator agrees on every verdict, the part of the description that is wrong, and the usable area. A backend test requires the committed file to equal a fresh run.
- Mutation check: `submission/capture/mutation_check_geometry.py`, 14 of 14 injected faults caught.
- Engine: `backend/tests/test_scrap_geometry_allocation.py` (19): L and U stock, a frame around a hole, holes near the boundary, several holes, damage at an edge, a 2 mm neck, grain, remnants of irregular stock, geometry the engine refuses.
- Browser: `frontend/e2e/scrap-geometry.spec.ts` (11): real form, real IndexedDB, real engine; judged by independent geometry on the request the page sent and the response the engine returned.
- Screenshots: `submission/evidence/geometry/` (11), from `submission/capture/capture-geometry.mjs`.

## Limitations, stated plainly
- Shapes are typed as points. There is no tracing from a photo, no measurement from images and no drag-to-draw editor; the numbers are only as good as the measuring.
- Holes and damage are the same to the engine (excluded material). Curves are polygons: a circle is however many points the user types (at most 100 per region).
- The engine does not check that damage lies inside the outline or that regions do not overlap; the form does. Data that reaches the engine by another route is trusted.
- A narrow neck is valid geometry; whether anything fits through it is the placer's heuristic.
- The coordinate frame is the piece's own; grain is the piece's x or y. A piece that is turned over or rotated physically needs to be re-entered.
- Remnant shapes remain derived from the plan, not measured. No physical test of any kind has been done.
- Quantity above 1 means identical pieces; two different irregular pieces are two records.