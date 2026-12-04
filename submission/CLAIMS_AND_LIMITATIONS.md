# Claims and limitations

Status words: **Implemented** = code exists. **Tested** = an automated test ran in this session (counts in
`evidence/TEST_RESULTS.md`). **Demonstrated** = shown in the real running app in this session (`evidence/journey-log.json`,
screenshots). **Planned** and **Not supported** are not claims.

## Current state (2026-12-04, 23:40 IST). This section supersedes every older row below that contradicts it.
Counts from runs in this session: backend 1268 passed, 48 skipped; Vitest 776; typecheck clean; production build succeeded;
Playwright 66 passed (real engine, real IndexedDB).

| Claim | Implemented | Tested | Demonstrated | Note |
|---|---|---|---|---|
| One inventory of physical pieces (`SCR-…#n`, `RMN-…`) on Discover Designs, Check Proposals and Production Plan; cut pieces never offered | yes | yes (Vitest, Playwright) | yes (browser) | Workspace and Projects (first version) still use the scrap record's own quantity |
| Original scrap and saved remnant labelled apart; remnants "derived from the cut layout, not measured"; the engine is told (`measurement_source`) | yes | yes | yes (browser) | No feature records a real measurement |
| One product from several pieces of one stock class, each component on exactly one piece | yes | yes (`test_multi_piece.py`, 17 tests; `e2e/multi-piece.spec.ts`, `e2e/demo-flow.spec.ts`) | yes (browser) | Engine-chosen, or bound by per-part `sources` |
| Independent re-check that each placed part is on one of its declared source pieces (`SOURCE_MATCH`, in the validator) | yes | yes (forged layouts refused) | yes | Sources outside the bound class are refused before placement (`SOURCE_CLASS_MISMATCH`, `proposal_eval.py`); a separate post-placement check (`STOCK_CLASS_RECHECK`) confirms every used sheet is of the bound class |
| Product → component → source piece → placement, unused pieces and predicted leftover per piece | yes | yes (on a captured real engine response) | yes (browser) | Leftover is predicted from the layout |
| Mixed-material or mixed-thickness product | **refused** | yes | yes (browser) | `SOURCE_CLASS_MISMATCH`: no joining method between different materials is validated |
| Remnant used in the next discovery, check and plan, lineage kept | yes | yes | yes (browser) | |
| AI discovery in the app | yes, **gated and off by default** | yes (no network; replies mocked only in unit tests of parsing and routing) | **no AI-produced design has been verified** | Free-only routing, owner attestation, single-use approval hash, ledger, daily limit. A live attempt on 2026-12-04 16:52 UTC left a reservation in the local usage ledger (`.offcut-private/`, not published) and no recorded reply |
| AI names its source pieces; compared with the layout's actual pieces | yes | yes | no (no live reply) | The model's list is never used for a verdict |
| Physical prototype, strength, assembly order, optimal allocation | **no** | | | Unchanged: never claimed |

