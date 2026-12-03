# Design direction (design milestone 1)

Status of this document: describes what is implemented in the frontend now. Items under "Not done" are planned, not implemented.

## Idea

Offcut's single story is a loop: **Scrap → Product A → Remnant → Product B → new remnant**. The interface shows that loop with real data in three places and
never with an illustration:

| Place | What it shows | Source of every shape |
| --- | --- | --- |
| Overview | The four-step loop in words, what Offcut checks and does not check, and a reuse ledger of saved remnants | `useRemnants()` (stored records only). With no remnants the ledger says so. |
| My Scraps | Each scrap's real outline, holes, damage and flute direction at true scale, availability, and "Lineage-locked" with counts | `ScrapRecord` geometry, `scrapLock()` over saved cuts and remnants |
| Production Plan | A step per cut piece: stock, the parts cut (coloured by product), the remnant left, and which remnant is cut again in the next step | `AllocationResponse` polygons through `lib/production/chain.ts` |
| Production Plan, ledger | Every saved remnant drawn at true scale with its parent, the operation and products that made it, and whether a later plan cut it | `RemnantRecord` outline and excluded regions |

Rule from `ui-ux-standards`: geometry views render stored or engine data only. The landing page therefore has no layout picture. It uses numbered text steps.

## System

- Type: system font stack; monospace for ids, dimensions and areas. Unchanged.
- Colour: warm greys, one ink-blue accent. Material colours are reserved for material and used the same way on every screen:
  - kraft brown: stock and original material (consumed material and clearance remain visible as kraft),
  - green: usable remnant (dashed outline: a remnant that a later step cuts again),
  - red hatch: damage, holes and earlier cuts,
  - grey: leftover not kept as stock,
  - blue, amber, green, violet fills with a number and a legend entry: products. Colour is never the only signal.
- Status: Badge tones keep their meaning. "Derived, not measured" is shown on every remnant. "Heuristic" is shown on every plan.
- Components: the existing panel, badge, button and notice components. New classes are appended at the end of `globals.css` under one heading.
- Motion: none added.
- Responsive: the loop is 4 columns on desktop, 2 below 1024 px, 1 below 641 px. Chain steps and remnant cards use `auto-fit` grids.

## Honesty constraints kept

No stage labels were added or changed (`backend/offcut/stages.py` remains the one place). Nothing says "ready to cut", "makeable" or "assembly checked".
Remnants are labelled derived, not measured. The search is labelled heuristic. Strength, assembly and physical performance are listed as not checked.
No statistic is shown that is not computed from stored data.

## Not done in this milestone

- Discover Designs and Check Proposals were not redesigned. They already show engine stages and rejections; the proposal-versus-verified distinction there is
  unchanged.
- The Production Plan still lists setup (stock, products, search) before the result. The result opens with the chain, not the setup.
- The lineage for a remnant that spans several saved plans is shown as separate remnant cards plus the existing text chain, not as one connected drawing.
- The overview does not show a drawing of the most recent plan. Plans are not stored; only their remnants and cuts are.
- Onboarding for entering irregular outlines (the scrap form) was not changed.

## Milestone 2: Production Plan, result first

After a successful plan the page opens on the result. The setup (stock, products, search) folds away and returns in place with "Change plan settings".
Before a plan, and while planning or after an error, the setup is shown as before, with a three-step guide when nothing has been planned.

| Part | What it shows | Source |
| --- | --- | --- |
| Result header | Plan id; chips for the independent check, products allocated, heuristic (orders tried, not proven optimal) and time limit; material used, products allocated with their engine verification label, material remaining, whether the remnant is saved, and how to reuse it | `AllocationResponse` through `lib/production/story.ts` |
| Material history | Original scrap, earlier plans and the saved remnants they left, this plan, and the remnants it leaves | Saved remnant records only (`lineage.source_piece_id`, `plan`). Plans are not stored. If an earlier record is missing, the trail says so and stops. |
| Reuse chain | Unchanged from milestone 1, now directly under the header | Engine polygons |
| After saving | The header says remnants are saved and offers "Plan the next product from the remnants", which opens the settings and clears the product choice. The previous result stays until the next plan is made. | `savedPlanId` (session state) |

Order of the result: header, (settings, if opened), out-of-date notice, chain and history, save panel, limitations, plan check and search, manufacturing plan,
quantities, lineage, fabrication files, "what this plan does not claim". Nothing was removed. The plan heading is still the first `h2` in the result; section
headings below it are now `h3`.

Mobile: facts stack, the history trail runs vertically, and buttons inside panels may wrap (a long cutting-sheet label made the page 541 px wide in a 390 px viewport).

Not done: plans are still not stored, so the history can only show plans that saved a remnant. The trail's wrapped second row starts with a connector arrow.
## Milestone 3: Check Proposals, proposal versus verification

After a check the page opens on the report. The editor folds away behind "Edit proposals or material, then check again", and the window scrolls to the report.
Before a check, and for a check read back from storage, the editor is shown as before.

Every card, top to bottom: name and the engine's label; the **verification ladder**; the reasons; what was proposed and the material it was checked against; the
geometry evidence; the existing detail lists (Not checked, Never checked); what the user can do next. For a verified card the geometry comes before the notes.

| Part | What it shows | Source |
| --- | --- | --- |
| Ladder | "Proposed" (the input, labelled "not a result"), then the four backend rungs: Compiled, Parts fit stock, Layout verified, Joints verified. Each is Reached, Stopped here or Not reached, with an icon and a word | `verification.stage`, `transitions`, `failed_checks`, `checks_not_run` |
| Why it stopped | The checks the rung needs, and which did not pass or did not run | the same fields. The engine's reason for a check that did not run stays in "Not checked" |
| Reasons | check, code, message, JSON path, **part**, measured value and limit | `findings` (`part_id` is new on screen) |
| What was proposed | parts with sizes, quantity and slots; thickness; stock class | the proposal as submitted this session, or the engine's parsed copy |
| Material checked against | each material at its real shape; "Could be used" and "Not used" | saved check materials, `compatibility.usable/excluded_material_ids` |
| Geometry evidence | each sheet the engine used at the material's real outline, with excluded regions, placed parts and clearance halos | `placement`, joined to the material record |
| No layout | the candidate materials and the proposed parts side by side at one scale, labelled "Not a layout" | materials and submitted proposal |
| Next steps | verified: open layout and cutting files, use in Production Plan. Rejected: edit this proposal, add or change a scrap (material rejections) | existing routes only |

Wording rules kept: a rung the proposal did not reach is never named as verified (the joints rung reads "Joint check (each joint on its own)" until the engine reaches
`joints_verified`). "Stopped here" is used only when the proposal is rejected or a check that rung needs failed. A verified proposal with no joints declared reads
"Not reached". No status was added: nothing says approved, safe or ready.

Limits: the edge margin is drawn only for rectangular pieces (the engine returns no inset polygon for an irregular one); for those it is stated. The parts of a
rejected proposal are shown only in the session that submitted it, because the engine returns `proposal: null` for a rejection and the saved check keeps only the answer.

Fixtures: `frontend/test/fixtures/proposals-evidence.json` is real engine output, made by `submission/capture/make_proposal_evidence_fixture.py` (an L-shaped scrap with
a hole and damage, and a U-shaped scrap).