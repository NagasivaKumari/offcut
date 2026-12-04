# Offcut

**Useful designs. Unexpected second lives.**

Offcut is a material-first design and fabrication tool for sheet scrap. You describe the pieces you have, including an
irregular outline, holes and damage. Offcut checks whether a proposed product fits those exact pieces, can cut one
product from several pieces of the same material, plans several products on shared stock, produces full-scale cutting
files for verified layouts, and keeps the leftovers as traceable stock for the next product.

> **Status: experimental.** Everything below is geometry and software checks. **No prototype has been built or cut, and
> nothing here claims strength, stability, slot fit or any physical result.** Allocation is a heuristic and is not
> claimed optimal. Remnant shapes are derived from the planned cut layout, not measured.
>
> **AI is optional and off by default.** Discover Designs can ask a free-tier model (Gemini, with Groq as fallback) for
> product ideas, but only when the engine operator enables it, attests the free tier, and approves the exact request by its
> hash. Without that, nothing is sent and no design is shown. **No AI-produced design has been verified yet**: the one
> completed provider call (2026-12-03, development script) was cut off at its token limit, and one live attempt on
> 2026-12-04 left no reply on record. Every proposal, from any source, is checked by the same deterministic engine; the AI
> never decides. Sample proposals in this repository were written during development with the Kiro coding assistant. They
> are not output of the app.

Built for Kiroween 2026, Frankenstein category. Submission documents: [`submission/`](submission/README.md).
Claims with their evidence status: [`submission/CLAIMS_AND_LIMITATIONS.md`](submission/CLAIMS_AND_LIMITATIONS.md).

## The problem
People who work with sheet material (cardboard, plywood, acrylic) end up with offcuts of odd shapes: an L-shaped
remnant, a sheet with a hole, a corner that is damaged. Design tools assume a clean rectangle, so the question "what can
I actually make from what I have, and will it fit?" is answered by guessing. Offcut starts from the material instead:
**material first, design second, fabrication third.**

## Why this is a Frankenstein
Four things that are usually separate tools run in one loop, and each one's output is the next one's input:

| Piece | What it does here |
|---|---|
| Computational geometry | Shapely polygons for the real outline, holes and damage; exact containment, overlap and clearance |
| Material intelligence | Category, thickness, grain direction, usable area and where each measurement came from |
| Digital fabrication output | Full-scale SVG cutting sheets, only for layouts that passed validation |
| Physical-feasibility validation | An independent checker recomputes every result from its coordinates, and each joint is checked on its own |

The loop closes because a plan's leftover (the remnant) becomes the stock for the next product.

## What you can do (each item is implemented and tested; see the limits below)
1. **My Scraps.** Record each piece: category, thickness, quantity and either a rectangle or an **irregular outline** typed
   as points, with **holes**, **damaged regions** and the **flute direction**. Invalid geometry is refused with the reason.
   A scrap that saved plans depend on is locked.
2. **One inventory of physical pieces.** Every page that checks or plans uses the same stock: each physical piece of a
   scrap (`SCR-XXXXXX#n`) and each saved remnant (`RMN-…`), never a piece a saved plan has cut. Original scraps and
   remnants are labelled differently, and a remnant always says its geometry is derived from a cut layout, not measured.
3. **Discover Designs** (experimental). Choose several pieces, including saved remnants. Offcut reports what it knows about
   them (usable area, unknowns, measurement provenance) and shows exactly what would be sent. A live AI request needs the
   operator setup and approval above; otherwise the page says why nothing was sent and shows no design. A separate,
   opt-in template library (one phone stand and four size-fitted families) is not discovery.
4. **Check Proposals.** Bring a proposal as `flat-sheet/1` or `flat-sheet/2` JSON. A deterministic compiler checks parts,
   slots, assembled collisions and each declared joint on its own, and an independent validator recomputes the cut
   layout. Each result gets a stage: **Rejected, Compiled, Parts fit stock, Layout verified, Joints verified (each joint
   on its own)**. Every result lists what was not checked.
