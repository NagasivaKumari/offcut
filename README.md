# Offcut

**Useful designs. Unexpected second lives.**

Offcut is a material-first design and fabrication tool for sheet scrap. You describe the piece you have, including an
irregular outline, holes and damage. Offcut checks whether a proposed design fits it, plans several products on shared
stock, produces full-scale cutting files for verified layouts, and keeps the leftovers as traceable stock for the next
plan.

> **Status: experimental.** Everything below is geometry and software checks. **No prototype has been built or cut, and
> nothing here claims strength, stability, slot fit or any physical result.** Allocation is a heuristic and is not
> claimed optimal. Remnant shapes are derived from the planned cut layout, not measured.
>
> **Every feature works without an AI service or an API key, and the deployed demo calls none.** Proposals are data that
> a person, a script or an assistant of your choice supplies; Offcut labels them "imported". Sample proposals in this
> repository were written during development with the Kiro coding assistant. They are not output of the app.
>
> **Optional, experimental: AI discovery.** The engine has one route that can call an external model
> (`POST /api/v2/ai/discover/run`). It is refused unless the operator sets `OFFCUT_AI_APP_LIVE=1` and an exact approval
> hash, the request is local, and the spend limits hold. It is off by default and in every test. An AI proposal is never
> trusted: the same deterministic compiler and validator that check imported proposals decide the result. Recorded runs
> (`submission/ai-runs/`) can be listed and re-checked without a key; they are recordings, not live generation.

Built for Kiroween 2026, Frankenstein category. Submission documents: [`submission/`](submission/README.md).
Claims with their evidence status: [`submission/CLAIMS_AND_LIMITATIONS.md`](submission/CLAIMS_AND_LIMITATIONS.md).

## What you can do (each item is implemented and tested; see the limits below)
1. **My Scraps.** Record each piece: category, thickness, quantity and either a rectangle or an **irregular outline** typed
   as points, with **holes**, **damaged regions** and the **flute direction**. Invalid geometry (a self-crossing
   outline, a hole that crosses the boundary or bridges a notch, overlapping regions) is refused with the reason. A scrap
   that saved plans depend on is locked: it cannot be deleted and its dimensions cannot change.
2. **Discover Designs.** Built-in generators (trays, organizers, divider grids, coasters) sized from your scraps. A
   suggestion is shown only if the placer and the independent validator accept it on your pieces. This searches only
   those four families.
3. **Check Proposals.** Bring a proposal as `flat-sheet/1` or `flat-sheet/2` JSON. A deterministic compiler checks parts,
   slots, assembled collisions and each declared joint on its own, and an independent validator recomputes the cut
   layout. Each result gets a stage: **Rejected, Compiled, Parts fit stock, Layout verified, Joints verified (each joint
   on its own)**. "Joints verified" means every declared joint passed its own check. It does not mean the object can be
   assembled in some order or that it is strong. Every result lists what was not checked. Imported proposals are never
   described as Offcut-generated.
4. **Production Plan.** Choose one to four verified proposals. Offcut places them on the stock you pick without using
   any material twice, on the real outline and clear of holes and damage. An independent checker (A1 to A9) recomputes
   the result from its coordinates. The page states that the search is a heuristic.
5. **Remnants and lineage.** Save a plan's leftover regions as remnant records with parent chain. A saved remnant is
   stock for the next plan, so one scrap can supply product A, then B from A's remnant, then C. Nothing is edited or
   deleted: remnants and cuts are append-only.
6. **Fabrication files.** Full-scale SVG cutting sheets in millimetres, only for validated layouts of allocated products.
7. **Workspace, Projects, Fabrication Studio** (from the first version): pick scraps and a design, save and reopen a
   project, download cutting files, and mark material used only when you confirm you cut it.

## Run it locally
Needs **Python 3.12**, **Node.js 18.18 or later** and **pnpm**.
```bash
git clone <this repository> offcut
cd offcut
pip install -r backend/requirements.txt     # engine
cd frontend && pnpm install && cd ..          # web app
node scripts/dev.mjs                          # starts both. Windows: start_servers.bat
```
Open **http://localhost:3000**. The engine runs on port 8000 (`/api/health` returns `{"status":"ok"}`). The web app
proxies `/api/*` to it (`OFFCUT_API_URL`, default `http://localhost:8000`). Data stays in your browser (IndexedDB).
Nothing is uploaded. If your Python command is not `python`, set `PYTHON=python3.12`.
`google-genai` is listed in `backend/requirements.txt` for the optional AI scripts only (`scripts/`). The engine package
never imports it, and no key is needed for anything in this tour. The root `requirements.txt` lists runtime packages
only and is what the Render deployment installs (`render.yaml`).

