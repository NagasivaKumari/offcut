# Material-First Generative Fabrication: technical feasibility assessment

Status: **assessment for review. No application code was changed for this document.**
Date: 2026-11-29. Deadline context: Kiroween submission on 5 December 2026, about five working days away.

## 0. Summary

1. **Part of this already exists in Offcut.** The generators added on 29 November (`backend/offcut/generators.py`) already produce trays, organizers and divider grids whose dimensions, compartment count and slot widths come from the user's rectangular scraps. Each is searched against those scraps and kept only if the placer and the independent validator accept it. Capabilities 1, 2, 4, 5 and 6 are partly implemented for **rectangular** scraps. The largest missing piece is capability 3, irregular scraps.
2. **None of the individual capabilities is new.** Parametric divider trays with thickness-aware joints exist in open-source and commercial tools. Design feedback against available scrap sheets is published research. True-shape nesting onto irregular remnants is standard in nesting software. "Inventory drives the design" is an established research paradigm in structural engineering. Section 7 lists the sources.
3. **What could be distinctive (unproven):** the *direction* of the workflow. Offcut starts from a personal inventory of small, possibly irregular and damaged household scraps, automatically picks product parameters that fit, verifies them with an independent geometric validator, and outputs cutting files and assembly steps. Our searches did not find a tool doing exactly this combination for household cardboard. That is **not evidence of originality**: the search was short and the closest work (Fabricaide) is very near.
4. **Recommended first product family:** *Adaptive cardboard desk organizer*. It unifies the existing tray, organizer and divider generators into one parametric family, made to work on irregular scraps with damaged regions, with flute direction respected and a test-fit coupon.
5. **Realistic before 5 December:** irregular outlines entered by hand (vertex editor and trace-over-photo with explicit scale), damaged regions, placer and validator support for them, organizer family unification, flute-aware rotation, fit coupon, and illustrated assembly steps. **Not realistic:** photo-based automatic measurement, arbitrary-angle nesting, structural analysis, joints between parts made of several scraps, universal product generation.
6. **Phone stand:** kept unchanged as the regression design. A golden-output test should pin its current layout coordinates before any placer change.

---

## 1. Current architecture: what is reusable

| Area | Module | State today | Reuse for the new direction |
|---|---|---|---|
| Part geometry | `fabrication/parts.py` (`Part`, `Cutout`) | Perimeter polygon plus rectangular cutouts; Shapely solid | Reused as is by the generators. Adequate for slots and notches. Needs no change |
| Design model | `backend/offcut/templates.py` (`DesignTemplate`, `AssemblyPlacement`) | Parts, quantities, thickness range, steps, constraints, axis-aligned assembly placements with offsets, overall size | Core of the product family. Needs: grain constraints per part, joint metadata, optional parameters schema |
| Generators | `backend/offcut/generators.py` | 4 kinds, parameters encoded in strict IDs, candidate search with binary search, worker processes, cache | Becomes the organizer family. Search logic reusable |
| Placement | `backend/offcut/placement_shape.py` | Bottom-left heuristic on exact Shapely outlines, 0/90/180/270°, clearance, margin; **rectangular sheets only** | Reusable core; sheet becomes a polygon with holes (section 4) |
| Validation | `backend/offcut/validation.py` | Independent re-check of shape match, containment in an inset **rectangle**, overlap, clearance, completeness | Containment generalises to `sheet.buffer(-margin) - holes`. Small change, high value |
| Compatibility | `backend/offcut/compatibility.py` | Thickness range, category, size, area, placement → five verdicts | Reusable. Size and area pre-checks must use polygon area and inscribed extents |
| Output | `backend/offcut/sheet_svg.py`, `fabrication/svg_export.py` | 1 unit = 1 mm SVG, calibration line, per sheet and per part | Sheet boundary drawn as polygon; damaged regions shown hatched |
| Assembly view | `frontend/lib/assemblyView.ts`, `AssembledView.tsx` | Extruded real outlines, painter's ordering, dimension lines | Reusable for illustrated, step-by-step assembly |
| Storage | `frontend/lib/storage/*` (IndexedDB v2) | Scrap is length × width × thickness; additive migrations | Needs schema v3: optional outline polygon and damage polygons |
| Tests | 293 backend, 107 Vitest, 13 Playwright | Real geometry assertions | Baseline for every change |

---

## 2. Capability assessments

### 2.1 Material-first product generation

**Existing code.** `suggest_ideas` already starts from the inventory: it groups scraps by thickness, derives candidate sizes from the largest usable dimensions, and keeps the largest candidate per kind that the full compatibility check accepts.

