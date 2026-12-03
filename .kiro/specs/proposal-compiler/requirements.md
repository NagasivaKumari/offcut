# Design proposal schema and deterministic compiler: requirements

Status: **implemented** (written and built 2026-11-30; spec first, then code). Module: `backend/offcut/proposal_schema.py`, `backend/offcut/proposals.py`. Tests: `backend/tests/test_proposals.py` (20).

> **Amended 2026-12-01.** This is the frozen v1 (`flat-sheet/1`). It is now consolidated into `.kiro/specs/proposal-pipeline/`,
> which governs from here on. Changes since this was written (W1a): the design ID is `imported:` + 16 hex over the proposal,
> clearance and an ID version (it was `proposal:` + 16 hex over the proposal); findings are records with `check`, `path`,
> `measured`, `limit` and `unit`; the compiler reports which checks passed and failed. The rows below are the original
> requirements and are kept as written.

Purpose: let a proposer (a person, a script or an AI model) describe a flat-sheet product as data, and let a deterministic
engine decide whether that description is a buildable design. The proposer never writes geometry code and is never trusted:
the compiler recomputes every number it relies on.

Scope of `flat-sheet/1` (first and only version):
- One uniform material thickness for the whole design.
- Parts are **rectangles** (width x height) with **edge slots** (rectangular notches opening from the top or bottom edge).
- Every physical piece has an axis-aligned placement in 3D: its two in-plane axes and its thickness axis are a permutation of x, y, z.
- No curves, bends, rotated parts, hinges, fasteners or glued laminates.

| # | Requirement | Status |
|---|---|---|
| 1 | A proposal is a JSON document with `"schema": "flat-sheet/1"`, `name`, `summary`, optional `rationale` (display only, never used by the engine), `thickness_mm`, `parts` and `placements`. Unknown fields are rejected. | Implemented |
| 2 | Proposals from the network are parsed by Pydantic with strict types, finite numbers, length limits (name 80, summary 240, rationale 600), at most 12 part kinds and 40 physical pieces. Schema errors are returned as structured findings, never as stack traces. | Implemented |
| 3 | The compiler produces a `DesignTemplate` whose parts are `fabrication.parts.Part` objects. `fabrication/parts.py` is not modified. | Implemented |
| 4 | The design ID is `proposal:` plus the first 16 hex characters of SHA-256 over the canonical JSON of the proposal. The same proposal always compiles to the same ID. | Implemented |
| 5 | Slot width must equal `thickness + 0.2 mm` within 0.1 mm. Finding code `SLOT_WIDTH`, with the proposed and required widths. | Implemented |
| 6 | Slot depth must be at least `2 x thickness` and at most half the part height. Finding code `SLOT_DEPTH`, with both numbers. | Implemented |
| 7 | A slot must keep at least `max(2 x thickness, 5 mm)` of material between its edge and the end of the part. Code `SLOT_BOUNDS`. | Implemented |
| 8 | Any two slots on one part must be separated by at least `2 x thickness` along the part's width. Code `SLOT_SPACING`. | Implemented |
| 9 | Part width and height must be between 10 mm and 600 mm; thickness between 0.5 mm and 12 mm. Codes `DIMENSION_RANGE`, `THICKNESS_RANGE`. | Implemented |
| 10 | Placements must name every physical piece exactly once (`ID` when quantity is 1, `ID#n` otherwise) and nothing else. Axes must be a permutation of x, y, z. Codes `PLACEMENT_COVERAGE`, `PLACEMENT_AXES`. | Implemented |
| 11 | **Assembly collision (2.5D).** Two pieces must not share volume. The check is exact for axis-aligned flat pieces: same thickness axis reduces to 2D polygon intersection plus a 1D interval; different thickness axes reduce to 1D interval intersections of clipped polygons. Overlap above 0.01 mm in every direction is a `ASSEMBLY_COLLISION`, reported with the overlap box in mm. | Implemented |
| 12 | **Connectivity.** Pieces closer than 0.3 mm (twice the slot clearance, plus margin) count as touching. Every piece must belong to one connected group; otherwise `ASSEMBLY_DISCONNECTED` names the loose pieces. Touching is not a strength claim. | Implemented |
| 13 | The compiler reports **all** problems it finds, not only the first, so a proposer can fix them together. | Partial: every part and placement problem is reported together; the collision and connectivity checks are skipped while those errors remain (finding `ASSEMBLY_NOT_CHECKED`) |
| 14 | A proposal that compiles has not been shown to be makeable from anyone's material. That is decided separately by the compatibility engine and placer (see `proposal-evaluation`). | Implemented |
| 15 | The compiler never calls a network service, reads no files and writes no files. | Implemented |

Explicitly not claimed:
- General 3D collision checking. Shapely is 2D; the check above is exact only for the axis-aligned flat case described.
- Strength, stiffness, stability or load capacity of any design.
- That the slot clearance of 0.2 mm suits any real material. It is the same assumption the existing generators make.
