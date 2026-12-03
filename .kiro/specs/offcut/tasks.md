> **STATUS: FUTURE / NOT IMPLEMENTED.** This specification describes a planned *adaptive stand generator* (parametric geometry, constraints C1-C12, fit coupon, photo input). None of this exists in the current product. The implemented product uses fixed geometry from `fabrication/parts.py`. See `docs/audit-and-plan.md` and the feature specs in `.kiro/specs/*/` for current work. Do not treat requirements below as existing functionality.

# OFFCUT — Implementation Tasks

**Status:** Pre-implementation  
**Convention:** Each task includes its acceptance criteria. Tasks are ordered by phase; within a phase, later tasks may depend on earlier ones.

---

## Phase 1 — Design engine, validator, SVG export, tests

### T-01 — Repository and project scaffold
- Create the directory structure: `frontend/`, `backend/app/{api,geometry,templates,imaging,exports}`, `backend/tests/`, `fixtures/`, `docs/`.
- Add `README.md`, `LICENSE`, `.env.example`, `.gitignore`.
- Add `backend/requirements.txt` with pinned versions.
- **Done when:** `README.md` describes how to install and run; directory structure matches the spec.

### T-02 — Polygon data structures and validation
- Implement `Polygon`, `Scrap`, `Slot`, `Component`, `PlacedComponent`, `Layout`, `StandParams`, `ValidationReport` dataclasses.
- Implement `validate_polygon(polygon)` — rejects self-intersecting, zero-area, fewer-than-3-vertex inputs.
- **Done when:** unit tests pass for valid polygons, self-intersecting polygons, degenerate polygons, and polygons with collinear vertices.

### T-03 — Stand template geometry
- Implement `generate_components(params: StandParams) -> list[Component]` in `geometry/templates/stand.py`.
- Output all four components (S1, S2, B1, K1) with correct vertex coordinates and slot positions derived from the parameter values, following the construction rules in `docs/stand-design.md`.
- Side panel outline must be the 6-vertex profile (§4.1.1 of stand-design.md). V1, V3, V4 must be collinear (floating-point check).
- Slot width must equal `params.t + params.c` everywhere.
- Slot depth must equal `params.H_r / 2` for all cross-lap slots (not `2*t`).
- Rail length must equal `params.W_i + 2 * params.t`.
- The function must raise `ParameterError` with the constraint ID for any violation of C1–C12.
- Phone dimensions `W_p` and `P_th` must not be altered to fit scraps.
- **Done when:** unit tests confirm (a) slot widths = `t+c`, (b) slot depths = `H_r/2`, (c) rail length = `W_i+2t`, (d) V1/V3/V4 collinearity, (e) `ParameterError` raised for C1 violation (`H·tan(θ) ≥ D`) and C10 violation (`H_r < 2·mw`), (f) bounding rectangles correct — for at least three distinct parameter sets.

### T-04 — Independent validator
- Implement `validate(layout, scraps) -> ValidationReport` covering V-01 through V-10.
- **Done when:** validator correctly rejects layouts with: a component outside scrap, component intersecting exclusion, two components overlapping, missing component, out-of-bounds dimension, slot/thickness mismatch, feature below minimum. All rejections include the check ID and a human-readable message.

### T-05 — Placement heuristic
- Implement the first-fit-decreasing area heuristic in `geometry/placer.py`.
- Heuristic must try four rotations and enforce edge margin and inter-part spacing.
- Return distinct failure reasons (see D-07 in requirements).
- **Done when:** fixture tests pass: large-rect fixture finds a valid layout; insufficient-area fixture returns `AREA_INSUFFICIENT`; two fixtures with different scrap shapes produce layouts with different component dimensions (not just different placement).

### T-06 — Fit-test coupon
- Implement `generate_fit_coupon(t: float) -> SVGString` producing a strip with slots at clearances 0.0, 0.1, 0.2, 0.3, 0.5 mm added to `t`.
- Each slot is labelled with its clearance value.
- **Done when:** unit test confirms slot widths match `t + clearance` for each step; SVG dimensions are correct at 1 mm = 1 SVG unit.

### T-07 — SVG export
- Implement `export_svg(layout, scraps) -> SVGString`.
- SVG uses mm as the unit (viewBox in mm). Through-cuts, slot cuts, labels, and reference lines use distinct strokes. A legend is included. Parts are numbered.
- Export is blocked (raises `ValidationError`) when `layout.validation_report.passed == False`.
- Calibration line of known length is included.
- **Done when:** unit test loads the SVG, parses the viewBox, and confirms 1 unit = 1 mm; test confirms export fails on an invalid layout; visual inspection shows correct part numbering.

### T-08 — Fixture tests (nine cases)
- Create fixtures and tests in `backend/tests/test_fixtures.py` for:
  1. Large rectangular scrap — layout must succeed.
  2. Multiple small scraps — components split across scraps.
  3. Irregular (non-rectangular) scrap — layout must succeed.
  4. Damaged region — component must not land on exclusion.
  5. Insufficient total area — returns `AREA_INSUFFICIENT`.
  6. Adequate area but awkward shape — allowed to fail with `SEARCH_EXHAUSTED`.
  7. Invalid polygon input — rejected before placement.
  8. Unsupported thickness — rejected with `THICKNESS_OUT_OF_BOUNDS`.
  9. Two different scraps producing different component dimensions (not just different positions).
- **Done when:** all nine fixture tests run and produce the expected outcomes.

