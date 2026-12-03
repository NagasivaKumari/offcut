# Design compiler (`flat-sheet/1`): requirements and acceptance criteria

> **SUPERSEDED on 2026-12-01 by `.kiro/specs/proposal-pipeline/`.** Kept unchanged below for traceability. It was never
> implemented. Where it differs from the consolidated specification, `proposal-pipeline` governs. Differences and the reason for
> each are in `docs/spec-reconciliation.md`. Not deleted.

Status: **proposed, awaiting approval.** Nothing here is implemented.
Scope source: `docs/ai-discovery-architecture.md` sections 4–6, approved direction of 2026-11-30.

## Scope

In scope:
- **Phase 2a:** schema validation (C1), part geometry (C2), slots (C3), and envelope fit plus
  placement with independent validation on given materials (C4, C9). Also the phone-stand
  regression, bundled development samples and one API endpoint.
- **Phase 2b** (separate review gate): the 2.5D assembly checks C5–C8 under the assumptions in
  the architecture document, section 6.3.

Out of scope:
- Gemini or any AI provider (no calls, no SDK, no key access);
- new runtime dependencies;
- portfolio optimisation;
- general 3D;
- non-sheet stock;
- frontend pages;
- cutting-sheet download for imported designs (planned for the UI phase).

## Terms

- **Proposal:** a JSON document in the `flat-sheet/1` schema. Its provenance is `imported`:
  someone supplied it, and Offcut does not claim to know who.
- **T:** the measured material thickness the proposal is compiled for. It comes from the request,
  never from the proposal.
