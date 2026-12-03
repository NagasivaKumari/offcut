# Material compatibility: design

- `backend/offcut/compatibility.py`, pure functions returning Pydantic models (`backend/offcut/models.py`).
- Order: thickness per material, category notes, part size, area, then placement plus validation. Placement is skipped only when no part fits any sheet.
- Finding codes: `THICKNESS_OK`, `THICKNESS_OFF_NOMINAL`, `THICKNESS_TOO_THICK`, `THICKNESS_TOO_THIN`, `THICKNESS_UNKNOWN`, `THICKNESS_UNKNOWN_HINT`, `CATEGORY_NOTE`, `CATEGORY_UNTESTED`, `PART_TOO_LARGE`, `AREA_INSUFFICIENT`, `NO_USABLE_MATERIAL`, `FITS`, `QUANTITY_INSUFFICIENT`, `NOTHING_PLACED`, `PLACEMENT_INVALID`.
- Severities: `error`, `warning`, `info`.
- UI: `components/results/CompatibilityPanel.tsx` states verdict and severity in words, not only colour, inside an `aria-live` region.
