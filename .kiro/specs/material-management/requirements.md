# Scrap inventory (material management): requirements

Status: **implemented**. Page: `/scraps`, `/scraps/[id]`.

| # | Requirement | Status |
|---|---|---|
| 1 | Create, read, update and delete scraps. Fields: name, category, material type, length, width, thickness (mm), quantity, condition, description, notes, photo. | Implemented |
| 2 | Categories: Cardboard, Corrugated cardboard, Plywood, MDF, Acrylic, Foam board, Plastic, Other. | Implemented |
| 3 | Validation: length and width 1 to 2000 mm (matches the backend), thickness 0.1 to 50 mm, quantity whole number 1 to 999, name 1 to 80 characters, material type required. | Implemented |
| 4 | Each physical piece (or stack of identical pieces) is an independent record with its own ID (`SCR-XXXXXX`). | Implemented |
| 5 | One photo per scrap: JPG, JPEG, PNG or WebP, at most 5 MB, checked by file signature, not only extension. Preview, replace, remove, view full size. Photos are references only; no dimension is read from them. | Implemented |
| 6 | The form separates fields the geometry engine uses (length, width, thickness, quantity, category) from informational fields. | Implemented |
| 7 | Search, filter (category, availability), sort, card and table views. | Implemented |
| 8 | Data survives reload. A malformed stored record is skipped and counted, never deleted or fatal. | Implemented |
| 9 | Consumed pieces (`used_quantity`) change only on explicit fabrication confirmation. | Implemented |
| 10 | Duplicate detection: same name, category and size prompts a warning. | **Not implemented** (dropped in the storage merge) |
