# Design compiler (`flat-sheet/1`): design

> **SUPERSEDED on 2026-12-01 by `.kiro/specs/proposal-pipeline/design.md`.** Kept for traceability. Not deleted.

Status: **proposed, awaiting approval.**

## 1. Modules (all new, in `backend/offcut/`; existing modules unchanged except where noted)

| Module | Responsibility |
|---|---|
| `proposal_schema.py` | Pydantic models for `flat-sheet/1` (`extra="forbid"`, bounded fields) |
| `compiler.py` | `compile_proposal(proposal, thickness_mm, settings, materials=None) -> CompileResult`. Pure; builds `Part`, `Cutout`, `AssemblyPlacement` and `DesignTemplate` objects |
| `proposal_samples/*.json` | Development samples (R12) |
| `api.py` (edit) | `POST /api/v2/proposals/compile`, `GET /api/v2/proposals/samples`; additive `source` on design responses |
| `assembly_check.py` | Phase 2b only |
| `tests/test_compiler.py`, `tests/test_proposals_api.py` | Tests for A1–A11 |

Compiled designs are **not registered** in the template registry. The backend stays stateless:
a client sends the proposal again whenever it needs the design.

## 2. Schema `flat-sheet/1`

```jsonc
{
  "schema": "flat-sheet/1",
  "name": "1..60 chars",
  "purpose": "<= 400 chars",
  "use_context": "<= 200 chars",
  "function": { "action": "<= 60 chars", "objects": ["<= 40 chars", "... max 5"] },
  "material": { "family": "<Category enum>", "nominal_thickness_mm": 0.5..25 },
  "parts": [{                                  // 1..12
    "id": "[a-z0-9_-]{1,24}",
    "label": "1..40 chars",
    "quantity": 1..20,
    "outline": [[u, v], ...],                  // 3..200 points, mm, 0..2000, CCW or CW
    "slots": [{                                // 0..8, open-ended rectangles
      "edge": "u_min|u_max|v_min|v_max",       // bounding-box edge the slot opens on
      "at": 0..2000,                           // slot centre along that edge
      "width": "T",                            // literal only
      "depth": 0.1..2000
    }],
    "grain": "any|along_u|along_v"             // maps to DesignTemplate.flute_axis
  }],
  "joints": [{ "type": "slot_interlock|glue", "a": "<instance>", "b": "<instance>" }],   // <= 64
  "assembly": [{                               // exactly one per instance
    "instance": "<instance>",
    "u_axis": "x|y|z", "v_axis": "x|y|z", "n_axis": "x|y|z",
    "u_offset": -2000..2000, "v_offset": -2000..2000, "n_offset": -2000..2000
  }],
  "functional_checks": [{ "kind": "object_fits", "box_mm": [x, y, z], "at": [x, y, z] }],  // <= 4; used in 2b
  "assembly_steps": ["<= 300 chars", "... max 20"],
  "assumptions": ["<= 200 chars", "... max 10"]
}
```

`assembly` reuses the existing `AssemblyPlacement` semantics. Part (u, v) map to world axes;
thickness runs along `n_axis` from `n_offset`. There is no rotation other than axis swaps and no
mirroring. The phone stand is expressible as-is. Text fields reject control characters; the UI
renders them as text only.

## 3. Checks and rejection codes

Record format: `{code, check, path, message, measured?, limit?, unit?}`.
Stages run in order (C1, then C2 and C3, then C4 and C9). All failures within a stage are
reported. A later stage runs only if the earlier ones pass.

| Check | Code | Condition | measured / limit |
|---|---|---|---|
| C1 | `SCHEMA_INVALID` | Pydantic error: type, enum, unknown field, length, range | none (path from the error) |
| C1 | `DUPLICATE_PART_ID` | two parts share an id | none |
| C1 | `TOO_MANY_INSTANCES` | Σ quantity > 64 | count / 64 |
| C1 | `UNKNOWN_INSTANCE` | a joint or assembly entry names a non-existent instance | none |
| C1 | `ASSEMBLY_INCOMPLETE` | an instance has no placement, or more than one | none |
| C1 | `AXES_NOT_DISTINCT` | u, v, n are not a permutation of x, y, z | none |
| C2 | `OUTLINE_SELF_INTERSECTS` | `not Polygon(outline).is_simple` or not valid | none |
| C2 | `OUTLINE_NO_AREA` | area < 1 mm² | area mm² / 1 |
| C2 | `SOLID_SPLIT_OR_HOLED` | outline minus slots is not one polygon without holes | piece count / 1 |
| C2 | `FEATURE_TOO_THIN` | morphological opening with radius `min_feature_mm / 2` (mitre joins) removes a piece of area > 0.25 · `min_feature_mm`² | estimated width mm (2 · area / length of the removed piece) / `min_feature_mm` |
| C3 | `SLOT_MOUTH_NOT_ON_EDGE` | the slot mouth segment is not covered by the outline boundary (tolerance 1e-6 mm) | uncovered length mm / 0 |
| C3 | `SLOT_OUTSIDE_PART` | the slot rectangle is not inside the outline (tolerance 1e-6 mm) | area outside mm² / 0 |
| C3 | `SLOT_TOO_DEEP` | depth ≥ part extent along the slot direction | depth / extent mm |
| C3 | `SLOT_OUT_OF_RANGE` | the slot does not lie within the edge's span | `at` / span |
| C3 | `SLOTS_OVERLAP` | two slots of one part overlap with positive area | area mm² / 0 |
| C4 | `PART_EXCEEDS_ALL_STOCK` | (materials given) a part fits no sheet in any allowed rotation; reuses `compatibility.py` findings | part bbox / largest usable sheet |
| C9 | `PLACEMENT_INCOMPLETE` | placement `status == "incomplete"` | placed / total; unplaced IDs |
| C9 | `PLACEMENT_INVALID` | placement `status == "invalid"` (validator violations listed) | none |

