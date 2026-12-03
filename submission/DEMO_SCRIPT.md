# Demo video script (YouTube, target 2:50, hard limit 3:00)

Rules this video must meet (from the official rules, see `OFFICIAL_RULES_CHECK.md`): under 3 minutes, public on YouTube,
shows the project working on the device it was built for, no copyrighted music or third-party trademarks. This script
uses the **real app**. Every action below was rehearsed against the running app on 2026-12-03 by
`submission/demo/rehearse-demo.mjs` (33 seconds of actions, 0 console errors, evidence in `submission/demo/rehearsal/`).
The rehearsal proves the clicks work. It does not time your narration.

## Setup (before recording)
1. `start_servers.bat` (or `node scripts\dev.mjs`). Open http://localhost:3000 in a **fresh browser profile** (empty inventory), window about 1280 x 800, zoom 100%.
2. Open `submission/demo/scrap-inputs.txt` (the text to paste) and `submission/demo/three-proposals.json` in a text editor, ready to copy.
3. Record the browser at 1080p. Narrate live or record voice-over afterwards. Use no music, or music you have the right to use.
4. Typing is the slow part. Paste, do not type. You may speed up or cut waiting time in editing (the engine takes 1 to 10 seconds per plan) but do not cut the results out. Do not edit numbers or screens.

## Timeline (about 400 spoken words; read it aloud once with a timer, and cut words before you cut screens)
| Time | Screen and exact actions | Narration |
|---|---|---|
| 0:00 | **Overview.** Pause one second on the tagline. | "Every workshop has offcuts nobody uses, because projects start from a design and then look for material. Offcut starts from the material you already have." |
| 0:12 | **My Scraps** → "Add scrap". Fill name, Corrugated cardboard, thickness 4, tick **Irregular outline**. Paste the **bow-tie** outline. | "Here is a corrugated scrap. I describe its real shape as points. First, a mistake: an outline that crosses itself." |
| 0:24 | The red drawing and message "crosses or touches itself". Paste the real **L** outline. Click **Add a hole**, paste the **notch-bridging hole**. | "It is refused with the reason. The L is fine. Now a hole whose corners are all inside the piece, but whose edge crosses the notch." |
| 0:36 | Message "not inside the piece". Replace it with the real hole. **Add a damaged region**, paste the damage. Set flute direction to length. Point at "Valid geometry. Usable area 903.0 cm2". Click **Add scrap**. | "Refused again, because part of it is outside the material. A correct hole, a damaged corner and the flute direction are valid, and the outline, hole and damage are saved as real geometry." |
| 0:55 | **Check Proposals.** Paste `three-proposals.json` into "Proposal JSON". Click **Check proposals**. Wait for "3 verified". Open one card briefly: the stage label and the "not checked" list. | "Now designs. These three proposals are data I pasted in. They were written with Kiro during development. Offcut calls no AI service. It compiles each against my scrap and checks the parts, slots, collisions and each joint. Everything it did not check is listed." |
| 1:20 | **Production Plan.** Tick "Plan Pen and brush cross divider", choose "Only the order I chose", click **Plan production**. Scroll to the drawing. | "Production Plan places the divider on the actual outline. The parts avoid the hole and the damaged corner." |
| 1:35 | Point at: "The independent plan check passed", the **Heuristic** badge, the green remnant, the utilization table. | "A separate checker recomputes every number from the coordinates and passed. The search is a heuristic, so it never claims the best answer. The green area is the remnant. Its shape is derived from the plan, not measured." |
| 1:50 | Click **Save 1 remnant(s)…**. Go to Production Plan again: the stock is now the remnant. Tick the **phone stand**, plan, save. | "I save the remnant. It becomes stock. Next, the phone stand is cut from that remnant, and I save that leftover too." |
| 2:12 | Tick **Second cross divider**, plan, save. Scroll to **Saved remnants and cut ledger**. | "A third product from the remnant of the remnant." |
| 2:25 | Point along the ledger lineage and areas: 763.6, 587.4 and 446.7 cm2, each "Derived, not measured". | "Each remnant lists its parent chain back to the original scrap. Usable area goes from 903 to 763, to 587, to 446 square centimetres." |
| 2:35 | **My Scraps** → open the scrap. Point at the lock notice and the disabled Delete. | "The original scrap is now locked, because saved plans depend on it. Lineage cannot be rewritten." |
| 2:42 | Back on the ledger or Overview. | "Offcut does not just suggest what to make from waste. It checks that a design fits the actual material, tracks what remains, and lets the remnants become stock for the next product. Nothing here is built or measured yet, and the allocation is a heuristic. The checks are in the open repository." |
| 2:55 | End card (optional): repository URL. | |

## What to say and not say
- Say: "imported proposals", "Joints verified (each joint on its own)" (only for the divider; the phone stand reads "Layout verified"), "derived, not measured", "heuristic", "not built yet".
- Do not say: AI-powered, AI-generated, ready to cut, makeable, assembly checked, strong, tested (about a physical object), optimal, "saves X kg of waste" or any number you did not measure.
- If a judge may think the app is "an AI tool", the first narration after 0:55 corrects it. Keep that line.

## Options when you run over 3:00
Cut in this order: the bow-tie step (0:12 to 0:24, keep only the bridging hole), the utilization table, the lock notice. Do not cut the three-plan chain or the closing line.

## Optional extra, only if you have time to record it separately (not in the 3 minutes)
The earlier geometry sequence (a U-shaped scrap refused for the divider although its bounding box would hold it, while a plain sheet of the same box accepts it) is shown in `submission/evidence/geometry/08` and `09`, with the steps in `submission/GEOMETRY_INPUT.md`. It is a strong proof that placement respects real geometry. It was not rehearsed in this session's script, so rehearse it before using it.

## Physical status line
If you do **not** build the divider before the deadline, keep the closing line as written. If you do build it, record the real result in `prototype/pen-brush-divider/physical-test-log.md` first (success or failure), then add one honest sentence. Never add a physical claim you have no measurement for.