**New algorithms and models.**
- A *parameter space* per family (ranges, steps, dependent constraints) instead of the hand-written candidate lists in `grid_candidates`.
- A search that maximises a declared objective (footprint, compartment count, material used) subject to "the validator accepts a layout". Today's binary search assumes that smaller always fits more easily. A small exhaustive or beam search over a coarse grid, followed by local refinement, is more honest about non-monotonic cases.
- Optional user intent: target drawer size, maximum height, minimum compartment size. Without intent, "material-first" can only maximise something arbitrary.

**Risks and assumptions.** The objective is a product decision, not a technical one. The search cost grows with parameters times placement cost, which is already 0.2 to 1 s per check. The search is heuristic and must stay labelled as such.

**Realistic here.** Yes, for one family: declarative parameter schema, objective, optional target constraints.

### 2.2 Parametric designs that adapt dimensions, compartments and structure

**Existing code.** `GridParams` already adapts outer size, wall height, wall count, compartment count, base yes or no, and slot width from thickness. `test_generators.py` checks slot positions and that crossing walls interlock without overlap.

**New algorithms and models.**
- Unequal compartment widths (for example one large and several small cells). The generator needs explicit crossing positions instead of even spacing. Interlock tests already work per crossing, so they extend directly.
- Structural rules expressed as constraints, for example maximum unsupported wall length relative to height, and minimum web between slots. Today these are fixed constants (`MIN_CELL_MM`, `END_MM`).
- **Splitting a part across two scraps** (a long wall from two short pieces) would need a new joint type and an assembly check. This is the most valuable structural adaptation and the riskiest.

**Risks and assumptions.** Cardboard stiffness and wall buckling are unknown. Any "structural" rule we add is a heuristic, not an engineering result. Splitting parts adds joints whose strength is unverified.

**Realistic here.** Unequal compartments and declared structural rules: yes. Split parts: not before the deadline.

### 2.3 Irregular scrap geometry and damaged regions

**Existing code.** Nothing in input or storage: a scrap is `length_mm × width_mm`. The placer and validator use Shapely throughout, so the geometry side changes are contained.

**New models.**
- `outline: [[x, y], ...]` (simple polygon, mm, counter-clockwise) and `damaged: [[[x, y], ...], ...]` (polygons to avoid), optional on the scrap. Rectangles stay the default.
- IndexedDB schema v3 (additive; existing rectangle records stay valid). API `MaterialIn` gains the same optional fields, validated at the boundary: polygon validity, vertex cap (for example 200), area limits, holes inside the outline.

**New algorithms.**
- Usable region = `outline.buffer(-edge_margin) - union(damaged).buffer(clearance)`.
- Placer: candidate positions stay a grid plus vertex-derived positions, but each candidate must lie inside the usable region, an exact Shapely `within` test. This is cheap with prepared geometry, because it is a yes/no test.
- Validator: containment against the same usable region, rebuilt independently from the request data.
- Pre-checks: replace bounding-box size checks with a check against the region (for example the minimum rotated rectangle, or simply skip and let placement decide).
- Input UI: a vertex editor in mm, and *trace over photo* with an explicit scale. The user clicks two points of known distance, or the four corners of a reference sheet such as A4 for a perspective correction.

**Risks and assumptions.**
- **Measurement accuracy.** Tracing over a phone photo has perspective and lens errors. The product rule says dimensions are never inferred from photos, so traced outlines must be shown with the measured distances for the user to confirm, and labelled "traced: verify before cutting".
- Only 90° rotations: irregular scraps waste more without free rotation. Arbitrary-angle nesting is a substantial algorithm (no-fit polygons) that existing tools already solve (section 7).
- Performance: more candidates are rejected on irregular regions.

**Realistic here.** Manual vertex editor, damaged regions, two-point scale tracing, placer and validator support: yes (estimated 2 days with tests). Four-point perspective correction: stretch. Automatic outline detection from photos: no.

### 2.4 Material-aware construction

**Existing code.** Slot width = thickness + 0.2 mm, slot depth = half the wall height; the thickness range is checked; category gives warnings.

