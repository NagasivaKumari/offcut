# Proposal pipeline: consolidated requirements

Status: **approved 2026-12-01.** W1a and W1b implemented; W1c implemented and under review. This is the authoritative specification for the proposal schema, compiler,
verification stages, evaluation, provenance and reporting. W1a is implemented (see tasks). Everything marked Planned is
designed, not built.

The earlier specifications are kept for traceability and are not deleted:
- `design-compiler/` is **superseded** by this document (it was never implemented).
- `proposal-compiler/` and `proposal-evaluation/` describe the shipped, **frozen v1** (`flat-sheet/1`) and still govern its
  behaviour, with one amendment: since W1a the word "accepted" in them means the stage `layout_verified`.

Differences and decisions: `docs/spec-reconciliation.md`. Target architecture: `docs/target-architecture.md`.

Pipeline: **proposal (any source) → schema → compile → assembly check → fit to stock and independent layout validation → report.**

Source tags: A = `design-compiler`, B = `proposal-compiler` and `proposal-evaluation`, N = new in this consolidation.
Status values: Implemented, Partial, Planned.

## Decisions (2026-12-01)

1. `flat-sheet/2` is the consolidated schema. `flat-sheet/1` is frozen. A tested v1-to-v2 conversion is required.
2. W1a is approved with a correction: **nothing is labelled "Assembly checked" until joint engagement (C6) and object-fit (C8)
   exist and pass.** The current top stage is "Layout verified". Stage transitions are explicit, provenance is set by the server,
   findings are structured records, and design IDs are namespaced and deterministic.
3. Pinning `google-genai` is approved **for later**. It is not an authorisation for a provider call and is not pinned yet.
4. The judge-facing demo uses a **recorded genuine paid-tier Gemini response, replayed through the real application and labelled
   as a replay.** No fake AI samples, no claim of live generation, no public unrestricted generation endpoint.
5. The pen-and-brush divider prototype starts from the engine's own generated cutting sheet after it passes dimensional and
   geometry checks (done: `prototype/pen-brush-divider/`). No separately designed substitute.
6. The target architecture for material lineage, multi-product allocation, quantity bounds and end-to-end irregular geometry is
   kept in full in `docs/target-architecture.md`.
7. The first provider call needs a separate approval after review of the exact model ID, prompt, schema, payload, token limits,
   estimated cost, provider settings and spend controls.
8. No commit or push. No destructive cleanup of either compiler specification.

## Verification stages (E)

A fixed ladder. A rung needs specific checks to have **passed**, and is reachable only from the rung below. A check that did not
run does not count. Implemented in `backend/offcut/stages.py`.

| Stage | Label shown | Requires | Meaning |
|---|---|---|---|
| `rejected` | Rejected | none passed | A check failed before the parts compiled |
| `compiled` | Compiled | C1, C2, C3 | Valid parts, slots and placements. Nothing beyond that |
| `parts_fit_stock` | Parts fit stock | C4, C9 | Every part fits the stock and the independent validator confirmed a complete cut layout |
| `layout_verified` | **Layout verified** | C5, C7 | The assembled pieces share no volume and form one connected object. **Highest stage reachable today** |
| `assembly_checked` | Assembly checked | C6, C8 | Declared joints engage and the functional box fits. **Unreachable: C6 and C8 do not exist** |

`makeable` is not a stage. Reaching `assembly_checked` is the strongest statement the engine will ever make, and it still does not
mean a person can assemble the object or that it is strong. A response that claims `assembly_checked` is refused by the client guard.

## Schema (S)

| # | Requirement | Src | Status |
|---|---|---|---|
| S1 | v1 (`flat-sheet/1`, rectangles, numeric thickness) stays accepted and unchanged. v2 (`flat-sheet/2`) adds polygon outlines, a `stock_group` reference instead of thickness, literal `"T"` slot width, declared joints, `holes`, `grain`, intent metadata and functional checks | A, B, N | v1 Implemented. v2 Implemented in the compiler (polygons, stock group, `"T"` slots, `grain`, intent text); `joints`, `holes` and `functional_checks` are refused until C6 and C8 exist. Accepted by the API since W1c |
| S2 | Strict parsing: unknown fields, wrong types, non-finite numbers and control characters are rejected. v2 limits: 12 part types, quantity 20, 64 instances, 200 vertices, 2000 mm, 8 slots per part, bounded text | A, B | v1 Implemented (own limits). v2 Implemented |
| S3 | A proposal cannot contain `source`, `provenance`, `model` or (v2) thickness. Unknown fields are rejected | A, B | v1 and v2 Implemented (tested for `source`, `provenance`, `model`, `kind`; v2 also refuses `thickness_mm`) |
| S4 | v1 proposals are lowered to v2 by a tested function and compile identically (vertex-equal parts, same assembly, same placement) | N | Implemented (`proposal_migration.py`). Refuses, with the reason, anything v2 cannot cut identically |

