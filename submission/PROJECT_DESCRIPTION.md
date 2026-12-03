# Offcut: project description (for the Devpost "text description" field)

**Useful designs. Unexpected second lives.** Category: Frankenstein.

## The problem
Workshops, schools and makers accumulate offcuts of cardboard, foam board, plywood and acrylic. Most are thrown away,
because every project starts from a design and only then looks for material. A design found online or suggested by a
chat assistant does not know the size, thickness, holes or damage of the piece on your table. Whether its parts fit that
piece, how to cut it, and what is left afterwards are all left to guesswork. Cutting a wrong layout wastes the very
material the project was meant to save.

## What Offcut does
Offcut starts from the material you have and answers four questions in one workflow:
1. **What exactly do I have?** You enter a scrap as measured data: category, thickness, and an outline of any shape,
   with holes, damaged regions and grain direction. Invalid shapes (a self-crossing outline, a hole that bridges a
   notch) are refused with the reason and the fix. The geometry check was tested against 253 cases from an independent
   Shapely oracle.
2. **Does this design fit it?** A proposal arrives as data (`flat-sheet/2`). A deterministic compiler checks the parts,
   slots, collisions in the assembled object and each declared joint on its own. A separate validator recomputes the
   cut layout from the output coordinates. The result carries a label from a fixed ladder (Rejected, Compiled, Parts fit
   stock, Layout verified, Joints verified) and a list of what was **not** checked.
3. **How do I use the material across several products?** Production Plan places one to four verified products on
   shared stock without using any material twice, on the real outline and clear of holes and damage. An independent
   checker (A1 to A9) recomputes every number from the plan's coordinates.
4. **What is left, and can it be used again?** Each plan can save its leftover regions as remnant records with parent
   lineage. A saved remnant becomes stock for the next plan with its real outline. A plan's consumed piece is never
   offered again, and a scrap that saved plans depend on cannot be deleted or have its dimensions changed.

**The central differentiator: Offcut does not merely suggest what to make from waste. It checks whether proposed designs
fit the actual available material, tracks what remains, and lets those remnants become stock for subsequent products.**

## Why the combination matters (Frankenstein)
Four things that are usually separate tools sit in one loop: computational geometry (Shapely polygons, exact
containment and clearance), material intelligence (category, thickness, grain, usable area), digital fabrication output
(full-scale SVG cutting sheets in millimetres, generated only for verified layouts) and a feasibility check that does
not trust the proposer. The loop closes because a plan's output, the remnant, is the next plan's input.

## Where AI fits, stated precisely
**The app calls no AI service and needs no API key.** Proposals are data. They can come from a person, a script or an
assistant the user chooses; Offcut labels them "imported" and never as Offcut-generated. The sample proposals bundled
with the repository were written during development with the Kiro coding assistant. They are not output of the app.
Kiro was used to build the software (specs, steering, hooks, agent-assisted implementation and testing; see
`KIRO_USAGE.md`). In-app AI discovery is **not implemented**. One experimental call to an external model was made from
a development script on 2026-12-03; its reply was cut off at the token limit and produced no proposal (record:
`submission/ai-runs/`). It is not part of the app and no further calls were made.

## How it is verified
Backend 999 passed and 48 skipped (the opt-in randomised audit), Vitest 711 passed, typecheck clean, Playwright 46
passed against the real engine and real IndexedDB (all run on 2026-12-03). Mutation checks: 11 of 11 injected faults in
the allocation engine and checker and 14 of 14 in the geometry validation were caught by the tests. These show the
software does what its tests say. They are not physical evidence.

## Limitations (all disclosed in the app and in `CLAIMS_AND_LIMITATIONS.md`)
- **Nothing has been built or cut.** No physical prototype exists. There is no claim about strength, stability, slot
  fit in the real world or that an object can be assembled in some order.
- Allocation is a heuristic (first-fit, chosen product order, up to 24 orders tried). It is **not** claimed optimal.
- Remnant shapes are **derived from the planned cut layout, not measured**. No feature records a real measurement yet.
- Scrap outlines are typed as points. There is no photo tracing.
- The engine cannot tell a hole from damage (both are excluded material), and the form, not the engine, checks that
  damage lies inside the outline.
- Flat 2.5D parts only: slotted sheet parts with one thickness. No curves, bends, hinges or fasteners.
- Data lives in one browser (IndexedDB). No accounts, no sync.
- No user study, adoption figure or environmental measurement exists, and none is claimed.

## Prior art
Offcut is not the first system to place designs on scraps (for example Fabricaide, CHI 2021, as cited in the repository's notes and not re-checked during submission preparation) and its placement is not
new. The combination described above (any proposal accepted only after independent checks, a label ladder that never
claims more than was checked, and remnants that feed later plans with lineage) was not found in a limited search
recorded in `docs/ai-discovery-architecture.md`. That is an absence of evidence from a limited search. It is not a claim of uniqueness.
