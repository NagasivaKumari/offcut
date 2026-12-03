# Proposal pipeline: tasks

Status: **approved 2026-12-01.** Task IDs are shared with `docs/target-architecture.md` section 9. Each task ends with the full
regression (176 baseline, backend, Vitest, `tsc`, build, Playwright) reported from the run.

## Done

- [x] W0. Review of `docs/spec-reconciliation.md`: decisions approved 2026-12-01 (see `requirements.md`)
- [x] W1a. Stage ladder, finding records, server-set `source`, namespaced IDs, client guards (2026-12-01)
- [x] Prototype package for the pen-and-brush divider (T4): `prototype/pen-brush-divider/`, 15 tests. The physical build is
      **not done**, and the package was not changed during W1b (hashes checked before and after)
- [x] W1b (2026-12-01, under review):
  - Exact 2.5D assembly geometry (`assembly.py`) for general simple polygons, checked against hand-computed volumes,
    boundary contact, clearance, invalid geometry, a point-counting oracle and the earlier clipping method
    (`test_assembly_geometry.py`, 47 tests). Mutation script `tests/mutation_check_assembly.py`: 5 of 5 injected bugs caught
  - v1 compiler now uses it. C5 findings carry the exact shared volume (mm³) and the overlap box
  - C4 findings carry `measured`, `limit`, `unit` (`test_measurements.py`, 14 tests)
  - `flat-sheet/2` schema and compiler: polygons, stock group, `"T"` slots, C1 to C3 plus C5 and C7
    (`proposal_schema_v2.py`, `proposals_v2.py`, `polygons.py`; `test_proposals_v2.py`, 40 tests)
  - Phone stand as an ordinary v2 proposal: vertex-equal to `fabrication/parts.py`, identical placement on five stock cases,
    no special case in the compiler (`test_phone_stand_v2.py`, 20 tests). This covers W1d's T1
  - v1 to v2 migration with an explicit record and refusals (`proposal_migration.py`; `test_proposal_migration.py`, 20 tests).
    This covers W1c's S4 and AC2

- [x] W1c (2026-12-01, under review): flat-sheet/2 through the application API and UI
  - Server-derived stock groups (`stock_groups.py`, `POST /proposals/stock-groups`); `POST /proposals/compile` (never verified);
    `POST /proposals/verify` (the full ladder for one proposal, recomputed from scratch; the server stores nothing);
    `/proposals/evaluate` accepts v2; `/compatibility` and `/sheet.svg` accept v2; `/placement` refuses v2 with a reason
  - Proposals are compiled by their own `schema` field (a discriminated union): never routed through v1, never converted
  - `compile_options.min_feature_mm` configurable; default equal to the thickness, labelled provisional in every result; part of the ID
  - The detail page re-verifies on open and shows only the live result; a stale ID shows "out of date" and no cutting files
  - Thresholds documented in `assembly.py` and pinned by `test_thresholds.py` (23)
  - Tests: `test_v2_api_lifecycle.py` (40), Vitest `v2.test.ts` (6) and report tests, Playwright `proposals-v2.spec.ts` (2)

## Next (in dependency order, not started)

- [ ] W1d (design revision 4 awaiting final approval, not started): `notch` and `cross_lap` joints (C6), object fit (C8), derived slot widths,
      `stock_class_id` / `inventory_revision` with placement restricted to the bound class, `joints_verified` replacing
      `assembly_checked`, deterministic e2e. Design: `w1d-design.md`
- [ ] W2b. `holes` and `tab_in_hole` joints (C6 for the remaining joint types)
- [ ] W2c. Mutation tests on the whole compiler (the assembly geometry has them)
- [ ] W2d. `POST /proposals/compile`, `GET /proposals/samples`, subprocess no-provider test (P2, P3, V4)

## W1d progress (approved revision 4)

