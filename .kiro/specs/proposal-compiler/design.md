# Proposal compiler: design

## Modules
- `proposal_schema.py`: Pydantic models only (`Proposal`, `PartIn`, `SlotIn`, `PlacementIn`). No geometry, no imports from the engine, so `models.py` can embed `Proposal` without a cycle.
- `proposals.py`: `compile_proposal(proposal) -> CompileOutcome(template | None, findings)`. Pure function. Builds `Part` objects, checks slots, checks placements, runs the 2.5D assembly checks and returns a `DesignTemplate`.

## Geometry
A part is `Part(perimeter=[(0,0),(w,0),(w,h),(0,h)], cutouts=[Cutout(...)])`. A slot at centre `x` with width `sw` and depth `d`:
- from the top edge: `Cutout(x - sw/2, x + sw/2, h - d, h)`
- from the bottom edge: `Cutout(x - sw/2, x + sw/2, 0, d)`
This matches `generators._strip`, so half-lap joints behave as in the existing generators.

## Assembly collision (2.5D)
Each piece is a polygon (perimeter minus slots) in its own `(u, v)` plane, extruded by `thickness` along its `n` axis, then mapped to world axes: `world[u_axis] = u + u_offset`, `world[v_axis] = v + v_offset`, `world[n_axis] in [n_offset, n_offset + t]`.

For a pair A, B:
1. Same `n` axis: the slabs must overlap by more than eps along `n`, and the two polygons, mapped onto the two remaining axes in sorted order, must intersect with area above eps.
2. Different `n` axes: `nA` is an in-plane axis of B and `nB` is an in-plane axis of A. Let `w` be the third axis. Clip A's polygon to `nB in slab_B` and B's polygon to `nA in slab_A`. The pieces overlap in volume exactly when the `w`-projections of the two clipped regions overlap by more than eps, because for a fixed `w` the `nA` and `nB` conditions are independent. Projections of a polygon onto an axis are intervals taken from its bounds, which is exact for polygons with interior holes.
3. `grow` parameter: contact is the same test with each polygon buffered and each slab widened by `grow = 0.15 mm`, so parts that sit 0.1 mm away on each side of a slot count as touching.

eps = 0.01 mm for collisions. Contact uses the same eps with the grown solids.

## Output
`DesignTemplate` fields: `id`, `name`, `summary`, `description` (includes the rationale, marked as the proposer's words), `status="experimental"`, `thickness_mm`, `slot_clearance_mm=0.2`, `min_thickness_mm = t - 0.3`, `parts`, `build_parts`, `assembly`, derived `assembly_steps` and `constraints`. `recommended_categories` stays `("cardboard","corrugated_cardboard")`, so other categories produce the usual untested-material warning.

## Findings
`ProposalFinding(code, severity, message, part_id, data)`. `data` carries the numbers (for example `{"proposed_mm": 3.0, "required_mm": 4.2}`) so a UI can show them without parsing text.

## Decisions
- Rectangles with edge slots only. It is enough to express trays, racks, combs, dividers and boxes, and keeps every check exact. More shapes are future work.
- Engineering ranges live in the compiler (with numbers in the message), while Pydantic enforces only type, finiteness, count and size limits. Reason: an out-of-range value from a proposer should produce an explanation, not a schema error.
- Contact is not joint strength. A butt contact and a slotted joint are both "touching".