5. **One product from several pieces.** A `flat-sheet/2` part may name its `sources` (piece ids). Each copy of the part is
   placed on exactly one of them or reported unplaced; the validator re-checks it (`SOURCE_MATCH`). Without `sources`
   the engine may still spread a product over several pieces of its stock class. The proposal page shows
   **product → component → source piece → placement**, the stage, the pieces left unused and each piece's predicted
   leftover. **Mixed materials or thicknesses in one product are refused**: no joining method between them is validated.
6. **Production Plan.** Choose one to four verified proposals. Offcut places them on your stock without using any
   material twice, on the real outline and clear of holes and damage. An independent checker (A1 to A9) recomputes the
   result. The page states that the search is a heuristic.
7. **Remnants and lineage.** Save a plan's leftover regions as remnant records with their parent chain. A saved remnant
   is stock for the next discovery, check and plan. Remnants and cuts are append-only.
8. **Fabrication files.** Full-scale SVG cutting sheets in millimetres, one per piece, only for validated layouts.
9. **Workspace, Projects, Fabrication Studio** (from the first version): pick scraps and a template, save a project,
   download its files, and mark material used only when you confirm you cut it.

## Run it locally
Needs **Python 3.12**, **Node.js 18.18 or later** and **pnpm**.
```bash
git clone https://github.com/NagasivaKumari/offcut.git
cd offcut
pip install -r backend/requirements.txt     # engine
cd frontend && pnpm install && cd ..          # web app
node scripts/dev.mjs                          # starts both. Windows: start_servers.bat
```
Open **http://localhost:3000**. The engine runs on port 8000 (`/api/health` returns `{"status":"ok"}`). The web app
proxies `/api/*` to it (`OFFCUT_API_URL`, default `http://localhost:8000`). Data stays in your browser (IndexedDB).
No API key is needed. AI discovery stays off unless the engine is started with the settings in `.env.example`
(free-only routing, owner attestation of the free tier, `OFFCUT_AI_APP_LIVE=1` and the approved request hash). The provider
adapters in `scripts/` are loaded only after every gate holds, so an engine without those settings never imports
`google-genai` and calls no provider.

**Deployment.** `render.yaml` describes the engine as a Render web service (`pip install -r requirements.txt`, then
`uvicorn backend.main:app --host 0.0.0.0 --port $PORT`, health check `/api/health`). The root `requirements.txt` holds the
runtime packages only (same pins as `backend/requirements.txt`, without `google-genai` and test tools). The web app is built
with `pnpm build` and started with `pnpm start` (both go through `scripts/next-locked.mjs`), with `OFFCUT_API_URL` set to the
engine's URL before building. The deployed demo sets no AI variables, so it calls no AI service. Free tiers sleep when idle,
so the first request can be slow.

## A three-minute tour (the same sequence as the demo video, rehearsed by `frontend/e2e/demo-flow.spec.ts`)
1. **My Scraps → Add scrap** twice: "Flap A" and "Flap B", corrugated cardboard, 140 × 70 mm, 4 mm.
2. **Discover Designs.** Choose both. Prepare discovery: the engine's report, the exact request, and (on an engine without
   AI setup) why nothing is sent.
3. **Check Proposals.** Paste `submission/demo/divider-only.json` and check. Open the divider: its two panels are on two
   different flaps, "Joints verified", with each piece's predicted leftover.
4. **Production Plan.** Plan the divider. Read the independent check and the Heuristic badge. Download both cutting sheets.
   Save the remnants.
5. **Discover Designs** again: both flaps are refused as cut; the remnants are offered, "derived from the cut layout, not
   physically measured".

## Tests (run on 2026-12-04, 23:00 to 23:35 IST)
| Suite | Command | Result |
|---|---|---|
| Backend, fabrication and geometry | `python -m pytest fabrication/test_parts.py fabrication/test_integration.py backend/tests geometry_check/test_geometry.py -q` | 1268 passed, 48 skipped (the 48 are an opt-in randomised audit: `OFFCUT_AUDIT=1`). Includes Hypothesis property-based tests in `test_allocation_properties.py` |
| Frontend unit and component | `cd frontend && pnpm test` | 776 passed (34 files) |
| Type check | `cd frontend && pnpm typecheck` | clean |
| Production build | `cd frontend && pnpm build` | succeeded |
| Browser (Chromium, real engine, real IndexedDB) | `cd frontend && pnpm exec playwright install chromium && node scripts/e2e.mjs` | 66 passed |
| Mutation checks | `python submission/capture/mutation_check_allocation.py`, `python submission/capture/mutation_check_geometry.py` | last run 2026-12-03: 11 of 11 and 14 of 14 injected faults caught |
| Independent geometry oracle | `python submission/capture/geometry_oracle.py` | 253 cases; a backend test requires the committed corpus to equal a fresh run |

