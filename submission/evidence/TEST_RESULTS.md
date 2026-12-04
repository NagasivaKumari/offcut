# Test results (executed 2026-12-03, this working tree)

| Suite | Command | Result |
|---|---|---|
| Backend | `python -m pytest backend -q` | **717 passed** in 75.17 s (final run). Baseline at the start of this work: 705 passed |
| Geometry and fabrication | `python -m pytest fabrication/test_parts.py fabrication/test_integration.py geometry_check/test_geometry.py -q` | **134 passed** in 0.93 s |
| Frontend unit (Vitest) | `pnpm test` in `frontend/` | **267 passed (267)** |
| Typecheck | `pnpm typecheck` | no errors (exit 0) |
| End to end (Playwright, real engine, production build) | `pnpm test:e2e` in `frontend/` | **20 passed** in 46.9 s, one run. Diagnostics: `frontend/test-results/e2e-diagnostics/2026-12-03T11-28-10-049Z-bd9004d4` |
| Real journey capture | `node submission/capture/capture-journey.mjs` | Completed. `journey-log.json`: stage `joints_verified`, design `imported:fd158696a7b37f62`, 0 console errors, downloaded SVG byte-identical to `prototype/pen-brush-divider/cutting-sheet.svg` |

## Competition milestone 1 (later the same day)
| Suite | Result |
|---|---|
| Backend, full | **824 passed** in 118.45 s (717 + 33 allocation + 74 AI module) |
| Geometry and fabrication | 134 passed |
| Allocation mutation check | 5 of 5 injected faults caught (`submission/capture/mutation_check_allocation.py`). One survivor was found and killed by adding a test |
| Frontend and E2E | not re-run: no frontend file changed in this milestone |
| Provider calls | **0**. Cost: $0 |

The 705 to 717 change is 12 more tests in `backend/tests/test_prototype_pen_brush_divider.py` (15 to 27).

## Test files changed, and why
- `backend/tests/test_prototype_pen_brush_divider.py`: pinned to the regenerated `flat-sheet/2` package. Three assertions
  changed on purpose: the proposal identity, the expected stage (`layout_verified` to `joints_verified`, C1 to C9 all run)
  and which strip's slot opens on which edge. Every SVG geometry assertion is unchanged. New tests: v1 backup intact, v2
  proposal names a stock class, joint results, thickness rebinding, engine verdict by thickness (3.7 to 4.3 mm and 6.0 mm), log still NOT BUILT.
- `backend/tests/test_proposal_migration.py`: the corpus entry for the prototype now reads
  `backup-flat-sheet-1/proposal.json` (the same v1 content as before) because `proposal.json` is now v2. The same v1
  proposal is migrated and checked as before. No assertion was changed.

## Not run or not established
- No test of a physical object. None exists.
- The `workflow.spec.ts:178` crash is not explained. It did not recur in the one run above.
- During the first full backend run after regeneration, 2 migration tests failed because of the corpus path above. They were fixed as described, and the later runs pass.

## Allocation audit (2026-12-03, evening)
| Suite | Result |
|---|---|
| Backend, full default run | **840 passed, 48 skipped** in 154 s. The 48 skipped are the heavy randomized audit (opt-in) |
| Heavy audit: `OFFCUT_AUDIT=1 python -m pytest backend/tests/test_allocation_adversarial.py` | **56 passed** in 243 s |
| `backend/tests/test_allocation.py` | 41 passed |
| Mutation check, engine and checker | 11 of 11 injected faults caught |
| Geometry and fabrication | 134 passed |
| Provider calls in this milestone | 0. Cost $0. (Earlier: one call, about $0.031 estimated, see `submission/ai-runs/`) |
See `submission/ALLOCATION_AUDIT.md` for the findings.
## Production Plan milestone (2026-12-03, night)
| Suite | Result |
|---|---|
| Backend, full default run | **842 passed, 48 skipped** in 111 s (48 skipped = opt-in audit) |
| Geometry and fabrication | 134 passed |
| Frontend unit (Vitest) | **339 passed** (267 before; +48 production logic on a real engine fixture, +24 component tests) |
| Typecheck | clean |
| Browser (Playwright, real engine, real IndexedDB, production build) | **35 passed** in 1.3 min: the 20 existing tests plus 15 new in `e2e/production.spec.ts`. Diagnostics: `frontend/test-results/e2e-diagnostics/2026-12-03T14-28-12-388Z-be7624af` |
| `backend/tests/test_allocation.py` | 43 passed; mutation check re-run after the last test was added: 11 of 11 injected faults caught, source restored, 43 passed |
| Screenshots | `submission/evidence/production/` (15 pictures and the downloaded cutting sheet), from `capture-production.mjs`, 0 console errors |
| Provider calls | 0 in this milestone |
What the 15 new browser tests cover: empty states; add a scrap and check three proposals; a plan with its drawing, quantities, lineage and honest search summary; the cutting-sheet download and its file name; an engine refusal of a sheet (the page downloads nothing); three other tabs; the save (remnants added, piece marked cut, the scrap record byte-identical); a tab that hears about the save marks its plan out of date and blocks save and fabrication; tabs that missed it are refused by the store (duplicate and consumed); persistence across reload; a plan on a saved remnant; a changed inventory (listening tab blocked, missed tab refused as stale); a remnant of a remnant; an unreadable stored record that makes saving refuse; navigation.
## Real scrap geometry input (2026-12-04)
| Suite | Result |
|---|---|
| Backend, full default run | **861 passed, 48 skipped** (842 before, +19 geometry-allocation tests; 48 skipped = opt-in audit) |
| Geometry and fabrication | 134 passed |
| Frontend unit (Vitest) | **668 passed** (339 before). New: 285 geometry (253 against the Shapely oracle), 33 storage/lock/payload, 12 component |
| Typecheck | clean |
| Browser (Playwright, real engine, real IndexedDB, production build) | **46 passed**: the 35 earlier tests plus 11 new in `e2e/scrap-geometry.spec.ts`. One earlier test failed in the first full run, caused by my change (an empty form showed a geometry error); fixed with a regression test and re-run |
| Geometry mutation check | 14 of 14 injected faults caught |
| Screenshots | `submission/evidence/geometry/`, 0 console errors |
| Provider calls | 0 |