| Claim | Implemented | Tested | Demonstrated | Note |
|---|---|---|---|---|
| Inventory of scraps with measured thickness, stored in the browser | yes | yes | yes | |
| Prompt built from the user's measurements | yes | yes | yes | 2379 characters in the capture run |
| Import of `flat-sheet/1` and `flat-sheet/2` proposals as data | yes | yes | yes | Source is labelled `imported`; origin text is the user's own claim |
| Compile bound to stock class and inventory revision | yes | yes | yes | |
| Stage ladder up to "Joints verified (each joint on its own)" | yes | yes | yes | Divider reached it on the real backend |
| Rejection with the failing check and numbers | yes | yes | yes (API) | C5 collision, 290 mm3, for the infeasible variant. No sheet: HTTP 422 |
| Cutting sheet SVG only for verified layouts | yes | yes | yes | Downloaded file is byte-identical to the prototype sheet |
| Sheet in millimetres with a 50 mm calibration line | yes | yes | yes | Measured from the SVG by an independent parser |
| Object fit (free space for a declared box) | yes | yes | yes | Reported on its own, never changes the stage |
| Same pipeline through the web app and the HTTP API | yes | yes | yes | Port 8000 and port 3000 returned the same design id and SVG |
| Works with no AI key | yes | yes | yes | Every feature in the tour runs without a key. The engine package contains no provider client; the gated AI route loads adapters from `scripts/` only on a live run |
| AI discovery: prompt, strict reply validation, spend controls, provenance record | yes (`ai_discovery.py`, `scripts/ai_discover.py`) | yes (74 tests, no network) | dry run, plus **one live call** on 2026-12-03 | One real call was made (about $0.031 estimated, reply cut off at the token limit, no proposal produced; record in `submission/ai-runs/`). Supersedes the earlier text of this row |
| **AI discovery inside the app (live)** | yes, experimental, off by default (`backend/offcut/ai_api.py`, gated by `OFFCUT_AI_APP_LIVE` and an exact approval hash, local requests only) | yes (router, safety and UI tests, no network) | **no**, not shown live in this submission | A second live attempt on 2026-12-04 was reserved in the local ledger and recorded no response. No evidence that it yields useful designs |
| Shared-stock allocation of 2 to 4 verified products, no double use | yes | yes (33 tests, 5 of 5 injected faults caught) | yes (API) | Heuristic; best among evaluated orders; not optimal |
| Remnants with parent lineage, derived from real geometry | yes | yes | yes (API) | Dimensions are derived from the layout, not measured. Web UI added later: see the Production Plan table below |
| Independent allocation checker (A1 to A9) | yes | yes | yes | Checks consistency of the plan, not the cutting order |
| **Physical prototype built and measured** | | | **no** | The log is blank. No photographs exist |
| Assembly order verified | no | | | Explicitly "not checked" |
| Strength, stability, load capacity | no | | | Always "not assessed" |
| Arbitrary 3D designs | no | | | 2.5D flat parts only |
| Multi-product allocation from shared inventory with lineage | yes | yes | yes (browser) | **Superseded:** implemented in the Production Plan milestone. See the Production Plan table below |
| Globally optimal material use | no | | | Never claimed. Placement is a heuristic |
| Irregular scrap outlines in the UI | yes | yes | yes (browser) | **Superseded:** see the real scrap geometry table below. Typed points only |

## Known unresolved items
- **Chromium renderer crash at `workflow.spec.ts:178`** (one interrupted run on 2026-12-02): cause unknown, not
  reproduced. In this session's single full E2E run all 20 tests passed (46.9 s). That is one run and does not
  explain or resolve the earlier crash. Diagnostics added earlier remain in place.
- Milestone 7 (full regression and docs) in the spec's task list is not marked complete.
- The repository is on GitHub (first commit 2026-12-03 23:44 IST). Deployment status is stated in the Devpost form.
- Slot clearance (0.2 mm) and engagement tolerances are provisional defaults, not measurements.

## Wording to avoid
"AI-powered" for the app, "generated by AI", "ready to cut", "makeable", "assembly checked", "strong", "tested" for
the physical object. Say instead: "proposal imported", "Joints verified (each joint on its own)", "physical test not
yet done".