## Compiler (C)

| # | Requirement | Src | Status |
|---|---|---|---|
| C1 | **Schema and cross-field consistency**: unique part IDs, one placement per instance, axes a permutation of x, y, z | A, B | v1 Implemented |
| C2 | **Part geometry**: simple polygon, positive area, solid is one piece, no feature thinner than `min_feature_mm`, size range | A, B | v1 Partial (size and thickness range only). v2 Implemented (no holes) |
| C3 | **Slots**: mouth on the boundary, inside the part, shallower than the part, no overlap, width T + clearance, depth between 2T and half the extent, end margin max(2T, 5 mm), spacing at least 2T | A, B | v1 Implemented (width, depth, margin, spacing). v2 Implemented (all listed) |
| C4 | **Fit to stock sizes**: every part fits some usable sheet in some rotation, reusing the compatibility engine | A, B | Implemented |
| C5 | **Assembly collision (2.5D)**: no two pieces share volume. Exact for right prisms parallel to coordinate planes. Reports the shared volume in mm³ | A, B | Implemented for v1 and v2 (`assembly.py`): exact shared volume in `measured`, overlap box in `data`. Compared with hand-computed volumes, a point-counting oracle and the earlier clipping method |
| C6 | **Joint engagement**: every declared joint touches, and a slot interlock has the mating part inside the slot | A | Planned |
| C7 | **Connectivity**: one connected object; loose pieces are named | A, B | v1 Implemented (proximity, 0.3 mm) |
| C8 | **Functional checks**: an `object_fits` box lies in open space, does not intersect any part and is supported | A | Planned |
| C9 | **Cut layout and independent validation**: the placer plus validator, with `status == "complete"` required | A, B | Implemented |
| C10 | Every failure of a stage is reported, not only the first. A later stage runs only if the earlier ones passed, and the result says which checks were not run and why | A, B | Implemented (`checks_run`, `checks_not_run`) |
| C11 | Every finding is a record: `code`, `check` (C1 to C9), `severity`, `path` (JSON pointer or null), `message`, `measured`, `limit`, `unit`, `part_id`, and `data` for earlier detail | A, N | Implemented, including C4 (thickness, part size, area, quantity) and C5 (volume). `NO_USABLE_MATERIAL` has no single number |
| C12 | The compiler is a pure function: no network, files, clocks or randomness. Same input gives byte-identical output | A, B | v1 Implemented (determinism tested for IDs; byte-identical output not tested) |

## Stages and reporting (E)

| # | Requirement | Src | Status |
|---|---|---|---|
| E1 | A result reports exactly one stage from the ladder above, the transitions attempted (with the checks each required and which were missing), `checks_run`, `checks_not_run` with reasons, and `failed_checks` | A, N | Implemented |
| E2 | Status follows the stage and nothing else: `verified` only when the stage is `layout_verified` or higher and no check failed. The word "accepted" is not used for a result | N | Implemented. Tests: exhaustive over every subset of implemented checks, none reaches `assembly_checked` |
| E3 | Batch evaluation of at most 10 proposals. Counts (proposed, schema_valid, compiled, verified, per stage, per failure group) are computed from the run, add up, and account for every proposal | B, N | Implemented (the server refuses to return counts that do not add up) |
| E4 | A layout is trusted only after the independent validator recomputes containment, overlap and clearance from output coordinates | architecture | Implemented |
| E5 | Quantity statements use "at least" for validated layouts and "no more than" for area bounds. Never "optimal" | C section 8 | Planned |

## Provenance and identity (V, P)

