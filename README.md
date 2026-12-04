# Offcut

**Useful designs. Unexpected second lives.**

Offcut turns the sheet scrap you already have into products you can cut. Describe your real pieces, including odd
outlines, holes and damage. Offcut works out whether a product fits those exact pieces, shows which piece every component
comes from, gives you full-scale cutting files, and keeps the leftovers as stock for the next product.

**Material first, design second, fabrication third.**

| | |
|---|---|
| **Hackathon** | Kiroween 2026 · **Category: Frankenstein** |
| **Demo video** | _YouTube link_ |
| **Built with** | Kiro IDE · Next.js 15 · React 19 · TypeScript · Python 3.12 · Starlette · Shapely |
| **License** | [MIT](LICENSE) |
| **Status** | Working software, experimental. Nothing has been physically built or cut yet |

![One product cut from two pieces: every component, its source piece and its position, checked independently](submission/evidence/release/03-components-and-source-pieces.png)

---

## The problem
Workshops, classrooms, makerspaces and hobbyists collect offcuts of cardboard, foam board, plywood and acrylic: an L-shaped
leftover, a sheet with a hole, a board with a damaged corner. Design tools and templates assume a clean rectangle, so the
question "what can I make from what I have, and will it actually fit?" is answered by guessing. Most offcuts end up in the
bin.

**Who it is for:** anyone who cuts flat sheet material by hand, knife, laser or CNC and wants to use leftovers first:
makers, design-and-technology teachers and students, makerspaces and small workshops.

## How Offcut solves it
1. **Record what you really have.** Each piece has its category, thickness, grain and true outline, with holes and damaged
   regions. Invalid shapes are refused with the reason.
2. **Discover what to make.** Choose several pieces, including leftovers from earlier plans. Offcut reports what it knows
   about them and can ask an AI model for up to three different products for exactly those pieces.
3. **Check it really fits.** Every proposal, from the AI or pasted in by you, is compiled and placed on your real pieces,
   and an independent validator recomputes containment, overlap, clearance and each part's source piece from the output
   coordinates. One product may be cut from several pieces of the same material.
4. **Cut it.** Production Plan plans one to four products on shared stock without using any material twice, and exports a
   full-scale SVG cutting sheet for every piece.
5. **Reuse what is left.** Leftovers are saved with their parent chain and become stock for the next product. A piece that
   has been cut is never offered again.

