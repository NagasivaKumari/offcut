# Open-ended scrap-to-product discovery: research and technical architecture

Revision 2 (2026-11-30). Supersedes revision 1 of this file.

Status: **proposal.** Section 1 marks each capability as one of:
- *implemented*: exists and is tested,
- *partial*: code exists but is incomplete or untested,
- *planned*: designed here, no code,
- *research-only*: not planned for the demonstrator.

No AI-proposed product has been built, cut or tested physically. Gemini has not been called.

Guiding rule (now in `.kiro/steering/product-vision.md`): **AI may propose and explain;
deterministic engineering systems alone decide manufacturability.**

Contents
0. Corrections to revision 1
1. Capability status
2. Repository status (inspected 2026-11-30)
3. All-material inventory model
4. Core architecture: representation-neutral core, geometry and manufacturing adapters
5. AI proposal schema and design compiler (first version: flat sheet, 2.5D assembly)
6. Deterministic validation boundaries
7. Discovery, near-duplicates and diversity
8. Quantity calculation and its guarantees
9. Multi-product portfolio optimisation and its limits
10. Data privacy, Gemini cost and offline fallback
11. Limits of the current geometry engine
12. Prior systems and research gaps
13. Defensible differentiation
14. Phased implementation plan
15. Open decisions

---

## 0. Corrections to revision 1

| Revision 1 said | Correction |
|---|---|
| The 3D collision check is "exact … with Shapely only". | Shapely is a 2D library. The first version supports one 2.5D case: flat parts of constant thickness whose planes are parallel to the coordinate planes. In that case a 3D overlap reduces to 2D operations plus 1D intervals, and the reduction is exact (section 6.3). Rotated parts, bent parts and arbitrary solids need a 3D engine (section 6.4). |
| `/api/v2/ideas` "already does" a binary search on the number of units. | Wrong. It does a binary search over the *size* of each generated design family (at most 6 checks per family, `MAX_CHECKS_PER_KIND = 6` in `generators.py`). Offcut computes no unit counts today. |
| The unit count is "the largest k" that fits. | A heuristic placer that finds k units proves **at least k** are feasible. It says nothing about k + 1. Section 8 separates the verified minimum from the upper bound. |
| The integer program finds the best plan. | It finds the **best plan among the generated cutting patterns**. That is not a global optimum (section 9.4). |
| Near-duplicates are removed by comparing shapes. | Shape alone is not enough: the same geometry can serve different uses. Section 7 replaces removal with grouping, and nothing is discarded. |
| In my reply: "No code was changed." | That sentence covered only that turn, which added this document. The Milestone 1 code changes from the turn before are still in the working tree (section 2). |

---

## 1. Capability status

| Capability | Status | Evidence or note |
|---|---|---|
| Scrap inventory in IndexedDB (rectangular sheets, 8 sheet categories) | implemented | Vitest storage tests; `frontend/lib/storage/` |
| v1 placement API | implemented | 176 baseline tests |
| v2 shape-aware placement on rectangular sheets, independent validator, compatibility verdicts | implemented | `test_v2.py` (72 tests) |
| Built-in generated designs (grid organizers, coasters), largest size per family | implemented | `test_generators.py` (31) |
| Per-part and combined-sheet SVG, assembled view, projects | implemented | `test_svg_endpoint.py`, Vitest, Playwright |
| Phone-stand golden regression test | implemented | `test_phone_stand_golden.py` (5) |
| Irregular scrap outlines, damaged regions, flute-direction check, offcut suggestions | **partial, experimental API** | Backend only; documented as experimental in `docs/audit-and-plan.md` section 9. 31 tests in `test_irregular.py` (2026-11-30). Not in the UI |
| `fit_clearance_mm` per material | **partial** | Accepted and validated, but unused by placement |
| Placement `status` (complete / incomplete / invalid); UI shows Passed only when complete | implemented | `test_irregular.py`, Vitest, Playwright (2026-11-30) |
| Unit counts for one product (verified minimum, upper bound) | planned | Section 8 |
| AI concept schema, compiler, 2.5D assembly checker | planned | Sections 5 and 6 |
| Gemini discovery service with repair and rejection | planned, **not approved** | Section 10 |
| Near-duplicate grouping and diversity report | planned | Section 7 |
| Multi-product portfolio (pattern generation + selection) | planned | Section 9. SciPy pinned only after formulation tests |
| Non-sheet stock (boards, rods, tubes), 1D cutting | planned (architecture only) | Section 3; adapter slot reserved |
| General 3D assembly (rotated, bent, curved parts) | research-only | Needs a 3D engine (section 6.4) |
| Strength, stability and load checks | research-only | No model; no physical tests |
| Measurement from photos | research-only | Dimensions come from the user. Approved tracing flow requires calibration and confirmation |
| Semantic similarity by embeddings | research-only | Extra data sent to Google; not approved |
| Globally optimal plans or nesting | research-only | Section 9.4 |

---

## 2. Repository status (inspected 2026-11-30)

### 2.1 Git

```
> git status --short
?? .gitignore
?? .kiro/
?? LICENSE
?? README.md
?? backend/
?? docs/
?? fabrication/
?? frontend/
?? geometry_check/
?? package.json
?? scripts/
?? start_servers.bat
> git diff --stat
(no output)
> git log
fatal: your current branch 'main' does not have any commits yet
```

The repository has **no commits**, so every file is untracked and `git diff` has nothing to compare
against. Git cannot show which lines Milestone 1 changed. The change set below was established by
reading the code, checking file modification times and probing behaviour.

**Recommendation:** make a first commit of the current tree before any further work. Every
later change then has a reviewable diff. The LICENSE copyright holder is "Offcut contributors" (your decision).

### 2.2 What is present (Milestone 1, written 2026-11-30 10:25–10:30)