- [x] Milestone 1 (under review): slot ids, derived slot widths, total process clearance, `stock_class_id` /
      `inventory_revision`, placement restricted to the bound class, migration v2. Tests: `test_w1d_slots_stock.py`,
      `test_w1d_flute.py`.
  - Golden equivalence (`legacy_t_golden.json`, pinned before any code change): the three compiling cases give
    identical outlines, slot rectangles, solid areas and fab SVGs (difference 0). Placement of the pinned parts and the new
    parts is identical on three stock cases. The collision case and the case with a hole are refused as before.
    The width rule equals the old `"T"` rule on all 1151 class thicknesses (0.50 to 12.00 mm, 0.01 mm grid).
    It differs off that grid (4.005 mm: old 4.205, new 4.2), which only a direct `compile_v2` call can reach.
  - Behaviour change, not a geometry change: a design bound to 4 mm card was placed on the 4 mm corrugated box in W1c.
    It is now placed only on the card.
- [x] Milestone 2 (under review): C6 for `notch` and `cross_lap` (`joints.py`), joint schema and refusals, joint references
      (C1), slot mates in the slot records. Tests: `test_w1d_joints.py` (46, hand-built fixtures and end-to-end). Mutation
      script: `tests/mutation_check_joints.py` (10 injected bugs).
  - C6 is computed and reported under `joints` (`verified`, `failed` or `not_declared`), but is not yet counted in the stage.
    `stages.py` still lists C6 as not implemented, and every joints result says so (`stage_effect`). Milestone 4 connects it.
  - Joint failures do not reject the compile. As the design requires, a design whose joints fail stays at `layout_verified`.
  - X3 (one pairwise direction fails) is reachable in a compiler-accepted proposal. The spec's slot (5 mm deep at
    z = 10) is refused by C3 (`SLOT_DEPTH`, `SLOT_BOUNDS`). Moved to 10 mm deep at z = 20, the proposal passes C1 to C5 and
    C7, and the joint fails with only `insert_b` failing, on the slot direction. Both forms are tested: the spec's values on
    hand-built geometry, the moved slot end to end.
  - Scene-sweep start positions are checked against world bounds computed from every transformed vertex. The test
    covers 4 orientations, offsets and thicknesses (3, 4, 6, 12 mm) and all 6 directions (24 cases).
  - The v2 Playwright tests fail since milestone 1, because the UI sends a stock label without its inventory revision
    (`INVENTORY_REVISION_REQUIRED`). The fix is in milestone 5.
- [x] Milestone 3 (under review): C8 object fit (`objectfit.py`), the `object_fits` schema and refusals, and the input range
      (`world_range()`, C1 `OBJECT_OUT_OF_RANGE`). Tests: `test_w1d_objectfit.py` (43). Mutation script:
      `tests/mutation_check_objectfit.py` (10 injected bugs).
  - C8 is computed and reported under `object_fit`, but is not yet counted in the stage (milestone 4), like C6.
  - The range [-2000, 4000] is checked against transformed geometry: 96 extreme pieces (every axis assignment, offset
    +-2000, outline 0 to 2000, thickness 0.5 and 12 mm) all lie inside it, and reach both ends. A compiled 2000 x 2000 piece
    at offset 2000 reaches 4000.
  - F3, decided in review: the box lowered by 1e-7 mm fails (1.6e-4 mm³ is above EPS_VOL = 1e-6 mm³). The design's test
    plan is corrected; the threshold is unchanged.
  - F9, accepted in review: the far box lies inside the range but away from every piece. It gets `SEAT_NO_BEARING_FACE`;
    directly above a piece the same rule gives `SEAT_GAP`.
  - C8 runs independently of C6. A valid proposal whose joint fails (the lid case), or whose joint engine reports an
    internal inconsistency, still gets a computed `object_fit` result (regression tests in `test_w1d_objectfit.py`).
