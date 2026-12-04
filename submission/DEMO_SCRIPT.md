# Demo video script (YouTube, target 2:45, hard limit 3:00)

Rules this video must meet (see `OFFICIAL_RULES_CHECK.md`): under 3 minutes, public on YouTube, shows the project working on
the device it was built for, no copyrighted music or third-party trademarks.

Every click from 0:12 to 2:20 is rehearsed by `frontend/e2e/demo-flow.spec.ts` against the real engine in a fresh browser
profile (passed on 2026-12-04 in the full run of 66 tests). Some on-screen texts you point at are asserted in other specs
instead: "Original scrap" and the predicted leftover in `e2e/multi-piece.spec.ts`, the Heuristic badge and the ledger's
"Derived, not measured" in `e2e/production.spec.ts`. The Overview shots at 0:00 and 2:35 are not rehearsed. The rehearsal
proves the clicks work. It does not time your narration.

## Setup (before recording)
1. `start_servers.bat` (or `node scripts\dev.mjs`). Open http://localhost:3000 in a **fresh browser profile** (empty
   inventory), window about 1280 x 800, zoom 100%.
2. Open `submission/demo/divider-only.json` in a text editor, ready to copy.
3. Record the browser at 1080p. Use no music, or music you have the right to use. You may cut waiting time; never cut results
   or edit numbers.
4. Leave AI discovery off (the default). The video shows honestly that nothing is sent without approval. Do **not** show a
   live AI result unless one was really produced and recorded, and then say "recorded, not live" if you replay it.

## Timeline (read the narration aloud once with a timer before recording)
| Time | Screen and exact actions | Narration |
|---|---|---|
| 0:00 | **Overview.** Pause on the tagline. | "Every workshop has offcuts nobody uses, because projects start from a design and then look for material. Offcut starts from the material you already have." |
| 0:12 | **My Scraps → Add scrap.** "Flap A", Corrugated cardboard, material type "Single wall", 140 × 70, thickness 4, quantity 1. Click **Add scrap** in the dialog. Repeat for "Flap B". | "Two small flaps of corrugated board. Neither is big enough for much on its own." |
| 0:35 | **Discover Designs.** Tick both flaps (each shows "Original scrap"). Click **Prepare discovery**. Point at the engine's report, then at "Exactly what the AI would be told", then at the blocked notice. | "I choose the pieces I have. Offcut reports what it knows: usable area, grain, what is unknown, and that the sizes are typed by me. It shows exactly what an AI model would be told. Live AI is off on this machine, so nothing is sent and no design is invented." |
| 1:00 | **Check Proposals.** Paste `divider-only.json`, click **Check proposals**, wait until the verified counter shows 1. Click **Open layout, assembly and cutting files** on the divider. | "A proposal is just data. This one was written with Kiro during development. Offcut compiles it, places it on my real pieces and checks it independently." |
| 1:15 | Scroll to **Components and the pieces they are cut from**. Point at the two rows: Panel A on one flap, Panel B on the other; "Joints verified"; the predicted leftover on each piece. | "Neither flap can hold both panels, so the product is cut from two pieces. Each component names its source piece and its position, and a separate validator re-checked every part from the coordinates. The joint passed its own check. Strength and assembly order are not checked." |
| 1:40 | **Production Plan.** Tick the divider, "Only the order I chose", **Plan production**. Point at "The independent plan check passed" and the **Heuristic** badge. Click both **Cutting sheet (SVG)** buttons. | "The production plan cuts the product from both flaps. An independent checker recomputes the plan, and it is a heuristic, so it never claims the best answer. One full-scale cutting sheet per piece." |
| 2:05 | Click **Save … remnant(s) and mark 2 piece(s) as cut**. Point at the remnant ledger: "Derived, not measured". | "I save the plan. The leftovers become remnants with their parent chain. Their shape is derived from the plan, not measured." |
| 2:20 | **Discover Designs** again. Point at the two flaps, now refused as cut, and at a remnant labelled "Derived from the cut layout, not physically measured". | "The cut flaps are never offered again. The remnants are, as stock for the next product." |
| 2:35 | Overview or the ledger. | "Offcut does not just suggest what to make from waste. It checks that a product fits the actual pieces, shows where every component comes from, and turns what is left into stock for the next one. Nothing here has been built or measured, and one product never mixes materials." |
| 2:50 | End card (optional): repository URL. | |

## What to say and not say
- Say: "proposal", "Joints verified (each joint on its own)", "derived, not measured", "heuristic", "not built yet", "AI is
  optional and off here".
- Do not say: AI-powered, AI-generated (no AI design has been verified), ready to cut, makeable, assembly checked, strong,
  tested (about a physical object), optimal, mixed-material, or any waste or CO2 figure.

## If you run over 3:00
Cut in this order: the second Add scrap (show only the first, then cut to the list), the prompt detail at 0:35, the
second cutting-sheet click. Keep the component table, the plan check and the reuse at 2:20.

## Optional extras (record separately, not in the 3 minutes)
- Irregular geometry: the L-shaped scrap with a hole and a damaged corner (`submission/demo/scrap-inputs.txt`), the
  bow-tie refusal, and the three-plan chain from the earlier script (`submission/demo/three-proposals.json`).
- A mixed-material refusal: the browser test `frontend/e2e/multi-piece.spec.ts` shows a divider whose second panel names a
  plywood piece being refused with "no joining method between different materials or thicknesses has been validated".