| # | Requirement | Src | Status |
|---|---|---|---|
| V1 | Server-set `source` on every design response: `builtin` or `imported`. A client cannot set it | A, B | Implemented (registry, generated and imported designs; the client guard requires it) |
| V2 | Evaluation responses carry `provenance.kind = "imported"` and each result `source: "imported"`. `gemini` or a model name appears only with a recorded, authorised provider call (model ID, UTC time, request hash, response hash, usage) | steering | Implemented for `imported`. The provider record type is Planned |
| V3 | A mock, fixture or test double is never reachable at runtime as a provider | steering | Implemented (no provider code exists; source scan test) |
| V4 | Importing the compiler leaves provider SDKs and HTTP clients out of `sys.modules` (subprocess test) | A | Planned |
| V5 | Sample proposals are labelled "written during development with the Kiro coding assistant; no AI service is called from the app". A deliberately infeasible sample says so and names its code | A, B | Implemented in the demo scenario and the prototype package; backend samples endpoint Planned |
| V6 | A recorded replay of a genuine provider response is labelled as a replay: model ID, UTC date of the real call, "recorded, not live" | decision 4 | Planned |
| P1 | `POST /api/v2/proposals/evaluate`: batch, materials, settings, importer's origin note | B | Implemented |
| P2 | `POST /api/v2/proposals/compile`: one proposal, materials (for the stock groups), optional compile options. 400 invalid JSON, 413 over 256 KB, 422 envelope errors; a failing proposal is a 200 with its stage | A | Implemented (W1c). Never reports a stage above `compiled` |
| P3 | `GET /api/v2/proposals/samples` | A | Planned |
| P4 | `POST /api/v2/proposals/prompt`: measurements only, no names, ids or keys | B | Implemented |
| P5 | `/compatibility`, `/placement` and `/sheet.svg` accept an optional `proposal`; the server recompiles it and requires the ID to match. `/sheet.svg` runs the compatibility check first | B | Implemented |
| P6 | Design IDs: `imported:` + 16 hex of SHA-256 over the canonical proposal, the slot clearance and an ID version. Key order does not matter; any compiled number changes the ID | A | Implemented (v1 proposals) |
| P7 | No stack traces. Compilation runs off the event loop | A, B | Implemented |

## Interface (U)

| # | Requirement | Src | Status |
|---|---|---|---|
| U1 | `/proposals`: inventory choice, prompt export, paste or load samples, report, loading, error and empty states | B | Implemented |
| U2 | `/proposals/[id]`: stage and its meaning, what was not checked, layout, assembled view, cutting sheet download, steps and constraints, imported label | B | Implemented |
| U3 | Each card shows its stage label from the server, the rejecting group, the stage reached, every finding with check, location, measured and limit, and "Not checked" with reasons | B, N | Implemented |

## Regression (T)

| # | Requirement | Src | Status |
|---|---|---|---|
| T1 | The phone stand re-expressed in v2 matches `fabrication/parts.py` vertex for vertex (1e-9 mm), the assembly of `_phone_stand_assembly()`, and gives the same placement on 300 × 200 × 4 mm | A | Implemented (`test_phone_stand_v2.py`; five stock cases, not only 300 × 200) |
| T2 | `test_phone_stand_golden.py` and the 176-test baseline pass unmodified | all | Implemented |
| T3 | Validation is never weakened to accept a proposal. Mutation tests: nudging a verified design's slot or placement by 1 mm changes the verdict or a measured value | N | Planned |
| T4 | A prototype's committed cutting sheet equals what the engine produces now, and its geometry is measured independently from the SVG | decision 5 | Implemented for the pen-and-brush divider (15 tests) |

## Acceptance criteria

| ID | Criterion | Status |
|---|---|---|
| AC1 | Every A criterion A1 to A13 and B1 to B6 passes, with the v2 naming | Planned |
| AC2 | S4: every v1 sample and test proposal compiles identically through v2 | Implemented: 12 bundled and test proposals (11 migrate and compile the same way, including one that both reject for a collision; 1 is refused because its 3 mm slot cannot be cut identically) plus 40 random ones |
| AC3 | C5 matches hand-computed volumes: crossing boards T × T × length within 1e-6 mm³; a trapezoid with piecewise-linear slices | Implemented, with concave L cases, a hole and the phone-stand mutations (86.4 and 43.2 mm³) |
| AC4 | T3 mutation tests pass | Partial: code mutations of the assembly geometry (5 of 5 caught, `mutation_check_assembly.py`, run by hand); geometry mutations of the phone-stand assembly (S2 moved 2 mm, B1 moved 1 mm, K1 moved away), each rejected with the hand-computed volume or the loose piece. Whole-compiler mutation testing is W2c |
| AC5 | E3 drop-guard: for any input list of n proposals, the response has exactly n results and the counts add up | Implemented (server raises otherwise; counts test) |
| AC6 | The UI never shows "Accepted" or "Assembly checked" while C6 and C8 do not exist, and lists the checks not run | Implemented (Vitest and Playwright assert the words are absent) |
| AC7 | Counts reported from a full run: 176 baseline, backend, Vitest, `tsc`, build, Playwright | Reported in `docs/audit-and-plan.md` section 11 |
| AC8 | W1a: explicit stage transitions; no stage reachable by skipping a rung; no unimplemented check can be claimed as passed | Implemented (`test_stages.py`) |

## Explicitly not claimed

General 3D collision. Strength, stiffness or stability. That a 0.2 mm clearance suits any real material. That `layout_verified`
means a person can assemble the object. That proposals come from any particular model. That any physical build has happened.
