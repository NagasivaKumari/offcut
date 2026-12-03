# Spec reconciliation: compiler and proposal evaluation

Date: 2026-12-01. Status: **decisions approved 2026-12-01** (section 6). The consolidated specification is
`.kiro/specs/proposal-pipeline/` and is authoritative. No source specification was deleted: `design-compiler/` carries a
"superseded" banner, and `proposal-compiler/` and `proposal-evaluation/` carry an "amended" note. Their original rows are
unchanged.

## 1. Sources

| Tag | Path | Written | Status |
|---|---|---|---|
| **A** | `.kiro/specs/design-compiler/` (requirements, design, tasks) | 2026-11-30 12:24, another Kiro session | Proposed, awaiting approval. **Nothing implemented.** |
| **B1** | `.kiro/specs/proposal-compiler/` | 2026-11-30, this session | Implemented. `backend/tests/test_proposals.py`, 20 tests |
| **B2** | `.kiro/specs/proposal-evaluation/` | 2026-11-30, this session | Implemented. `test_proposal_api.py` 22, Vitest 20, Playwright 3 |
| **C** | `docs/ai-discovery-architecture.md` sections 4 to 10 | 2026-11-30 | Design document. A derives from it |
| **D** | `.kiro/specs/offcut/` | 2026-11-22 | Marked "future, not implemented". An older adaptive phone-stand generator. Not part of this consolidation; archive it when the consolidation is approved |

A and B both name their schema `flat-sheet/1`. They are different formats. That is the main conflict.

## 2. Differences and decisions

"v2" below means the consolidated schema `flat-sheet/2`. B's shipped format stays `flat-sheet/1`, frozen.

| # | Topic | A (unimplemented) | B (implemented) | Decision in the consolidated spec |
|---|---|---|---|---|
| 1 | Schema name | `flat-sheet/1` | `flat-sheet/1` | Conflict. B's stays `flat-sheet/1` (shipped, tested). The merged format is `flat-sheet/2`. v1 proposals are lowered into v2 and must compile identically |
| 2 | Part shape | Polygon outline, 3 to 200 vertices | Rectangle only | v2 uses polygons. **B cannot express the phone stand** (its side panel has six vertices), so B cannot satisfy A's regression criteria A1 and A2 |
| 3 | Thickness | Taken from the request or stock group. The proposal cannot choose it | Declared in the proposal, then checked against material | v2 takes thickness from the stock group the proposal targets. Reason: the thickness is a measured fact about the user's stock, not a design choice, and the AI should not be able to invent it |
| 4 | Slot width | Literal `"T"`, compiled to T + clearance | Number, tolerance 0.1 mm | v2 literal `"T"`. v1 keeps its numeric check |
| 5 | Clearance | Request setting, default 0.2 mm, labelled an assumption | Constant 0.2 mm | Request setting. A measured value from a fit test replaces the default |
| 6 | Slot checks | Mouth on the part boundary, inside the outline, shallower than the part, no overlap | Width, depth (2T to half height), end margin (max(2T, 5 mm)), spacing (2T) | **Union.** A and B each miss checks the other has |
| 7 | Part checks | Simple polygon, solid is one piece, minimum feature width | Size range 10 to 600 mm | Union. Size range widened to 2000 mm to match stock limits |
| 8 | Limits | 12 types, quantity 20, 64 instances, 2000 mm | 12 types, quantity 40, 40 pieces, 600 mm | A's limits for v2. v1 keeps its own |
| 9 | Assembly collision | Planned (phase 2b): exact volume by integration, joint engagement, connectivity, object-fit | Implemented: clipping-based 2.5D overlap test, proximity connectivity, no declared joints | Keep B's as the interim C5 and C7. Add A's declared joints (C6), exact volume with analytic tests, and object-fit (C8). **B reports overlap extents, not volumes, and has not been checked against analytic volumes.** That is a gap |
| 10 | Result stages | `rejected`, `parts_compiled`, `parts_fit`, `assembly_checked`, `makeable`, plus `checks_run` and `checks_not_run` | `accepted` or `rejected` at stage `schema`, `compile` or `material` | **Adopt A's vocabulary.** It is more honest. B's "Accepted" means compiled, fits, and collision and connectivity passed, so it maps to `assembly_checked`. It is not `makeable`, because joint engagement and object-fit are not checked yet. The UI badge must be renamed |
| 11 | Rejection record | `{code, check C1 to C9, path, message, measured, limit, unit}` | `{code, severity, message, part_id, data}` | A's record plus `severity`. B's `data` keys map to `measured` and `limit` |
| 12 | Design ID | `imported:` + 16 hex of SHA-256 over proposal, T and clearance | `proposal:` + 16 hex of SHA-256 over the proposal | `imported:` and include T and clearance in the hash. Cost: fixture, tests and e2e regex change. Stored data impact is nil, because only the last check is stored and it is replaced on the next check |
| 13 | Provenance | `source: "imported"` or `"builtin"` on design responses | `provenance` object on the evaluation response only | Both. `source` on every design response. A `provenance` object on evaluation and discovery responses |
| 14 | API | `POST /proposals/compile` (one proposal, T, settings, optional materials), `GET /proposals/samples` | `POST /proposals/evaluate` (batch), `POST /proposals/prompt`; plan endpoints accept `proposal` | Keep all. `compile` is the pure single-proposal function, `evaluate` is a batch of compile plus the material stage, and samples are served by the backend |
| 15 | Samples | Backend `proposal_samples/`, with a wrapper note, one deliberately infeasible, and the phone stand re-expressed | Frontend `demo-scenario.json`, seven samples, two deliberately infeasible, plus a demo inventory | Move the proposals to the backend with A's wrapper. Each deliberately infeasible sample names its expected code. Drop "exactly one". Keep the demo inventory |
| 16 | Sample wording | "Written by Offcut developers. **Not produced by any AI or provider.**" | "Written during development with the Kiro coding assistant. No AI service is called from the app" | **B's wording. A's is inaccurate:** the samples were written by an AI assistant. I made the same mistake in B and corrected it on 2026-12-01 |
| 17 | Intent metadata | `purpose`, `use_context`, `function`, `assumptions`, `assembly_steps` in the schema | `summary`, optional `rationale` | A's. They are needed for the use-signature grouping in C section 7 |
| 18 | Grain direction | `grain` maps to `flute_axis` | None | A's |
| 19 | Functional checks | `object_fits` box | None | A's, under C8 |
| 20 | Phone-stand regression | Vertex-equal re-expression and identical placement (A1, A2) | Existing golden test only | A's, once polygons exist |
| 21 | No-provider guarantee | Subprocess test that `google.genai` and `httpx` are not imported | Source scan for network client imports | Both |
| 22 | Frontend | Out of scope | Implemented | Keep B's, with the stage badge change |
| 23 | Contradiction inside A | `material.nominal_thickness_mm` in the schema, but thickness "is not the proposal's choice" | | Replace with a `stock_group` reference. The server substitutes the group's measured thickness |