**New models.**
- Per-material fit profile: clearance and cutting method (knife or laser kerf). Boxes.py exposes a similar "burn" setting ([Boxes.py manual](https://florianfesti.github.io/boxes/html/usermanual.html)).
- **Flute or grain direction** on scraps and parts. Corrugated board is much stiffer along the flutes ([practical guide](https://hbmag.com/how-to-make-strong-cardboard-structures-step-by-step/)). Walls should have flutes vertical. This becomes an allowed-rotation constraint per part relative to the scrap's flute direction. The placer already supports per-request rotation sets; this needs a per-part set.
- **Fit coupon:** a small test piece with slots at, for example, t+0.0, t+0.2 and t+0.4 mm. The user cuts it first and records the best fit, which becomes the clearance. The original `.kiro/specs/offcut` spec proposed this. It turns an unverified assumption into a user measurement.

**Risks and assumptions.**
- Cardboard compresses and its thickness varies across a sheet. Slot fit is the main physical unknown, and a fit coupon reduces but does not remove it.
- Fab-lab reports show best-fit slots differ from nominal thickness by a few tenths of a millimetre ([MIT HTMAA 2026 example](https://pub.cba.mit.edu/863.26/anais.jeger/weeks/week02.html)). The current 0.2 mm default is an assumption.

**Realistic here.** Fit profile, flute-direction constraint and fit coupon generator: yes (about 1 day).

### 2.5 Multi-scrap allocation and feasibility validation

**Existing code.** Parts are sorted largest first and placed on the first sheet with a position; quantities expand to copies; the validator re-checks everything; layouts across several scraps already work and are tested.

**New algorithms.**
- Allocation objective: prefer small or damaged scraps for small parts, keep large scraps intact, minimise the number of scraps used. Today's order is "the order the user selected".
- A simple improvement: try several sheet orderings (by area, ascending and descending) and keep the validated layout with the best objective. A more principled one: an assignment or bin-packing formulation. Structural reuse research treats it this way ([Brütting et al. 2020](https://www.frontiersin.org/articles/10.3389/fbuil.2020.00057)).
- Report leftover regions per scrap (already computed as `unused_regions`) so they can be kept as new, smaller scraps after fabrication.

**Risks.** Search cost multiplies with orderings. Optimality cannot be claimed.

**Realistic here.** Multi-order search, allocation objective, and "keep the offcut" (creating a new scrap record from the largest unused region on fabrication confirmation): yes (about 1 day).

### 2.6 Fabrication-ready files and assembly instructions

**Existing code.** Validated combined sheets per scrap, per-part SVGs, calibration line, text steps, and a 3-D view with source scrap per part.

**New work.**
- Irregular sheet boundaries and damaged regions in the sheet SVG (draw, never cut).
- Part labels engraved or marked in a non-cut colour on each part, so parts can be identified after cutting.
- Illustrated steps: an exploded sequence rendered with the existing projection, showing which parts are added in each step.
- Optional DXF export: a new dependency, so it needs approval.

**Risks.** Printers that scale the file. Mitigated by the existing calibration line.

**Realistic here.** Yes for SVG changes and illustrated steps (about 1 day).

---

## 3. Physical assumptions that remain unverified

| Assumption | Where it matters | Mitigation available in software |
|---|---|---|
| Slot clearance 0.2 mm suits household cardboard | Every joint | Fit coupon; per-material clearance |
| Thickness is uniform across a scrap | Joint fit | Ask for several measurements; warn on spread |
| Walls do not buckle at the generated heights | Organizer walls | Conservative height-to-length rule, labelled as a heuristic |
| Flute direction is known | Stiffness | User marks it; parts respect it |
| Traced outlines are accurate | Irregular scraps | Show measured distances; require confirmation |
| Knife cutting has negligible kerf | Fit | Cutting-method setting |

No software change can verify these. A physical test (cutting and assembling one organizer from real scraps) is the only evidence. The project still has none.

---

## 4. Data model changes (additive)

```
Scrap (IndexedDB v3, optional fields)
  outline_mm:   [[x, y], ...] | null      # null = rectangle length × width
  damaged_mm:   [[[x, y], ...], ...]      # regions to avoid
  flute_dir:    "length" | "width" | null # corrugated only
  fit_clearance_mm: number | null         # from a cut fit coupon

MaterialIn (API, optional, validated)
  outline, damaged, flute_dir, clearance_mm

DesignTemplate
  per-part allowed rotations relative to flute
  parameter schema + objective (family level)
```

The existing rectangle path stays the default, so phone-stand requests and stored records keep their meaning.

---

## 5. Proposed first product family: adaptive cardboard desk organizer

One family, replacing the three separate grid kinds:

- **Parameters:** outer width and depth, wall height, column and row crossing positions (unequal allowed), base yes or no, slot clearance (from material or fit coupon).
- **Inputs:** the selected scraps (rectangular or traced irregular, with damaged regions and flute direction), and optional intent such as "fits a drawer of W × D" or "at least N compartments".
- **Output:** the largest organizer that the validator places on those scraps, with the scrap allocation, cutting sheets (irregular boundaries, damaged regions marked), a fit coupon, illustrated assembly steps, and leftover offcuts saved back to inventory on confirmation.
- **Demo story:** a damaged cereal box and an irregular shipping-box flap become a 3 × 2 desk organizer sized to a real drawer, with the dent avoided and the flutes vertical.

Overlap: parametric divider trays already exist ([Boxes.py DividerTray](https://florianfesti.github.io/boxes/html/_modules/boxes/generators/dividertray.html), [MyLaserTools tray generator](https://www.mylasertools.com/tray-layout-generator)). Offcut's contribution would be choosing the parameters from an irregular personal inventory, not the tray geometry itself.

---

## 6. Plan and estimate (needs your approval)

| # | Work | Est. | Tests |
|---|---|---|---|
| 0 | Golden test pinning current phone-stand layouts (coordinates for 300×200, 190×110, 100×110 ×4) | 0.25 d | pytest |
| 1 | Irregular outline and damaged regions: API, placer, validator, compatibility, sheet SVG | 1.5 d | containment, holes, invalid polygons, golden unchanged |
| 2 | Scrap v3 storage, vertex editor, two-point-scale trace over photo | 1.5 d | Vitest, Playwright |
| 3 | Organizer family: unequal crossings, intent constraints, flute rotation, fit coupon | 1 d | interlock, flute, coupon geometry |
| 4 | Allocation ordering search, keep-the-offcut on confirmation | 0.5 d | allocation objective, inventory update |
| 5 | Illustrated assembly steps, part labels on sheets | 0.5 d | Playwright |

About 5 days in total, with no slack before 5 December. If time is short, drop 4 and 5 first. Items 0 to 2 are what make the "irregular scrap" claim true.

Not planned: arbitrary-angle nesting, automatic photo measurement, split parts across scraps, structural analysis, AI-proposed designs.

---

## 7. Related work and products (not exhaustive)

| Work | Overlap with Offcut |
|---|---|
| [Fabricaide](https://groups.csail.mit.edu/hcie/files/research-projects/fabricaide/CHI_2021_Fabricaide.pdf) (Sethapakdi et al., CHI 2021, MIT) | Live feedback on how a laser-cut design packs onto the user's available material sheets, including scrap, with a fast packing algorithm and material tracking ([source code](https://github.com/tichaesque/Fabricaide)). **Closest prior work.** Difference: the user designs and the tool gives feedback, whereas Offcut would choose parameters automatically. That difference is a matter of degree. |
| [kyub](https://dl.acm.org/doi/fullHtml/10.1145/3290605.3300796) (Baudisch et al., CHI 2019) | 3-D editor that unfolds box structures into laser-cut plates with finger joints; material-aware joinery |
| [XR-penter](https://arxiv.org/abs/2501.15413) (Iyer, Dogan, Larsson, Igarashi) | Users register physical scrap wood as virtual twins and design assemblies from them in XR |
| [Towards Zero-Waste Furniture Design](https://discovery.ucl.ac.uk/id/eprint/1479528/1/Koo%20et%20al%20Towards%20Zero-Waste%20Furniture%20Design.pdf) (Koo et al.) | Proposes design variations that use material more efficiently |
| [Brütting et al.](https://www.frontiersin.org/articles/10.3389/fbuil.2020.00057), [Design of Truss Structures Through Reuse](https://www.researchgate.net/publication/328854479_Design_of_Truss_Structures_Through_Reuse) | Structural design driven by a stock of reclaimed elements: the "inventory as design input" paradigm |
| [re(al)form, IAAC](https://blog.iaac.net/realform-3/) | Scanning irregular wood offcuts into a digital material library |
| [Boxes.py](https://florianfesti.github.io/boxes/html/usermanual.html) | Open-source parametric generators with thickness and burn (kerf) settings, including divider trays |
| [Deepnest](https://github.com/Jack000/Deepnest), commercial true-shape nesting plugins ([example](https://acutep.com/)) | True-shape nesting with arbitrary containers and irregular remnants |
| Glowforge camera placement ([support](https://support.glowforge.com/hc/en-us/articles/360033633714-Alignment)) | Manual placement of designs onto physical scrap seen through a camera |
| Autodesk 123D Make / Slicer for Fusion 360 (discontinued) | Interlocking slotted slices from 3-D models, made from cardboard or wood |

Content from these sources was rephrased for compliance with licensing restrictions.

---

## 8. Decisions needed

1. Approve the first product family and the plan in section 6, or reorder it.
2. Optimisation objective when the user gives no intent: largest footprint, most compartments, or most material used?
3. Is trace-over-photo with a two-point scale acceptable, given that traced outlines must be confirmed by the user?
4. Should the three current grid kinds be merged into the one organizer family (simpler), or kept side by side?
