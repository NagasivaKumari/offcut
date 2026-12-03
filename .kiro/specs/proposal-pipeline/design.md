# Proposal pipeline: consolidated design

Status: **approved 2026-12-01.** See `requirements.md` for traceability and `docs/spec-reconciliation.md` for the decisions.
Sections 1 and 4 describe what W1a built (for v1 proposals). Sections 2, 3 and 5 are design only. Section 7 records decisions.

## 1. Flow

```
 proposal JSON (v1 or v2) ── lower v1→v2 ──► parse (C1) ──► compile (C1-C3) ──► assembly (C5, C7; C6, C8 planned)
        │                                                                              │
   source set by server                                         fit to stock sizes (C4) ──► cut layout + independent validation (C9)
   (builtin | imported | gemini*)                                                      │
                                                                         resolve_stage(passed, failed)
                                                         rejected < compiled < parts_fit_stock < layout_verified < assembly_checked
 * gemini only with a recorded provider call
```

Every group of checks collects all of its failures and then stops. Execution order differs from the ladder: collision (C5) and
connectivity (C7) run during compilation, but the ladder puts them after the stock checks, because the ladder orders *what has
been established*, not *when it ran*. The stage is computed once, from the set of checks that passed, by `stages.resolve_stage`.
It is the only place status is decided.

### Stage rules
- A rung needs its checks to have passed and the rung below to be reached. Nothing is inferred from a check that did not run.
- A result lists every transition attempted, with the checks required and the ones missing, so a reader can see why it stopped.
- `resolve_stage` raises if asked to count C6 or C8 as passed. This is the guard against promoting a result by mistake.
- `status` is `verified` only when the stage is `layout_verified` or higher and no check failed. It is never decided anywhere else.
- A proposal that compiles but fails on the stock stays at `compiled` and is rejected with `failed_at = "material"`. A design with
  a collision also stays at `compiled` (C1 to C3 passed) and is rejected with `failed_at = "compile"`, because C5 failed.

## 2. `flat-sheet/2`

> Amended by `w1d-design.md`. Slots have an `id` and no `width`, and the width is derived. Joints and functional checks follow
> that file, and so does stock binding by `stock_class_id`. The schema below is the original sketch.

```jsonc
{
  "schema": "flat-sheet/2",
  "name": "1..60 chars",
  "purpose": "<= 400",  "use_context": "<= 200",
  "function": {"action": "<= 60", "objects": ["<= 40 each, max 5"]},
  "stock_group": "G1",                    // alias from the inventory facts; the server substitutes the measured thickness T
  "material_family_hint": "corrugated_cardboard",   // display only
  "parts": [{                             // 1..12
    "id": "[A-Z][A-Z0-9_]{0,15}", "label": "1..40", "quantity": 1,
    "outline": [[u, v], ...],             // 3..200 points, mm
    "slots":   [{"edge": "u_min|u_max|v_min|v_max", "at": 0, "width": "T", "depth": 0}],
    "holes":   [{"x": 0, "y": 0, "w": 0, "h": 0}],   // closed rectangular slots, for tab joints. Placement treats a part with holes as solid (see section 6)
    "grain": "any|along_u|along_v"
  }],
  "joints": [{"type": "slot_interlock|tab_in_hole|glue", "a": "<instance>", "b": "<instance>"}],
  "assembly": [{"instance": "...", "u_axis": "x", "v_axis": "y", "n_axis": "z", "u_offset": 0, "v_offset": 0, "n_offset": 0}],
  "functional_checks": [{"kind": "object_fits", "box_mm": [x, y, z], "at": [x, y, z]}],
  "assembly_steps": ["<= 300 each, max 20"],
  "assumptions": ["<= 200 each, max 10"]
}
```

`holes` and `tab_in_hole` are additions to A's schema. Reason: tab-and-slot joinery is the most common
construction for flat-pack objects, and without it the proposals collapse into variants of slotted boards.

## 3. v1 lowering

A v1 part becomes a four-vertex outline. `edge: "top"` becomes `v_max`, `"bottom"` becomes `v_min`. The numeric slot
width is kept as a `width_mm` escape that is valid only for lowered v1 input and is rejected in native v2. Thickness
becomes an explicit stock group of one. The equivalence test (AC2) compares parts, cutouts, assembly and placement.

## 4. Records

```jsonc
{"code": "SLOT_WIDTH", "check": "C3", "severity": "error", "path": "/parts/0/slots/0/width",
 "message": "...", "measured": 3.0, "limit": 4.2, "unit": "mm"}
```
`data` from the shipped v1 findings maps to `measured` and `limit`. The v1 `data` object stays for compatibility.

## 5. Assembly check (C5 to C8)

Valid only for the 2.5D case: right prisms whose planes are parallel to coordinate planes, rigid.

- **Parallel pieces:** shared volume = thickness-interval overlap × area of the 2D intersection.
- **Perpendicular pieces:** V = ∫ a(z) · b(z) dz, where a and b are slice lengths. Both are piecewise linear in z, so the
  product is quadratic between breakpoints and Simpson's rule is exact on each piece.
- Collision: V > 1 mm³. Contact: V ≤ 1 mm³ and distance ≤ 0.01 mm.
- C6: a `slot_interlock` passes when the mating piece's solid lies inside the slot region and the two solids share no volume.
  `tab_in_hole` passes when the tab lies within the hole with the declared clearance.
- C8: an `object_fits` box must not intersect any piece and must be supported (rest on a piece's top face).

The shipped v1 clipping test is retained as a cross-check until the integral method matches it on every test.
**It has not been compared with analytic volumes yet.** Until AC3 passes, results say "geometric check only".

## 6. Known engine limits that bear on this design

- The placer treats a part with a closed interior hole as its full outline (`placement_shape.py`, "conservative
  fallback"). Safe (it never wrongly accepts) but wasteful, and there is no part-in-hole nesting. Parts with holes have no
  tests in the repository. Acceptance for `holes` includes a validator test on a holed part.
- Four rotations only. No kerf model. Placement is a heuristic and is not monotonic in the number of copies.

## 7. Decisions

| Decision | Why | Alternative rejected |
|---|---|---|
| Keep v1 frozen, add v2 | Shipped, tested, in the UI and the fixtures | Edit v1 in place: breaks stored fixtures and the e2e test |
| Thickness from the stock group | It is a measured fact about the user's stock | Proposal declares it: the model could invent thicknesses that match nothing |
| A stage ladder, not a verdict word. Names differ from A's: `compiled`, `parts_fit_stock`, `layout_verified`, `assembly_checked`; `makeable` dropped | "Accepted" overstated what is checked, and A's `parts_fit` and `assembly_checked` did not match what is verified today. Each rung names what has been established | Keep "accepted": a reader of the code sees joint engagement is unchecked. Keep A's names: "assembly checked" would be claimed for a result whose joints were never examined |
| Declared joints | Lets C6 verify a claimed interlock, rather than inferring it from proximity | Proximity only: cannot tell a slot from a butt contact |
| No adapter framework yet | There is one geometry kind (`flat2d`). Abstractions with one implementation are speculation | Build C section 4 adapters now |