- [x] Milestone 4 (under review): the ladder `rejected → compiled → parts_fit_stock → layout_verified → joints_verified`.
  - **Promotion:** C6 promotes only on complete evidence for every declared joint (`joint_evidence_complete`). A
    `verified` joints record with any rule, seat or insertion check missing counts as a failed C6
    (`joints_evidence: incomplete`).
  - **C6 and C8 never reject:** a failed C6 keeps the stage at `layout_verified`. C8 is not a rung, so it never raises or
    lowers the stage.
  - **Every result:** `structural: not_assessed`, `assembly_sequence: not_checked`, and a `not_checked` list that adds the
    support of every `support: none` object check.
  - **Design text:** the v2 constraints now state whether joints and objects were declared.
  - **Frontend (Option A, minimal):** the stage guards in `lib/api.ts` know the new ladder, refuse `assembly_checked`
    wherever a live response names it, and require the `joints_verified` count.
  - **Stored batches:** version 3 rows saved before milestone 4 stay readable (`lib/storage/storedStages.ts`): the zero
    `assembly_checked` count and its failed transition are read in memory, and the row is not changed. The full version 4
    conversion is milestone 5.
  - **Fixtures:**
    - The v1 evaluate fixture was regenerated from the backend.
    - The previous capture is kept byte-identical as `proposals-evaluate-v3-stored.json`.
    - A new captured fixture, `proposals-evaluate-stages.json`, covers the new stage combinations.
    - The v2 fixture is still the W1c capture, read as a stored row, and is to be regenerated in milestone 5.
  - **Amendment:** single-piece designs are `not_applicable` (design 4.6).
  - **Fixed in the milestone 4 review:**
    - The proposal report's footer said joint engagement and object fit "are not checked yet". It now says that "Layout
      verified" does not mean the joints are verified, and what "Joints verified" adds.
    - `by_stage` must have exactly the five stage keys: a missing or unexpected key is refused, not repaired. This applies
      to live responses and stored rows alike.
    - Tests: the rendered report for a failed joint; missing and unexpected count keys; a deep-frozen stored row compared
      byte for byte with the fixture file.
  - **Tests:** `test_stages.py` (rewritten for the new ladder), `test_w1d_stages_api.py`, Vitest `stages.test.ts` and
    `storedStages.test.ts`. Mutation script: `tests/mutation_check_stages.py`.
- [x] Milestone 5 (under review): the frontend.
  - **Stock-class workflow (3.2):** the checker reads `/proposals/stock-groups` for the selected material, shows the
    classes with their revision, and sends that revision. With none, labels are refused by the server.
    `INVENTORY_STALE` re-reads the classes.
  - **Saved batch version 4:** saves record the revision. Version 3 rows stay readable and are never rewritten:
    - stage names (milestone 4);
    - W1c flat-sheet/2 proposals converted in memory (`legacyBatch.ts`). The `LEGACY_*` refusals carry their paths.
    - stock rebinding on reopening: bound, out of date, or `LEGACY_STOCK_AMBIGUOUS` with an in-memory choice;
    - the old ID is kept and shown as "ID changed by the format update";
    - stored findings appear only as "Stored result (before the format update)".
  - **C6 and C8 display:**
    - card summaries for joints and object fit, and the "Never checked" list;
    - a joints panel with rules, seat, and pairwise and scene-wide insertion per direction, plus the assembly-order
      sentence;
    - an object-fit panel with free space and support. For `support: none` it says "Support: not checked".
  - **Wording:** in `lib/proposals/describe.ts`. Rendered-UI scans for support and assembly claims run in Vitest and
    Playwright.
  - **Fixtures:**
    - The v2 fixture was regenerated. The W1c capture is kept byte-identical as `proposals-evaluate-v2-v3-stored.json`.
    - New capture: `proposals-verify-objectfit.json`.
  - **Tests:** `legacyBatch.test.ts` (27), `Results.test.tsx` (13), and one new Playwright journey (a cross-lap reaching
    Joints verified).
  - **Corrected in the milestone 5 audit: legacy stock matching.** The first version matched on thickness only. A legacy
    class is now matched by `classMatches`, which needs all three:
    - thickness, to 0.01 mm;
    - category, one of the categories of the materials of the stored group;
    - process, the same slot clearance, plus the same process kind and clearance basis wherever the record establishes them.

    Outcomes:
    - Missing or inconsistent stored metadata is refused (`establishStoredStock`), with no binding and no choice.
    - No match is out of date.
    - One match binds only if the record establishes the process. A W1c record does not, so it always asks.
    - Several matches ask for a choice.

    Tests: `legacyBatch.test.ts` L4 (rewritten for the corrected rule), `Results.test.tsx` (no request before the choice),
    and `e2e/legacy-batch.spec.ts`.
