# Allocation and remnant audit (2026-12-03)

Scope: `backend/offcut/allocation.py`, `allocation_check.py`, `allocation_api.py`. Method: an independent oracle that shares no code
with them, run on seeded random worlds; targeted attacks; mutation testing of the engine and of the checker.
Nothing here concerns the AI module. No provider was called.

## What was attacked, and what held
| Attack | Result |
|---|---|
| 40 random worlds: rectangles, L-shaped outlines, interior damage/holes, flute direction, quantity 1 to 2, a decoy of another category, 2 to 4 products, grain on the strips | **0 violations** of: containment in the real material, 5 mm margin to edges and damage, 3 mm clearance between ALL parts including parts of different operations, remnants overlapping parts, remnants overlapping each other, parts plus remnants exceeding the material, stock-class compatibility, completeness of each product, no piece cut twice, grain kept along the flutes |
| 6 more worlds under the full order search (24 orders) | 0 violations; the chosen order has the maximum number of products allocated among the evaluated orders |
| Third-generation remnants (a remnant of a remnant of a remnant) | chain and offsets correct; all four products placed on one 420 x 297 sheet |
| Interior hole in the middle of the only sheet; L-shaped scrap; scrap too small for any part | parts avoid the hole and stay inside the outline; nothing is allocated when nothing fits |
| Same-thickness piece of another category listed first | never touched (found a gap in the first tests: mutant M5 survived until this test was added) |
| Grain along the length on a sheet whose flutes run along its width, through a remnant chain | every strip rotated 90 or 270 degrees; the remnants kept the flute direction |

## Defects and gaps found, and what was done
| # | Finding | Severity | Fix |
|---|---|---|---|
| 1 | **Search cost.** One random world took 40 s alone (and over 200 s inside the test run): every order re-placed the same prefix of products on irregular sheets, with no time bound. The first audit run took 14.5 minutes | High for an interactive button | Prefix states are shared between orders (64 instead of 96 placements for 4 products), the search stops starting new orders after `max_seconds` (default 30, the given order is always evaluated), and `search: given_order` evaluates only the user's order. The response reports `orders_possible`, `orders_evaluated`, `stopped_by_time_limit` and the objective. A test proves shared-prefix work gives the same answer as evaluating each order alone |
| 2 | **Lost ledger.** When no proposal verified, the response returned `pieces: []`, silently dropping the user's inventory | Medium (a UI built on it would lose stock) | The untouched pieces and `unused_stock` are returned. The old test that asserted the empty list was changed deliberately |
| 3 | **Checker did not compare the root's outline or damage with the user's record.** An engine that dropped a damaged region from its own echo would have passed A4 | High | A1 now compares usable material as areas against the inventory record. Mutant M7 is caught |
| 4 | **Checker did not test clearance between parts of different operations.** The engine's remnant kerf made it true, but nothing independently checked it | Medium | A5 now measures it. Mutant M8 is caught |
| 5 | **Checker did not test the edge margin.** | Medium | A4 now measures distance to the edge and to damage when the margin is given (the API always gives it). Mutant M9 is caught |
| 6 | Checker's "piece cut twice" rule was not pinned by any test (mutant M10 survived) | Low | Test now requires the specific message |
| 7 | My own A6 rule was too strict (flagged a remnant for overlapping the parts later cut from it) | Test-only | Narrowed to the remnant's lineage; mutant M11 confirms the clearance rule still bites |
| 8 | The whole backend suite now takes about 154 s. `.kiro/hooks/backend-regression-on-save.json` allows 120 s | Tooling | Not changed (your hook). The heavy randomized audit is opt-in (`OFFCUT_AUDIT=1`); the default suite still grew by about 40 s |

## Mutation results
11 of 11 injected faults are caught by `backend/tests/test_allocation.py` (`submission/capture/mutation_check_allocation.py`).

## What this audit does NOT show
- The oracle uses Shapely, as does the engine. A bug in Shapely or a wrong shared assumption would not be seen. The kerf model (3 mm around
  parts, mitre joins) and the 5 mm margin are assumptions inherited from the placer, not measurements of a knife.
- No cutting order is planned or checked. A piece that is cut, whose remnant is later cut again, needs the cuts made in plan order.
- Remnant dimensions are derived from the layout, not measured on the real offcut.
- Placement is first-fit; the order search is exhaustive only over product order, not over placements. Results are the best among the
  evaluated candidates, not optimal.
- Random worlds use one stock class and parametric crosses plus one fixture design; they do not cover every geometry the compiler accepts.
- This is an API-level audit. Allocation is not yet in the web application.

## Highest-value missing capability
**A production-planning workflow in the web app that makes remnants real inventory.** Today the engine can plan two or more products on one
stock and name the remnants, but a user cannot see or run any of it, and a remnant cannot re-enter the inventory with its lineage. Without
that, none of the successive-reuse story can be demonstrated on the actual application, and the physical demonstration has no plan to follow.