| File | Present change |
|---|---|
| `backend/offcut/models.py` | `MaterialIn` gained `outline_mm`, `damaged_mm`, `flute_dir`, `fit_clearance_mm` and the `normalise_shape` validator (rejects self-crossing or tiny outlines; moves the outline to the origin; sets length and width to its bounding box). `SheetInfo` gained `outline`, `damaged`, `flute_dir`, `offcuts`. New `Offcut` model |
| `backend/offcut/sheet_geometry.py` (new) | `usable_region` = outline eroded by the margin minus damaged regions dilated by the margin. The chord approximation is scaled so the polygonal region always lies inside the exact one |
| `backend/offcut/placement_shape.py` | `_find_position_irregular` (exact `contains` test against the usable region), `allowed_for_flute`, `suggest_offcuts`, sheets carry outline, damage and flute data |
| `backend/offcut/validation.py` | Accepts 5-tuple sheets; `_containment_problem` checks exact distances to the outline and damaged regions; new `FLUTE_DIRECTION` check |
| `backend/offcut/templates.py` | `DesignTemplate.flute_axis` (empty for all designs) and `physical_validation = "untested"` |

Only proposed (not present): API documentation of the new fields, tests for them, use of
`fit_clearance_mm`, any frontend support.

### 2.3 Exposure

`api.py` parses requests with `PlanRequest.model_validate`, and `PlanRequest` contains
`MaterialIn`. **So the v2 endpoints already accept the new fields.** A client that sends
`outline_mm` or `damaged_mm` reaches the untested code path. The frontend never sends them. A
search of `frontend/app`, `components` and `lib` finds no use of `outline_mm`, `damaged_mm`,
`flute_dir` or `offcuts`. Existing requests without the fields behave as before: the full
suite passes, including the phone-stand golden test.

### 2.4 Tests run in this session

- Baseline: `176 passed in 1.21s`.
- Full backend (fabrication, backend/tests, geometry_check): `298 passed in 52.57s`.
- Frontend: `tsc --noEmit` exit 0; Vitest `Test Files 9 passed (9)`, `Tests 107 passed (107)`.
- Playwright was not re-run in this session (frontend unchanged since its last run of 13 passed).

### 2.5 Behaviour probe of the irregular path (in memory, not a committed test)

Phone stand, 300 × 200 × 4 mm cardboard, default 5 mm margin and 3 mm clearance. Distances were
measured with Shapely on the returned coordinates:

| Input | Result |
|---|---|
| Rectangle (control) | success, validated, 4 parts placed |
| Damaged square (100,50)–(200,150) | success, validated, 4 placed; min distance part→damage 5.006 mm, overlap area 0.0 |
| L-shaped outline 300×80 + 120×200 | success, validated, all parts inside the outline, min distance to its edge 5.006 mm |
| Self-crossing outline | HTTP 422, `Outline crosses itself; edges must not intersect` |
| 60 × 60 outline (too small) | success = false, 4 unplaced |

The probe supports the code being correct for these cases. It is not a substitute for tests.
Recommended next step (on approval): turn these cases into pytest tests. Then decide whether to
keep the fields reachable now or gate them until the UI ships.

Note: for the too-small case the response has `validation.passed = true` and `success = false`.
That is existing, documented behaviour. COMPLETENESS means every part is either placed or listed as
unplaced; `success` additionally requires that nothing is unplaced. Quantity counting
(section 8) must use `success`, never `validation.passed` alone.

### 2.6 Existing wording that overstated (fixed 2026-11-30)

`app/designs/page.tsx`, `app/page.tsx` and `Workspace.tsx` claimed to show everything that can
be made. They now say the page shows built-in design families sized to the scraps, and that
only these families are searched. The navigation label "Discover Designs" is unchanged.

### 2.7 `success = false` with `validation.passed = true` (resolved 2026-11-30)

The API now returns `status` (`complete`, `incomplete`, `invalid`) and
`validation.all_parts_placed`, and the UI shows "Passed" only for complete layouts. Details are
in `docs/audit-and-plan.md` section 9.

---

## 3. All-material inventory model

The inventory describes **stock**, not products. One record per physical item (or identical
batch). Every property carries its **provenance**, and the engine treats the four kinds
differently:

| Provenance | Meaning | Engine use |
|---|---|---|
| `measured` | entered or traced by the user and confirmed | used for geometry |
| `declared` | stated by the user without measuring (e.g. "pine") | used for rules and labels |
| `assumed` | a default the system filled in | used only if labelled in the output |
| `unknown` | missing | the item is excluded from anything that needs it; reported as "needs information" |

### 3.1 Record (proposed, additive)

```jsonc
{
  "id": "SCR-…",
  "stock_class": "sheet",            // sheet | linear | block | flexible_sheet | other
  "material": { "family": "corrugated_cardboard", "provenance": "declared", "notes": "…" },
  "geometry": {                      // shape depends on stock_class
    "sheet":  { "thickness_mm": 4.0, "outline_mm": [[0,0],…] | null,
                "length_mm": 300, "width_mm": 200, "damaged_mm": [[…]] },
    "linear": { "length_mm": 900, "section": { "kind": "rect", "w_mm": 45, "h_mm": 18 } },
    "block":  { "bbox_mm": [l, w, h] }
  },
  "anisotropy": { "kind": "flute|grain|none", "direction": "length|width", "provenance": "measured" },
  "condition": { "usable": true, "notes": "…" },
  "quantity": 1,
  "process_tests": [{ "process": "laser_2d", "fit_clearance_mm": 0.2, "date": "…" }]
}
```

- **Today:** only `sheet` exists. The current `Scrap` and `MaterialIn` map onto `stock_class = "sheet"`
  with no change to stored data. The IndexedDB upgrade only adds fields that a parser fills with
  defaults, and no records or stores are deleted. That follows the storage rule.
- Material families are labels plus rules owned by manufacturing adapters (section 4). Examples:
  which processes may cut a family, whether flute direction matters, which joint types are
  allowed. **There is no built-in table of physical properties** such as strength or stiffness.
  A family without rules is usable only by processes that declare they accept "other".
