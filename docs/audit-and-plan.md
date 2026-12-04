# Offcut: Phase 1 Architecture Audit and Implementation Plan

Audit date: baseline taken from the working tree (no git commits exist yet).
Everything below was verified by reading source or running commands, not copied from the brief.

## 1. Verified baseline

| Item | Result |
|---|---|
| Python | 3.12.10 |
| Shapely / Starlette / Pydantic / Uvicorn | 2.2.0 / 1.10.0 / 2.14.3 / 0.34.0 |
| FastAPI | 0.115.6 is installed in the environment but is **not imported** by the backend. Do not import it. |
| Test run | `python -m pytest fabrication/test_parts.py fabrication/test_integration.py backend/tests/test_api.py geometry_check/test_geometry.py` gives **176 passed** (41 + 32 + 42 + 61) |
| Frontend type check | `node node_modules/typescript/bin/tsc --noEmit` passes. Next.js reports v15.5.29 (package.json pins 15.3.3). |
| Git | Branch `main` has **zero commits**. Nothing is version-controlled yet. |
| Frontend tests | None. No test runner is installed. |
| Browser tests | None. |

### Toolchain defect on this machine

`npm`, `npx` and `node` resolve to stray files in `D:\` (`D:\node.exe`, `D:\npm.ps1`). `npm` fails with
`Cannot find module 'D:\node_modules\npm\bin\npm-prefix.js'`. Node itself runs. `pnpm` 10.32.1 works
(`%APPDATA%\npm\pnpm.cmd`). Plan: run frontend scripts through `node node_modules/...`
or pnpm, and keep `package-lock.json` as is unless the user agrees to change package manager.

## 2. What exists

### fabrication/ (source of truth)
- `parts.py`: four parts. S1 and S2 share a 6-vertex perimeter (bbox 80 x 100 mm) with two rectangular cutouts
  (B-slot x 37.9-42.1, y 0-12; K-slot x 0-12, y 47.9-52.1). B1 and K1 share an 8-vertex connector perimeter
  (bbox 71 x 24 mm). Thickness constant 4.0 mm. Slot width 4.2 mm (0.2 mm clearance).
- `svg_export.py`: per-part full-scale SVG (1 unit = 1 mm, 10 mm margin, 50 mm calibration line) and a
  not-to-scale multi-part preview.
- Cached SVGs `S1_fab.svg` etc. are committed artifacts.
- `validate_integration.py` is a script, not a test module.

### geometry_check/
Independent checker with its own geometry and report (61 tests). Left unchanged.

### backend/
- `main.py`: Starlette app. Routes: `GET /api/health`, `/api/parts`, `/api/template`, `/api/svg/{part_id}`,
  `/api/svg/preview/all`; `POST /api/placement`. CORS allows only `localhost:3000`.
- `placement.py`: shelf first-fit on bounding rectangles, 0/90 degrees, fixed 5 mm edge margin and 3 mm spacing.
  Validation re-checks bounding-box containment and pairwise bbox overlap only.

### frontend/
Next.js 15 app router with five routes (`/`, `/workspace`, `/template`, `/downloads`, `/assembly`).
State is a list of `{width_mm, height_mm}` scraps in `localStorage` key `offcut_scraps_v1`.
API access is through a `/api/*` rewrite to `localhost:8000`.

## 3. Findings

### Correctness and honesty (keep)
- The placement code and UI already state that it is bounding-box only. This wording must be preserved.
- All geometry is fixed coordinates, not derived from formulas. Good for preservation.

### Weaknesses
1. **Hard-coded template.** `main.py` hard-codes `/api/template` data and valid part IDs (`{"S1","S2","B1","K1"}`).
   `place_parts` calls `all_parts()` directly. Adding a second design requires editing several modules.
2. **Material model is only width x height.** No thickness, category, quantity, name or notes. The 4.0 mm
   thickness is never checked against user material.
3. **Placement validation is bbox-level.** It cannot detect a true outline collision or a part outline leaving
   the sheet, and it cannot validate a shape-aware layout.
4. **No combined cutting sheet.** Only per-part SVGs exist.
5. **`GET /api/svg/{part_id}` writes into `fabrication/`** on cache miss and serves the cached file afterwards.
   A change to `parts.py` would leave stale SVGs on disk. Serving should generate in memory.
6. **Import by `sys.path.insert`** in `main.py` and `placement.py` (flat `parts`, `svg_export` modules).
   Works, but blocks clean packaging. Treat as a compatibility constraint; do not move `fabrication/`.
7. **Spec drift.** `.kiro/specs/offcut/*` describes an adaptive stand generator (parameters C1-C12, fit coupon,
   photo input) that does not exist in code. It must be marked as future, not current.
8. **Storage** is one unversioned key, silent failure on write, no schema validation of stored values beyond a
   shape filter, no migration path.
9. **Repo hygiene.** `test_output.txt`, `test_results.txt`, `.pytest_cache/`, `frontend/tsconfig.tsbuildinfo`,
   `.next/` at repo root, no root `.gitignore`.
10. **Start script** `start_servers.bat` runs `uvicorn main:app` from `backend/`, while the README says
    `uvicorn backend.main:app` from the root. The batch file also blocks on the backend, so the frontend never starts.
11. **CORS** is hard-coded to localhost.
12. **Encoding.** Source files are UTF-8 but contain non-ASCII characters (em dash, degree sign). PowerShell
    `Get-Content` shows mojibake. This is a display issue only; use explicit UTF-8 reads.

## 4. Decisions and rationale

| Decision | Choice | Why |
|---|---|---|
| Backend framework | Stay on Starlette, no FastAPI | Mandatory; FastAPI 0.115.6 conflicts with Starlette 1.10. |
| Geometry location | `fabrication/parts.py` unchanged | Mandatory. New templates wrap it, they do not replace it. |
| Template architecture | New package `backend/offcut/` with a `DesignTemplate` dataclass and registry. `phone_stand` template builds its parts by calling `fabrication.parts.all_parts()`. | Adds extensibility without touching geometry. |
| Persistence (v1) | Browser `localStorage` behind a versioned repository layer with Zod-free manual validation, schema version and migration from `offcut_scraps_v1`. No database and no login. | Single user, no server-side secrets, hackathon deployment. A DB without multi-device need is decoration. |
| Server-side state | None. The backend stays stateless; projects store inputs and a placement snapshot client-side. | Keeps deployment simple and data private. |
| Placement | Keep `POST /api/placement` as is. Add `POST /api/v2/placement` (shape-aware, Shapely) and `POST /api/v2/compatibility`. | No removal of existing API. |
| Shape-aware algorithm | Candidate-position search (bottom-left style grid scan) over 0/90/180/270 degrees using real Shapely polygons buffered by clearance. Independent validator re-checks containment, overlap and clearance from the output coordinates. Labelled "heuristic, not optimal". | Honest, testable. |
| Combined cutting sheet | Generated server-side from validated placement coordinates and actual `Part` outlines. Refused if validation fails. | Brief requires verified coordinates. |
| Frontend tests | Vitest + Testing Library; Playwright for end to end. | Standard for Next.js. These are new dev dependencies and need approval (see section 7). |
| AI | Not implemented in this release. Parsing free text into a material is documented as planned/experimental. | No value without an API key; the core must work without it. |

## 5. Material properties: used by the engine vs informational

| Property | Used by engine? | How |
|---|---|---|
| Length, width (mm) | Yes | Sheet boundary for placement |
| Thickness (mm) | Yes | Compared with design thickness (4.0 mm) in the compatibility engine, with tolerance |
| Quantity | Yes | Number of identical sheets available to the placer |
| Category | Partly | Warnings only (for example, cardboard slot fit varies). It does not change geometry. |
| Name, notes, other properties | No | Informational |

## 6. Phased implementation plan

| Phase | Deliverables | Gate |
|---|---|---|
| 1 Audit | This document, steering files, specs, hooks | 176 tests green |
| 2 Foundation | App shell (sidebar + mobile nav), design tokens, shared components, error boundary, versioned storage layer, eight routes | `tsc`, lint, build pass |
| 3 Core modules | Materials CRUD, design library + detail, workspace stepper, projects CRUD, fabrication page, dashboard from real data | Manual run through; component tests |
| 4 Engineering | `backend/offcut` template registry, compatibility engine, shape-aware placer + independent validator, combined SVG, new v2 API | New pytest suites plus all 176 |
| 5 Testing | Backend, Vitest, Playwright journey | Executed results recorded |
| 6 Deployment | Production build, env config, deployment doc, security and performance review | Build and demo run |

Order inside the build: Phase 4 backend work is scheduled **before** the Phase 3 workspace and fabrication pages
are finished, because those pages consume `v2` APIs. Phase 2 can proceed in parallel.

## 7. Open questions and approvals needed

1. **New dependencies.** Frontend: `vitest`, `@testing-library/react`, `@testing-library/jest-dom`, `jsdom`,
   `@playwright/test`. Backend: none planned (`pytest` and `httpx` already installed). Approve?
2. **Package manager.** `npm` is broken on this machine. Use pnpm (installed) for new installs? This would add
   `pnpm-lock.yaml`, and `package-lock.json` would be dropped or left stale.
3. **Git.** The repository has no commits. May I add a root `.gitignore` and make an initial commit of the
   current state as a rollback point before Phase 2? (I will not commit without your approval.)
4. **Cleanup.** May I delete `test_output.txt` and `test_results.txt` (duplicates of test output) and stop tracking caches?
5. **Spec drift.** I propose keeping `.kiro/specs/offcut/` and adding a banner that it describes a future adaptive
   generator, not the current product.
6. **Frontend visual direction.** Proposed: neutral warm-grey palette, one ink-blue accent, kraft-brown only for
   material rendering, system font stack plus a monospace for dimensions. Confirm or redirect.

## 8. Changelog: merge of concurrent sessions (2026-11-28)

Three Kiro sessions edited this repository at the same time. Their work was merged into one implementation.

### Storage (frontend)
- One authoritative IndexedDB database, `offcut`, now **version 2**. Stores: `scraps`, `images`, `meta` (v1) and `projects`, `activity` (added in v2). Upgrades only create missing stores; nothing is deleted.
- Scrap schema additions: `description` and `used_quantity`. Rows written in schema 1 are read with defaults (`""`, `0`).
- Migrations, each one-time, transactional and non-destructive (source data is never modified or deleted):
  - `offcut_scraps_v1` (first prototype) into `scraps`, thickness left unknown.
  - `offcut.scraps`, `offcut.projects`, `offcut.activity` (interim localStorage build) and the `scrap-images` store into the v2 stores. Imported projects drop their old-contract check and must be re-checked.
- Preferences live in `meta` under key `preferences`. No other browser storage is used.

### Engine (backend/offcut)
- Kept the v2 models, validator, compatibility engine and API of the backend session. Replaced the placer's search core with a vectorised exact-distance search on real cut outlines (perimeter minus slots). Results: S2 nests at x = 47 mm on 300 x 200 (bbox would need 88 mm); 190 x 110 now fits all four parts.
- `MaterialIn.thickness_mm` accepts `null` (not measured). Such material is excluded from placement; verdict `needs_information` when nothing else is usable.
- New verdict `partially_compatible` when a validated layout places some but not all parts. `AREA_INSUFFICIENT` is now a warning; placement is skipped only if no part fits any sheet.
- `PlanSettings.rotations` (subset of 0/90/180/270). Invalid rotation angles now raise instead of silently mapping to 270.
- `GET /api/v2/designs` additionally returns `geometry` and `total_part_area_mm2` per design (additive).
- Removed orphaned `backend/offcut/layout.py` and `geometry.py` after their tests were ported.
- v1 endpoints unchanged in shape. `/api/svg/{part_id}` now generates in memory instead of writing to `fabrication/`.

### Frontend
- Fixed build: `postcss.config.mjs` loaded `@tailwindcss/postcss`, which was never a declared dependency. Tailwind is not used; the plugin list is now empty.
- Package manager: pnpm, one lockfile (`frontend/pnpm-lock.yaml`). Test dependencies approved: vitest, @testing-library/*, jsdom, @playwright/test.

### Verified test results (run in this session)
| Suite | Result |
|---|---|
| Baseline (fabrication, test_api, geometry_check) | 176 passed |
| All backend incl. `test_v2.py` (72) and `test_svg_endpoint.py` (11) | 259 passed |
| Vitest | 95 passed, 8 files |
| TypeScript `tsc --noEmit` | 0 errors |
| `next build` | succeeded, 11 routes |
| Playwright (Chromium, production build, real engine) | 12 passed |

ESLint is not installed, so `next build` skips linting.
## 9. Changelog: repository safety, irregular-scrap tests, placement status (2026-11-30)

### Repository
- First commit prepared (162 files staged, not committed). `.gitignore` additionally excludes Python tool caches, packaging output and credential files (`*.pem`, `*.key`, `*.p12`, `credentials*.json`, `service-account*.json`, `secrets.*`).
- LICENSE copyright holder is "Offcut contributors". A personal user path was removed from section 1.

### Engine (additive API changes)
- **Experimental fields** on v2 material input: `outline_mm`, `damaged_mm`, `flute_dir`, `fit_clearance_mm`. They are accepted by every v2 endpoint that takes materials. No frontend support yet. `fit_clearance_mm` is validated (0 to 2 mm) but **not used** by placement. Tests: `backend/tests/test_irregular.py`.
- v2 sheets additionally return `outline`, `damaged`, `flute_dir` and `offcuts` (suggested leftover rectangles, also on rectangular sheets).
- **Placement status.** `validation.passed` covers only the parts that were placed, so it can be `true` when parts did not fit. New fields:
  - `placement.status`: `complete` (ready to cut), `incomplete` (placed parts valid, some parts did not fit; not ready to cut), `invalid` (validation failed; must not be cut). `success` is true exactly when the status is `complete`.
  - `validation.all_parts_placed`, computed by the validator from its own inputs.
  - `validation.scope`, a sentence stating what `passed` covers.
  - The incomplete message now starts "Incomplete, not ready to cut". The COMPLETENESS check detail states how many parts are unplaced.
- `validation.passed` keeps its meaning, so compatibility verdicts (`partially_compatible`) are unchanged.

### Frontend
- `placementStatus()` in `lib/api.ts` is the single rule for "may this be cut". It derives the status for projects saved before the field existed. `LayoutResults` shows Passed, Incomplete or Failed from it; `isFabricable` uses it.
- Designs page, overview and workspace wording now say "built-in designs that fit your scraps" instead of claiming to show everything that can be made.
- Fixtures `compatible-300x200.json`, `partial-140x140.json` and `needs-info.json` regenerated from the engine. Apart from the new fields and messages, the only change is part B1 in the partial fixture at y = 108.0001 mm instead of 108.0 mm (the `NUDGE_MM = 1e-4` candidate offset).

### Verified test results (run in this session)
| Suite | Result |
|---|---|
| Baseline (fabrication, test_api, geometry_check) | 176 passed |
| All backend incl. `test_irregular.py` (31) | 329 passed |
| Vitest | 114 passed, 9 files |
| TypeScript `tsc --noEmit` | 0 errors |
| `next build` | succeeded, 11 routes |
| Playwright (Chromium, production build, real engine) | 13 passed |
## 10. Changelog: design proposals (2026-11-30)
Specs first (`.kiro/specs/proposal-compiler/`, `.kiro/specs/proposal-evaluation/`, `.kiro/steering/provenance.md`), then code.

### Added (additive; nothing removed, no store or record deleted)
- `backend/offcut/proposal_schema.py`, `proposals.py`, `proposal_eval.py`. Format `flat-sheet/1`: one thickness, rectangular parts with edge slots, axis-aligned placements. The compiler checks slot width, depth, bounds and spacing, part sizes, placement coverage and axes, 2.5D collision between pieces and connectivity. The collision check is exact only for axis-aligned flat parts. It is not a general 3D check.
- `POST /api/v2/proposals/evaluate` and `POST /api/v2/proposals/prompt`. `PlanRequest` gained an optional `proposal`; without it every request behaves as before. v1 endpoints are unchanged.
- Provenance: the response says `imported` and nothing else. The server sets it, unknown request fields are rejected, and a test asserts no network client code exists in the engine. No AI provider is called and no key exists.
- Frontend: `/proposals`, `/proposals/[id]`, navigation entry "Check Proposals", `lib/storage/proposalRepository.ts` (the last check, stored in the existing `meta` store under key `proposal_batch`; no new object store, so no schema upgrade; rows are validated on read).
- Demo scenario `frontend/lib/proposals/demo-scenario.json`: sample inventory and seven sample proposals written during development with the Kiro coding assistant (not produced by Offcut's engine; no AI service is called from the app). Two are deliberately infeasible and say so in their names.

### Changed
- `POST /api/v2/sheet.svg` now runs the compatibility check before building a cutting sheet. Before, it called the placer directly, and the placer ignores thickness, so a sheet could be produced for material the design cannot use (for example 6 mm plywood for the 4 mm phone stand). It now returns 409 unless the verdict is `compatible` or `compatible_with_warnings` and the layout is complete. This is a behaviour change for requests that previously returned 200 for unusable thickness.
- README wording: "see everything you can make from your pieces" replaced by a statement that only four built-in families are searched; limitations updated.

### Known gap, not changed
- `POST /api/v2/placement` still calls the placer directly and ignores thickness. The application uses `/compatibility`, which excludes unusable sheets first. Left alone because it is a documented endpoint with its own tests.

### Verified test results (run in this session)
| Suite | Result |
|---|---|
| All backend (fabrication, geometry_check, backend/tests including 20 compiler and 22 proposal API tests) | 371 passed |
| Vitest | 134 passed, 11 files |
| TypeScript `tsc --noEmit` | 0 errors |
| `next build` | succeeded, 13 routes (ESLint not installed, so linting is skipped) |
| Playwright (Chromium, production build, real engine) | 16 passed (3 new) |
## 11. Changelog: W1a, consolidated specification and prototype package (2026-12-01)
Specification first: `.kiro/specs/proposal-pipeline/` (authoritative), `docs/spec-reconciliation.md`, `docs/target-architecture.md`. The
earlier compiler specifications are kept: `design-compiler/` is marked superseded, `proposal-compiler/` and `proposal-evaluation/`
are marked amended. Nothing was deleted.

### Added (additive)
- `backend/offcut/stages.py`: the verification ladder `rejected, compiled, parts_fit_stock, layout_verified, assembly_checked`. Each rung needs named checks to have passed and the rung below; every transition attempted is reported; counting C6 or C8 as passed raises. `assembly_checked` is unreachable because joint engagement and object-fit do not exist.
- Finding records: `code`, `check` (C1 to C9), `severity`, `path` (JSON pointer or null), `message`, `measured`, `limit`, `unit`, `part_id`, `data`. The compiler reports which checks passed and failed.
- `source` on every design response (`builtin` or `imported`), set by the server (`DesignTemplate.source`).
- `prototype/pen-brush-divider/`: proposal, inventory, the engine-generated cutting sheet, a generation record, `generate_sheet.py`, build instructions and an empty physical test log. **No physical build exists.**
- Tests: `test_stages.py`, `test_proposal_records.py`, `test_prototype_pen_brush_divider.py` (backend); `proposals.test.ts` and `ProposalReport.test.tsx` extended (frontend); `e2e/proposals.spec.ts` extended.

### Changed (compatibility notes)
- **Evaluation response** (`POST /api/v2/proposals/evaluate`, shipped one day earlier, frontend is the only consumer): `status` is `verified` or `rejected` (was `accepted` or `rejected`); `stage` was replaced by `failed_at` (`schema`, `compile`, `material` or null) and a `verification` object; each result has `source: "imported"`; `counts.accepted` became `counts.verified`, and `counts.by_stage` was added. `counts.compiled` now means "reached the compiled stage or higher", so a design that compiles but collides is counted.
- **Design IDs** are `imported:` + 16 hex of SHA-256 over the canonical proposal, the slot clearance and an ID version. They were `proposal:` + 16 hex over the proposal. Existing IDs are not stored anywhere but the last saved check.
- **Saved check** in IndexedDB (`meta` key `proposal_batch`) is version 2. A version 1 row reads as absent and is replaced by the next check. No other record is touched and nothing is deleted.
- **UI wording:** "Accepted" is gone. Verified cards say "Layout verified" and list what was not checked. "Format check" replaces "Schema check".
- **Client guard:** `DesignSummary.source` is required, and a response that claims `assembly_checked` is refused. `frontend/test/fixtures/designs.json` was regenerated from the engine; the only difference was the added `source` field.

### Found while preparing the prototype
- The cutting sheet SVG has a 24 mm footer (disclaimer and calibration line) below the sheet. A 297 × 210 mm sheet gives a 297 × 234 mm SVG that does not fit an A4 page at 100%. The prototype uses a 150 × 130 mm piece. The footer layout itself was not changed.

### Known gaps (unchanged by this work)
- C5 findings have no `measured` value (v1 reports extents). C4 findings from the compatibility engine have no `measured` or `limit`.
- The collision check has not been compared with analytic volumes. No mutation tests yet.
- `POST /api/v2/placement` still ignores thickness (see section 10).

### Verified test results (run in this session)
| Suite | Result |
|---|---|
| Baseline (fabrication, test_api, geometry_check) | 176 passed |
| Phone-stand golden | 5 passed |
| All backend | 421 passed |
| Vitest | 143 passed, 11 files |
| TypeScript `tsc --noEmit` | 0 errors |
| `next build` | succeeded (ESLint not installed, linting skipped) |
| Playwright (Chromium, production build, real engine) | 16 passed |
## 12. Changelog: W1b, general polygons, exact assembly geometry, v1 to v2 migration (2026-12-01)
Under review. W1c and W2 are not started.

### Added (additive)
- `backend/offcut/assembly.py`: exact shared volume of axis-aligned flat prisms with general simple polygons (concave allowed).
  Same thickness axis: interval overlap x 2D intersection area. Different axes: the integral of a product of two piecewise-linear
  slice lengths, exact on each piece with three samples. Touching is a grown-solid test with stated distance bounds.
- `backend/offcut/polygons.py`: minimum feature width by morphological opening, with the inscribed width of each removed feature.
- `backend/offcut/proposal_schema_v2.py`, `proposals_v2.py`: the `flat-sheet/2` schema and compiler. Thickness comes from the
  stock group; slot width is `"T"`; `joints`, `holes`, `functional_checks` and a `thickness_mm` field are refused with a reason.
- `backend/offcut/proposal_migration.py`: v1 to v2 with a record of every change; anything that would change the cut geometry
  (a v1 slot width that is tolerated but not exact, quantity over 20, more than 8 slots) is refused, not adjusted.
- Tests: `test_assembly_geometry.py` (47), `test_measurements.py` (14), `test_phone_stand_v2.py` (20), `test_proposal_migration.py` (20),
  `test_proposals_v2.py` (40); independent oracles in `tests/geometry_oracles.py`; `tests/mutation_check_assembly.py` (run by hand).
- `backend/tests/data/phone_stand.flat-sheet-2.json`: the phone stand written as an ordinary v2 proposal, from the coordinates in
  `fabrication/parts.py`. `fabrication/parts.py` and the protected tests were not modified.

### Changed (compatibility notes)
- **v1 assembly check** now uses `assembly.py`. The collision rule changed from "overlap above 0.01 mm in every direction" to
  "shared volume above 1 mm³". The ASSEMBLY_COLLISION message now states the volume; `measured` is the volume in mm³; the
  overlap box in `data` is exact (v1 inflated it by 0.01 mm). Verdicts, stages, IDs and counts on every existing test and on the
  demo scenario are unchanged.
- **Findings from the compatibility engine** (`Finding` in `models.py`) gained optional `measured`, `limit`, `unit`. Filled for
  THICKNESS_TOO_THICK, THICKNESS_TOO_THIN, THICKNESS_OFF_NOMINAL, PART_TOO_LARGE, AREA_INSUFFICIENT and QUANTITY_INSUFFICIENT.
  For PART_TOO_LARGE the pair is the dimension that fails by most, in the orientation that fails by least, and the usable size.
- **Frontend**: a collision shows its volume, limit and overlap box. `test/fixtures/proposals-evaluate.json` regenerated from the
  engine; the only differences are the new numeric fields and the exact overlap box.
- **Evaluator** refuses `flat-sheet/2` at the API with `SCHEMA_VERSION_NOT_ENABLED`, because the plan endpoints cannot open a v2
  result yet. The v2 path is exercised directly by tests.

### Investigated: why C4 and C5 had no numbers
- C4: `compatibility.py` computed every number it quoted but only wrote it into the message text. Now structured.
- C5: v1 never computed a volume; it eroded and clipped polygons and reported extents. Now the exact volume.

### Evidence for geometric correctness
- Analytic: crossing boards 640 mm³; same-plane plates; a trapezoid 525 mm³; five cuts through a concave L; a plate with a hole.
- Phone stand: vertex-equal to `fabrication/parts.py` (1e-9 mm); identical placement on five stock cases; no pair shares volume by
  the exact method, the point-counting oracle, or `fabrication/validate_integration.py`. Hand-computed mutations: S2 moved 2 mm gives
  86.4 mm³ per rail; B1 moved 1 mm gives 43.2 mm³ per panel.
- Random: 80 concave pairs against the point-counting oracle (max error 2.11 %, mean 0.25 %); 146 collision decisions against the
  earlier clipping method (0 disagreements); 3000 random box pairs against exact Euclidean distance for the touching rule.
- Mutation: 5 injected bugs in the assembly geometry, 5 caught.
- One test expectation of mine was wrong and was corrected after checking: a 0.2 mm grid over a 0.9 mm overlap gave 48.0 mm³
  against the exact 43.2 mm³. The oracle converges to 43.2 at 0.1 and 0.05 mm, and the test now uses a stated discretisation bound.

### Verified test results (run in this session)
| Suite | Result |
|---|---|
| Baseline (fabrication, test_api, geometry_check) | 176 passed |
| Phone-stand golden | 5 passed |
| All backend | 562 passed |
| Assembly mutation script | 5 of 5 mutations caught; baselines pass |
| Vitest | 144 passed, 11 files |
| TypeScript `tsc --noEmit` | 0 errors |
| `next build` | succeeded (ESLint not installed, linting skipped) |
| Playwright (Chromium, production build, real engine) | 16 passed |
## 13. Changelog: W1c, flat-sheet/2 through the application API and UI (2026-12-01)
Under review. W1d and W2 are not started.

### Added (additive)
- `backend/offcut/stock_groups.py` and `POST /api/v2/proposals/stock-groups`: one group per distinct measured thickness (0.01 mm),
  numbered by increasing thickness, derived on the server. Unmeasured materials belong to no group.
- `POST /api/v2/proposals/compile`: one proposal, compiled only. The stock checks do not run, so the highest stage is `compiled`.
- `POST /api/v2/proposals/verify`: the full ladder for one proposal, recomputed from scratch on every call. The server stores
  nothing; this is how a client "retrieves" a result. A `design_id` that no longer matches returns 409.
- `CompileOptions.min_feature_mm` (0.5 to 20 mm). Default: equal to the thickness, labelled provisional in every result. Part of
  the design ID, so a layout or cutting sheet requested under other options is refused.
- Frontend: `verifyProposal`, `useLiveVerification`, stock groups and schema on the report, compile options on each v2 card.

### Changed (compatibility notes)
- `PlanRequest.proposal` is a union discriminated by `schema`: `flat-sheet/1` or `flat-sheet/2`, never guessed, never converted.
  `compile_options` is refused unless the proposal is v2.
- `/api/v2/proposals/evaluate` accepts v2 (it refused it with `SCHEMA_VERSION_NOT_ENABLED` before). The response adds
  `stock_groups`; each result adds `schema` and `compile_options`. v1 results are otherwise byte-identical (fixture regenerated
  and compared).
- `/api/v2/compatibility` and `/api/v2/sheet.svg` accept v2 proposals. `/api/v2/placement` refuses them with 422, because it
  does not check thickness; its v1 behaviour is unchanged.
- The proposal detail page no longer shows the saved placement. It re-verifies on open; a 409 shows "out of date" and offers
  no cutting files; a proposal that fails on re-verification is shown as failing.
- Saved check in IndexedDB is batch version 3 (adds `compile_options`). Older rows read as absent. Nothing is deleted.
- `assembly.py` documents the collision threshold and the touching band, with rationale and limits.

### Verified test results (run in this session)
| Suite | Result |
|---|---|
| Baseline (fabrication, test_api, geometry_check) | 176 passed |
| Phone-stand golden | 5 passed |
| All backend | 625 passed |
| Assembly mutation script | 5 of 5 caught; baselines pass |
| Vitest | 152 passed, 12 files |
| TypeScript `tsc --noEmit` | 0 errors |
| `next build` | succeeded (ESLint not installed, linting skipped) |
| Playwright (Chromium, production build, real engine) | 18 passed |

Environment note: three times now, the first Playwright start after a fresh `next build` failed with "Could not find a production
build", and the next start against the same, unchanged build (same BUILD_ID) passed. The cause is not known. It is not a race with the
build: the last run waited 20 s after the build, with no node process left.

## 14. Changelog: W1d milestone 5, the frontend for stock classes, saved batch v4, joints and object fit (2026-12-02)

Approved on 2026-12-02, after the audit correction to legacy stock matching described below. The engine changes of W1d
(milestones 1 to 4) are listed in `.kiro/specs/proposal-pipeline/w1d-design.md` section 9 and are consolidated here in
milestone 7. No backend file changed in milestone 5.

### Added (additive)
- The checker shows the stock classes of the selected material (`POST /api/v2/proposals/stock-groups`): label, category,
  thickness, `stock_class_id`, and the `inventory_revision` the labels belong to.
- Result cards show one line for joints (C6) and one for object fit (C8), and a "Never checked" list: assembly order,
  strength and stability, and support for every `support: none` object.
- The detail page has a joints panel (rules, seat, pairwise and scene-wide insertion per direction) and an object-fit panel
  (free space, support). The server's records are validated by new guards (`isJointsResult`, `isObjectFitResult`), which
  refuse self-contradicting records.
- `ApiError.code` carries the server's error code (for example `INVENTORY_STALE`).

### Changed (compatibility notes)
- **The saved check is now batch version 4.** Its `compile_options` add `inventory_revision`.
- **Version 3 rows are still read, in memory only, and never rewritten.** In particular:
  - the zero `assembly_checked` count of rows saved before W1d milestone 4;
  - flat-sheet/2 proposals written by W1c with `"width": "T"` slots. Those are converted when unambiguous (width removed,
    ids in stored order), and otherwise refused per proposal with `LEGACY_SLOT_AMBIGUOUS`, `LEGACY_RECORD_UNEXPECTED`,
    `LEGACY_RECORD_INCONSISTENT` or `LEGACY_SLOT_COUNT`, with the JSON path.
- **Reopening a converted proposal binds a stock class of the saved material.** The proposal's ID changes and is shown as
  "ID changed by the format update". The binding rule changed during the milestone 5 review:
  - **As first delivered (superseded):** legacy stock was matched on thickness only. One class with the saved thickness was
    bound, none meant out of date, and two or more asked the user to choose (`LEGACY_STOCK_AMBIGUOUS`).
  - **Defect found in the milestone 5 audit:** thickness alone does not identify a stock class. A class of another
    material category or another process (slot clearance) with the same thickness could have been bound automatically.
  - **Corrected rule (approved, current):** a legacy class is matched by `classMatches` in
    `frontend/lib/storage/legacyBatch.ts`, which needs all three of:
    - thickness, to 0.01 mm;
    - material category, one of the categories of the materials of the stored group;
    - process: the same slot clearance, and the same process kind and clearance basis wherever the stored record
      establishes them.

    The outcomes are:
    - missing or inconsistent stored metadata is refused (`establishStoredStock`), with no binding and no choice;
    - no match means out of date;
    - one match binds only if the record establishes the process. W1c records never recorded the process kind or the
      clearance basis, so they always ask. `knife` is not assumed;
    - several matches ask the user to choose (`LEGACY_STOCK_AMBIGUOUS`). The choice is not saved, and nothing is sent to
      compile or verify before it is made.
  - Stored v3 and v4 records are not modified by either version; the Playwright test `e2e/legacy-batch.spec.ts` compares
    them byte for byte at each step.
- **Version 1 and 2 rows still read as absent.** Nothing is deleted.
- **A v2 check sends the inventory revision of the classes shown.** Without it, a label such as G1 is refused by the server.
  A stale revision is shown as "the stock classes changed", and they are read again.
- **The detail page re-sends saved compile options only for flat-sheet/2.** The server refuses them for flat-sheet/1 on
  `/compatibility` and `/sheet.svg`.
- **`VerifyRequest.design_id` is optional.** It is left out only for a proposal converted from a W1c row.
- **The v2 test fixture was regenerated against the W1d engine.** The W1c capture is kept byte-identical as
  `proposals-evaluate-v2-v3-stored.json`.

### Verified test results (run in this session)
| Suite | Result |
|---|---|
| Baseline (fabrication, test_api, geometry_check) | 176 passed |
| Phone-stand golden | 5 passed |
| All backend | 829 passed |
| Mutation scripts | assembly 5, joints 13, object fit 10, stages 9 caught (1 equivalent, documented) |
| Vitest | 208 passed, 16 files |
| TypeScript `tsc --noEmit` | 0 errors |
| `next build` | succeeded |
| Playwright (Chromium, production build, real engine) | 19 passed, first run after a fresh build |

These results are from the first delivery, before the audit. After the legacy-matching correction the same session ran:
Vitest 224 passed (16 files), Playwright 20 passed on a fresh build (adding `e2e/legacy-batch.spec.ts`), backend 829,
baseline 176, `tsc` 0 errors, `next build` succeeded, and 5 of 5 mutations of the new matching code were caught.

The intermittent first-run failure did not recur in five fresh-build runs (see `tasks.md`, Known issues). It stays open.

## 15. Changelog: W1d milestone 6, build lock and deterministic e2e (2026-12-02)
Under review. Design: `.kiro/specs/proposal-pipeline/w1d-design.md` section 7. Details and refinements: `tasks.md`,
milestone 6. No backend file changed.
### Changed (compatibility notes)
- **Every Next command runs through the build lock.** `pnpm build`, `pnpm dev` and `pnpm start` call
  `scripts/next-locked.mjs`, which holds `frontend/.next.lock` while Next runs. A busy lock exits with code 75 at once.
- **A direct `next build`, `next dev`, `next start` or `next lint` is refused** by `next.config.ts` ("Run Next through
  pnpm build / dev / start / test:e2e; ..."). So is a direct `playwright test`, at web-server start. `next lint` was not
  usable before either, because ESLint is not installed.
- **The browser tests build into `.next-e2e`**, under `.next-e2e.lock` for the whole run: `pnpm test:e2e` runs
  `scripts/e2e.mjs`. `pnpm build` is no longer needed first. The frontend server is never reused, and port 3000 must be
  free. The engine on port 8000 is still reused if it is running.
- **`OFFCUT_NEXT_DIST_DIR`** selects the build directory; only `.next` and `.next-e2e` are accepted.
- `node scripts/dev.mjs` starts the web app through the lock. A forced stop leaves a stale lock, which the next run
  recovers and keeps as `.next.lock.stale-*`.
- Playwright's own output moved to `frontend/test-results/playwright/`. Run diagnostics are in
  `frontend/test-results/e2e-diagnostics/` and are never deleted.
### Verified test results (run in this session)
| Suite | Result |
|---|---|
| Baseline (fabrication, test_api, geometry_check) | 176 passed |
| Phone-stand golden | 5 passed |
| All backend | 829 passed |
| Mutation scripts | assembly 5, joints 13, object fit 10, stages 9 caught, none survived |
| Vitest | 261 passed, 17 files (224 before, plus 37 for E2) |
| TypeScript `tsc --noEmit` | 0 errors |
| `pnpm build` (through the lock) | succeeded |
| E1 lock module (`pnpm test:lock`) | 19 passed |
| E3, E5, E6 (`scripts/tests/lock-integration.test.mjs`) | 9 passed |
| E7 (two runs from a deleted `.next-e2e`) | 20 passed each, BUILD_IDs differ, probe 200, BUILD_ID unchanged |
| E4 (`pnpm test:e2e` while `next dev` holds `.next.lock`) | 20 passed, dev lock unchanged |

These are the results of the first delivery. The intermittent failure did not recur in them.

### Corrected in the milestone 6 audit
- **Stale-lock recovery is serialised by `<lock>.recovering`.** The first version could briefly move a live lock away in
  one interleaving, and a third process could then have held a second lock. Details are in `tasks.md`, milestone 6.
- **Signals.** On Windows, `e2e.mjs` stops the running child's whole process tree; before, Playwright's web servers kept
  running on ports 3000 and 8000. A second signal to `next-locked` stops Next before the lock is released.

### Verified test results after the audit (run in this session)
| Suite | Result |
|---|---|
| Baseline | 176 passed |
| Phone-stand golden | 5 passed |
| All backend | 829 passed |
| Vitest (includes E2, 37) | 261 passed, 17 files |
| TypeScript `tsc --noEmit` | 0 errors |
| `pnpm build` (through the lock) | succeeded, BUILD_ID `Y5Ta1zBVRyFn8LPB-ug4e` |
| E1 lock module | 28 passed |
| Lock mutation check | 5 of 5 caught |
| E3 (both orders and dev wins), E5, E6, lifecycle | 23 passed |
| E7 | runs 1 and 2: 20 passed each; BUILD_IDs `qqoetGRe146vS8vVz_mT2`, `qUnJ5ypnxuKqbiFXqFE0j`; probe 200; unchanged |
| E4 | **failed: 18 passed, 1 failed (`workflow.spec.ts:343`), 1 did not run.** Probe 200, BUILD_ID unchanged, dev lock unchanged |

The E4 failure is the intermittent `workflow.spec.ts:343` failure, with its error captured for the first time: the Next
proxy to `/api/v2/ideas` failed with `ECONNRESET`. It was not rerun to get a pass. Its probable cause and possible fixes
are in `tasks.md`, Known issues. It stays open.

### Final correction (2026-12-03, pending review)
Details are in `tasks.md`, milestone 6 and Known issues.
- **Proxy timeout.** `experimental.proxyTimeout` is now 120 000 ms, the longest browser timeout, from
  `frontend/lib/engineTimeouts.ts`. Before, Next 15.3.3 cut every `/api/*` request at 30 s, including the ideas
  (90 s) and proposal (120 s) requests. That 30 s cut was reproduced independently (500 after 30 044 ms), and the new
  limit was verified with real Next.js requests. E4 then passed 20 of 20 under the original concurrent-dev condition.
  The duration of the request that failed in the original E4 run was never recorded, so that individual failure is
  attributed to the 30 s timeout by its log signature, not by a measurement. `workflow.spec.ts:343` is accepted as
  fixed, pending the final milestone review.
- **Ideas search.** It no longer computes offcut suggestions and unused regions, which no idea reports. The ideas
  response is byte-equal to a pre-change capture for 5 inventories (`backend/tests/test_ideas_golden.py`).
  - On an idle machine, the first uncached call went from 5.43 s to 2.76 s.
  - With 8 CPU burners on 8 CPUs, it went from 11.69 s to 10.51 s.
  - Every other caller still computes them.
- **Browser timeout message.** A request that times out in the browser now says so, instead of saying that the engine
  is unreachable.
- **Port 8000.** `pnpm test:e2e` reuses a server on port 8000 only if it is the Offcut engine, identified by the exact
  `/api/health` body (pinned by `backend/tests/test_health_identity.py`). It refuses to run, before building, if
  another program owns the port, and never touches that program.
- **Lock files.** "Removing a lock file by hand" is in `frontend/README.md`, and the lock's refusal messages point to it.

| Suite | Result |
|---|---|
| Backend (includes 9 ideas-golden and 1 health-identity test) | 839 passed |
| Baseline / phone-stand golden | 176 / 5 passed |
| Vitest | 267 passed, 18 files |
| `tsc --noEmit` | 0 errors |
| `pnpm build` | succeeded |
| E1 | 28 passed |
| E3 (both orders and dev wins), E5, E6, lifecycle | 23 passed (after two test-helper corrections) |
| Proxy timeout (real `next start`), 2 runs | 3 passed each: 35 s → 200 (35 023, 35 024 ms); no answer → 500 (120 024, 120 029 ms); reset → 500 (27, 26 ms) |
| Port 8000 identity | 10 passed; reuse run 20 passed, engine reused and left running |
| E4 (with `next dev` holding `.next.lock`) | 20 passed; test 343 took 10.7 s |
| E7 | 20 passed twice; BUILD_IDs `V2uUsdMFe4mKvoDbZ-sl_`, `UF8d-EctV4ncQbaYpLItV` |
| Interrupted E7 attempt | **failed**: Chromium "Page crashed" in `workflow.spec.ts:178`; cause unknown, kept open |

**Renderer crash, investigated 2026-12-03: unresolved.** The renderer crashed, not the browser, at the third
compatibility check of test 178; the third request never reached the engine. A deliberate renderer crash reproduces
the failure but not what followed it: teardown normally finishes in about 0.3 s, while the original run wrote nothing
for 7.5 minutes before the user powered the machine off. No Windows event, crash dump or report explains it. The
crash's trace was lost, because Playwright empties its output folder on every run. Diagnostics changed so that it
cannot be lost again:
- Playwright's output is now kept per run in the diagnostics folder;
- Chromium's stderr and exit information are logged (`DEBUG=pw:browser`);
- browser memory and CPU are sampled every 2 s (`resources.jsonl`).

The focused reproduction runs are waiting for port 3000.

## Final submission build (2026-12-03)
- `prototype/pen-brush-divider/` regenerated from a `flat-sheet/2` proposal with the W1d compiler. The real backend returned
  `joints_verified` with C1 to C9 run (design `imported:fd158696a7b37f62`). The `flat-sheet/1` package (design
  `imported:94845234a86d0239`, `layout_verified`) is kept unchanged in `backup-flat-sheet-1/`. Which strip carries which slot is swapped; the slot, strip and margin dimensions are the same.
- Compatibility: `prototype/pen-brush-divider/proposal.json` is now v2, so `test_proposal_migration.py` reads the v1 original from the backup folder, and `test_prototype_pen_brush_divider.py` was updated deliberately (see its docstring). `generate_sheet.py` rebinds only `stock_group` when `--thickness` differs and records both hashes.
- Observation, not changed: `assembled_size_mm` labels width, depth and height as z, x and y extents (y-up convention). A z-up v2 design shows these swapped. The divider uses y-up so it reads 120 x 120 x 50 mm.
- Submission package: `submission/`. Physical build: not done. No AI provider was called.

## Competition milestone 1 (2026-12-03): allocation, remnant lineage, AI discovery module (no provider call made)
- New `POST /api/v2/allocation/plan` (`backend/offcut/allocation.py`, `allocation_check.py`, `allocation_api.py`): plans 1 to 4 verified proposals on one inventory without using material twice; remnants are derived from real geometry with parent lineage; an independent checker (A1 to A9) recomputes consistency from the output coordinates. Additive: existing endpoints are unchanged. Heuristic, best among evaluated orders, not optimal. Tests: `backend/tests/test_allocation.py` (33), mutation check `submission/capture/mutation_check_allocation.py` (5 of 5 mutants killed).
- New `backend/offcut/ai_discovery.py`: prompt, spend controls and strict reply validation for inventory-conditioned discovery. It contains no network or SDK code. The only provider adapter is `scripts/gemini_transport.py`, outside `backend/`, so `test_no_network_client_code_in_the_engine` stays unchanged and passing. `scripts/ai_discover.py` is a dry run by default and refuses a live call without `--approved-ceiling-usd`. Tests: `backend/tests/test_ai_discovery.py` (74). No provider call has been made, no key was read into any file, and `requirements.txt` is unchanged (the adapter needs `google-genai`, whose pin is not added until approved).
- Compatibility: if an in-app live endpoint is later approved, the guard test must be amended deliberately (a provider client would then exist in the engine's process). That requires the owner's approval.
## Allocation audit (2026-12-03): compatibility notes
- `POST /api/v2/allocation/plan` gained optional `search` ("all_orders" | "given_order") and `max_seconds` (1 to 120, default 30), and its response gained `search` (orders possible and evaluated, whether the time limit stopped it). When nothing could be allocated, `pieces` and `unused_stock` now list the user's untouched pieces instead of being empty. Additive; the endpoint has no other consumer yet.
- `check_allocation` gained an optional `edge_margin_mm` and now also checks root outline and damage against the inventory (A1) and clearance between parts of different operations (A5). Stricter, never looser.
- `backend/tests/test_allocation.py`: two assertions changed deliberately (the empty ledger; the wall-clock `seconds` field excluded from the determinism comparison). Nothing else was loosened. See `submission/ALLOCATION_AUDIT.md`.
## Production Plan milestone (2026-12-03): compatibility notes
- IndexedDB `offcut` moves from version 2 to **3**: adds the stores `remnants` and `cuts`. No store or record is changed or deleted. Older databases upgrade by adding them. Records are immutable once written.
- `POST /api/v2/allocation/plan`: `sheet_request` now carries `settings`, so the cutting sheet is made with the plan's clearance and margin. Additive.
- `lib/api.ts` exports `requestJson` and `requestText` for `lib/allocationApi.ts`; `MaterialPayload` gains optional `outline_mm`, `damaged_mm`, `flute_dir`. Additive. `ENGINE_TIMEOUT_MS` is unchanged (allocation uses the 120 s proposals timeout; the test that pins its keys still passes).
- New page `/production` and a menu entry. No existing page, test or endpoint was changed or weakened.
- Tests changed: none weakened. One existing assertion pair in `test_allocation.py` was replaced earlier (see the allocation audit). New: `lib/production/production.test.ts`, `components/production/production.test.tsx`, `e2e/production.spec.ts`.
## Real scrap geometry milestone (2026-12-04): compatibility notes
- Scrap records gain OPTIONAL keys `outline_mm`, `holes_mm`, `damage_mm`, `flute_dir`; they exist only when the user described a shape. No migration, no schema version change; rectangular records are unchanged (pinned by tests).
- `ScrapRepository`: `update` and `delete` now run inside a transaction that also reads `cuts` and `remnants`, and refuse changes to the stock of a scrap that saved plans refer to (new error code `locked`). `list()` additionally returns `invalid_reasons`.
- `toPayload` (checker, workspace) and the planner now send the real outline and exclusions. For rectangular scraps the payload is byte-identical to before.
- `lib/production/geometry.ts`: `ringProblem` tolerance is now a distance (1e-9 mm), the minimum region area is 1 mm2 (the engine's own limit), and `ringWithin` replaces the vertex-only containment test for remnants too (stricter, exact for concave pieces).
- ScrapFormDialog no longer resets itself when the same scrap is re-read, so a refusal message stays visible (found by the browser test).
- No backend source was changed in this milestone. No existing test was weakened or removed.
## Small fixes (2026-12-04): compatibility notes
- `frontend/lib/materials.ts` `toPayload` now sends the engine's category name. The UI category `plastic` is sent as `plastic_sheet`, the same mapping the Production Plan uses (`engineCategory`). Before this, the Ideas and Proposal checker paths sent `plastic`, which the engine rejects (`Category("plastic")` raises). All other categories are unchanged. Stored data is not changed.
- `.kiro/hooks/backend-regression-on-save.json`: the hook runs `fabrication/test_parts.py`, `fabrication/test_integration.py`, `backend/tests` and `geometry_check/test_geometry.py` with `-x`. That is now 995 passed, 48 skipped in about 125 s (136 s seen earlier), which left no margin under the old 120 s timeout. The scope is unchanged and the timeout is 240 s. The description said "176 tests, about 2 seconds" and was corrected.

## Changelog: design milestone 1

Frontend presentation only; no backend contract, storage schema or verification semantics changed. See [design-direction.md](design-direction.md).

- Overview: loop hero, checked/tracked/not-claimed statements, reuse ledger from stored remnants. The first two quick-action tiles were replaced by two buttons.
- My Scraps: cards draw the real outline, holes, damage and flute direction. Locked scraps show a "Lineage-locked" badge with counts.
- Production Plan: a reuse-chain section (one true-scale step per cut piece) opens the result. The plan heading moved above it and its id is unchanged.
- Remnant ledger: saved remnants are drawn at true scale above the table. The table and its test id are unchanged.
- New pure module lib/production/chain.ts with tests; view.ts exports ringPath and piecePath (no behaviour change).

## Changelog: design milestone 2

Frontend presentation only; no backend contract, storage schema or verification semantics changed. See [design-direction.md](design-direction.md).

- Production Plan: the result (header, history, reuse chain) is first after a plan. The setup folds away and reopens with a button. Section headings inside the result are now h3; the plan id heading stays the first h2.
- New: lib/production/story.ts (tests in story.test.ts), ResultHeader, ReuseTrail. Mobile: buttons in panels may wrap.
- Capture script: submission/demo/capture-milestone2.mjs writes to submission/demo/milestone2/.

## Changelog: design milestone 3

Frontend presentation and tests only; no backend source, API contract or verification semantics changed. See [design-direction.md](design-direction.md).

- Check Proposals: result first, verification ladder, proposed-versus-material panel, geometry evidence at the real outline, next steps. New: lib/proposals/ladder.ts and evidence.ts (with tests), five components, a real-engine fixture and its generator.
- FindingList now shows the part id. LayoutCanvas exports Part. ProposalReport takes optional materials, submitted, onRevise and nextLinks; without them it renders as before (one link per verified card).
- Fix: milestone 2 styled .facts for the whole app, which changed the measured/limit lists in findings. Those rules are now scoped to .result-head.

## Scrap-driven discovery (2026-12-04): compatibility notes

Why: Discover Designs and the Overview ran the built-in search (`/api/v2/ideas`) on every visit. That search offers four fixed families
and puts every registered template that fits (the phone stand) first, so the same products were shown whatever the scraps were. The
AI route existed but took one scrap and exactly one concept, and showed its result only on Check Proposals.

Added (additive; discover-v2 and every `/api/v2/*` route are unchanged)
- `ai_discovery.py`: discover-v3 beside v2. `build_request_v3`, `parse_reply_v3`, `system_prompt_v3`, `response_schema_v3`. Up to 3 concepts that
  serve different functions, each with `problem_solved` and `why_this_scrap`, or none with `no_result_reason`. Parts carry `grain`. `ProposalRequest`
  gained `max_concepts` (default 1). `parse_reply` is now `_parse_json_object` + `_parse_concepts`; v1 and v2 behaviour is the same.
- `discovery_report.py`: `inventory_report` (usable and placeable area from the real outline and excluded regions, what is not known and whether it
  blocks the piece) and `find_duplicates`. The report is shown to the user and is also written into the v3 prompt.
- `ai_providers.py`: `ProviderRouter._judge_many` for v3. Every concept is verified on its own. Outcomes `VERIFIED` (at least one verified),
  `REJECTED_BY_VERIFIER`, `NO_CANDIDATES`, `REPLY_REJECTED`. The v2 path is untouched.
- `ai_api.py`: `concepts` (1 to 3, default 1) on preview and run. `concepts = 1` is discover-v2 exactly. Preview adds `concepts_asked` and
  `inventory_report`; run adds `candidates` for v3; recorded v3 runs re-check through `/api/v2/ai/runs/evaluate`. The approval of a v2 request does
  not approve a v3 request (different prompt, different hash). Gates, free-only policy, ledger and loopback check are unchanged.
- Frontend: `DiscoveryWorkspace` (multi-scrap choice, engine report, approval, loading state, candidate cards drawn from engine placements),
  `CandidateCard`, `CandidatePreview`, `InventoryPicker`, `InventoryReportPanel`, `RecordedRuns`, `lib/discovery/candidateFacts.ts`. `SheetInfo` gained
  optional `outline` and `damaged`.

Changed
- `/designs`: discovery first. The built-in families moved into a collapsed section that loads only when opened (`BuiltInExamples`). The Overview
  panel "Built-in designs that fit your scraps" became "Discover what to make" and no longer runs the search.
- `AiDiscoveryPanel` (single scrap, one concept) is replaced by `DiscoveryWorkspace`; its tests were rewritten for the new contract and every
  assertion's intent was kept. `e2e/ai-discovery.spec.ts` and one step of `e2e/workflow.spec.ts` (open the examples first) were updated the same way.

Not changed: validation thresholds, `stages.py`, the placer, the validator, allocation, goldens, the v1 routes, provider approval and spend controls.

Known limits
- A live run needs the operator's configuration (keys, free-tier attestation, `OFFCUT_AI_APP_LIVE=1`, a matching `OFFCUT_AI_APPROVED_SHA256`, and
  `OFFCUT_AI_MAX_OUTPUT_TOKENS`). Without it the page says why and shows no design. No real provider call was made in this work.
- A concept uses one stock class (one material and thickness). Designs that combine materials are not supported by `flat-sheet/2`.
- Distinctness compares part sizes, counts and slots only.

## Remnant reuse and multi-piece products (2026-12-04): compatibility notes

Why: Discover Designs and Check Proposals offered scrap records (`SCR-XXXXXX`, grouped quantity) and ignored the cut ledger, so a piece
cut by a saved plan was still offered and saved remnants could not be chosen. A product's parts could be spread over several pieces only
where the placer chose; a proposal could not say which piece a part comes from, and the validator never saw material ids.

Added (additive; proposals without the new field keep their design IDs and behaviour)
- `flat-sheet/2` `PartV2.sources`: optional list (1 to 20) of material ids the part may be cut from. Part of the design ID when set.
- `DesignTemplate.part_sources`; `place_design` places each copy of such a part only on one of its sources, or reports it unplaced.
- `validate_layout(..., sheet_material_ids, sources)`: the `SOURCE_MATCH` check, recomputed from the output. Absent when no part names
  sources.
- `proposal_eval.source_findings`: `SOURCE_UNKNOWN` (a source not in the request, for example a piece already cut) and
  `SOURCE_CLASS_MISMATCH` (a source of another stock class: mixing materials or thicknesses is refused, no joining method is validated),
  both C4 errors before placement. `STOCK_CLASS_RECHECK`: every sheet that received a part must be of the bound class.
- discover-v3 schema and prompt: every part must give `sources` from the inventory ids. Changes the v3 request hash, so earlier approval
  hashes no longer match. `ai_api` candidates gain `pieces` (declared by the model, used by the layout, and the differences).
- Frontend: `lib/discovery/componentMap.ts`, `components/proposals/ComponentSources.tsx` (product → component → source piece →
  placement, unused pieces, predicted leftover), shown on discovery candidates and on the proposal page.

Changed
- Discover Designs and Check Proposals now use `buildPlanningInventory(scraps, remnants, cuts)`, like Production Plan: one material per
  physical piece (`SCR-…#n`, `RMN-…`, quantity 1), cut pieces never offered. A saved check made before this lists grouped scrap ids and
  still reads; its source ids simply cannot name piece ids. Check Proposals lists at most 50 pieces and says how many it left out.
- The Overview counts only original pieces that no saved plan has cut.

Not changed: stages, thresholds, joints, the allocation checker (A1 to A9 do not re-check sources; the placer inside allocation does),
v1 routes, the provider gates. Workspace and Projects still count by the scrap record's own quantity.

## Measurement provenance (2026-12-04): compatibility notes

- `MaterialIn.measurement_source`: optional, `"user_entered"` (default) or `"derived_from_cut_layout"`. Any other value is refused (422). It
  changes how a piece is described, never how it is placed or checked. A request without it is read exactly as before, so every existing
  request hash and approval is unchanged (the pending first-run approval `b3fa5339...` was re-computed and is the same).
- The browser sends `"derived_from_cut_layout"` for every saved remnant (`lib/production/inventory.ts`); scraps the user entered are sent
  without the field. A remnant's payload therefore changes, and with it the planning-inventory fingerprint of a stock that holds remnants.
  The fingerprint is stored on saved remnants as a record only and is never compared later, so nothing saved is invalidated.
- Discovery prompt (v1, v2, v3): when any piece is derived, the header no longer says every piece is typed by the user, and each piece
  states its own source; a derived piece reads "derived from a saved cut layout, not physically measured (measured: false)". v3 also lists
  `DIMENSIONS_DERIVED` under "Not known or not confirmed". An inventory of typed pieces only produces the same text as before.
- Inventory report: each piece has `measurement` = `{source, measured, note}`; `measured` is `false` for a derived remnant and `null` (not
  recorded) for a typed piece, never `true`. The standing note names both sources when a remnant is present.
- Allocation: a root piece takes its `measurement_source` from the request, so a saved remnant used as stock is no longer labelled
  `user_entered` in `/api/v2/allocation/plan` responses.
- Tests: `backend/tests/test_measurement_provenance.py`, `frontend/lib/discovery/provenance.test.tsx`. Two exact-payload assertions were
  extended with the new field (`DiscoveryWorkspace.test.tsx`, `e2e/production.spec.ts`); neither was loosened.