## 3. What each side gets wrong or lacks

**A lacks:** any implementation or test; slot end margins and slot spacing; a batch evaluation path; a UI; a prompt exporter; its sample label is inaccurate (row 16).

**B lacks:** polygon parts; the phone stand; thickness as a measured fact; declared joints and joint-engagement checks; the stage vocabulary; JSON-pointer paths; measured and limit fields; a hash that includes thickness and clearance; exact-volume verification of the assembly check; `source` on built-in designs.

**B's UI says "Accepted".** Under A's stricter vocabulary that overstates (row 10).

## 4. Migration plan (additive, tested)

1. Add v2 beside v1. Do not edit v1 behaviour.
2. Write a v1-to-v2 lowering function. Test that every v1 sample and test proposal compiles to the same parts, cutouts, assembly and placement through v2 (vertex equal).
3. Rename IDs and the stage badge in one change, updating fixtures and tests together.
4. After the equivalence tests pass, keep v1 accepted at the API with a deprecation note. Remove nothing.

## 5. Decisions for you

1. Accept the `flat-sheet/2` naming, with v1 frozen?
2. Accept the stage vocabulary change (the UI will say "Assembly checked", not "Accepted")?
3. Accept the ID prefix and hash change?
4. After you approve, mark `.kiro/specs/design-compiler/` as superseded by a header line pointing to `proposal-pipeline`, and keep it. I will not delete it.

## 6. Resolution (2026-12-01)

| Decision | Outcome |
|---|---|
| 1. `flat-sheet/2` naming, v1 frozen, tested v1→v2 conversion | Approved. The conversion and its equivalence tests are W1c and are **not built yet** |
| 2. Stage vocabulary | Approved **with a correction.** Not "Assembly checked" until joint engagement and object-fit exist and pass. The ladder is `rejected, compiled, parts_fit_stock, layout_verified, assembly_checked`. Today's top stage is "Layout verified". `makeable` was dropped. **Row 10 is resolved this way, not as A proposed** |
| 3. Record format (row 11) | Implemented in W1a for v1 findings |
| 4. ID prefix and hash (row 12) | Implemented: `imported:` + 16 hex over the proposal, the clearance and an ID version |
| 5. Provenance (row 13) | `source` on every design response and on every evaluation result. The provider kind is still absent |
| 6. Sample wording (row 16) | The wording in B is canonical. A's "not produced by any AI" is inaccurate and is not used |
| 7. Not deleting anything | Done |

Not done by W1a, and still open from the table in section 2: polygons and the phone stand in the compiler (rows 2, 20), thickness
from the stock group (3), literal `"T"` slots (4), request-level clearance (5), the union of slot and part checks in v2 (6, 7),
limits (8), exact assembly volumes and joints (9), backend samples and `compile` endpoint (14, 15), intent metadata, grain and
functional checks (17 to 19), the no-provider subprocess test (21).