## Production Plan (2026-12-03, night)
| Claim | Implemented | Tested | Demonstrated | Note |
|---|---|---|---|---|
| Plan 1 to 4 verified proposals on shared stock in the web app | yes | yes | yes (browser) | Heuristic. Orders evaluated and time limit shown. Not optimal |
| Drawing of originals, parts by product, consumed and remaining regions, remnant lineage | yes | yes | yes | From engine polygons only. Areas recomputed in the browser and compared with the engine |
| Cutting sheets for allocated products only, named for plan, product and piece | yes | yes | yes | Blocked on a failed plan check, an unallocated product, a stale plan, or an engine refusal |
| Remnants saved as additive records with lineage, never edited | yes | yes (unit + real IndexedDB) | yes | Sizes derived from the layout, not measured |
| Duplicate, stale, consumed and invalid saves refused | yes | yes | yes | Two layers: the page, and the store inside one transaction |
| Original -> A -> remnant -> B -> remnant -> C, across plans | yes | yes | yes | Browser (3 plans) and engine (parts checked in the original frame) |
| Irregular scraps and holes entered in the UI | yes (added in the next milestone) | yes | yes | Superseded by the real scrap geometry table below |
| Cut order, physical measurement of remnants | **no** | | | Not planned, not recorded |
## Real scrap geometry input (2026-12-04)
| Claim | Implemented | Tested | Demonstrated | Note |
|---|---|---|---|---|
| Enter an irregular outline, holes, damage and flute direction in My Scraps | yes | yes | yes (browser) | Typed points, not traced or measured from photos |
| Geometry validated before save, with the reason and the fix | yes | yes (253 cases vs an independent Shapely oracle) | yes | Concave containment is exact |
| Accurate scaled preview, invalid input drawn as typed | yes | yes | yes | |
| Real outline and exclusions reach the engine, never a bounding box | yes | yes | yes | Request captured in the browser |
| Plans respect the actual outline, holes, damage and grain | yes | yes (engine + browser, independent geometry) | yes | L, U, frame, neck, grain |
| Invalid stored geometry is skipped, reported, never repaired | yes | yes | yes | |
| A scrap that saved plans refer to cannot be deleted or have its stock changed | yes | yes (unit, real IndexedDB, stale tab) | yes | Labels stay editable |
| Tracing from photos, measurement from images | **no** | | | Not implemented |
| Hole and damage distinguished by the engine | **no** | | | Both are excluded material |
## Submission audit (2026-12-03): every public claim checked against code and evidence
Run in this session unless stated. Counts: backend 995 passed and 48 skipped; Vitest 672; Playwright 46; mutation 11/11 and 14/14; oracle 253 cases.
| Public claim | Verdict | Basis |
|---|---|---|
| Enter an irregular scrap with holes, damage and grain; invalid shapes refused with reasons | Implemented, tested, demonstrated | Geometry spec (11 tests), 253-case oracle, rehearsal on 2026-12-03 (bow-tie and notch-bridging hole refused, valid L saved) |
| Plans respect the real outline, holes and damage | Implemented, tested, demonstrated | Engine tests with independent geometry, rehearsal plan on the L, screenshot `geometry/08` and `09` (U refused for the divider while the plain sheet accepts it) |
| Verified proposals are placed on shared stock, no material used twice | Implemented, tested, demonstrated | Production spec (15 tests), allocation checker A1 to A9, rehearsal |
| Remnants tracked with lineage and reused (A, then B from A's remnant, then C) | Implemented, tested, demonstrated | Rehearsal on an irregular scrap: remnants of 763.6, 587.4 and 446.7 cm2, each with parent chain |
| Scrap locked once saved plans depend on it | Implemented, tested, demonstrated | Unit, real IndexedDB and stale-tab tests; rehearsal shows the lock notice |
| Cutting sheets only for verified, allocated layouts | Implemented, tested, demonstrated | Production spec, engine refusal path |
| Stage "Joints verified (each joint on its own)" | Implemented, tested, demonstrated | Divider reaches it. The **phone stand reaches only "Layout verified"** in the rehearsal, so never say the stand's joints are verified |
| Works with no AI key; the demo calls no AI service | Verified | No provider client in the engine package (`google-genai` is imported only by `scripts/gemini_transport.py`). An optional gated AI route exists and is off by default |
| Allocation is optimal | **Not claimed. False to claim.** | First-fit heuristic, up to 24 product orders, time limit |
| Remnants are measured | **Not claimed.** | "Derived, not measured" on every remnant; no measurement feature |
| Physical prototype built or tested | **No.** | Log is blank; no photographs |
| Strength, safety, load capacity, assembly order | **No.** | Always listed as not checked |
| Users, adoption, customers, waste or CO2 saved | **None exist.** Do not state any | No study or data |
| Globally unique | **Not claimed.** | Prior art exists (Fabricaide cited in the repo notes). Only a limited search was done |

Known display issues to disclose if asked (not fixed, no features may be added now): an irregular remnant shows its bounding-box size (for example 420 x 297 mm) beside the word "irregular", and a scrap record that a saved plan consumed can still read "Available" on My Scraps because plans never edit scrap records. Production Plan stock lists and the lock notice show the true state.