- [x] Milestone 6 (under review): build lock and e2e (design section 7).
  - **Build directories:** `.next` for `pnpm build / dev / start`, `.next-e2e` for `pnpm test:e2e`. `next.config.ts`
    accepts only these two names in `OFFCUT_NEXT_DIST_DIR`. `tsconfig.json` lists `.next-e2e/types/**/*.ts`, so Next
    does not rewrite it on an e2e build.
  - **Lock (`scripts/build-lock.mjs`):** `wx` create; record `{pid, hostname, command, dist_dir, started_utc, nonce}`;
    exit 75 at once when the lock is not taken; release only with our nonce, on exit, SIGINT and SIGTERM (after Next has
    exited). Stale only if it parses, is from this host, and the pid gives `ESRCH`.
    - **Refinements of design 7.3, to review:**
      - The kept stale file is `<lock>.stale-<utc>-<first 8 hex of the recoverer's nonce>`, so two recoverers never
        write the same name.
      - **Recovery is serialised by `<lock>.recovering`** (created with `wx`; corrected in the milestone 6 audit). Only
        its holder renames the stale lock, and only after reading the lock again under the guard and finding the nonce it
        judged stale. A live lock has a live pid and is removed only by its holder, so it is never the file renamed.
        - **Superseded first version:** rename without a guard, then compare the moved file's nonce and put a wrongly
          moved live lock back with `fs.linkSync`. In the interleaving "B judges stale; A renames and creates; B
          renames", B briefly moved A's live lock away, and the lock path was empty until B restored it. A third
          process taking `wx` in that gap would have held a second lock, and B's `linkSync` would then fail.
        - The `linkSync` restore stays only as a fallback for a lock file replaced by hand between the re-check and the
          rename. If the restore fails, the moved file is kept and named in the message, and nothing is overwritten.
        - A recoverer killed while holding `.recovering` leaves it behind. Later recoveries of that lock then exit 75
          (`recovery_busy`) until it is removed by hand. Normal acquisition does not look at it.
      - Exit 75 is used for every case where the lock is not taken: busy, unparsable, another host, lost or busy
        recovery. The message says which.
      - **Signals (corrected in the audit):** on the first signal, `next-locked` passes it to Next and releases after
        Next exits. A second signal force-stops Next (on Windows its whole tree) and then releases. On Windows, `e2e.mjs`
        stops the running child's whole tree with `taskkill /T /F`, because `child.kill` ended only Playwright and left
        `next start` and uvicorn running on ports 3000 and 8000, which a test showed.
  - **`scripts/next-locked.mjs`:** `build | dev | start [--inherit]`. `--inherit` neither takes nor releases the lock.
  - **Guard (`next.config.ts`):** a function of `phase`; every phase except `PHASE_INFO` needs
    `OFFCUT_BUILD_LOCK_NONCE` equal to the nonce in `<distDir>.lock`.
  - **`scripts/e2e.mjs`:** design 7.4 steps 1 to 8. The port check also runs before the build, to fail early. Playwright
    gets the BUILD_ID; its global setup (`e2e/global-setup.ts`) probes `/_next/static/<BUILD_ID>/_buildManifest.js`.
    The frontend web server is `next-locked start --inherit`, with `reuseExistingServer: false`. Playwright's `outputDir`
    moved to `test-results/playwright`, because Playwright empties it at the start of a run.
  - **Diagnostics** (`frontend/test-results/e2e-diagnostics/<utc>-<nonce prefix>/`): `lock.json`, `build.log`,
    `playwright.log` (`DEBUG=pw:webserver`), `fswatch.log`, `probe.json`, `summary.json`, and `tree-diff.json`
    (paths, sizes and mtimes of `.next-e2e` after the build against after the tests). The tree diff was added because,
    on Windows, fs.watch also reports access-time changes, so its "change" lines can be reads.
  - **Root launcher** `scripts/dev.mjs` now starts the web app through `next-locked.mjs`.
  - **Tests:**
    - E1 `scripts/tests/build-lock.test.mjs` (28, `pnpm test:lock`): every recovery interleaving through test hooks;
      `linkSync` restore and its failure; an orphaned `.recovering`; release ownership; 2 and 3 real processes racing.
    - E2 `test/next-config.test.ts` (37, Vitest).
    - E3, E5, E6 and lifecycle `scripts/tests/lock-integration.test.mjs` (23, real processes):
      - E3 in both orders, plus a deterministic dev-wins test: `pnpm dev` holds the lock, `pnpm build` exits 75 with the
        lock byte-identical, dev still serves 200, and the lock is released when dev exits;
      - SIGINT, SIGTERM, a double SIGTERM, and SIGTERM during the build workers, for `next-locked`;
      - SIGTERM during the build and during Playwright, for `e2e.mjs`;
      - a forced kill, which leaves a stale lock that is recovered and kept;
      - the refusals (invalid directory, malformed lock, foreign-host lock, busy e2e lock, port in use) and Next failing
        on its own.

      Each checks that no lock is left, and that no process of the tree, nor a child of it, survives.
      `scripts/tests/signal-preload.mjs` (test-only, loaded with `--import`) delivers the signals, because Windows
      cannot run another process's signal handlers.
    - E4 and E7 `scripts/tests/e2e-runs.mjs e4|e7`.
    - Lock mutation check (`%TEMP%\offcut_lock_mutations.ps1`, not in the repository): 5 of 5 caught. The mutations
      were: no re-check, no `.recovering` guard, restore failure not reported, release ignores the nonce, guard not
      removed.
  - **Findings:**
    - E6 confirmed the design 7.2 claim for this Next version (15.3.3): direct `next build`, `next dev` and `next start`
      fail while loading the config, and no file under `.next` or `.next-e2e` changed (paths, sizes, mtimes, BUILD_ID).
    - In the three full runs of E4 and E7, `next start` wrote nothing into `.next-e2e` during the tests.
    - The first E3 run had the build winning both rounds, so dev-wins was not covered. That case now has its own test;
      in the audit run, the racing rounds also went one each way.
    - `pnpm lint` (`next lint`) loads the config in the build phase, so the guard refuses it. It was already unusable:
      ESLint is not installed. It is not routed through the lock.
  - **Final correction (not approved yet):**
    - **Port 8000 identity** (`scripts/engine-identity.mjs`): a server there is reused only if `GET /api/health`
      answers 200 with exactly `{"status":"ok","service":"offcut-api"}` on every address that listens (127.0.0.1 and
      ::1). Anything else refuses the run with exit 1, before the build, and the other program is not touched.
      - It is checked before the build, after the build, and in the global setup (`engine.json` in the diagnostics).
      - The body is pinned by `backend/tests/test_health_identity.py`. No endpoint was added or changed.
      - Tests: `scripts/tests/engine-identity.test.mjs` (10): the real engine is recognised; the body seen on port
        8000, a 404, an extra field, an error status, a non-JSON body, a silent listener, and an IPv6-only impostor are
        refused; `e2e.mjs` with another program on port 8000 refuses before building, releases its lock, and leaves the
        program answering the same, with the same pid. `scripts/tests/e2e-runs.mjs reuse` covers reuse end to end.
    - **Proxy timeout and ideas latency:** see Known issues, `workflow.spec.ts:343`.
    - **Test-helper corrections in `lock-integration.test.mjs`** (no product change):
      - Side files: tests required no `.stale-*` file at all, which failed once real recoveries had kept some, as the
        design intends. Each test now compares with the files present before it, so it still must add none.
      - Process trees: Windows keeps a process's parent pid after the parent exits and reuses pids. One run counted
        Intel's `esrv.exe` (started 20 minutes earlier, stale parent pid 13744) as a survivor of the e2e tree. A process
        now counts as a child only if it started after its parent, and as still alive only if its pid has the start
        time recorded in the snapshot.
    - **Orphaned `.recovering`:** still fail-closed. The refusal message now points to the manual procedure in
      `frontend/README.md`, "Removing a lock file by hand": check the host, that no lock-holding process runs, and the
      recorded pid and its start time (pid reuse), then remove only the guard.