- `process_tests` records a cut test-fit result (approved earlier). It overrides the default
  clearance for that material and process. Nothing else is inferred from it.
- Linear and block stock are listed so the core interfaces do not assume sheets. No adapter for
  them is planned before the deadline.

---

## 4. Core architecture

### 4.1 Principle

The core (inventory, concept store, quantity search, portfolio optimiser, plan view) must not
know what a part looks like. It only asks adapters two questions:

1. *Can this multiset of parts be produced from this stock item by this process?* The answer
   is a validated **pattern** with leftover material, or a list of failure codes.
2. *Does this set of parts assemble into the declared product?* The answer is pass, or failure
   codes.

New geometry, materials and processes are added as adapters. The core does not change.

```
                AI proposal (versioned JSON)          built-in generators / phone stand
                          |                                        |
                          v                                        v
                   Design compiler  ---->  Design IR  <------------+
                                        (parts, joints, assembly; each part names a
                                         geometry representation, a stock class and
                                         a process)
                                             |
            +--------------------------------+--------------------------------+
            v                                v                                v
   GeometryAdapter[repr]          AssemblyAdapter[repr]           ManufacturingAdapter[process]
   - validate part geometry       - collisions, contact,          - material/process rules
   - canonical outline/solid        connectivity, object fit      - pattern(stock, parts)
                                                                  - independent validator
                                                                  - output files, cut steps
            \                                |                                /
             +---------------> Validation report (codes) <-------------------+
                                             |
                    Quantity search (8)  /  Portfolio optimiser (9)  /  UI
```

### 4.2 Adapters

| Adapter | Key | Status | Wraps |
|---|---|---|---|
| Geometry | `flat2d` (polygon + edge cutouts, constant thickness) | basis implemented | `fabrication/parts.py` `Part`, `Cutout` |
| Geometry | `linear1d` (length of a section) | planned (architecture only) | none |
| Geometry | `solid3d` (B-rep or mesh) | research-only | needs a 3D kernel (6.4) |
| Assembly | `axis_aligned_prisms` (2.5D) | planned | new, Shapely + intervals (6.3) |
| Assembly | `general_3d` | research-only | 3D kernel |
| Manufacturing | `sheet_2d_laser`, `sheet_2d_knife` | basis implemented | `placement_shape`, `validation`, `sheet_svg` |
| Manufacturing | `linear_saw` (1D cutting stock) | planned (architecture only) | none |
| Manufacturing | `cnc_router_2_5d` (tool radius, inside corners) | research-only | none |

Process rules live in the manufacturing adapter. They are data that must be cited or tested,
never invented. A rule is only "assumed" when there is no source. Examples:
- knife: maximum thickness (user setting); laser: kerf (user setting or test-fit);
- minimum feature width (setting, default labelled "assumed");
- allowed joint types; whether the process accepts a material family.

### 4.3 Design IR

```text
DesignIR
  id, schema_version, source = "builtin" | "imported"   # set by the server, never by the client.
                                                         # A provider label is added only when a real,
                                                         # authorised call is recorded (model ID, time).
  parts[]: PartIR { id, quantity, representation, geometry, stock_req, process, anisotropy_req }
  joints[]: { type, a, b }
  assembly: { representation, placements[] }
  functional_checks[]
  text: { name, purpose, use_context, steps[], assumptions[] }   # AI-written, unverified
```

The phone stand and the generated designs are converted to DesignIR by thin wrappers, and
`DesignTemplate` stays unchanged. That keeps the v1 and v2 APIs as they are and makes the phone
stand a regression fixture for the whole pipeline.

---

## 5. AI proposal schema and design compiler

### 5.1 First version: `flat-sheet/1`

Accepted scope (your decision 5): flat 2D parts, edge slots, axis-aligned assembly, slot-interlock
and glue joints. The AI cannot choose a thickness or a slot width. `T` is a token for the
measured thickness of the chosen thickness group.

```jsonc
{
  "schema": "flat-sheet/1",
  "name": "≤ 60 chars", "purpose": "…", "use_context": "…",
  "function": { "action": "free text verb phrase, e.g. 'hold upright'",
                "objects": ["free text, e.g. 'paperback books'"] },
  "inventory_basis": "which envelopes or thickness group it relies on",
  "material": { "family": "corrugated_cardboard", "thickness_group_mm": 4.0 },
  "parts": [{
    "id": "side", "label": "Side panel", "quantity": 2,
    "outline": [[0,0],[120,0],[120,80],[0,80]],
    "slots": [{ "edge_point": [60,80], "direction": [0,-1], "width": "T", "depth": 40 }],
    "anisotropy": "any|along_x|along_y"
  }],
  "joints": [{ "type": "slot_interlock|glue", "a": "side#1", "b": "shelf#1" }],
  "assembly": [{ "instance": "side#1", "plane": "XZ|YZ|XY", "flip": false, "origin": [0,0,0] }],
  "functional_checks": [{ "kind": "object_fits", "box_mm": [75,12,150], "at": [0,10,20] }],
  "assembly_steps": ["…"],
  "assumptions": ["…"]
}
```

Limits: up to 12 part types, quantity 1–20, up to 200 vertices per outline, coordinates 0–2000 mm,
ids `[a-z0-9_-]{1,24}`. Excluded from `flat-sheet/1`: interior holes, through-tabs, finger joints,
bending or scoring, fasteners, rotated or curved assemblies, and any strength or load figure. A
later schema (for example `flat-sheet/2`, `linear/1`) is a new version with its own compiler and
tests. Old versions keep compiling.

The same schema is sent to Gemini as the structured-output response schema. Pydantic validates
it again on the server, because a schema-conforming response can still be geometrically wrong.

### 5.2 Compiler

`compile(concept, inventory_summary, settings) -> DesignIR | CompileErrors`:
1. Validate the schema and limits (Pydantic).
2. Resolve `T` to the thickness group's measured thickness. Slot width = T + fit clearance, from
   `process_tests` or the setting.
