# Production Plan milestone (2026-12-03)
> **Update 2026-12-03:** the limitation "Only the pieces the UI can describe" and the section "Findings outside this milestone" below are out of date. Irregular scraps are now enterable (`GEOMETRY_INPUT.md`), the `plastic` payload mismatch was fixed, the hook timeout is 240 s, and current test counts are in `evidence/TEST_RESULTS.md`. The original text is kept unchanged below.


## What a user can do, in the real web app (`/production`, menu: "Production Plan")
1. **Stock.** See every piece of stock the plan may use: each physical scrap piece (`SCR-XXXXXX#1`) and each saved remnant (`RMN-...`). Untick any piece. Remnants are labelled "derived, not measured".
2. **Products.** Choose 1 to 4 proposals from the last proposal check (only ones that reached Layout verified). The engine verifies each again, on the stock chosen, before planning.
3. **Plan.** "Try every order" (up to 24 orders, time-limited) or "Only the order I chose". The page shows the real number of orders evaluated, whether the time limit stopped the search, and says the result is a **heuristic, not proven optimal**.
4. **See the plan.** Which stock piece supplies each product. A drawing built from the engine's polygons only: original outline and damage, each part coloured by product, the clearance ring that is consumed, and the remnant regions with their real outlines and holes. Material quantities and utilization with the calculation method written out. The parent-child lineage tree.
5. **Fabricate.** One cutting-sheet download per allocated product and piece, only if the independent plan check passed, only for an allocated product, and not when the plan is out of date. The file name states the plan, the product and the piece: `offcut_PLN-<plan>_<Product>_on-<piece>_sheet1.svg`. The engine itself refuses anything but a complete validated layout.
6. **Save remnants.** Adds the leftover regions as new records with their lineage and marks the consumed pieces as cut. Original scrap records are never edited or deleted.
7. **Reuse.** A saved remnant is stock for the next plan, with its real outline, holes, thickness, category and grain. A saved plan's consumed piece is never offered again.

## Data model (additive: IndexedDB version 3)
| Store | Key | Holds |
|---|---|---|
| `remnants` | `RMN-` + 14 hex of the content (lineage and geometry) | A leftover region: geometry in its own frame, category, thickness, flute direction, usable area, parent chain, producing operations, offsets in the source and in the original scrap, the plan, `measured: false` |
| `cuts` | piece id | A piece (scrap piece or saved remnant) that a saved plan consumed, with plan, operations, products |
Nothing in either store is edited or deleted by the app. The `scraps` store is read, never written. A record that does not parse is counted and makes saving refuse, because it could hide a piece that was already cut.

Saving is one read-write transaction: it re-reads scraps, remnants and cuts, applies `decideCommit`, and only then adds rows. Refusals: invalid (geometry, lineage, ancestor saved together), duplicate (same remnant or plan), consumed (piece already cut), stale (stock fingerprint changed), limit, empty.

## The successive-reuse demonstration (Original stock -> Product A -> Remnant -> Product B -> New remnant -> Product C -> New remnant)
- In the browser, three separate plans on a fresh profile (`submission/capture/capture-production.mjs`, screenshots 01 to 12): the pen-and-brush divider on a 420 x 297 x 4 mm scrap; the phone stand on the saved remnant; a second divider on the remnant of that remnant. Lineage and ledger after each step.
- In the engine, the same three plans as separate requests, where each plan receives only the previous plan's remnant as a plain material record, checked in the ORIGINAL sheet's frame: every part of every plan lies on real material, 5 mm from the damaged region, 3 mm from every other part, and no two parts overlap (`test_original_stock_to_product_a_to_remnant_to_product_b_to_remnant_to_product_c_across_three_plans`).

## Test evidence (this session)
See `evidence/TEST_RESULTS.md`. In short: backend 842 passed, 48 skipped (opt-in audit); Vitest 339 passed; browser 35 passed (20 existing + 15 new, real engine, real IndexedDB).

## Limitations, stated plainly
- **Heuristic.** First-fit placement, product order only. The best plan among the evaluated orders is not an optimum. A time limit can stop the search; the page says so.
- **Derived, not measured.** Remnant shapes come from the planned cut layout and the 3 mm clearance and 5 mm margin assumptions. Nothing has been cut. Saving a plan records an intention. Cut the material and measure the real leftover before relying on a remnant. There is no feature yet to record a measurement.
- **Cut order.** A piece that is cut and then cut again needs the cuts in plan order. This is not planned or checked.
- **One stock class per product.** A design is bound to one category and thickness; there is no substitution.
- **Only the pieces the UI can describe.** Scraps entered in the UI are rectangles. Irregular outlines and holes exist in the engine and in saved remnants, but the My Scraps form cannot yet enter them, and photos are not used.
- **Original frame is not drawn.** A plan on a saved remnant draws that remnant (with earlier cuts shown as excluded). The full history in the original scrap's frame is in the records but not drawn.
- **Remnant records are never merged or reconciled** with later measurements. They are immutable.
- **Sheet engine limits:** at most 50 stock pieces and 4 products per plan. Browser storage keeps at most 500 remnants.
- **Not claimed:** strength, stability, that any object can be assembled in some order, global optimality, physical results. No prototype has been built.

## Findings outside this milestone (not changed)
- `lib/materials.ts` `toPayload` sends the UI category `plastic` to the engine unchanged, but the engine's name is `plastic_sheet`, so a plastic scrap would be rejected by the proposal check. The new planner maps it correctly; the older path is untouched.
- The save-hook `backend-regression-on-save` allows 120 s; the full backend suite takes about 111 s on this machine.
