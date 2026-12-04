# Offcut: submission package

Start the application (repository root): `start_servers.bat`, or `node scripts\dev.mjs`. Engine on
http://localhost:8000, web app on http://localhost:3000. Requirements: Python 3.12 with `pip install -r
backend/requirements.txt`, Node and `pnpm install` in `frontend/`. Use pnpm, not npm.

Try it: follow the three-minute tour in the repository README (two 140 x 70 mm flaps, `demo/divider-only.json`, one product
cut from both, its cutting sheets, its remnants reused). The same sequence runs automatically in `frontend/e2e/demo-flow.spec.ts`.

| File | Contents |
|---|---|
| `PROJECT_DESCRIPTION.md` | Problem, what Offcut does, where AI fits (optional, gated, never the judge), differentiation |
| `ARCHITECTURE.md` | Components, schema, verification, limitations |
| `DEMO_SCRIPT.md` | Timed script under 3 minutes |
| `KIRO_USAGE.md` | How Kiro was used (with a section for you to complete) |
| `CLAIMS_AND_LIMITATIONS.md` | Every claim with implemented, tested, demonstrated status, and known failures |
| `evidence/` | Test results, screenshots, downloaded SVG, journey log, rejected example |
| `capture/capture-journey.mjs` | Script that reproduces the evidence against the running app |

Physical prototype: **not built.** See `prototype/pen-brush-divider/README.md` and `physical-test-log.md`.

## Competition preparation (2026-12-03)
| File | Contents |
|---|---|
| `PROJECT_DESCRIPTION.md` | Devpost text description |
| `DEMO_SCRIPT.md` | Timed demo script under 3 minutes, using the real app |
| `demo/` | `divider-only.json` (the video's proposal), `scrap-inputs.txt` and `three-proposals.json` (the irregular-geometry extra), `build_demo_proposals.py`, `rehearse-demo.mjs`, `rehearsal/` (screenshots and log from 2026-12-03) |
| `KIRO_USAGE.md` | Kiro usage write-up with parts for you to complete |
| `PRE_EXISTING_WORK.md` | Pre-existing work disclosure draft with dates for you to confirm |
| `backup-before-m4-2026-12-03/` | Copies of documents as they were before this preparation |

Private preparation notes (rules check, checklists, judge review, deployment and student notes, social drafts) are kept locally and are not part of the published repository.
