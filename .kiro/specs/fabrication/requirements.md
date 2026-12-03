# Fabrication Studio and shape-aware placement: requirements

Status: **implemented**. Page: `/fabrication`. Endpoints: `POST /api/v2/placement`, `POST /api/v2/sheet.svg`.

| # | Requirement | Status |
|---|---|---|
| 1 | Per-part full-scale SVG downloads stay available for S1, S2, B1, K1. | Implemented |
| 2 | Shape-aware placement on real Shapely outlines, rotations 0/90/180/270 (configurable), clearance (default 3 mm) and edge margin (default 5 mm). Described as a heuristic, not optimal nesting. | Implemented |
| 3 | An independent validator rebuilds geometry from output coordinates and checks shape match, sheet references, containment, overlap, clearance and completeness. It shares no code with the placer. | Implemented |
| 4 | A combined cutting sheet SVG per used sheet (1 unit = 1 mm): sheet boundary, margin, cut outlines, slots, labels, rotation, clearance used, 50 mm calibration line. Refused (HTTP 409) unless every part is placed and validation passes. | Implemented |
| 5 | Fabrication Studio: summary, live zoom and pan viewer of backend SVGs, downloads. | Implemented |
| 6 | Inventory changes only on explicit confirmation that parts were physically cut. Previews and downloads never change status. | Implemented |
| 7 | Combined sheet for a partial layout (only the parts that fit). | Not implemented, by decision: partial layouts are refused |