- [ ] Milestone 7: full regression and docs.

## Known issues

- **Playwright first-run failure (unresolved, baseline).** On the first full run after a fresh `next build`, one test failed
  (`e2e/workflow.spec.ts:343`, "shows what can be made from the scraps..."), one did not run, and 16 passed, in 2.1 min.
  The test passed alone, and the next full run passed 18 of 18. The error text was not captured. In W1c the same
  symptom showed as a missing `.next/BUILD_ID` at server start. Root cause unknown. It is to be investigated in the W1d e2e
  milestone, and the error captured if it recurs. It is not fixed or hidden by retries. It did not recur on the first runs
  after fresh builds in milestones 2 and 4.
  - **Milestone 5 investigation:** five fresh `next build` + full-suite runs, with no retries and full output saved.
    - Three of them ran with `DEBUG=pw:webserver`; each got a new BUILD_ID and passed 19 of 19. The other two were the
      milestone's first run and the final run, which passed 18 of 19 and 19 of 19; the one failure was a new milestone 5
      test, not this one.
    - Every run started both servers fresh, with no reuse of a running server.
    - The failure did not recur, so no error text exists yet, and the cause is still unknown.
    - The stray `D:\offcut\.next\trace` (23 Nov) is still there and was not deleted.
  - **Milestone 6:** four full runs through `scripts/e2e.mjs`, each with a fresh build into `.next-e2e` (two from a
    deleted `.next-e2e`) and its own BUILD_ID, passed 20 of 20, including `workflow.spec.ts:343`. Each run's
    manifest probe gave 200, BUILD_ID was unchanged, and the three runs with a tree diff showed no write to `.next-e2e`.
    - The e2e build and server now use their own directory under a lock, and a direct or concurrent `next` call is
      refused. That removes one candidate cause, another process writing the build directory during a run. Whether
      it was the cause is not shown: the failure has not recurred since milestone 0, so no error text exists.
    - The stray `D:\offcut\.next\trace` (23 Nov) is still there and was not deleted.
  - **Milestone 6 audit: it recurred, and the error was captured for the first time.** Run E4,
    `test-results/e2e-diagnostics/2026-12-02T15-14-33-354Z-bb847352/`, gave 18 passed, 1 failed (`:343`), and 1 did not
    run (`:390`). The run passed its manifest probe and kept its BUILD_ID, so this is not a build problem.
    - **Error:** at `workflow.spec.ts:348`, no `idea-card` appeared within 60 s. The web server logged
      `Failed to proxy http://localhost:8000/api/v2/ideas [Error: socket hang up] { code: 'ECONNRESET' }`. The engine
      logged no response to that request, while every other request has its `200 OK` line.
    - **Investigation (milestone 6 final correction):**
      - **The 30 s proxy timeout is reproduced.** Next 15.3.3 proxies `/api/*` with `proxyTimeout || 30000`
        (`next/dist/server/lib/router-utils/proxy-request.js:33`); `experimental.proxyTimeout` is in the config schema
        (`server/config-schema.js:351`) and is passed for HTTP proxying (`server/lib/router-server.js:340`). Through a
        real `next start` with no `proxyTimeout`, an upstream answering after 35 s gave **500 after 30 044 ms**, with
        the same log line as E4: `Failed to proxy … [Error: socket hang up] { code: 'ECONNRESET' }`.
      - **A keep-alive reset was tested and not reproduced.** Uvicorn closes idle connections after 5 s, and Node's
        global agent keeps them open; 63 request pairs through Next with gaps of 4.90–5.10 s against the real engine
        all succeeded. It is not excluded, but it produced nothing.
      - **The failed E4 request's duration was never recorded**, so it is not proven that it took more than 30 s. The
        log signature is the same for a timeout and for a reset.
      - **A second problem found:** the proposal evaluate and verify requests allow 120 s in the browser, and ideas
        90 s, but the proxy cut all of them at 30 s.
      - **Withdrawn:** the in-process timings reported in the audit (16.3 s, 6.1 s, 27–44 s) were wrong. The timing
        script had no `__main__` guard, so each spawned pool worker re-ran it, and backend save hooks were running a
        full pytest suite at the same time.
    - **Profile** (cProfile, the 8 searches of the test-343 inventory run serially in-process): 45 compatibility
      checks; `place_design` was 94% of the time. Inside it, the position search (`_find_position`, 64 039 `dwithin`
      calls) was about two thirds, and the offcut suggestions and unused regions (`_fill_sheet_stats` →
      `suggest_offcuts`) about a quarter. The independent validator was under 3%.
    - **Fixes:**
      - `experimental.proxyTimeout` = 120 000 ms, the longest browser timeout (`lib/engineTimeouts.ts`, shared by
        `lib/api.ts` and `next.config.ts`). Verified through a real `next start`
        (`scripts/tests/proxy-timeout.test.mjs`, two runs): 35 s upstream → 200 after 35 023 and 35 024 ms; never
        answering → 500 after 120 024 and 120 029 ms; dropped connection → 500 after 27 and 26 ms.
      - The ideas search no longer computes offcut suggestions and unused regions, which an idea never reports
        (`layout_extras=False` in `generators._search_kind` and the built-in-design loop of `api.ideas`). Placement,
        validation, verdicts, summaries and materials used are unchanged: the full ideas response is byte-equal
        to a capture made before the change for 5 inventories (`backend/tests/test_ideas_golden.py`). Every other
        caller keeps the default.
      - A browser timeout now says "The Offcut engine did not answer within N s", not that the engine is unreachable.
    - **Timings** (`backend/tests/bench_ideas.py`, real Uvicorn, one sample each; before and after interleaved, no hook
      running; "first" = test-343 inventory uncached, "other" = a second inventory uncached, "repeat" = cached):

      | CPU burners (of 8 CPUs) | first, before → after | other, before → after | repeat |
      |---|---|---|---|
      | 0 | 5.43 → 2.76 s | 4.87 → 2.10 s | 0.01–0.02 s |
      | 4 | 5.86 → 5.34 s | 5.63 → 3.95 s | 0.00 s |
      | 8 | 11.69 → 10.51 s | 10.39 → 7.78 s | 0.01 s |

      The remaining cost is the placer's position search. Changing it would change the core placement code, so it
      was not done.
    - **E4 after the fixes** (`next dev` holding `.next.lock`, diagnostics `2026-12-03T10-47-31-293Z-4d2a9d8f/`):
      20 passed; test 343 took 10.7 s (20.6–30.2 s in the passing runs before); both ideas requests 200; no
      `Failed to proxy` line. E7 (twice) and the reuse run also passed 20 of 20.
  - **Status: accepted as fixed, pending the final milestone review.** Qualification:
    - Next.js's default proxy timeout was reproduced independently, at about 30 s (500 after 30 044 ms, with the same
      `Failed to proxy … ECONNRESET` line as E4).
    - The corrective `proxyTimeout` (120 000 ms) was verified with real Next.js requests: a 35 s answer reached the
      browser, a request that never got an answer was cut at about 120 s, and a dropped connection failed at once.
    - E4 passed 20 of 20 under the original concurrent-dev condition.
    - The duration of the request that failed in the original E4 run was never recorded. That failure is attributed to
      the 30 s timeout by its log signature and by the measured timings; it was not measured at 30 s, and this is not
      claimed.