3. Build `Part` objects with `Cutout`s exactly as `fabrication/parts.py` does.
4. Build the assembly placements.
5. Run the checks in section 6 and return codes, never prose. Gemini receives the codes in a
   repair request (at most 2 rounds, batched in one call each). After that the concept is
   rejected and listed with its first failing check in plain words.

The compiler is deterministic and pure. The same concept and settings always give the same
result, so stored concepts are **recompiled and revalidated every time they are opened**. A
stored verdict is never trusted.

---

## 6. Deterministic validation boundaries

### 6.1 Labels and what earns them

| Label shown | Requires | Does **not** mean |
|---|---|---|
| Imported | proposal JSON supplied to Offcut (source `imported`); Offcut compiles and checks it but does not claim to know who wrote it | anything in its text is true |
| AI-written (future) | only after an approved, recorded provider call (model ID, timestamp) | anything is true |
| Compiled geometry | C1–C8 pass | it fits your scraps, or works |
| Makeable from your scraps | C1–C9 pass on the current inventory | it is the best layout, or it is strong |
| Digitally validated | the same as above, for a saved plan, revalidated on open | physical success |
| Physically tested | a recorded physical test | (never shown today; none exist) |

### 6.2 Checks

| Code | Check | Owner | Method |
|---|---|---|---|
| C1 | Schema, limits, ids | compiler | Pydantic |
| C2 | Outline valid, simple, area > 0, no feature thinner than the minimum width | geometry `flat2d` | Shapely `is_valid`, `is_simple`. `buffer(-w/2)` must stay one non-empty polygon; `w` is a labelled setting |
| C3 | Slots start on an edge; depth less than the part extent; width = T + clearance | geometry `flat2d` | Exact 2D |
| C4 | Each part fits some stock item of its group and process (envelope) | manufacturing | existing compatibility check |
| C5 | No two parts share volume in the assembly | assembly | 6.3 |
| C6 | Every declared joint makes contact; slot interlocks engage | assembly | 6.3 |
| C7 | Joint graph connects all instances | assembly | graph search |
| C8 | Each `object_fits` box shares no volume with any part and touches at least one part face | assembly | 6.3 |
| C9 | All parts placed on the inventory and the independent validator accepts the layout | manufacturing | `place_design` + `validate_layout`; `success` required |

Outside the boundary: stability, load, stiffness, durability, glue strength, how well cardboard
slots hold, and whether the product is useful. These are shown as unverified or left to the user.

### 6.3 Supported 2.5D assumptions (first version)

Exactness holds only when **all** of these are true:

1. Each part is a right prism: a planar polygon P (outline minus slots) extruded by a constant
   thickness T.
2. Each part's plane is parallel to one coordinate plane (XY, XZ or YZ). Positions are arbitrary;
   flipping is allowed; no other rotations.
3. Parts are rigid and undeformed (no bending, compression or tolerance stack-up beyond the
   stated clearance).

Under these assumptions every pairwise test is 2D polygon operations plus 1D intervals. Shapely
computes those exactly up to floating-point precision. It does not do 3D; the reduction does.

- **Parallel parts** (same normal axis). The shared volume is
  |overlap of thickness intervals| × area(P_A ∩ P_B), using 2D coordinates in the shared plane.
- **Perpendicular parts**, for example A in XZ (thickness along y, y ∈ I_A) and B in YZ
  (thickness along x, x ∈ I_B). Define:
  - a(z) = length of the slice of P_A ∩ {x ∈ I_B} at height z,
  - b(z) = length of the slice of P_B ∩ {y ∈ I_A} at height z.

  The x and y conditions are independent, so the shared volume is V = ∫ a(z) · b(z) dz. Both slice
  lengths are piecewise linear in z between polygon vertex heights. Splitting at the union of
  breakpoints, the product is quadratic on each piece, so Simpson's rule gives V exactly. The other
  axis pairs are the same with the axes renamed.
- **Collision** means V > ε_vol (default 1 mm³). **Contact** for C6 means V ≤ ε_vol and the
  distance is 0 within a 0.01 mm tolerance. A slot interlock passes when the two slot regions
  overlap along the joint line, and the cut solids have zero shared volume.
- The method generalises the hand-written phone-stand check in
  `fabrication/validate_integration.py`. The phone stand is the first test fixture.

### 6.4 What general 3D would need (research-only)

Rotated, bent, curved or 3D-printed parts break assumption 2 or 1. Candidate engines:

| Need | Candidate | Installed here | In requirements |
|---|---|---|---|
| Robust booleans and volumes of extruded or rotated solids | `manifold3d` (mesh booleans) | no | no |
| Mesh collision and distance | `trimesh` with `python-fcl` | trimesh yes, fcl no | no |
| B-rep solids, curved surfaces, STEP export | OpenCascade via CadQuery (`OCP`) | yes (unused by Offcut) | no |
| Stability or load | a physics engine or FEA, plus physical tests | no | no |

Any of these is a new dependency and needs your approval. None is planned for the demonstrator.
Mesh booleans are approximate for curved solids, so their exactness claims would be weaker than
in 6.3.

---

## 7. Discovery, near-duplicates and diversity

### 7.1 Discovery without a catalogue

- The engine sends an inventory summary of envelopes only (section 10.1). Examples: thickness
  groups, the largest usable rectangles per group, counts, material families.
- Gemini returns N concepts (default 8) in `flat-sheet/1`. The prompt asks for spread across **use
  contexts** (rooms, activities, users) and never names product types. No product list exists in
  code, prompt or schema.
- Built-in designs and the phone stand are the fallback, labelled "built-in". They are never
  presented as discovered.

### 7.2 Why shape comparison is not enough

Two concepts with identical cut files can be different products: a 4-slot rack used for
plates and the same rack used for files are distinct uses. Two concepts with different geometry can
be the same product, such as a phone stand at two sizes. Comparing shapes alone would wrongly merge
the first pair and keep both of the second as if they were distinct.

### 7.3 Two separate similarity measures