## How Kiro was used
Built in **Kiro IDE**. Everything below is committed in [`.kiro/`](.kiro/README.md).

| Kiro feature | What exists in this repository | What it changed |
|---|---|---|
| **Specs** | `.kiro/specs/`: 12 folders, each with `requirements.md`, `design.md` and `tasks.md`. `proposal-pipeline/` is the authoritative one | Features were specified first, built, then the specs were updated to say what actually passed. Requirements are marked Implemented, Partial or Not implemented |
| **Steering** | `.kiro/steering/`: 7 files (5 always loaded, 2 only when editing geometry or frontend files) | `provenance.md` stopped unsupported labels: no "Assembly checked", no "AI-generated" without a recorded provider call, no physical claims without a prototype |
| **Hooks** | `.kiro/hooks/`: backend regression, frontend tests and type check on save, and a guard that asks for confirmation before edits to `fabrication/parts.py` | Regressions showed up on every save. The guard protects the geometry source of truth |
| **Custom agent** | `.kiro/agents/claims-auditor.md`, read-only | Checks every public claim against code, tests and evidence. Its pre-submission report found outdated statements about AI, property tests and commit history, which were corrected |
| **Property-based testing** | Hypothesis in `backend/tests/test_allocation_properties.py` (3 `@given` tests on the allocation engine) | Randomised inputs against the allocation invariants, alongside the independent geometry oracle and mutation checks |
| **MCP, Kiro powers** | Not used | |

Write-up with failures found and corrected: [`submission/KIRO_USAGE.md`](submission/KIRO_USAGE.md).

## How it works
```
frontend/   Next.js 15, React 19, TypeScript   UI, IndexedDB storage (scraps, remnants, cuts, projects), SVG viewers
backend/    Python 3.12, Starlette, Shapely    stateless engine: compile, validate, place, allocate, check, SVG, gated AI routes
fabrication/parts.py                           fixed phone-stand geometry: the single source of truth for that design
geometry_check/                                an independent geometry checker, kept separate
submission/                                    claims, evidence, demo and competition documents
.kiro/                                         specs, steering, hooks and a custom agent used to build it
```
- **Real geometry.** Shapely polygons with 0/90/180/270 degree rotation, a cutting clearance and an edge margin. Holes and
  damage are excluded material. Bounding boxes are never used for placement.
- **Nothing is trusted unchecked.** The validator and the allocation checker rebuild every result from output coordinates.
  AI replies go through the same compiler, placer and validator as any imported proposal.
- **Units** are millimetres in all data and APIs. The engine is stateless.
- **API.** New endpoints are under `/api/v2/`. The original `/api/*` v1 endpoints are unchanged.
- **Engine limits.** At most 50 stock pieces and 4 products per plan, 200 outline points, 100 per region, 20 regions.

## Known limitations
- No physical build or measurement exists. Remnant sizes are derived, not measured.
- One product uses one material and thickness. Mixed-material products are refused, never approximated.
- No AI-produced design has been verified. Live AI needs operator setup and per-request approval. The recorded run of
  2026-12-03 (`submission/ai-runs/`, provider google-gemini, model `gemini-3.8-flash`, finish reason MAX_TOKENS) is a
  recording, not live generation, and produced no proposal.
- Allocation is a first-fit heuristic over product orders, not an optimiser.
- Scrap outlines are typed. There is no photo tracing. The engine cannot tell a hole from damage.
- Flat 2.5D slotted parts of one thickness only. Assembly order and strength are not checked.
- Workspace and Projects (the first version) count material by the scrap's own quantity and do not read the production cut
  ledger. My Scraps shows a scrap record's own quantity; Production Plan, Check Proposals, Discover Designs and the Overview
  show what saved plans have cut.
- Data lives in one browser. No accounts or sync.

## License
[MIT](LICENSE)
