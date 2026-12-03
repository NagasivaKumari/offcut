# Workspace: requirements

Status: **implemented**, with gaps listed below. Page: `/workspace`.

| # | Requirement | Status |
|---|---|---|
| 1 | Five steps: select materials, select design, check compatibility, fabrication layout, save project. | Implemented |
| 2 | Pick saved scraps with photos and measurements, or add a new scrap without leaving the page. | Implemented |
| 3 | The layout view draws sheet boundaries, real part outlines and slots, labels, rotation, clearance, unused regions, failed placements and validation violations, using only backend coordinates. | Implemented |
| 4 | The check re-runs automatically when the selection, design or settings change. | Implemented |
| 5 | Save as a project. Reopening a project restores its selection, settings and stored result. | Implemented |
| 6 | Backend failure shows an error with retry and keeps the selections. | Implemented |
| 7 | Saving is possible from any step once material and design are chosen. | Partial: the save step opens after a check result exists |
| 8 | Choose between the bounding-box (v1) and shape-aware (v2) placer. | Not implemented: only the shape-aware placer is offered |