1. **Geometric signature** (deterministic): part count per type; sorted part areas; assembled
   bounding box; joint graph shape (degree sequence). Near-equal means counts match and every
   numeric entry is within 10 %.
2. **Use signature** (deterministic, text): normalised word sets from `function.action`,
   `function.objects` and `use_context` (lower-case, stop words removed, simple stemming).
   Near-equal means the Jaccard similarity of both the action-plus-objects set and the context set
   is at least 0.5.

This text comparison is weak: it misses synonyms ("hold" and "store"). For that reason its only
effect is **grouping**, never deletion.

### 7.4 Decision rule: group, never discard

| Geometry | Use | Action |
|---|---|---|
| near-equal | near-equal | **Same concept**: keep the better-placing one as the card and list the other as a variant |
| near-equal | different | **One design, several uses**: one card, one set of cut files, listed uses |
| different | near-equal | **Variants of one use**: grouped under the use; each keeps its own geometry and validation |
| different | different | Distinct concepts |

Every proposal stays viewable in the session report, including rejected ones. The model may
suggest that two concepts are the same, but that suggestion is only displayed. The rules above
decide the grouping.

### 7.5 Diversity

Diversity cannot be guaranteed. It is **measured and reported** for each run:
- distinct geometry groups,
- distinct use groups,
- makeable concepts per group.

If fewer than N/2 distinct use groups are makeable, one top-up request (bounded to one) lists the
covered uses and asks for different ones. The user can also mark "more like this" or "not
useful", which is passed as text in the next request. Semantic comparison with embeddings
would catch synonyms. It is research-only because it sends more data to Google and costs money.

---

## 8. Quantity calculation and its guarantees

For one product with n_j parts of type j per unit, the result has three parts.

### 8.1 Verified minimum (lower bound)

- k_found is the largest k for which a placement of k × (all parts) on the inventory
  returned `success = true` *and* passed the independent validator. That proves **at least
  k_found units are feasible**. The proof is the validated layout itself, which is stored with the
  result and can be downloaded.
- Search: start at k = 1, double while successful, then bisect between the last success and the
  first failure. A cap (default 20) and a time budget limit the search.
- The greedy placer is **not monotonic**. Failing at k does not prove k is infeasible, and it can
  even fail at k while succeeding at k + 1. The search therefore reports the largest k it
  verified, not "the maximum".

### 8.2 Upper bound (no plan can exceed it)

U = min over:
- the **area bound** for each thickness group g:
  floor( Σ usable area of group-g stock that can hold at least one part of the product
  ÷ Σ_j n_j · area(part j) over parts of group g ). This is valid because parts cannot overlap.
- the **per-part bound** for each part type j:
  floor( Σ_s floor(usable area_s ÷ area(part j)) over stock s where j fits ÷ n_j ).
- the search cap.

Usable area is computed as in `sheet_geometry.usable_region`, with the margin removed; it
equals the plain rectangle area minus the margin strip. Clearances between parts are ignored,
which keeps the bound valid but loose.

### 8.3 What the UI shows

"**At least 3 units** (validated layout). **No more than 5** (area limit)." When k_found = U, the
count is exact: "Exactly 3". Between those numbers, the honest answer is "unknown". A better
nester (for example NFP-based) could raise k_found; the bound cannot be beaten by any layout.

---

## 9. Multi-product portfolio optimisation and its limits

### 9.1 Problem

Given selected products P (typically 2–5) and stock items S, choose units u_p of each product and
the parts cut from each stock item. Every unit must be complete, the layout valid, and
competition between products for the same stock shown. Quantities are never computed per product
and added.

### 9.2 Stage 1: pattern pool (placer + validator)

For each stock item s, generate patterns. A pattern is a validated placement of a multiset of
parts, possibly from several products, on s alone:
- one complete unit of p (if it fits on s alone),
- fills of p: as many parts of p as fit, in priority order,
- mixes for each pair (p, q): alternate p and q parts,
- the remainder of a fill: what is left after one complete unit.

Each pattern stores its counts a_{k,p,j}, its waste area and its largest-offcut area L_k. Every
pattern is checked by the independent validator before it enters the pool. The empty pattern is
always present. Time budget: default 10 s per plan request.

### 9.3 Stage 2: selection (integer program)

- Variables: x_{s,k} ∈ {0,1} (pattern k on stock s); u_p ∈ ℤ≥0 with u_p ≤ U_p from 8.2.
- Constraints:
  - Σ_k x_{s,k} = 1 for each s (one pattern per stock item, possibly empty);
  - Σ_{s,k} a_{k,p,j} · x_{s,k} ≥ n_{p,j} · u_p for each product p and part type j (complete
    units only).
- Lexicographic objective, solved as a sequence of integer programs, each fixing the previous
  optimum:
  1. maximise Σ_p w_p u_p (weights from user interest, default equal);
  2. minimise the number of non-empty patterns (scraps opened);
  3. maximise Σ L_k x_{s,k} (keep large reusable offcuts).
- Surplus parts in a chosen pattern (more than complete units need) are dropped before cutting.
  Removing parts from a valid layout cannot create overlap or containment violations. The final
  combined layout is still re-checked by the validator.
- Size: tens of stock items and hundreds of patterns, small for HiGHS via
  `scipy.optimize.milp`. SciPy 1.15.3 is installed but **not pinned**. Per your decision, it is
  pinned only after the formulation tests in 9.6 pass.
- Fallback (no SciPy): sequential allocation on the *remaining* inventory for every priority
  order of the selected products (at most 5! = 120 orders), keeping the best plan under the same
  lexicographic objective. This is still joint allocation, but weaker.

### 9.4 Guarantees and limits

- If the solver ends with a zero optimality gap, the plan is **the best plan among the generated
  patterns**, not a global optimum. A better pattern that the generator did not produce, because
  the placer is greedy and the pattern families are fixed, could give a better plan.
