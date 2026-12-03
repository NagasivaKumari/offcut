# Material compatibility: requirements

Status: **implemented**. Endpoint: `POST /api/v2/compatibility`.

| # | Requirement | Status |
|---|---|---|
| 1 | Input: materials, design ID, settings (clearance, edge margin, allowed rotations). Output: a verdict and findings, each with a code, severity and a plain-language message that includes the numbers used. | Implemented |
| 2 | Verdicts: `compatible`, `compatible_with_warnings`, `partially_compatible`, `incompatible`, `needs_information`. | Implemented |
| 3 | Thickness: unknown thickness gives `needs_information` and the sheet is never placed. Thicker than the slot width (4.2 mm) or thinner than 3.5 mm excludes the sheet. Off-nominal but in range is a warning. | Implemented |
| 4 | Size: each part must fit an eligible sheet in some rotation after margins. | Implemented |
| 5 | Area: total part area against usable sheet area (a warning; not sufficient on its own). | Implemented |
| 6 | Quantity and layout: the shape-aware placer and independent validator decide the final verdict. A partial validated layout gives `partially_compatible`. | Implemented |
| 7 | Category: not recommended for the design gives a warning; geometry checks still apply. | Implemented |
| 8 | The result never claims physical suitability; the UI shows the limitation note with every result. | Implemented |
| 9 | Optional AI helper that may rephrase findings but never change the verdict. | Not implemented (planned) |

The 3.5 mm minimum thickness is an engineering assumption, not a measured value.