## A three-minute tour (the same sequence as the demo video)
1. **My Scraps → Add scrap.** Name it, choose Corrugated cardboard, thickness 4, tick **Irregular outline**. Paste the
   points from `submission/demo/scrap-inputs.txt` (a bow-tie, then the real L, a bad hole, the real hole, a damaged corner).
   Flute direction: length. Save.
2. **Check Proposals.** Paste `submission/demo/three-proposals.json` into "Proposal JSON" and check. Three verified.
3. **Production Plan.** Plan the divider, read the independent check and the Heuristic badge, save the remnant. Plan the
   phone stand on that remnant, save. Plan the second divider on the remnant of the remnant, save. Read the ledger.
4. **My Scraps → the scrap.** It is locked.

## Tests (counts from the last run, 2026-12-03, 23:40 to 23:55 IST)
| Suite | Command | Result |
|---|---|---|
| Backend, fabrication and geometry | `python -m pytest fabrication/test_parts.py fabrication/test_integration.py backend/tests geometry_check/test_geometry.py -q` | 999 passed, 48 skipped in about 3 to 5 minutes (includes 4 Hypothesis property-based tests). The 48 are an opt-in randomised audit: `OFFCUT_AUDIT=1 python -m pytest backend/tests/test_allocation_adversarial.py` |
| Frontend unit and component | `cd frontend && pnpm test` | 711 passed (27 files) |
| Type check | `cd frontend && pnpm typecheck` | clean |
| Browser (Chromium, real engine, real IndexedDB) | `cd frontend && pnpm exec playwright install chromium && node scripts/e2e.mjs` | 46 passed |
| Mutation checks | `python submission/capture/mutation_check_allocation.py`, `python submission/capture/mutation_check_geometry.py` | 11 of 11 and 14 of 14 injected faults caught |
| Independent geometry oracle | `python submission/capture/geometry_oracle.py` | 253 cases; a backend test requires the committed corpus to equal a fresh run |
Only the browser suite needs Playwright's browser download. Details: `submission/evidence/TEST_RESULTS.md`.

## How it works
```
frontend/   Next.js 15, React 19, TypeScript   UI, IndexedDB storage (scraps, remnants, cuts, projects), SVG viewers
backend/    Python 3.12, Starlette, Shapely    stateless engine: compile, validate, place, allocate, check, SVG
fabrication/parts.py                           fixed phone-stand geometry: the single source of truth for that design
geometry_check/                                an independent geometry checker, kept separate
submission/                                    claims, evidence, demo and competition documents
.kiro/                                         specs, steering and hooks used to build it
```
- **Real geometry.** Shapely polygons with 0/90/180/270 degree rotation, a cutting clearance and an edge margin. Holes and
  damage are excluded material. Bounding boxes are never used for placement.
- **Nothing is trusted unchecked.** The validator and the allocation checker rebuild every result from output coordinates.
  The browser also recomputes areas and compares them with the engine's.
- **Units** are millimetres in all data and APIs. The engine is stateless.
- **API.** New endpoints are under `/api/v2/` (designs, compatibility, placement, discover, sheet.svg, proposals/*,
  allocation/plan). The original `/api/*` v1 endpoints are unchanged.
- **Engine limits.** At most 50 stock pieces and 4 products per plan, 200 outline points, 100 per region, 20 regions.

## Known limitations
- No physical build or measurement exists. Remnant sizes are derived, not measured, and no feature records a measurement yet.
- Allocation is a first-fit heuristic over product orders, not an optimiser. A time limit can stop the search; the page says so.
- Scrap outlines are typed. There is no photo tracing. The engine cannot tell a hole from damage, and the form (not the
  engine) checks that damage lies inside the outline.
- Flat 2.5D slotted parts of one thickness only. No curves, bends, hinges or fasteners. Assembly order is not checked.
- Remnant records show their bounding-box size (for example 420 x 297 mm) next to "irregular"; the true area is in the
  usable-area column.
- A scrap record is never edited by a plan, so the list can still show a consumed piece as available. Production Plan
  and the lock notice show the real state.
- Data lives in one browser. No accounts or sync.
- Imported proposals are not generated by Offcut. A recorded run on 2026-12-03 (provider google-gemini, model
  `gemini-3.8-flash`, finish reason MAX_TOKENS, so its reply was cut off) is stored in `submission/ai-runs/` with its
  request and response hashes. It is a recording, not live generation, and nothing here shows that AI discovery gives
  useful designs.

## License
[MIT](LICENSE)