- If the time limit stops the solver, the plan is reported with its gap.
- **Global bound:** a separate relaxation using only the area constraints,
  Σ_p u_p · A_{p,g} ≤ U_g for each thickness group g, gives an upper bound on what *any* plan
  could achieve. The UI shows both: "Best plan found: 2 trays + 4 coasters. No plan can exceed 9
  weighted units (area limit)."
- One pattern per stock item: a stock item is cut once. Re-cutting the remainders is captured
  only through remainder patterns.
- Patterns are per stock item. Products whose units span several items are allowed, because
  units are counted across all items.
- The process is not modelled beyond feasibility: no cutting time, cost or machine bed size,
  unless the manufacturing adapter adds a constraint.

### 9.5 Showing competition

- **Pairwise frontier:** for p, q and t = 0..U_p, the maximum u_q with u_p ≥ t. Within one
  pool this is non-increasing in t, because each step only tightens a constraint. The tests
  assert this.
- **Contested stock:** items used by p in one frontier plan and by q in another.
- **Plan list:** up to 5 non-dominated plans (units vector, scraps opened, waste, largest offcut),
  each with validated combined sheet SVGs.
- **Remaining material:** leftover regions and suggested offcuts per item. They are saved to the
  inventory only after user confirmation.

### 9.6 Tests required before pinning SciPy

1. Hand-built instances with a known optimum (including one where independent per-product counts
   would over-promise).
2. Random small instances (≤ 4 stock items, ≤ 4 patterns each): the integer program equals brute-force
   enumeration over the pool.
3. The fallback never beats the integer program on the same pool.
4. Every chosen plan has complete units and passes the validator on real coordinates.
5. The global area bound is ≥ every plan found.
6. The frontier is non-increasing.
7. A multi-design validator entry point exists. Today `validate_layout` takes one design, so
   completeness is checked per product and per unit.

---

## 10. Data privacy, Gemini cost and offline fallback

### 10.1 What may be sent (text only, per your decision 2)

Nothing is sent until you approve AI integration and the user presses "Discover". Then only an
**envelope summary** is sent:
- material family (enum), stock class,
- thickness groups (numbers),
- the largest usable rectangles per group (numbers), item counts,
- anisotropy flags,
- the user's process (enum).

Not sent by default: scrap names, notes, condition text, photos, outlines, ids (replaced with
aliases S1…Sn), project data, activity. Free text is sent only if the user turns on "include
notes", and it is passed as quoted data, never as instructions. Before the first request in
a session, the UI shows the **exact JSON payload** that will be sent.

### 10.2 Key and logging

- `GEMINI_API_KEY` is read by the backend only. It is never sent to the browser, never logged,
  and never stored in fixtures. The `/api/*` rewrite means the browser talks only to Offcut.
- Server logs record token counts, latency, model name and an inventory hash, but never prompts
  or responses.
- SDK: the official `google-genai` (your decision 4), pinned when integration is approved.

### 10.3 Cost estimate (not measured)