- **Slot width:** T + `slot_clearance_mm`. The clearance comes from request settings (default 0.2 mm,
  the phone stand's value, labelled an assumption), never from the proposal.

## Requirements

R1. **Strict schema.** Unknown fields, wrong types and out-of-range values are rejected (C1).
    Limits:
    - 1–12 part types; quantity 1–20 per part; at most 64 instances in total;
    - 3–200 vertices per outline; coordinates 0–2000 mm; at most 8 slots per part;
    - text fields length-limited.

R2. **Thickness is not the proposal's choice.** Slot `width` must be the literal `"T"`. The
    compiled width is measured and equals T + clearance.

R3. **Valid part geometry (C2).** Every outline is a simple polygon with positive area. The
    solid (outline minus slots) is one polygon without holes. No feature is thinner than
    `min_feature_mm` (default T, labelled an assumption).

R4. **Real slots (C3).** Each slot:
    - opens on the outline boundary along its whole mouth;
    - lies inside the outline;
    - is shallower than the part extent in its direction;
    - does not overlap another slot.

R5. **Assembly description is complete and consistent (C1).** There is exactly one placement per
    instance. Its three axes are a permutation of x, y, z. Every joint and placement references
    an existing instance. Instance IDs follow `DesignTemplate.instances()`: `id` for quantity 1,
    `id#1..id#n` otherwise.

R6. **Measurable rejections.** Every failure returns a record with:
    - `code`, `check` (C1–C9) and a JSON-pointer `path`;
    - a plain-language `message`;
    - `measured` and `limit` with units, when a number is involved.

    The compiler collects all failures of a stage before stopping. It never returns prose
    without a code.

R7. **Deterministic and pure.** The same proposal, T and settings give a byte-identical result
    and the same design ID: `imported:` + the first 16 hex characters of the SHA-256 of the
    canonical JSON of the proposal, T and clearance. Proposal key order has no effect. There are
    no file writes, network access, clocks or randomness.

R8. **Independent validation on materials (C4, C9).** When materials are supplied, the compiled
    design is placed with the existing `place_design` and checked by the existing
    `validate_layout`. "Parts fit your scraps" requires placement `status == "complete"`.

R9. **Honest stages.** A result reports exactly one stage, and lists the checks run and not run:

    | Stage | Meaning |
    |---|---|
    | `rejected` | a C1–C3 check failed |
    | `parts_compiled` | C1–C3 passed; assembly not checked (2a) |
    | `parts_fit` | C1–C4 and C9 passed on the supplied materials; assembly not checked (2a) |
    | `assembly_checked` / `makeable` | added in 2b; `makeable` requires C1–C9 |

    No stage before `makeable` may be described as makeable or ready to cut.

R10. **Provenance set by the server.**
     - Compiled proposals report `source: "imported"`. Built-in designs report `source: "builtin"`,
       an additive field on existing v2 design responses.
     - A `provenance`, `source` or `model` field inside a proposal is rejected as unknown (C1).
     - Nothing is labelled AI, Gemini or with a model name.

R11. **Phone-stand regression.** The bundled phone-stand sample compiles into parts, cutouts,
     assembly and placement identical to the built-in `PHONE_STAND`. The existing golden test
     stays unchanged and passing.

R12. **Development samples.** Samples are bundled under `backend/offcut/proposal_samples/`.
     - Each file states it was written by Offcut developers during development.
     - Exactly one sample is deliberately infeasible, says so, and names the rejection code it
       must produce.
     - Samples are listed by `GET /api/v2/proposals/samples` with that note.
     - They are never presented as provider output.

R13. **API safety.**
     - `POST /api/v2/proposals/compile` returns 400 for a body that isn't JSON, 413 for a body
       over 256 KB, and 422 for an envelope error (missing `proposal`, invalid `thickness_mm`,
       settings or materials) with `{"detail": [...]}`.
     - A proposal that fails compilation is a valid request with a negative result: 200 with
       `stage: "rejected"`.
     - No stack traces. Compilation runs in the thread pool.

R14. **No regressions.** The v1 endpoints are unchanged. Existing v2 responses change only by the
     additive `source` field.

## Acceptance criteria (Phase 2a)

Each criterion is an automated test unless marked *doc*.

| ID | Criterion |
|---|---|
| A1 | The phone-stand sample compiles to `parts_compiled`. For S1, S2, B1 and K1, the perimeters and cutouts equal `fabrication/parts.py` vertex for vertex (abs. difference ≤ 1e-9 mm). Assembly placements equal `_phone_stand_assembly()`. Solid areas equal those of `fabrication/parts.py` |
| A2 | Placing the compiled phone stand and `PHONE_STAND` on 300 × 200 × 4 mm gives identical `placed` lists (IDs, rotations, coordinates) and both reach `status == "complete"` |
| A3 | `test_phone_stand_golden.py` passes unmodified |
| A4 | Each rejection code in `design.md` §3 has at least one test built from a real polygon. The test asserts the code, `check`, `path`, and `measured`/`limit` where defined. Examples: a self-crossing outline; a 1 mm tab with T = 4 (FEATURE_TOO_THIN, measured width ≈ 1 mm); a slot deeper than the part (measured depth vs extent); a slot whose mouth is not on the boundary |
| A5 | A slot `width` other than `"T"` is rejected. For T = 3.0 and clearance 0.25, the measured compiled slot width is 3.25 mm |
| A6 | Determinism: compiling the same proposal twice, and with shuffled key order, gives byte-identical JSON and the same `design_id`. Changing T changes the ID |
| A7 | Provenance: the response has `source: "imported"`. A proposal containing `provenance`, `source` or `model` is rejected (C1). `GET /api/v2/designs` reports `source: "builtin"` for every built-in design |
| A8 | C9: with a scrap too small, the result is `stage: "parts_compiled"` plus a `PLACEMENT_INCOMPLETE` finding listing the unplaced instance IDs. It is never `parts_fit` |
| A9 | Limits: 13 part types, 201 vertices, a coordinate of 2001 mm, and 65 instances are each rejected with C1 and a path. A 300 KB body returns 413. Non-JSON returns 400. No response contains "Traceback" |
| A10 | The deliberately infeasible sample produces exactly the code its file names; every other sample compiles |
| A11 | No provider code: importing the compiler leaves `google.genai` and `httpx` absent from `sys.modules` (test run in a subprocess) |
| A12 | Full regression: 176 baseline, all backend, Vitest, `tsc`, `next build` and Playwright pass. Counts are reported from the run |
| A13 | *doc*: `docs/audit-and-plan.md` changelog entry. The architecture document's status table marks the compiler C1–C4 + C9 implemented and C5–C8 planned |

## Acceptance criteria (Phase 2b, separate gate)

| ID | Criterion |
|---|---|
| B1 | The phone stand passes C5–C8 |
| B2 | Moving S2 by −2 mm along z (into B1's end tab) fails C5 with `measured` equal to the hand-computed shared volume within 1e-6 mm³ |
| B3 | The exact perpendicular-volume method equals an analytic value for crossing rectangular boards (T × T × overlap length) and for a trapezoidal part (piecewise-linear slices) |
| B4 | A slot interlock with the rail moved out of its slot fails C6. A part touching nothing fails C7 |
| B5 | An `object_fits` box intersecting a part fails C8 with the measured volume; a floating box fails C8 as unsupported |
| B6 | Only after B1–B5 pass does any result reach `makeable` |