## Small fixes run (2026-12-04)
Vitest 672 passed (23 files), typecheck clean, Playwright 46 passed, hook-scope pytest 995 passed / 48 skipped in 125 s.

## Demo rehearsal (2026-12-03, submission preparation)
`node submission/demo/rehearse-demo.mjs` against the real app (ports 3000 and 8000, fresh profile, no mocks): bow-tie and notch-bridging hole refused, valid L saved (903.0 cm2), three proposals verified, three plans saved in a chain (remnants 763.6, 587.4, 446.7 cm2), scrap lock notice shown, 0 console errors, 33 s of actions. Evidence: `submission/demo/rehearsal/`. No product code was changed in this step. Provider calls: 0.

## Final pre-commit run (2026-12-03, 22:25 to 22:40 IST, after the design-milestone changes)
Typecheck clean. Vitest **678 passed** (24 files). Backend, fabrication and geometry **995 passed, 48 skipped** in 145 s. Playwright **46 passed** (2.5 min). Demo rehearsal passed: three chained plans on the irregular scrap, independent plan check passed each time, lock notice shown, 0 console errors. A first rehearsal attempt failed because the servers were restarted by another session mid-run ("Engine offline"); the re-run against the restarted servers passed. Provider calls: 0.

## Final pre-commit run (2026-12-03, 23:40 to 23:55 IST)
Typecheck clean. Vitest **711 passed** (27 files). Backend, fabrication and geometry **999 passed, 48 skipped** (275 s, run alongside Vitest), including 4 new Hypothesis property-based tests in `backend/tests/test_allocation_properties.py`. Playwright **46 passed** (2.1 min). Property tests against injected engine faults (run on the repository before an incident, see below): M1 to M4 caught, M5 survived, M6 not completed. Incident: a fault-injection process was killed while rewriting `backend/offcut/allocation.py`, leaving it empty. It was rebuilt from the session log and verified against the compiled bytecode cache (every code object identical, size identical); the allocation suites then passed. Later fault runs use a temporary copy only.

## 2026-12-04, 23:00 to 23:45 IST (final integration: remnant reuse, multi-piece products, measurement provenance)
| Suite | Command | Result |
|---|---|---|
| Backend, fabrication and geometry | `python -m pytest fabrication/test_parts.py fabrication/test_integration.py backend/tests geometry_check/test_geometry.py -q -p no:cacheprovider` | 1268 passed, 48 skipped in 446.95 s |
| Frontend unit and component | `cd frontend && pnpm test` | 776 passed (34 files), run twice, the second after the last code change |
| Type check | `cd frontend && pnpm typecheck` | clean |
| Production build | `cd frontend && pnpm build` | exit 0, 14 routes; warning only: ESLint is not installed, so the build skips linting |
| Browser (Chromium, real engine on :8000 started 22:59 IST after the last engine change, real IndexedDB) | `cd frontend && node scripts/e2e.mjs` | 66 passed. Diagnostics: `frontend/test-results/e2e-diagnostics/2026-12-04T17-58-39-078Z-08a33a3f/summary.json` (build_exit 0, playwright_exit 0, result passed) |

Failures found and fixed on the way (none hidden, none re-labelled as flaky):
- `e2e/discovery-inventories.spec.ts`: a race in the test itself (`.all()` ran before the picker rendered). Fixed by waiting for the first box.
- `e2e/production.spec.ts`: the remnant payload gained `measurement_source: "derived_from_cut_layout"` (an intended contract addition); the exact-payload assertion now includes it.
- `e2e/demo-flow.spec.ts`: the second piece's cutting sheet is numbered `sheet2` within the product; the filename assertion was corrected and now also requires the two names to differ.
- `components/designs/CandidateCard.test.tsx`: the stage label now appears in the card header and in the component table; the assertion is scoped to the header, and a second assertion checks the table shows the same stage.
- `workflow.spec.ts:299` failed twice on 2026-12-04 at 21:45 because the template is no longer pre-selected in Workspace; the other session updated the spec, and it passed in every later run.