Prices are from the Gemini Developer API pricing page, fetched 2026-11-30
(<https://ai.google.dev/gemini-api/docs/pricing>, which redirects to
<https://aistudio.google.com/docs/pricing>). Standard tier, USD per 1M tokens:

| Model | Input | Output (incl. thinking) | Note |
|---|---|---|---|
| `gemini-3.8-flash` | $0.75 | $3.75 | through 2026-12-31; $1.50 / $7.50 from 2027-01-01 |
| `gemini-3.5-flash-lite` | $0.30 | $2.50 | |
| `gemini-2.5-flash` | n/a | n/a | deprecated; from 2026-12-01 routes to 3.5 Flash-Lite and is billed at its rates |

The free tier is "free of charge" for both models listed, but the pricing page says free-tier
content is **used to improve Google's products** ("Used to improve our products: Yes"); paid tier: No.
Inventory data from users should therefore go only through the paid tier. The free tier is
acceptable only with synthetic fixture inventories.

Token budget per discovery request. These are estimates from the schema and prompt sizes, enforced
as caps with `max_output_tokens` and a thinking budget:

| Call | Input tokens | Output tokens (cap) |
|---|---|---|
| Generate 8 concepts | ≈ 3,000 (instructions 1,000, schema 1,200, summary 800) | 8,800 (4,800 JSON + 4,000 thinking) |
| Repair round (batched; ≤ 2) | ≈ 8,200 (base + up to 8 concepts + error codes) | 8,800 |
| Diversity top-up (≤ 1) | ≈ 3,500 | 8,800 |

| Scenario | Tokens in / out | 3.8 Flash | 3.5 Flash-Lite |
|---|---|---|---|
| Typical (generate + 1 repair) | 11,200 / 17,600 | ≈ $0.074 | ≈ $0.047 |
| Worst case (all 4 calls at cap) | 22,900 / 35,200 | ≈ $0.149 | ≈ $0.095 |
| Development: 200 worst-case requests | | ≈ $30 | ≈ $19 |

Output caps dominate the estimate, so real cost should be lower. It is unmeasured until
the first approved call. Real counts come from the response `usage_metadata` and are reported
per request.

Cost controls:
- a server-side per-request ceiling (refuse if the cap-based estimate exceeds it);
- a daily request limit (`OFFCUT_AI_DAILY_LIMIT`);
- an in-memory cache keyed by inventory hash and settings;
- tests replay recorded responses and never call Gemini.

Recording the fixtures needs about 10–20 approved calls (≈ $1.50–$3 worst case at 3.8 Flash).

Schedule risk: deprecations and price changes on 2026-12-01 fall four days before the deadline.
The model name is an environment variable (`OFFCUT_GEMINI_MODEL`), and nothing depends on a
specific model.

### 10.4 Offline fallback

No key, no approval, a network error, a quota or rate error, a timeout (default 30 s per call) or a
cost ceiling hit: the API returns `{"error": "AI discovery unavailable", "fallback": "builtin"}`.
The UI then shows the built-in designs labelled "built-in". Inventory, placement, quantities,
portfolio plans, projects and fabrication files all work without AI.

---

## 11. Limits of the current geometry engine

| Area | Limit | Consequence |
|---|---|---|
| Placement | Greedy bottom-left over a grid (step max(w,h)/100) plus edge and vertex candidates; not optimal, not monotonic in k | Quantities are verified minimums |
| Rotations | 0/90/180/270 only (`ALLOWED_ROTATIONS`) | Diagonal nesting not found |
| Scope per call | `place_design` and `validate_layout` handle one design | Portfolios need a multi-design entry point |
| Part shapes | Perimeter minus edge-open cutouts. Parts whose cutouts leave interior holes fall back to the full outline; no part-in-hole nesting | Schema v1 excludes holes and through-tabs |
| Stock | Rectangular sheets in the UI. Irregular and damaged sheets are backend-only and untested (section 2) | Summary uses rectangles until tested |
| Assembly | Only the phone stand's hand-written integration check exists | Needs the 2.5D checker (6.3) |
| Joints | Cross-lap edge slots only | Schema v1: slot interlock and glue |
| Kerf | Not modelled; clearance and margin only | Laser kerf is an assumption the user sets |
| Material behaviour | No bending, compression or strength model; flute direction is a geometric check | No physical claims |
| Stock classes | Sheets only | Linear and block stock need new adapters |
| Speed | About 0.2–1 s per placement call; ideas search about 2.5 s with a process pool | Quantity, repair and pattern searches need time budgets |

---

## 12. Prior systems and research gaps

Limitations come from the papers' own discussion where available; otherwise they are marked
"my reading".

- **Fabricaide** (Sethapakdi, Anderson, Sy, Mueller; CHI 2021). Live feedback that packs a user's
  laser-cut design onto the real remaining sheets, including sheets with holes. The user supplies
  the design. Strength and flexibility are listed as future work. *Closest prior work for
  placement onto scraps. Offcut's placement is not new.*
- **Scrappy** (Wall, Jacobson, Vogel, Schneider; CHI 2021). Scrap objects as infill in FDM prints.
  A different process and goal.
- **XR-penter** (Iyer, Dogan, Larsson, Igarashi; CHI 2025). XR design with digital twins of scrap
  wood and guided cutting. The user designs (my reading); no automatic proposals or multi-product
  planning.
- **Stock-constrained design** (Brütting, Senatore, Fivet et al.: structures from reused
  elements) and **zero-waste furniture** (Koo, Hergel, Lefebvre, Mitra; IEEE TVCG 2017). They
  optimise a given design type against stock. No open-ended proposals.
- **kyub** (Baudisch et al., CHI 2019) and **Boxes.py** (parametric boxes and trays with kerf
  settings). The user picks the product type. Boxes.py is a generator catalogue.
- **Autodesk 123D Make / Slicer for Fusion 360.** 3D model to interlocking slices, on new stock.
- **SVGnest / Deepnest.** NFP nesting with a genetic search; tighter layouts than Offcut. No
  product, assembly or unit-completeness model.
- **Cutting stock and assortment** (Gilmore and Gomory pattern formulation; later multi-size
  and defect-aware work, e.g. Arbib et al. on glass). The mathematics of section 9 is established.
  Here it is applied to user-chosen generated concepts and personal stock.
- **Text-to-CAD research** (MUSE arXiv 2605.28579; BenchCAD; CADSmith; CADCodeVerify; "Done Is
  Not Correct" arXiv 2611.10063). These report large losses from executable output to valid
  geometry to usable design, and silent failures. That is why every concept passes
  deterministic checks and why the AI never writes CAD code here.
- **Consumer AI upcycling apps** (Revolvo, UpcycleMe, Crafty AI, CraftCycle, ReCraft AI). Photo
  or text to ideas and guides. From their public descriptions (not tested), I found no measured
  dimensions, cut geometry, fit validation or multi-product planning.

Gaps found by this search (absence of evidence, not proof):
1. open-ended proposals rejected unless they compile and fit measured stock;
2. multi-product planning over a personal scrap inventory with visible trade-offs;
3. reported rejection rates of AI-proposed physical designs against real inventories.

---

## 13. Defensible differentiation

The claims Offcut can demonstrate and test:
1. **Validate-or-reject discovery.** Every concept shown as makeable passed C1–C9 on the user's
   inventory. The run report shows the counts proposed, compiled, makeable and rejected per check.
2. **Joint quantities.** "At least / no more than" per product, and portfolio plans with
   frontiers, contested stock and remaining material, labelled "best among generated patterns".
3. **One geometry source.** The preview, part SVGs, combined sheets and assembly view come from
   the same validated coordinates. No AI image is used as geometry.
4. **Honest labels** (6.1) and **works without AI** (10.4).

Claims Offcut must not make:
- novelty from using Gemini;
- new or optimal placement;
- global optimality of plans;
- usefulness, strength or stability;
- any waste or success figure not computed from a stored run.

---

## 14. Phased implementation plan

Today is 2026-11-30; the deadline is 2026-12-05. Estimates are working days, including tests.
Each phase ends with the full suite green (176 baseline, then all backend, Vitest and
Playwright) and a status note in `docs/audit-and-plan.md`.

| Phase | Content | Days | Needs approval |
|---|---|---|---|
| 0 | First git commit of the current tree; this document reviewed | 0 | LICENSE name, commit |
| 1 | Tests for the existing Milestone 1 code (the probe cases in 2.5 plus edge cases); decide whether to gate the new fields | 0.5 | yes (you paused M1) |
| 2 | Design IR, `flat-sheet/1` schema, compiler C1–C4, phone stand as IR (vertex-equal to `parts.py`) | 1 | yes |
| 3 | 2.5D assembly checker C5–C8 (6.3) with real-geometry tests | 1 | yes |
| 4 | Quantity search: verified minimum + upper bound, for built-in designs and compiled concepts; fix the overstated wording (2.6) | 0.5 | yes |
| 5 | Gemini service with `google-genai`: summary, payload preview, structured output, repair, rejection report, grouping (7.4), cost controls, fallback; fixtures recorded once | 1 | **API spending, SDK pin** |
| 6 | Frontend: discovery page, concept detail (existing `AssembledView`, part SVGs), labels, `concepts` IndexedDB store (additive) | 1–1.5 | yes |
| 7 | Portfolio: multi-design validator, pattern pool, sequential fallback, then integer program after the 9.6 tests | 1.5–2 | SciPy pin after tests |
| 8 | Finish irregular scraps in the UI (tracing, calibration, confirmation) | 1.5 | yes |

Total: about 8–9 days, so **not everything fits before the deadline.** A realistic demonstrator
for 2026-12-05 is phases 0–4 plus either phase 5+6 (AI discovery) or phase 7 with the sequential
fallback (portfolio without AI). Doing both risks finishing neither. Phases 1–4 and 7 need no
API spending. Phases 8 and the research-only items follow after the deadline.

---

## 15. Open decisions

1. Approve this document and the repository status (section 2).
2. Make the first git commit (and confirm the LICENSE name).
3. Phase 1: write tests for the Milestone 1 code, and keep the new fields reachable or gate them?
4. Demonstrator focus for 2026-12-05: AI discovery (phases 5–6) or the portfolio (phase 7)?
5. When AI is approved: model (`gemini-3.8-flash` or `gemini-3.5-flash-lite`), paid tier,
   per-request ceiling and total development budget.
6. Fix the overstated sentence on the designs page (2.6) as part of phase 4?

---
## 16. Free-only discovery router (added 2026-12-04)
Status: **experimental, development script only.** No API route, no UI. Not proven until a recorded run reaches Layout verified.

- `backend/offcut/ai_discovery.py` gains **discover-v2** beside v1 (v1 unchanged): exactly one concept; the inventory block
  sends each piece's real outline and every excluded region (holes travel as `damaged_mm`, as the app sends them), never only
  the bounding box; a complete `flat-sheet/2` response schema with every property required; `parse_reply_v2` = `parse_reply`
  plus "exactly one concept". The inventory model has no condition field, so condition is not sent.
- `backend/offcut/ai_providers.py` (no network or SDK code): `FreeOnlyPolicy`, `GeminiProvider`, `GroqProvider`,
  `ProviderRouter`, `RouterConfig.from_env`. Transports: `scripts/gemini_transport.py` (`gemini_router_transport`, google-genai
  as pinned) and `scripts/groq_transport.py` (standard-library HTTPS, no new dependency).
- Free-only rule: a provider is called only if its model has `free_tier: true` evidence in `backend/offcut/ai_free_tier.json`
  that has not passed its `expires_utc` (2026-12-31) and is younger than `max_age_days`, **and** the owner attests the account
  is on the free tier (`OFFCUT_AI_*_ACCOUNT_TIER=free`). The attestation is the owner's statement, labelled
  `FREE_TIER_ATTESTED`; it is **not** provider verification, because neither provider reports the tier through its API.
  `OFFCUT_AI_FREE_ONLY` must be `true`; there is no paid mode.
- Routing: Gemini first. The fallback (Groq) is used only for quota, billing, model-unavailable, transient and timeout
  failures, and only if it is itself attested free. Never for invalid input, malformed or truncated replies, redirects or
  verifier results. At most 2 provider calls per run, each provider at most once, no retries, no redirects (both transports
  refuse them, so no key is forwarded).
- Usage: every call is reserved in `.offcut-private/ai-usage.jsonl` (fixed path, gitignored) and flushed to disk before it
  is made; the daily limit counts reservations, so failed, fallback and interrupted calls count.
- Approval: a live run needs `--approve` with the full 64-character approval sha256 printed by the dry run. It binds the
  request, provider order, models, output caps, reasoning settings, attempts and timeout; any change needs a new approval.
  Router records (`submission/ai-runs/*.router.json`, gitignored) hold inventory ids and measurements, never scrap names or keys.
- Verification is unchanged: the proposal goes through `evaluate_one`. Success is the existing `layout_verified` or
  `joints_verified` stage; anything else is reported with its stage and first error.
- Tests: `backend/tests/test_ai_router.py` and `backend/tests/test_ai_router_safety.py` (offline; the real parser and verifier
  on the L scrap; the real transports over in-process HTTP handlers, so redirects and single attempts are tested without network).
- Observation (2026-12-04): google-genai 3.3.0 serialises `thinkingConfig` with snake_case keys (`thinking_level: "LOW"`).
  Whether the API applies it is confirmed only by the first live call (recorded `tokens_thinking`).

### 16.1 In-app flow (added 2026-12-04)
- Discover Designs has an "AI design discovery" panel (`frontend/components/designs/AiDiscoveryPanel.tsx`). The user picks
  one scrap, then "Show what would be sent" calls `POST /api/v2/ai/discover/preview`, which builds the exact discover-v2
  request (real outline, holes and damage as excluded regions; no names), the route, each provider's free-tier decision and
  the approval hash. It never calls a provider.
- "Ask the AI for one design" calls `POST /api/v2/ai/discover/run`, the only route that can reach a provider
  (`backend/offcut/ai_api.py`). It is refused unless `OFFCUT_AI_APP_LIVE=1` and `OFFCUT_AI_APPROVED_SHA256` (the hash the
  page showed) are set on the engine, the router configuration is valid and free-only, a provider is attested, the request
  is local, the approval is unused (it is marked used before the call), no other run is in progress and the daily limit
  allows it. The router, ledger and verifier are unchanged.
- The run's proposal goes through the existing `evaluate_batch`; the response carries provenance kind `ai` (model, UTC time,
  request and response hashes, usage). The user saves it as the current check, and Check Proposals, the proposal page
  (layout and cutting sheet), and Production Plan use it as they use any check.
- Recorded runs (`submission/ai-runs/*.router.json`) can be re-checked with `POST /api/v2/ai/runs/evaluate`, labelled
  "recorded, not live". The proposal is re-parsed from the recorded raw reply, whose sha256 must match the record.
