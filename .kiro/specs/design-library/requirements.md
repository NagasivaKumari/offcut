# Design library and ideas from scraps: requirements

Status: **implemented**. Pages: `/designs` (ideas), `/designs/[id]` (details). Endpoint: `POST /api/v2/ideas`.

| # | Requirement | Status |
|---|---|---|
| 1 | From the user's available scraps, show everything that can be made: generated designs sized from their measurements and thickness, plus registered designs that fit. | Implemented |
| 2 | Each idea shows a picture of the finished object (projected from real part geometry), its finished size, category, part count, complexity, the scraps it uses and the engine verdict. | Implemented |
| 3 | An idea is listed only if the placer and independent validator accept a layout on the user's scraps. Kinds that do not fit are listed with the reason. | Implemented |
| 4 | Details page: finished view with dimension lines and which scrap each part comes from, flat parts drawing, components with quantities, per-part SVGs, assembly steps, constraints. | Implemented |
| 5 | "Make this from my scraps" opens the Workspace with the design and the needed scraps selected. | Implemented |
| 6 | Filters: product category and complexity. | Implemented |
| 7 | Generated kinds: open tray, compartment organizer, divider grid, coaster set. Slot width = material thickness + 0.2 mm; crossing walls interlock flush. | Implemented |
| 8 | Overall assembled dimensions for every design. | Implemented |
| 9 | Free-text search. | Not implemented |
| 10 | Open-ended ideas beyond the built-in kinds (for example AI-proposed designs). | Not implemented (would need an AI service; see product-vision steering) |