- **Renderer crash in an interrupted run (new, unresolved).** In the first E7 attempt after the fixes
  (`test-results/e2e-diagnostics/2026-12-02T16-53-25-928Z-23bb6232/`), Chromium reported "Page crashed" during
  `workflow.spec.ts:178`, after 3.8 s, at 22:24:28. Tests 1–12 had passed and 14–20 did not run.
  - The two compatibility responses just before the crash were 200 with bodies under 5 KB. The trace records only
    "Page crashed", without a reason.
  - The machine was then powered off by the user at 22:31:54 (System log event 1074), so the run never finished. Its
    lock was later recovered by E4 and kept as `.next-e2e.lock.stale-2026-12-03T10-47-31-297Z-4d2a9d8f`. There are no
    Resource-Exhaustion events in the System log.
  - Cause unknown. Test 178 passed in every other run, before and after the fixes. It is not hidden by a retry and is
    kept as a failure.
  - **Investigation (2026-12-03):**
    - **Evidence lost:** the crash's trace, screenshot and `error-context.md` were deleted by the next run, because
      Playwright empties its output folder at the start of every run, and milestone 6 had put that folder outside the
      per-run diagnostics. What is known of the trace was read before the deletion: the call log ended in "Page
      crashed", and the last responses were two `POST /api/v2/compatibility` 200s (4 986 and 4 746 bytes) plus `blob:`
      image loads.
    - **Where it crashed:** the last step of test 178 (line 222, the third compatibility check, plywood). In all 10
      other runs whose log includes the engine's output, test 178 sent 3 compatibility requests. In this run only 2 reached the
      engine. The page showed "Checking compatibility…", so the renderer died after the click and before a third
      request reached the server. The whole file runs serially on one page created in `beforeAll`, so that renderer
      had lived through tests 8–13.
    - **What crashed: the renderer, not the browser.** A deliberate renderer crash (`Page.crash` over CDP, in a
      disposable copy of the file's structure, 3 runs) gave the same failure: a waiting `expect` failed 20–30 ms
      later, the "Page crashed" line appeared in 1 of 3 call logs, the browser stayed connected, and a new page in the
      same browser worked.
    - **What is not explained:** in those runs, teardown took about 0.3 s (`context.close()` 38–55 ms), and Playwright
      printed its summary. In the crashed run nothing was written after 22:24:28 for 7.5 minutes: no summary, no
      web-server shutdown, no `summary.json`. So something besides the renderer crash was stuck, the runner or the
      machine.
    - **Windows:** every event log was read for 22:23:30–22:31:55. There was no sleep, display or driver reset,
      resource-exhaustion, Windows Error Reporting or application-crash event. There were no crash dumps or Crashpad
      reports. The only browser-related event was a Google Chrome update unpacked by GoogleUpdater at 22:26:23, two
      minutes after the crash. Playwright uses its own `chromium_headless_shell-1255`, not the installed Chrome. A
      Wi-Fi adapter internal error was logged at 22:20:09. The machine was powered off by the user at 22:31:54
      (event 1074).
    - **Memory now:** 15.8 GB, of which about 7–8 GB free with the user's own Chrome using about 1.4 GB. Memory at the
      time of the crash was not recorded.
    - **Diagnostics added** so a recurrence leaves evidence: per-run Playwright output inside each run's diagnostics
      folder (never wiped); Chromium stderr and exit information (`DEBUG=pw:browser`); `resources.jsonl`, with free
      memory and the memory and CPU time of the browser processes every 2 s.
    - **Not done yet:** a focused reproduction attempt (3 instrumented runs of `workflow.spec.ts` alone). It needs
      port 3000, which is in use by the user's own `scripts/dev.mjs` session.
  - **Assessment: unresolved.** No Offcut defect was found: the responses before the crash were normal, and test 178
    passed in the 11 other recorded runs. No environmental cause was found either, so neither is claimed.
- **v2 Playwright tests (2, known since milestone 1): fixed in milestone 5.** `proposals-v2.spec.ts:39` and `:91` failed,
  expecting 1 verified and getting 0, because the UI sent a stock label without its inventory revision
  (`INVENTORY_REVISION_REQUIRED`).
  - The checker now reads the stock classes and sends their revision. The detail page re-sends the saved revision for v2 only.
  - Both tests pass on the real engine. Their expectations follow the approved per-class labels: G1 is now the 4 mm card, so
    the phone stand is placed on the card lids.
  - The out-of-date test now gets 409 `INVENTORY_STALE`.
- **Flute direction.** Enforced by the placer and re-checked by the validator (`FLUTE_DIRECTION`) only for parts with a
  declared `grain` on scraps whose `flute_dir` is known.
  - On a scrap with an unknown direction nothing is enforced, and the result now says so (`FLUTE_DIRECTION_NOT_CHECKED`,
    flat-sheet/2 only).
  - When a part cannot be placed because of flute direction, the message is the generic "no position on the given sheets".
    It does not name the flutes as the reason.
  - Built-in designs and flat-sheet/1 proposals declare no grain. `flute_dir` describes corrugation only; plywood face
    grain is not modelled.

## Known limitations after W1b

- Interior holes in parts are refused. The placer's handling of holed parts has no tests.
- The touching proxy is exact for a gap along one axis and never reaches beyond 0.424 mm (2 x 0.15 x sqrt 2) across a corner.
- Minimum feature width defaults to the thickness (an assumption). Removed features under 5 % of min_feature² are ignored.
- The collision threshold is now a volume (1 mm³). v1 used 0.01 mm in every direction. All existing tests and the demo counts are
  unchanged by this, but the two rules differ for very thin slivers.
- The randomised comparison with the point-counting oracle uses an empirical tolerance (4 % + 3 mm³); the largest error measured
  was 2.11 %. The hand-computed phone-stand cases use a stated discretisation bound instead.
- `NO_USABLE_MATERIAL` has no single number to report and keeps `measured` empty.