| Your pieces | Discover Designs |
|---|---|
| ![My Scraps with an L-shaped offcut and two flaps](submission/evidence/release/01-my-scraps.png) | ![Discover Designs: chosen pieces, the engine's report and the exact AI request](submission/evidence/release/02-discover-designs.png) |

| Production plan from two pieces | Leftovers become stock |
|---|---|
| ![Production Plan cutting one product from two flaps, independent check passed](submission/evidence/release/04-production-plan.png) | ![The cut flaps are refused; their remnants are offered, derived from the cut layout, not measured](submission/evidence/release/05-remnants-reused.png) |

## Why this is a Frankenstein
Five parts that are usually separate tools are stitched into one loop, and each part's output is the next part's input:

| Part | Role in Offcut |
|---|---|
| Computational geometry | Shapely polygons for real outlines, holes and damage; exact containment, overlap and clearance |
| Material intelligence | Category, thickness, grain, usable area, and whether a size was typed or derived from a cut |
| AI proposal (optional) | A free-tier model proposes products for the chosen pieces; it never decides anything |
| Digital fabrication | Full-scale millimetre SVG cutting sheets, only for layouts that passed validation |
| Feasibility validation | An independent validator and plan checker recompute every result from its coordinates |

The loop closes because what one plan leaves over becomes the material for the next.

## Quick start
Needs **Python 3.12**, **Node.js 18.18+** and **pnpm**. No account, login or API key.
```bash
git clone https://github.com/NagasivaKumari/offcut.git
cd offcut
pip install -r backend/requirements.txt     # engine
cd frontend && pnpm install && cd ..          # web app
node scripts/dev.mjs                          # starts both (Windows: start_servers.bat)
```
Open **http://localhost:3000**. The engine runs on port 8000 (`/api/health` returns `{"status":"ok"}`) and the web app
proxies `/api/*` to it. Your data stays in your browser (IndexedDB); nothing is uploaded.

### Try it in three minutes
1. **My Scraps → Add scrap** twice: "Flap A" and "Flap B", corrugated cardboard, material type "Single wall",
   140 × 70 mm, thickness 4, quantity 1.
2. **Discover Designs:** tick both, click **Prepare discovery** and read the engine's report on your pieces. With AI enabled
   (below), tick the approval and click **Start discovery**.
3. **Check Proposals:** paste `submission/demo/divider-only.json`, click **Check proposals**, then **Open layout, assembly
   and cutting files**. The divider's two panels are cut from the two different flaps.
4. **Production Plan:** plan the divider, download both cutting sheets, save the remnants.
5. **Discover Designs** again: the cut flaps are refused, and their remnants are offered as new stock.

This exact sequence runs automatically in `frontend/e2e/demo-flow.spec.ts`.

### Optional: turn on AI discovery
1. Copy `.env.example` to `.env` (gitignored) and add `GEMINI_API_KEY` and, for the fallback, `GROQ_API_KEY`.
2. Confirm in each provider's console that the account is on the free tier, then set
   `OFFCUT_AI_GEMINI_ACCOUNT_TIER=free` and `OFFCUT_AI_GROQ_ACCOUNT_TIER=free`. Offcut has no paid mode.
3. Start the engine with those variables in its environment plus `OFFCUT_AI_APP_LIVE=1` (nothing loads `.env`
   automatically). Approve runs either per exact request (`OFFCUT_AI_APPROVED_SHA256`, the hash the page shows) or, for a
   local demo, with `OFFCUT_AI_APPROVAL=page`, where the tick on the page is the approval.

Never set `OFFCUT_AI_APP_LIVE` on a public deployment. Live runs are accepted only from the same machine.

## Where AI fits, and where it does not
- **AI proposes; the deterministic engine decides.** An AI reply goes through the same compiler, placer and validator as
  a pasted proposal. The pieces the model says it used are compared with the pieces the layout actually used.
- **Guard rails:** off by default, free tier only (Gemini first, Groq as fallback), one run at a time, a daily limit, a
  usage ledger, and every run recorded in `submission/ai-runs/`. Photos are never sent.
- **Honest record so far:** no AI-produced design has been verified yet. The 2026-12-03 call was cut off at its token
  limit. In the in-app run of 2026-12-04 18:41 UTC, Gemini answered HTTP 503 (temporarily unavailable) and the Groq
  fallback answered HTTP 403 because Groq's front end refused the adapter's default User-Agent (fixed since, see
  `backend/tests/test_groq_user_agent.py`), so no design came back
  ([run record](submission/ai-runs/2026-12-04T18-41-27Z-ed50e1d7cc6b.router.json)).
- Sample proposals in this repository were written during development with the Kiro coding assistant. They are not output
  of the app.

## What is verified
Each result gets exactly one stage, decided in one place: **Rejected, Compiled, Parts fit stock, Layout verified,
Joints verified (each joint on its own)**. Every result lists what was **not** checked. "Joints verified" means each
declared joint passed its own check; it does not mean the object can be assembled in some order or that it is strong.

A product that mixes materials or thicknesses is **refused**, because no joining method between different materials has
been validated.

## Tests
Run on 2026-12-04. Details: [`submission/evidence/TEST_RESULTS.md`](submission/evidence/TEST_RESULTS.md).

| Suite | Command | Result |
|---|---|---|
| Backend, fabrication, geometry | `python -m pytest fabrication/test_parts.py fabrication/test_integration.py backend/tests geometry_check/test_geometry.py -q` | 1268 passed, 48 skipped (opt-in randomised audit) |
| Frontend unit and component | `cd frontend && pnpm test` | 776 passed |
| Type check | `cd frontend && pnpm typecheck` | clean |
| Production build | `cd frontend && pnpm build` | succeeded |
| Browser (real engine, real IndexedDB) | `cd frontend && pnpm exec playwright install chromium && node scripts/e2e.mjs` | 66 passed |
| Mutation checks | `python submission/capture/mutation_check_allocation.py`, `python submission/capture/mutation_check_geometry.py` | 11 of 11 and 14 of 14 injected faults caught (2026-12-03) |

No test calls an AI provider.

## How Kiro was used
Built in **Kiro IDE**. Everything below is committed under [`.kiro/`](.kiro/README.md) at the repository root.

| Kiro feature | In this repository | What it changed |
|---|---|---|
| **Spec-driven development** | `.kiro/specs/`: 12 specs, each with requirements, design and tasks | The compiler, verification ladder, allocation and remnant lineage were specified before code; specs were then updated to what actually passed. Audits and fixes ran as conversational sessions against them |
| **Steering** | `.kiro/steering/`: 7 files (5 always on, 2 by file match) | `provenance.md` blocks AI labels without a recorded call and any physical claim; `testing-requirements.md` blocks quoting a test count that was not run |
| **Agent hooks** | `.kiro/hooks/`: tests and type check on save, a guard before edits to `fabrication/parts.py` | Regressions surfaced on every save; the guard protects the geometry source of truth |
| **Custom agent** | `.kiro/agents/claims-auditor.md` (read-only) | Audits every public claim against code, tests and evidence; its report corrected these documents before submission |
| **Property-based testing** | Hypothesis in `backend/tests/test_allocation_properties.py` | Random inputs against allocation invariants, beside an independent geometry oracle and mutation checks |
| **MCP, Kiro powers** | Not used | |

Full write-up: [`submission/KIRO_USAGE.md`](submission/KIRO_USAGE.md).

## Architecture
```
frontend/   Next.js 15, React 19, TypeScript   UI, IndexedDB storage (scraps, remnants, cuts, projects), SVG viewers
backend/    Python 3.12, Starlette, Shapely    stateless engine: compile, validate, place, allocate, check, SVG, gated AI routes
fabrication/                                   fixed phone-stand geometry and its SVG exporter
geometry_check/                                an independent geometry checker
submission/                                    claims, evidence, demo and competition documents
.kiro/                                         specs, steering, hooks and the custom agent
```
Units are millimetres everywhere. The engine is stateless. Bounding boxes are never used for placement. Limits: 50 stock
pieces and 4 products per plan, 200 outline points, 20 excluded regions.

**Deployment.** `render.yaml` describes the engine as a Render web service (root `requirements.txt`, runtime packages only).
Build the web app with `cd frontend && pnpm build && pnpm start` and set `OFFCUT_API_URL` to the engine before building.
No hosted instance has been verified yet.

## Known limitations
- Nothing has been built, cut or measured; no claim about strength, stability, real slot fit or assembly order.
- One product uses one material and thickness; mixed materials are refused.
- No AI-produced design has been verified yet.
- Allocation is a first-fit heuristic, not an optimiser.
- Remnant sizes are derived from the planned layout, not measured. Outlines are typed; there is no photo tracing.
- Flat 2.5D slotted parts only. Data lives in one browser; no accounts or sync.
- Workspace and Projects (the first version) count material by each scrap's own quantity and do not read the production
  cut ledger.

Every claim with its evidence: [`submission/CLAIMS_AND_LIMITATIONS.md`](submission/CLAIMS_AND_LIMITATIONS.md).

## License
[MIT](LICENSE)