The `FEATURE_TOO_THIN` thresholds are implementation parameters. The tests fix them:
the phone stand's 4.2 mm tabs must pass at T = 4, and a 1 mm tab must fail.

## 4. Compilation

1. Validate the schema (C1 Pydantic and the cross-field rules).
2. For each part, normalise the outline orientation (CCW). Do not translate it: the assembly
   offsets refer to the given coordinates.
3. Build slot rectangles from the edge, `at`, width (T + clearance) and depth, as `Cutout(x_lo, x_hi, y_lo, y_hi)`.
   Example: phone-stand B-slot `{edge: v_min, at: 40, depth: 12}` at T = 4 and clearance 0.2 gives
   (37.9, 42.1, 0, 12), equal to `SIDE_PANEL_BSLOT`.
4. Run the C2 and C3 checks on the real Shapely geometry.
5. Build a `DesignTemplate`:
   - `id = imported:<hash>`, `status = "experimental"`, `thickness_mm = T`, `slot_clearance_mm`;
   - `parts` and `build_parts` from the compiled parts;
   - `assembly` from the placements;
   - `flute_axis` from `grain`;
   - `assembly_steps` from the text, titled "Step n";
   - `constraints` include "Imported proposal; compiled and checked by Offcut", each assumption
     prefixed "Unverified:", and "Physical performance untested".
6. If materials are given: run C4 via `check_compatibility`, then C9 via `place_design`. The stage
   follows R9.

Response (`POST /api/v2/proposals/compile`):

```jsonc
{
  "source": "imported",
  "design_id": "imported:3f9c…",
  "stage": "rejected | parts_compiled | parts_fit",
  "checks_run": ["C1", "C2", "C3", "C4", "C9"],
  "checks_not_run": [{ "check": "C5-C8", "reason": "Assembly checks are not implemented yet (planned)." }],
  "rejections": [ /* records, empty unless rejected */ ],
  "findings":   [ /* C4/C9 records that do not reject the proposal, e.g. PLACEMENT_INCOMPLETE */ ],
  "design":     { /* same shape as GET /api/v2/designs/{id}, incl. part geometry; null if rejected */ },
  "placement":  { /* PlacementResultV2 incl. status; null without materials */ },
  "thickness_mm": 4.0, "slot_clearance_mm": 0.2
}
```

## 5. Phase 2b (separate gate): assembly checks C5–C8

These implement the architecture document, section 6.3, exactly:
- parallel prisms: interval overlap × 2D intersection area;
- perpendicular prisms: V = ∫ a(z) b(z) dz, split at the breakpoints and integrated exactly with
  Simpson's rule on each piece;
- collision when V > 1 mm³; contact when V ≤ 1 mm³ and distance ≤ 0.01 mm.

Codes: `PARTS_COLLIDE` (C5, volume mm³), `JOINT_NO_CONTACT` and `SLOT_NOT_ENGAGED` (C6),
`ASSEMBLY_DISCONNECTED` (C7, components), `OBJECT_COLLIDES` and `OBJECT_UNSUPPORTED` (C8).
Valid only under the 2.5D assumptions. Results say "geometric check only; stability and strength
not assessed".

## 6. Samples

| File | Purpose | Expected |
|---|---|---|
| `phone-stand.json` | regression: the built-in phone stand re-expressed | `parts_compiled` / `parts_fit` on 300 × 200 × 4 |
| `two-slot-card-holder.json` | a second simple slot-interlock design written for development | `parts_compiled` |
| `deliberately-infeasible-slot-too-deep.json` | deliberately infeasible | `rejected`, `SLOT_TOO_DEEP` |

Wrapper:

```json
{"sample": {"note": "Development sample written by Offcut developers. Not produced by any AI or provider.",
            "deliberately_infeasible": false, "expected_stage": "parts_compiled", "expected_code": null},
 "proposal": {}}
```