### T-09 — Property tests
- Implement Hypothesis tests in `backend/tests/test_properties.py`:
  - For any `StandParams` within bounds, generated slot widths equal `t + c`.
  - For any `StandParams` within bounds, slot depths equal `H_r / 2` (not `2*t`).
  - For any `StandParams` within bounds, rail length equals `W_i + 2*t`.
  - For any valid `StandParams`, V1/V3/V4 of the side panel outline are collinear.
  - For any `StandParams` where `H·tan(θ) >= D`, `generate_components` raises `ParameterError` with C1.
  - For any valid polygon, `validate_polygon` returns True.
  - For any self-intersecting polygon, `validate_polygon` returns False.
- **Done when:** Hypothesis runs with no counterexamples at the default settings.

---

## Phase 2 — UI, manual editor, PDF, assembly guide, persistence

### T-10 — Backend API routes
- Implement the seven API endpoints listed in `design.md` §7 (excluding imaging).
- **Done when:** `pytest` with `httpx` test client passes for each endpoint, including error cases.

### T-11 — Frontend scaffold
- Initialise Next.js with TypeScript and Tailwind. Configure ESLint.
- Implement the seven-screen routing structure.
- Apply the warm-charcoal/cardboard-tan colour scheme.
- **Done when:** `npm run build` succeeds with no type errors; all seven routes render without crashing.

### T-12 — SVG polygon editor (manual entry)
- Implement the editor component: add rectangles by width/height, draw polygon vertices, delete vertices, undo, mark exclusion regions, enter cardboard thickness, enter optional grain angle, rotate display.
- Validate on change; show inline error messages for invalid polygons.
- **Done when:** frontend unit tests cover add/delete/undo/exclusion/rotation; malformed polygon shows an error without crashing.

### T-13 — Stand configuration screen
- Implement angle preset selector (Shallow / Medium / Steep), dimension inputs within allowed bounds, and a "Generate layout" action.
- All presets display the label "unverified — not physically tested."
- **Done when:** selecting each preset updates the angle value correctly; out-of-bounds dimension inputs are rejected with a message.

### T-14 — Layout results screen
- Render the validation report and the SVG cutting-plan preview.
- Show pass/fail per validator check.
- **Done when:** a valid layout renders all parts; an invalid layout shows the failure reason without crashing.

### T-15 — PDF export
- Implement `export_pdf(layout, scraps, page_size) -> bytes` in `exports/pdf_export.py`.
- Include print instructions, calibration line, numbered parts, legend.
- **Done when:** PDF opens in a viewer at correct physical scale; calibration line measures correctly when printed at 100%.

### T-16 — Assembly guide
- Implement the step-through SVG assembly guide with consistent part IDs.
- Include troubleshooting and limitations text.
- **Done when:** guide renders all steps; part IDs match the cutting plan.

### T-17 — Project persistence
- Serialise and deserialise project state to `localStorage`.
- Include schema version field.
- **Done when:** a project survives a page refresh; loading an older schema version shows a migration warning rather than crashing.

### T-18 — Sample geometry
- Add two sample projects (different scrap shapes) labelled "Sample geometry — not live analysis."
- **Done when:** samples load and generate valid layouts without user input.

---

## Phase 3 — Photo input

### T-19 — Calibration marker detection
- Implement marker detection in `imaging/calibration.py`.
- If detection fails, return a failure signal (not a crash).
- **Done when:** unit test with a synthetic marker image returns the correct pixels-per-mm; test with a markerless image returns a failure signal.

### T-20 — Perspective correction
- Implement homography from four user-provided corner points.
- **Done when:** unit test with a known synthetic homography produces corrected coordinates within 1 mm.

### T-21 — Contour detection
- Implement scrap-outline detection in `imaging/contours.py`.
- Results are always returned as candidates requiring user confirmation.
- **Done when:** unit test with a synthetic white-on-dark rectangle detects the outline within 2 mm; images without clear contrast return an empty candidate list rather than crashing.

### T-22 — Outline confirmation screen
- Implement the overlay editor for confirming and correcting detected outlines.
- **Done when:** user can move vertices; confirmed outlines pass to material state.

---

## Phase 4 — Polish, accessibility, regression, documentation

### T-23 — Accessibility audit
- Verify keyboard navigation, focus states, contrast ratios (WCAG AA), reduced-motion, and non-colour-only validation messages.
- **Done when:** automated axe-core scan passes; manual keyboard walkthrough documented.

### T-24 — End-to-end tests (Playwright)
- Implement: enter material → generate layout → inspect validation → download SVG.
- **Done when:** Playwright test passes in CI on two fixture inputs.

### T-25 — Physical test worksheet
- Confirm `docs/physical-test-log.md` exists and is empty of results (see requirements).
- **Done when:** file exists with all required fields, no pre-filled test results.

### T-26 — Documentation
- Complete `README.md` with install, run, test commands and dependency notes.
- Complete `docs/kiro-usage.md` with factual Kiro development examples.
- **Done when:** a fresh clone can be installed and run following only the README.

### T-27 — Demo outline
- Write `docs/demo-outline.md` with a three-minute demo script.
- Clearly separate physical cutting footage from live software execution.
- **Done when:** document exists and distinguishes physical and software sections.

---

## Constraints and ordering notes

- T-03 depends on T-02.
- T-04 depends on T-02 and T-03.
- T-05 depends on T-03 and T-04.
- T-07 depends on T-04 and T-05.
- T-08 depends on T-05 and T-07.
- T-10 depends on T-05, T-06, T-07.
- Phase 2 tasks depend on Phase 1 completion.
- Phase 3 tasks are independent of Phase 2 UI tasks but depend on Phase 1 data structures.
- T-24 depends on Phase 2 completion.
