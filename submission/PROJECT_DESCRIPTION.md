# Offcut: project description (for the Devpost "text description" field)

**Useful designs. Unexpected second lives.** Category: Frankenstein.

## The problem
Workshops, schools and makers accumulate offcuts of cardboard, foam board, plywood and acrylic. Most are thrown away,
because every project starts from a design and only then looks for material. A design found online or suggested by a
chat assistant does not know the size, thickness, holes or damage of the pieces on your table. Whether its parts fit,
how to cut them, and what is left afterwards are left to guesswork.

## What Offcut does
Offcut starts from the material you have and answers five questions in one workflow:
1. **What exactly do I have?** Each scrap is measured data: category, thickness, and an outline of any shape, with holes,
   damaged regions and grain direction. Invalid shapes are refused with the reason. Discover Designs, Check Proposals and
   Production Plan work on the same list of physical pieces: each piece of a scrap and each saved remnant, never a piece
   that a saved plan has already cut.
2. **What could I make from these pieces?** Discover Designs takes several chosen pieces, including saved remnants,
   reports what is known and unknown about them, and can ask a free-tier AI model for up to three product ideas. That
   step is off by default and needs the operator's setup and approval of the exact request; otherwise nothing is sent and
   nothing is shown. Proposals can also be pasted in as data (`flat-sheet/2`).
3. **Does it really fit?** A deterministic compiler checks parts, slots, collisions in the assembled object and each
   declared joint on its own. The placer puts each component on exactly one piece; a part may name the pieces it must be
   cut from. A separate validator recomputes containment, overlap, clearance, completeness and the source of every part
   from the output coordinates. The result gets a label from a fixed ladder (Rejected, Compiled, Parts fit stock, Layout
   verified, Joints verified) and a list of what was **not** checked. One product may use several pieces of one material
   and thickness. A product that mixes materials is refused, because no joint between different materials is validated.
4. **How do I cut it?** Production Plan places one to four verified products on shared stock without using any material
   twice, and an independent checker (A1 to A9) recomputes the plan. Full-scale SVG cutting sheets, one per piece, are
   produced only for verified layouts.
5. **What is left, and can it be used again?** A plan saves its leftover regions as remnants with their parent chain.
   A remnant is stock for the next discovery and plan, always labelled as derived from the cut layout, not measured.

**The central differentiator: Offcut does not merely suggest what to make from waste. It checks whether a product fits the
actual pieces, shows which piece each component comes from, tracks what remains, and lets those remnants become stock
for the next product.**

## Why the combination matters (Frankenstein)
Four things that are usually separate tools sit in one loop: computational geometry (Shapely polygons, exact containment
and clearance), material intelligence (category, thickness, grain, usable area, measurement provenance), digital
fabrication output (millimetre SVG cutting sheets, only for verified layouts) and a feasibility check that does not trust
the proposer, human or AI. The loop closes because a plan's output, the remnant, is the next product's input.

## Where AI fits, stated precisely
- AI may propose; only the deterministic engine decides. An AI reply goes through the same compiler, placer and validator as
  a pasted proposal, and the pieces the model names are compared with the pieces the layout actually used.
- Live AI is gated: free-only routing in the configured order (the example configuration asks Gemini, then Groq), the
  owner's attestation of the free tier, one approval hash per exact request, a usage ledger and a daily limit. The engine's
  material records have no image field, so photos are never sent. Core features work without any key.
- **No AI-produced design has been verified.** One development-script call on 2026-12-03 returned but was cut off at its
  token limit and produced no proposal (`submission/ai-runs/`). One live attempt on 2026-12-04 left a reservation in the
  local usage ledger (not published) and no reply.
- The sample proposals bundled with the repository were written during development with the Kiro coding assistant. They
  are not output of the app. Kiro was used to build the software (see `KIRO_USAGE.md`).

## How it is verified (run on 2026-12-04)
Backend 1268 passed and 48 skipped (an opt-in randomised audit), Vitest 776 passed, typecheck clean, production build
succeeded, Playwright 66 passed against the real engine and real IndexedDB. The browser suite includes the whole loop for
one product cut from two pieces: add scraps, choose pieces, verify the product with each component on its own piece,
refuse a mixed-material variant, plan it, download both cutting sheets, save the remnants, and find the cut pieces gone
and the remnants offered in the next discovery. These show the software does what its tests say. They are not physical
evidence.

## Limitations (all disclosed in the app and in `CLAIMS_AND_LIMITATIONS.md`)
- **Nothing has been built or cut.** No claim about strength, stability, real slot fit, or an assembly order.
- One product uses one material and thickness. Mixed materials are refused, not approximated.
- No AI-produced design has been verified; live AI needs operator setup and per-request approval.
- Allocation is a heuristic (first-fit over product orders). It is **not** claimed optimal.
- Remnant shapes are **derived from the planned cut layout, not measured**.
- Scrap outlines are typed as points. There is no photo tracing. Holes and damage are both treated as excluded material.
- Flat 2.5D parts only. Data lives in one browser. No user study, adoption figure or waste measurement exists.

## Prior art
Offcut is not the first system to place designs on scraps (for example Fabricaide, CHI 2021, as cited in the repository's
notes and not re-checked during submission preparation) and its placement is not new. The combination above was not found
in a limited search recorded in `docs/ai-discovery-architecture.md`. That is not a claim of uniqueness.
