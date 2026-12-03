# W1d design: joint engagement (C6), object fit (C8), stock identity, deterministic e2e

Status: **revision 4, awaiting final approval. Do not implement yet.**

Revision history:
- Revision 1: approved in review, with corrections.
- Revision 2 (2026-12-01): six corrections, marked "Corrected (rev 2)".
- Revision 3: six further points, marked "Corrected (rev 3)".
- Revision 4: three points, marked "Corrected (rev 4)":
  - pairwise and scene-wide insertion;
  - the C8 coordinate range;
  - legacy slot identity.

Sections without a mark restate what was already approved. Where this file and `design.md` section 5 differ, this file wins
for C6 and C8.

Scope:
- `notch` and `cross_lap` joints only, `flat-sheet/2` only, and the 2.5D case only (right prisms whose planes are parallel to
  coordinate planes).
- No new joint types. No change to `fabrication/parts.py`, the protected tests or the prototype package (`flat-sheet/1`, which
  this design does not touch).
- Out of scope and unchanged: `holes`, `tab_in_hole`, `glue`, `host_edge` seating (deferred, see 4.4), measured slot clearance
  (planned, see 2.4), structural assessment, assembly sequence planning and provider calls.

## 1. Frames and tolerances

- **World frame.** Right-handed x, y, z, in millimetres.
  - Each instance maps its part frame (u, v, n) onto world axes through its `assembly` entry, as today.
  - Axis names are unsigned, so every part axis maps onto a positive world axis.
  - A part occupies its outline in (u, v) and the interval `[n_offset, n_offset + T]` along n.
  - Below, `ê_a` is the world unit vector for axis a, and `X·ê_a` is a world coordinate.
- **Numerical tolerance.** It is used for floating-point comparison only and never stands in for a fabrication allowance:
  - `EPS_LEN = 1e-6 mm`, `EPS_AREA = 1e-6 mm²`, `EPS_VOL = 1e-6 mm³`.
  - Parallel test: a direction counts as parallel to an axis when the sine of the angle between them is ≤ `EPS_ANG = 1e-9`.
- **Fabrication allowances.** These are provisional defaults, and each is reported in the result with its value and source:
  - joint play: 0 to 0.5 mm;
  - seat tolerance: 0.5 mm;
  - object clearance: 0.2 mm;
  - slot clearance: 0.2 mm total (see 2.4).

  The object clearance and the slot clearance are separate constants and are never substituted for each other.
- **Collision thresholds.** The C5 threshold stays at 1 mm³ for undeclared contact. Inside a declared joint, C6 allows at most
  `EPS_VOL`. They are separate constants and are pinned separately in `test_thresholds.py`.

## 2. Slots

### 2.1 Stable slot IDs
Each slot has a declared `id` matching `^[a-z][a-z0-9_]{0,15}$`, unique within its part. A slot is referenced as
`<instance>/<slot id>`, for example `WALL#2/s1`. Reordering a part's slots does not change any reference.

### 2.2 Slot void
- The void of a slot is the material actually removed: `void = slot_rect ∩ outline`, extruded over the part's thickness.
  It is not the nominal rectangle.
- A slot whose void has area below `EPS_AREA` is rejected (`SLOT_EMPTY`).
- `solid(P)` is the part's outline minus all of its voids, extruded. `prism(P)` is the outline extruded with no voids removed.

### 2.3 Slot width — Corrected (rev 2)
- **No width field.** Symbolic widths are removed. A `flat-sheet/2` slot is `{"id", "edge", "at_mm", "depth_mm"}`. A `width`
  key is refused with `SLOT_WIDTH_NOT_ALLOWED`.
- **Derived width.** At compile time, `nominal_width_mm = mate_thickness_mm + slot_clearance_total_mm`, where
  `slot_clearance_total_mm` is defined in 2.4.
- **Mate thickness.** It is the thickness of the joint's other member. A slot in no joint is cut for the proposal's stock class
  thickness. It is recorded with `width_basis = "stock_class_thickness"` and gets a `SLOT_UNJOINED` warning. In W1d every part
  comes from one stock class, so both bases give the same number.
- **Rounding.** Thickness and clearance are rounded to 0.01 mm before they are added, so the width is exact to 0.01 mm.
- **Record.** The compiled result records every derived value, as shown below. The cutting sheet uses `nominal_width_mm` and
  nothing else.

```jsonc
"slots": [{"slot": "WALL#1/s1", "part_id": "WALL", "nominal_width_mm": 4.2, "mate": "BASE#1",
           "mate_thickness_mm": 4.0, "slot_clearance_total_mm": 0.2, "slot_clearance_basis": "process_default",
           "process": "knife", "width_basis": "mate_thickness", "depth_mm": 20.0, "void_area_mm2": 80.0}]
```

### 2.4 Slot clearance — Corrected (rev 3)
- **Definition.** `slot_clearance_total_mm` is the **total** clearance across the slot: `nominal_width − mate_thickness`.
  It is not a per-side value. For a centred mate, the gap per side is half of it.
- **What it is.** It is a property of the cutting process, here `knife`. It is not a property of the material, and it is not
  a tolerance for any other joint or check. It does not drive object clearance (C8), seat tolerance or joint play limits.
- **W1d value.** `0.2 mm`, with basis `process_default`. It is an assumption shared with the generators, not a measurement.
- **`MaterialIn.fit_clearance_mm` is not used.** No interface sets this field, the engine never reads it, and it records no
  process, cut date or mate thickness. W1d ignores it. If a material in the bound class has it set, the result carries an
  `FIT_CLEARANCE_IGNORED` note that says why, and the slot still uses the process default. The field stays accepted, so v1
  requests are unchanged.
- **Measured clearance is planned, not designed here.** It would need a per-process test-fit record (process, mate thickness, the
  cut width, the result, the UTC date), attached to a stock class. Until it exists, no measured value can change a slot width.
- **Frozen into the design.** Three things carry the clearance:
  1. The process and clearance are inputs to `stock_class_id` (3.1).
  2. The compiled result records `slot_clearance_total_mm`, `slot_clearance_basis` and `process` (2.3).
  3. The design ID hash includes `stock_class_id`, `slot_clearance_total_mm` and `slot_clearance_basis` explicitly. `ID_VERSION`
     is incremented, because the ID inputs change: `width` is removed, and `stock_class_id` and the basis are added.

  A different clearance or process gives a different class, a different ID and different cut widths. A saved design never picks
  up a new clearance silently: re-verification against a changed class returns "out of date".

### 2.5 Legacy `"T"` data — Corrected (rev 3)
Where legacy data appears:
- Saved batches of version 3 hold `flat-sheet/2` proposals whose slots carry `"width": "T"` and have no `id`.
- The batch rows also hold `compile_options.stock_group` and `compile_options.thickness_mm`.
- The fixtures `backend/tests/data/phone_stand.flat-sheet-2.json` and `frontend/test/fixtures/proposals-evaluate-v2.json` also
  contain `"T"`.

The v4 reader in `lib/storage/` converts each v3 row in memory, and never writes back to the stored row:

1. **Unambiguous slots** are converted. A part qualifies when every slot has `width` exactly equal to the string `"T"` and no
   `id`. The conversion removes `width` and assigns `id`s `s1`, `s2`, ... in stored order.
   - Removing `width` cannot change geometry, because `"T"` meant thickness + 0.2, which is the derived width.
   - Assigning ids in stored order is deterministic.
2. **Ambiguous slots are rejected.** Any other `width` value is reported as `LEGACY_SLOT_AMBIGUOUS`, with the JSON path. The
   proposal is shown as "cannot be converted" and is not compiled. Rejected values include:
   - a number, even 4.2;
   - `"t"`, `" T"`, `"2T"` or `null`;
   - a missing `width`;
   - a slot that already has an `id` together with `"T"`.
3. **Stock rebinding.** The reader looks up the current inventory's stock classes that have the saved `thickness_mm`.
   - Exactly one class: it binds that class. This is not a guess: under the old rule, the same scraps formed the group.
   - No class: the result is "out of date".
   - Two or more classes, for example 4 mm cardboard and 4 mm plywood: the reader reports `LEGACY_STOCK_AMBIGUOUS`, and the
     user has to choose. Nothing is compiled until they do.
4. **Design IDs.** The old ID is kept as `legacy_design_id`. The detail page finds the row by the stored ID and shows the new ID,
   with "ID changed by the format update". That page re-verifies live as before.
5. **Slot identity — Corrected (rev 4).** Assigning `s1`, `s2`, ... in stored order cannot silently break a reference. The
   basis for that is below.
   - **References inside a proposal: none can exist.** Before W1d, the `flat-sheet/2` schema refused `joints`
     (`proposal_schema_v2.py`, `_NOT_YET`). `assembly` entries name instances, not slots. So no stored v2 proposal refers to a
     slot.
   - **References outside a proposal: positional, in stored results only.** The W1c compiler identifies a slot in three ways:
     - the JSON pointer `path` (`/parts/{pi}/slots/{si}/...`);
     - a 1-based `data.slot`;
     - message text such as "WALL slot 2" (`proposals_v2.py`, lines 196 to 250; `proposal_migration.py`, lines 104 and 105).

     These are kept in the findings of saved v3 batch rows.
   - **The mapping is fixed and one-to-one.** Under the conversion, position `si` (0-based) becomes `s{si+1}`. That is exactly
     the old `data.slot` number, and `path` index `si` points at the same array element. JSON array order is preserved by
     IndexedDB's structured clone, and the conversion neither reorders nor removes slots.
   - **Stored findings are never re-attached.** Findings in a v3 row are shown only as that row's stored record, labelled
     "stored result (before the format update)". They are never re-keyed to slot ids or merged with a live result. The live
     result comes from re-verification and uses the new ids, so a stale positional reference cannot be shown as a current one.
   - **After W1d,** v2 findings identify slots by `"slot": "<instance or part>/<id>"`. The JSON pointer `path` stays, because it
     locates the input field. It is no longer used to identify the slot.

   **Rejected records.** The whole proposal is rejected and shown as "cannot be converted", with nothing compiled, when any of
   these hold:
   - `LEGACY_SLOT_AMBIGUOUS`: any slot condition in point 2.
   - `LEGACY_RECORD_UNEXPECTED`: the v3 proposal has a `joints` or `functional_checks` key, or any slot has an `id`. v3 data
     cannot contain these, so their presence means the record was not produced by W1c.
   - `LEGACY_RECORD_INCONSISTENT`: a stored finding of the row refers to a slot that does not exist in the stored proposal.
     For example, `path` `/parts/0/slots/3/...`, or `data.slot` 4, when part 0 has two slots. It also covers a part index
     beyond `parts`, and a finding whose `part_id` does not match the part at that index. The stored findings and the proposal
     then disagree about which slot is which, and no conversion can be shown to keep the attribution.
   - `LEGACY_SLOT_COUNT`: a part has more than 8 slots, so ids could not stay within the schema limit.

   Rejection is reported per row, with the JSON path and the code. The stored row is not modified.

Server side:
- The backend accepts no legacy form. `width` is always refused.
- The v1→v2 migration emits no `width`. Its record lists each derived width and its basis.

The two fixtures are rewritten. Before that, the W1c compile output is pinned as a golden file (section 8, L1).

## 3. Stock identity and compatibility

### 3.1 Identity — Corrected (rev 3: process inputs)
```
stock_class_id     = "sc-"  + first 12 hex of SHA-256(canonical JSON {
                        "category": <Category>, "thickness_mm": <rounded to 0.01>,
                        "process": {"kind": "knife", "slot_clearance_total_mm": 0.2,
                                    "slot_clearance_basis": "process_default"}})
inventory_revision = "inv-" + first 12 hex of SHA-256(canonical JSON of the available scraps of all classes:
                        id, stock_class_id, outline, damaged regions, quantity; sorted by id)
```
`G1`, `G2`, and so on are display labels, assigned per inventory revision. They are never identity.

### 3.2 Binding
- **Naming the class.** A compile, evaluate or verify request names the stock class in one of two ways:
  - as a `stock_class_id`;
  - as a display label, together with the `inventory_revision` the label was read from.
- **Stale revision.** If the request's revision is not the current one, it fails with 409 `INVENTORY_STALE`, and the response
  carries the current revision.
- **Recorded binding.** The compiled result records the `stock_class_id`, the class's category, thickness and process, and the
  `inventory_revision`.

### 3.3 Placement uses only the bound class — Corrected (rev 2)
- **Candidates.** By default the placer receives only scraps whose `stock_class_id` equals the proposal's. Thickness alone never
  allows a substitution between categories.
- **Exclusions.** Each scrap that is left out is listed once in `excluded_stock`, with the reason `STOCK_CLASS_MISMATCH`.
- **Empty class.** If the class has no scraps, C4 fails with `NO_STOCK_IN_CLASS` and there is no fallback.
- **Substitution.** It is not implemented, and no request field allows it. A future substitution would have to be:
  - explicit, naming both classes;
  - recompiled for the target class;
  - reported with `substituted_from` and `substituted_to`;
  - given a new design ID.

  It is never inferred from thickness.
- **Stock groups.** `stock_groups.py` changes to one group per stock class. Labels may renumber; IDs do not change.
- **`flat-sheet/1`.** These proposals are unchanged and report "stock class not bound (flat-sheet/1)".

## 4. Joint engagement (C6)

### 4.1 Schema — Corrected (rev 3: `host_edge` removed)
```jsonc
"joints": [
  {"id": "j1", "type": "notch", "host": "BASE#1/s1", "guest": "WALL#1", "seat": "slot_bottom", "insert": "-z"},
  {"id": "j2", "type": "cross_lap", "a": "DIV_A#1/s1", "b": "DIV_B#1/s1", "seat": "mutual_bottoms", "insert": "-z"}
]
```
- `insert` is the direction in which the moving member travels to its final position. The moving member is the guest for a
  notch and `a` for a cross-lap.
- `seat` must be `slot_bottom` for a notch and `mutual_bottoms` for a cross-lap.
- `"seat": "host_edge"` is refused with `SEAT_TYPE_DEFERRED` (see 4.4).
- Joint `id` matches `^j[0-9]{1,3}$` and is unique.
- A slot can be in at most one joint (`SLOT_IN_TWO_JOINTS`).

### 4.2 Notch rules
Notation for a notch:
- Host H has slot s, on edge e, at position `at`, with width w and depth d.
- `ê_d` is the world axis of the slot's depth direction: the axis that the host's v maps to for `v_min` and `v_max`, or u for
  `u_min` and `u_max`.
- `ê_w` is the world axis of the slot's width direction. `ê_h` is the world axis of the host's n.
- Guest G has thickness t_G.

Rules:
- **N0 orientation:** G's n axis must map to `ê_w`, and `insert` must be `±ê_d` (`JOINT_ORIENTATION`).
- **N1 play:** `0 ≤ w − t_G ≤ 0.5` (`JOINT_PLAY`). In W1d this is always 0.2 mm, but it is kept as a check against compiler
  errors.
- **N2 interference:** `vol(solid(G) ∩ solid(H)) ≤ EPS_VOL` (`JOINT_INTERFERENCE`).
- **N3 occupancy:** `vol((solid(G) ∩ prism(H)) \ void_s) ≤ EPS_VOL` (`JOINT_OUTSIDE_SLOT`).
- **N4 engagement:** `vol(solid(G) ∩ void_s) > EPS_VOL` (`JOINT_NOT_ENGAGED`). Without it, a guest far from the slot would pass
  N2 and N3 trivially.
- **N5 seating:** `slot_bottom`, see 4.4.
- **N6 insertion:** see 4.5.

### 4.3 Cross-lap rules
For slot s_a on A and slot s_b on B:
- N0 applies to each slot, with the other member as the guest.
- N1 applies to each slot, against the other member's thickness.
- N2 applies between `solid(A)` and `solid(B)`.
- N3 and N4 apply to each slot.
- Seating uses `mutual_bottoms` (4.4).
- Insertion uses four checks: pairwise and scene-wide, each in both directions (4.5).

### 4.4 Seating — Corrected (rev 3)
**Common rule.**
- A seat compares a **reference face** R, with plane coordinate c_R and unit outward normal `n̂ = σ ê`, against the candidate
  **bearing faces** F_i of the other member. ê is a world axis and σ ∈ {+1, −1}.
- **Candidates.** A face F_i is a candidate only if it is planar, lies in a plane `X·ê = c_i`, and has outward normal `−n̂`,
  using the parallel test of section 1.
- **Projection.** `proj(F)` is the orthogonal projection along ê onto the reference plane, given in the plane's two world
  coordinates. For a face in a plane `X·ê = const`, the projection is an exact translation.
- **Signed gap.** `g_i = σ (c_i − c_R)`. A positive gap means the faces are apart. A negative gap means the bearing face has
  passed through the reference plane into the reference member.
- **Overlapping faces.** `O_i = R ∩ proj(F_i)`. The overlapping set is `E* = { i : area(O_i) > EPS_AREA }`.
- **Governing face.** If `E*` is empty, the seat fails with `SEAT_NO_BEARING_FACE`. Otherwise `g_min = min over E* of g_i`.
  The contact set is `C = { i ∈ E* : g_i ≤ g_min + EPS_LEN }`, and `A = area(⋃ over i ∈ C of O_i)`. Overlaps are counted once.
- **Pass.** The seat passes when `−EPS_LEN ≤ g_min ≤ seat_tolerance` and `A > EPS_AREA`.
  - A gap outside that range fails with `SEAT_GAP` (`measured` = g_min, `limit` = the bound that was crossed).
  - Too little contact fails with `SEAT_NO_CONTACT` (`measured` = A).
  - The result reports R's plane (axis and c_R), n̂, g_min, A and the contact faces.
- **Non-parallel faces.** A face that is not parallel to R is never a bearing face. It can at most touch R along a line or at a
  point, so it would contribute zero area. Such faces are excluded before any gap is computed. If they penetrate the reference
  member, N2 reports that as volume. A slanted shoulder therefore never seats, which is conservative.

**`slot_bottom` (notch).**
- **R.** R is the part of the void boundary lying on the bottom line. For a slot on a `*_max` edge, that line is
  `depth coordinate = edge − d`. For a `*_min` edge it is `edge + d`. In the plane coordinates (`ê_w`, `ê_h`):
  `R = { (p, q) : p ∈ B_w, q ∈ [h_off, h_off + T_H] }`.
  - `B_w` is the union of the intervals, along the width axis, of the segments of `∂void_s` that lie on the bottom line.
  - It is usually the full width, but it is shorter where the outline cuts into the slot.
- **Plane coordinate.** c_R is the bottom line mapped to world coordinates.
- **Normal.** σ = +1 for a `*_max` edge and −1 for a `*_min` edge. The normal points from the host material toward the mouth.
- **Bearing faces.** They are G's side faces: each edge segment of `∂(outline_G \ voids_G)` whose outward 2D normal maps to
  `−n̂`, extruded over G's thickness interval along `ê_w`. Under N0, such a segment runs along `ê_h`, so
  `proj(F) = [g_off, g_off + t_G] × [q0, q1]`, where [q0, q1] is the segment's extent along `ê_h`.

**`mutual_bottoms` (cross-lap).**
- **Normals.** Let `insert = s ê_i`, with s ∈ {+1, −1}.
  - The reference face R is the bottom face of s_a, with normal `+s ê_i` (toward A's mouth, which faces `insert`).
  - The bearing face is the bottom face of s_b, with normal `−s ê_i`.
  - Both faces are perpendicular to ê_i by construction: slots are axis-aligned rectangles on bounding-box edges.
- **Formulas.** The common rule applies with ê = ê_i and σ = s, so `g = s (c_b − c_a)` and `A = area(proj R_a ∩ proj R_b)`.
- **Mouths.** If either mouth condition of 4.5 fails, the seat is reported as `not_computed`, with that reason, and the joint
  fails.

**`host_edge`: deferred.**
- **Reason.** Under N0 and N3, a notch guest cannot touch the host's edge face beside the mouth with positive area.
  - The guest's extent along `ê_w` is its thickness interval `[g_off, g_off + t_G]` everywhere.
  - N3 places the part of the guest inside the host prism within the void. With play ≥ 0, that interval lies inside the mouth
    interval `[at − w/2, at + w/2]`.
  - The host's edge face beside the mouth lies at `u ∉ (at − w/2, at + w/2)`.
  - So the overlap of the projections has zero area, or is a line when play = 0.
- **Consequence.** A rigorous `host_edge` seat would need a different guest model, such as a stepped tab or a guest wider than
  the slot. That is a new joint type and outside W1d.
- **Test.** The refusal (`SEAT_TYPE_DEFERRED`) is tested, and so is the argument, on a constructed case where the area is zero.

### 4.5 Insertion — Corrected (rev 2, rev 3 and rev 4)
Insertion is checked at two scopes. Each scope is computed and reported on its own, so a reader can tell whether a failure
comes from the joint's own geometry or from the rest of the object.

**Common definitions.**
- Let P be the moving member and `d̂` the unit direction in which it travels into its final pose.
- For a set of fixed pieces O:

  ```
  s(P, O)        = min { t ≥ 0 : bbox(P − t·d̂) ∩ bbox(⋃O) = ∅ } + 1 mm      (start fully clear of every piece in O)
  sweep(P, d̂, O) = solid(P) ⊕ { −t·d̂ : t ∈ [0, s(P, O)] }    (exact: a prism swept along an axis is a prism, using Shapely)
  blocked(P, d̂, O) = [ (Q, vol(sweep ∩ solid(Q))) for Q in O if that volume > EPS_VOL ]
  ```

- **Mouth facing.** "Slot s's mouth faces direction d̂" means that the outward normal of the edge s opens from (+u for `u_max`,
  −v for `v_min`, and so on) maps to d̂ in the world. This is a property of one slot. It does not depend on scope.

**1. Pairwise insertion (joint validity).** O is the partner only. It answers one question: can the two members be brought
together along the declared direction at all?
- **notch:** `pair_insert` needs `blocked(G, insert, {H}) = []` and the host slot's mouth facing `−insert`.
- **cross_lap:** two named checks:
  - `pair_insert_a` needs `blocked(A, insert, {B}) = []` and s_a's mouth facing `insert`.
  - `pair_insert_b` needs `blocked(B, −insert, {A}) = []` and s_b's mouth facing `−insert`.
- **The two pairwise volume tests must agree.** This holds only for the two-body case. For a rigid translation, the interiors
  of `A + t·d̂` and `B` meet exactly when the interiors of `B − t·d̂` and `A` meet. So the two pairwise volume tests must give the
  same pass or fail, although their volumes may differ.
  - Both are computed, as a cross-check of the sweep code.
  - A disagreement raises `INSERTION_INCONSISTENT`, an internal error that is never shown as a pass.
  - A pairwise result that differs by direction can only come from the mouth condition (test X3).

**2. Scene-wide insertion (insertion with the rest of the object in place).** O is every other instance in its final pose,
including the partner: `O = scene \ {P}`.
- It answers a narrower question: can P be inserted along this direction from fully outside the object, after every other
  piece is already in place?
- **notch:** `scene_insert` needs `blocked(G, insert, scene \ {G}) = []`.
- **cross_lap:** two named checks:
  - `scene_insert_a` needs `blocked(A, insert, scene \ {A}) = []`.
  - `scene_insert_b` needs `blocked(B, −insert, scene \ {B}) = []`.
- **The two directions may differ.** The equivalence argument above covers two bodies only. A third piece can lie on one
  member's path and not on the other's. So different results are expected, and they are not an inconsistency. Each blocked
  result names every blocking instance and its swept interference in mm³.
- **Invariant, used as a cross-check.** The scene sweep starts at least as far out as the pairwise sweep, and its obstacle set
  includes the partner. So if a pairwise volume test fails, the matching scene-wide test must fail too. A scene pass after a
  pairwise volume failure raises `INSERTION_INCONSISTENT`.
- **What a scene-wide failure means.** "Not insertable last along this direction." A buildable object might still be assembled
  by inserting this member before the blocking piece. W1d does not search orders, so it reports the failure and does not
  claim the object is unbuildable.

**Joint result.** A joint passes insertion only if all of these pass:
- for a notch: `pair_insert` and `scene_insert`;
- for a cross-lap: `pair_insert_a`, `pair_insert_b`, `scene_insert_a` and `scene_insert_b`.

The two directions must both pass at both scopes. The result reports each check separately:

```jsonc
"insertion": {
  "pairwise": {"insert_a": {"passed": true,  "mouth_ok": true, "blocked_by": []},
               "insert_b": {"passed": true,  "mouth_ok": true, "blocked_by": []}},
  "scene":    {"insert_a": {"passed": false, "blocked_by": [{"instance": "LID#1", "swept_mm3": 1600.0}]},
               "insert_b": {"passed": true,  "blocked_by": []}}
}
```

Codes:
- `INSERTION_MOUTH`: a slot opens the wrong way. Pairwise only.
- `INSERTION_BLOCKED_PAIRWISE`: the partner is in the way.
- `INSERTION_BLOCKED_SCENE`: a third piece is in the way, given that pairwise passed.

Each code carries the check name, the slot, and the blocking instances.

**Assembly sequence check (not implemented, not in W1d).** This would show that some order and some paths bring every piece to
its final pose without passing through pieces already placed. Scene-wide insertion is not this check. It tests one member,
inserted last, along one declared direction, and searches no order.
- Every result whose joints pass lists `{"check": "assembly_sequence", "status": "not_checked", "reason": "Each joint was
  checked for insertion last along its declared direction, with all other pieces in place. No assembly order was searched."}`.
- `joints_verified` never implies that the object can be assembled in any particular order.

### 4.6 Joint result states — Amended (milestone 4)
- The joints result is one of `verified`, `failed`, `not_declared` or `not_applicable`.
- A design with no declared joints is `not_declared`. It never reaches `joints_verified`, and its result says "No joints
  declared; joint engagement was not checked."
- *Amendment approved in the milestone 4 review:* a design with exactly one physical piece is `not_applicable`, and its
  result says "Single-piece design: there is no joint to check."
  - **Precedence:** `not_applicable` takes precedence over `not_declared`.
  - **Why no conflict is possible:** a single-piece design cannot declare a valid joint. The two members must be different
    pieces (`JOINT_MEMBERS_SAME`, C1), so such a proposal is rejected before C6 runs.
  - **Quantity:** one part with quantity 2 is two pieces, so it is `not_declared`, not `not_applicable`.
  - **Stage:** `not_applicable` never reaches `joints_verified`, and C6 is listed as not run with the reason above.

## 5. Object fit (C8) — Corrected (rev 2 and rev 3)

### 5.1 Schema
```jsonc
"functional_checks": [{"id": "f1", "kind": "object_fits", "object": "pen",
  "box_mm": [w, d, h], "at_mm": [x, y, z],   // axis-aligned box, min corner, world frame
  "up_axis": "+z", "support": "below" | "none", "clearance_mm": 0.2}]   // up_axis and support required
```
The **bottom face** of the box is the face whose outward normal is `−up`. Its coordinate along the up axis is
`b = at[k]` if up is positive, and `b = at[k] + box[k]` if up is negative, where k is the up axis.

### 5.2 Validation before geometry
**Value limits** (`OBJECT_BOX_INVALID`). All values must be finite, and:
- `1 ≤ box_mm[i] ≤ 2000`;
- `0 ≤ clearance_mm ≤ 5`.

**Envelope.** The envelope is the box grown by `clearance_mm` on every face except the bottom face. So it grows by 2c on each
horizontal axis and by c on the up axis.

**Input coordinate range — Corrected (rev 4).** The box and its envelope must lie within `[−2000, 4000]` mm on every world
axis. Otherwise the proposal is refused at C1 with `OBJECT_OUT_OF_RANGE`, `measured` set to the coordinate and `limit` set to
the bound.

*What kind of limit this is.* It is an **input-range limit of the product**. It is not a geometric result, and it is never
reported as infeasibility. Its value is derived from limits the `flat-sheet/2` schema already enforces on pieces
(`proposal_schema_v2.py`, `COORD_MAX_MM = 2000`):
- outline coordinates are in `[0, 2000]`;
- assembly offsets are in `[−2000, 2000]`;
- thickness is at most 12 mm (`proposals.py`, `MAX_THICKNESS_MM`), so along a piece's normal it reaches at most
  `2000 + 12 = 2012`.

Any axis can be a piece's u, v or n axis. So every point of every piece lies within `[−2000, 4000]` on every axis, and that is
the tightest per-axis range the schema guarantees.

*Purpose:*
1. **Bounded computation.** Without a bound, finite values such as 1e300 would give infinite or meaningless areas and volumes.
2. **Tested range.** The geometry code and its tests cover coordinates inside the piece range. Near 4000 mm, double precision
   resolves about 1e-12 mm, far below `EPS_LEN`.
3. **Nothing checkable is lost.** A part of the box beyond the range can touch no piece. Rejecting it only refuses objects that
   extend past the region any declared design can occupy.

*What it is not.* A box inside the range is never rejected for its position. Whether the object actually fits is decided only by
the geometric checks F1 and F2 below, and failures there use the geometric codes (`OBJECT_COLLIDES`, `OBJECT_CLEARANCE_SHORT`,
`OBJECT_UNSUPPORTED`). `OBJECT_ENVELOPE_INFEASIBLE` from revision 3 is withdrawn. The case where clearance makes an object fail
to fit is `OBJECT_CLEARANCE_SHORT`.

*If the schema limits change,* this range is recomputed from them in code (`world_range()` in one place) and not restated as a
literal.

### 5.3 Checks
**F1 free space.** Two volumes are computed against every piece, using `solid` with voids removed:
- `vol_box = vol(box ∩ solid(piece))`;
- `vol_env = vol(envelope ∩ solid(piece))`.

Results:
- `vol_box > EPS_VOL`: `OBJECT_COLLIDES`, with `measured` = vol_box and the piece.
- `vol_box ≤ EPS_VOL < vol_env`: `OBJECT_CLEARANCE_SHORT`, with `measured` = vol_env and `limit` = clearance_mm. The object
  would fit with zero clearance, but not with the clearance asked for. This is a failure.
- Faces that only touch give a volume of 0 and pass.

**F2 support, only for `support: "below"`.** This applies the common seat rule of 4.4:
- The reference is the box's bottom face, given as the footprint rectangle in the plane normal to up.
- The candidates are piece faces whose outward normal is `+up`:
  - a flat piece's top or bottom face, as `outline \ voids`;
  - a standing piece's side faces, as edge segments with outward normal mapping to `+up`, extruded over the piece's thickness.
- Slanted faces never count, and void areas are never support.
- The gap is `g = b − c_face` along up.
- The test passes when `−EPS_LEN ≤ g_min ≤ seat_tolerance` and `support_area = area(⋃ over the contact set of
  (face ∩ footprint)) > EPS_AREA`.
- A failure is `OBJECT_UNSUPPORTED`, with `measured` set to g_min or to the area.
- A gap of up to 0.5 mm counts as resting. That is the provisional seat tolerance, and the result shows it.

**`support: "none"`.** F2 does not run.
- The result records `{"support": "not_checked", "reason": "declared support: none"}`.
- No text in the API or UI may call the object supported, resting or held.

### 5.4 Result
- The object-fit result is one of `verified`, `failed` or `not_declared`, for each check and overall.
- With `support: "none"`, a passing check reads "free space verified; support not checked".
- The overall result is `verified` only if every declared check passed.

## 6. Stages and results

```
rejected < compiled < parts_fit_stock < layout_verified < joints_verified
object_fit:  verified | failed | not_declared          (a separate result, not a rung)
structural:  not_assessed                              (always)
```

- `assembly_checked` is removed from the ladder.
- `joints_verified` requires all of:
  - `layout_verified`;
  - at least one declared joint;
  - every declared joint passing.
- `resolve_stage` remains the only place where stage and status are decided. `IMPLEMENTED_CHECKS` gains C6 and C8.
- The client guards refuse unknown stage names and `assembly_checked`.
- Saved batches move to version 4 (see 2.5 and section 9).
- Steering and the UI change "Assembly checked" to "Joints verified (each joint on its own)". The "not checked" list always
  includes assembly sequence, structural behaviour, and support for any `support: "none"` check.

## 7. Deterministic e2e — Corrected (rev 2 and rev 3)

### 7.1 Build directories
| Command | Writes | Lock | How it is run |
|---|---|---|---|
| `pnpm build` | `.next` | `.next.lock` | `node scripts/next-locked.mjs build` |
| `pnpm dev` | `.next` | `.next.lock` | `node scripts/next-locked.mjs dev` |
| `pnpm start` | `.next` (`trace`, cache) | `.next.lock` | `node scripts/next-locked.mjs start` |
| `pnpm test:e2e` | `.next-e2e` | `.next-e2e.lock`, held for the whole run | `node scripts/e2e.mjs` |
| Playwright `webServer` (frontend) | `.next-e2e` | inherits the e2e lock | `node scripts/next-locked.mjs start --inherit` |
| `vitest`, `tsc` | neither | none | they do not load `next.config` and do not write build output |

- `next.config.ts` reads `OFFCUT_NEXT_DIST_DIR`. Only `.next` (the default) and `.next-e2e` are accepted, and any other value
  throws. Next resolves the value relative to the project directory.
- Each script resolves the project directory once from `import.meta.url`. It passes it as `cwd` and checks that the absolute
  path of the build directory is `<frontend>/<name>`.

### 7.2 Locks cannot be bypassed through Next
- `next.config.ts` exports a function of `phase`. For every phase except `PHASE_INFO`, it requires the environment variable
  `OFFCUT_BUILD_LOCK_NONCE` to equal the `nonce` in `<distDir>.lock`. Otherwise it throws:
  "Run Next through pnpm build / dev / start / test:e2e; the build directory is locked by …" or "… is not locked".
- `next build`, `next dev` and `next start` all load `next.config` before they write. So a direct
  `node node_modules/next/dist/bin/next …`, `pnpm exec next …` or `npx next …` fails before writing, whichever directory it
  targets.
- `playwright test` run directly fails the same way, because its web server has no nonce.
- `--inherit` does not acquire or release a lock. It only passes on the parent's nonce, which the config then checks against
  the lock file.
- **Residual bypasses, documented:**
  - editing `next.config.ts`;
  - copying a nonce into the environment by hand;
  - running Next somewhere it cannot find `frontend/next.config.ts`, which cannot write to `frontend/`'s build directories.
    The stray `D:\offcut\.next\trace` from 23 November is that case. It is reported, not deleted.
- **Unverified claim.** That Next writes nothing before the config throws is checked by test E6. If E6 shows a write, the guard
  is reported as incomplete, and the claim is withdrawn.

### 7.3 Lock protocol
**Acquire.** `fs.openSync(lockPath, "wx")`, which is atomic. The lock records `{pid, hostname, command, dist_dir, started_utc,
nonce}`, with a random nonce.

**Busy.** If a live process holds the lock, exit with code 75 and name the holder. There is no waiting, polling or retry loop.

**Release.** On exit, `SIGINT` and `SIGTERM`, remove the lock only if its nonce is ours.

**Stale lock.** A lock is stale only if all of these hold:
1. the file parses;
2. its hostname is this machine's;
3. `process.kill(pid, 0)` throws `ESRCH`.

Recovery renames the lock to `<lockPath>.stale-<utc>`, keeping it, and retries `wx` once. If two processes recover at once, one
gets `ENOENT` and exits with code 75.

**Never recovered automatically:**
- a lock that does not parse;
- a lock from another host;
- a lock whose pid is alive, including a reused pid.

The message names the file and says to remove it by hand once no build is running.

### 7.4 BUILD_ID checks (no delays)
1. Acquire the e2e lock.
2. Build into `.next-e2e`.
3. Read `BUILD_ID`. Fail if it is missing.
4. Refuse to start if port 3000 is bound. `reuseExistingServer` is false for the frontend.
5. The `webServer` waits on its URL.
6. Before the tests, `GET /_next/static/<BUILD_ID>/_buildManifest.js` must return 200.
7. After the tests, BUILD_ID must be unchanged.
8. Release the lock.

Diagnostics go to `frontend/test-results/e2e-diagnostics/`: `DEBUG=pw:webserver` output and an `fs.watch` log of `.next-e2e`.

## 8. Test plan — Corrected (rev 3)

Every geometric expectation below is calculated by hand and written into the test with its working. No result is mocked.
Common fixture values: T = 4.0 mm, slot clearance 0.2 mm total, so w = 4.2 mm; seat tolerance 0.5 mm; object clearance 0.2 mm.

**Slots and clearance (S).**
- S1: the derived width is 4.2, `slot_clearance_basis = "process_default"`, `process = "knife"`, and the record is complete.
- S2: a `width` key is refused with `SLOT_WIDTH_NOT_ALLOWED`.
- S3: a material with `fit_clearance_mm = 0.5` still gets a 4.2 mm slot and an `FIT_CLEARANCE_IGNORED` note. Its
  `stock_class_id` equals that of the same material without the field.
- S4: the design ID changes when the clearance or its basis changes, by direct calls to the ID function.
- S5: `ID_VERSION` is incremented, and old IDs are not reproduced.
- S6: duplicate slot ids are refused, and so is a reference to a slot that does not exist.
- S7: reordering a part's slots leaves all references valid and keeps the geometry vertex-equal.

**Legacy `"T"` (L).**
- L1: before any code change, the current W1c compile output is pinned to `backend/tests/data/legacy_t_golden.json`, with the
  SHA-256 of the code files that produced it. The output pinned is the outlines with slots, the slot rectangles and the SVG path
  data, for the phone stand v2 and every v2 fixture proposal. After the change, the converted proposals compile to vertex-equal
  outlines (within 1e-9 after normalising vertex order) and the same slot widths. The phone stand v2 gives identical placement
  on the existing five stock cases.
- L2: the v4 reader converts a v3 row. The output has no `width`, has ids `s1..sn` in stored order, and the stored row is
  byte-identical after reading.
- L3: ambiguous slot data is rejected with `LEGACY_SLOT_AMBIGUOUS` and the correct path, once for each of: `4.2`, `"t"`, `" T"`,
  `"2T"`, `null`, a missing `width`, and an `id` together with `"T"`. Nothing is compiled.
- L4: stock rebinding with one matching class binds it; with none gives "out of date"; with cardboard and plywood both at 4 mm
  gives `LEGACY_STOCK_AMBIGUOUS`, and nothing is compiled.
- L6, slot identity:
  - A part with three slots gets `s1`, `s2`, `s3`. A stored finding with `path` `/parts/0/slots/1/at_mm` and `data.slot` 2
    refers to the element that became `s2`. That mapping is computed, not assumed.
  - The stored finding is shown only under "stored result (before the format update)", never re-keyed, and never merged into
    the live result.
- L7, rejection of each unexpected or inconsistent record, with nothing compiled and the stored row byte-identical:
  - `LEGACY_RECORD_UNEXPECTED` for `joints`, `functional_checks`, and a slot `id`.
  - `LEGACY_RECORD_INCONSISTENT` for a finding at `/parts/0/slots/3` on a part with two slots, for `data.slot` 4, for part
    index 5 of 2, and for a `part_id` that does not match.
  - `LEGACY_SLOT_COUNT` for a part with 9 slots.
- L5: the v1→v2 migration emits no `width`, and its record lists the derived widths. The existing `SLOT_WIDTH_NOT_EXACT`
  refusal still holds.

**Stock (K).**
- K1: `sc-` and `inv-` IDs are stable when the scraps are reordered.
- K2: 4 mm cardboard and 4 mm plywood give different classes.
- K3: placement for a cardboard proposal ignores a plywood scrap and lists it in `excluded_stock`. The layout uses only cardboard.
- K4: an empty class gives `NO_STOCK_IN_CLASS` with `measured = 0`, and there is no fallback.
- K5: a stale revision gives 409 `INVENTORY_STALE` with the current revision.
- K6: stock groups are now per class: two categories at one thickness give two labels.

**Notch (N).** Host 100 × 60, slot on `v_max` at u = 50, depth 20. Guest 4 mm thick.
- N-a: a guest centred in the slot, resting on the bottom, passes. The hand values are: the bottom plane is v = 40 with normal
  +v; g = 0; and A = 4.0 × 4.0 = 16 mm². The bottom region is 4.2 × 4.0, and the guest face is 4.0 × 4.0.
- N-b: a guest raised by 0.3 mm passes with g = 0.3. Raised by 0.5 mm, it passes (boundary). Raised by 0.5 + 1e-4 mm, it fails
  with `SEAT_GAP` and `measured` 0.5001.
- N-c: a guest lowered by 0.01 mm gives g = −0.01. It fails `SEAT_GAP`, and N2 reports interference of 4.0 × 4.0 × 0.01 =
  0.16 mm³. C5 at 1 mm³ still passes, which proves the thresholds are separate.
- N-d: a guest whose bearing edge is slanted at 10° fails with `SEAT_NO_BEARING_FACE`.
- N-e: the guest is 4.0 mm in a 4.2 mm slot, so centred it has 0.1 mm free on each side.
  - Offset by 0.1 mm along the width, it touches the slot wall and passes N2 and N3 (0 mm³; boundary).
  - Offset by 0.2 mm, it reaches 0.1 mm into host material over the slot depth. N3 fails with 0.1 × 20 × 4 = 8 mm³ outside the
    slot, and N2 reports the same 8 mm³.
- N-f: a guest 30 mm away fails N4 (`JOINT_NOT_ENGAGED`) and passes N2 and N3.
- N-g: `"seat": "host_edge"` is refused with `SEAT_TYPE_DEFERRED`. Separately, a constructed contact gives area 0 under the
  common rule, which demonstrates the argument in 4.4.
- N-h: an insertion path through another feature of the host is blocked. The sweep interference is hand-computed.

**Cross-lap (X).** A in the x–z plane, B in the y–z plane, both 100 × 60, insert = −z.
- X1: matched slots (A's opens down, B's opens up, each 30 deep) pass. All four insertion checks pass (pairwise and scene-wide, in both directions; with no other piece, the scene is the pair).
  So does
  `mutual_bottoms`, with g = 0 and A = 4.0 × 4.0 = 16 mm².
- X2: the X1 slots, with A placed 5 mm higher. A's slot bottom is at z = 35 and B's at z = 30. With s = −1,
  g = −(30 − 35) = 5. This fails `SEAT_GAP` (`measured` 5, `limit` 0.5). Both insertion checks pass, and N2 gives 0 mm³.
- X3, asymmetric (one direction passes, the other fails, and the joint fails):
  - **A.** Slot s1 on `v_min` at u = 50, depth 30. Its mouth faces −z = `insert`.
  - **B.** B's outline has an open notch from the top, drawn into the polygon itself, at y ∈ [47.9, 52.1], z ∈ [30, 60]. B's
    declared slot s1 is on `u_max` at v = 10, depth 5, so its mouth faces +y.
  - **Volumes.** A passes through B's outline notch, so both volume sweeps give 0 mm³.
  - **Expected.**
    - `pair_insert_a` passes;
    - `pair_insert_b` fails with `INSERTION_MOUTH` (s_b's mouth faces +y, not +z);
    - both scene checks pass their volume tests (0 mm³), because the mouth condition is pairwise only;
    - N4 for s_b fails;
    - the seat is `not_computed`;
    - the joint and the joints result are `failed`;
    - the stage stays `layout_verified`.
- X4, scene-wide asymmetric (pairwise passes, one scene direction fails, and the joint fails):
  - **Setup.** The X1 pair, plus a lid `LID#1` lying flat at z ∈ [60, 64] over x, y ∈ [0, 100]. The lid rests on the top edges
    of A and B, so it touches them (0 mm³) and is connected (C7).
  - **Expected.**
    - `pair_insert_a` and `pair_insert_b` pass, with 0 mm³ each.
    - `scene_insert_a` fails with `INSERTION_BLOCKED_SCENE`, blocked by `LID#1` with 1600 mm³. A comes from above, and its
      footprint is x ∈ [0, 100], y ∈ [48, 52], so 100 × 4 = 400 mm². A's material reaches z = 60 at every x, so the sweep
      covers the lid's full 4 mm thickness over that footprint: 400 × 4 = 1600 mm³.
    - `scene_insert_b` passes. B comes from below, and its sweep stays at z ≤ 60, so it only touches the lid (0 mm³).
    - The joint is `failed`, and the stage stays `layout_verified`.
    - No `INSERTION_INCONSISTENT` is raised, because a difference between directions in the scene is expected.
- X5: an injected sweep error that negates `d̂` in one pairwise direction only raises `INSERTION_INCONSISTENT`. It is never
  shown as a pass.
- X6, scene-wide failure in both directions:
  - **Setup.** X4, plus a base plate `BASE#1` at z ∈ [−4, 0] over x, y ∈ [0, 100].
  - **Expected.**
    - `scene_insert_a` is blocked by `LID#1` (1600 mm³).
    - `scene_insert_b` is blocked by `BASE#1`. B's footprint is x ∈ [48, 52], y ∈ [0, 100], so 400 mm², and B's material
      reaches z = 0 at every y: 400 × 4 = 1600 mm³.
    - Each result names only its own blocker.
    - Pairwise still passes in both directions.
- X7, a pairwise failure implies a scene failure:
  - **Setup.** The X1 geometry with `insert = +z`, which is the wrong way.
  - **Expected.** Both pairwise checks fail with `INSERTION_MOUTH` and `INSERTION_BLOCKED_PAIRWISE`.
    - Pairwise A: A comes from below. Its material at x ∈ [48, 52], y ∈ [48, 52], z ∈ [30, 60] sweeps through B's material
      there at z ∈ [0, 30]: 4 × 4 × 30 = 480 mm³.
    - Pairwise B: by the same argument, 480 mm³.
    - Both scene checks also fail, as the invariant requires.
- X8: an injected scene check that leaves the partner out of O, run on X7, raises `INSERTION_INCONSISTENT` through the
  invariant. It is never shown as a pass.

**Sequence (Q).**
- Q1: X1 passes, and its result lists `assembly_sequence: not_checked` with the reason text from 4.5. No field or UI text calls
  the order of assembly verified.
- Q2: in X4, the scene failure message says "not insertable last along -z with all other pieces in place". It does not say the
  object cannot be assembled.

**Object fit (F).** A base plate lies flat with its top at z = 4, and two walls stand 40.4 mm apart (inside faces). The box is
40 × 40 × 50, up = +z, clearance 0.2.
- F1: the box rests on the base at z = 4 between the walls. Both g = 0 and the support area of 1600 mm² pass.
- F2, gap boundary: a box raised by 0.5 passes; raised by 0.5 + 1e-4, it fails `OBJECT_UNSUPPORTED` with `measured` 0.5001.
- F3, penetration: a box lowered by 0.01 gives `OBJECT_COLLIDES` with 40 × 40 × 0.01 = 16 mm³. A box lowered by 1e-7 also
  gives `OBJECT_COLLIDES`, with 40 × 40 × 1e-7 = 1.6e-4 mm³.
  - *Corrected in the milestone 3 review.* This plan earlier said the 1e-7 case "passes, within `EPS_LEN`". That was wrong.
    F1 compares a shared **volume** with `EPS_VOL` = 1e-6 mm³, and 1.6e-4 mm³ is above it. Only the seat gap (−1e-7 mm, a
    length) is within `EPS_LEN`, so F2 alone would pass.
  - The threshold is kept at 1e-6 mm³: over a large face, even a film thinner than `EPS_LEN` is a real overlap.
- F4: with half the footprint over the base edge, the support area is 800 mm². With the footprint just touching the base edge,
  the area is 0 and the check fails `OBJECT_UNSUPPORTED`.
- F5: two overlapping supports give a union area counted once. The hand value is less than the sum.
- F6: a footprint over a slot void excludes the void: 1600 − 4.2 × 20 = 1516 mm².
- F7: the only face below is slanted, so the check gives `OBJECT_UNSUPPORTED` with `SEAT_NO_BEARING_FACE`.
- F8, clearance-expanded envelope: the walls are at 40.4 mm.
  - With clearance 0.2, the envelope is 40.4 mm wide and passes (touching, 0 mm³).
  - With walls at 40.3 mm and clearance 0.2, the check gives `OBJECT_CLEARANCE_SHORT` with vol_box = 0. The centred envelope,
    40.4 wide, reaches 0.05 mm into each wall over its depth of 40.4 mm and its height of 50.2 mm (the bottom is not grown). So
    vol_env = 2 × 0.05 × 40.4 × 50.2 = 202.808 mm³. The walls are 80 mm long and 60 mm tall, so they cover the envelope.
  - With walls at 39.9 mm, the check gives `OBJECT_COLLIDES`.
- F9, input coordinate range (a product limit, not a geometric result):
  - A box with its top at z = 3999.8 and clearance 0.2 has its envelope reach 4000.0. It is accepted (boundary).
  - Top at 3999.9 gives an envelope at 4000.1. It is refused at C1 with `OBJECT_OUT_OF_RANGE`, `measured` 4000.1 and `limit`
    4000. No response contains "infeasible".
  - A bottom at z = −2000 is accepted. A bottom at −2000.01 is refused.
  - A box inside the range but away from all pieces is not refused for position. The test places it at (3000, 3000, 3000),
    so no piece lies under its footprint. F1 passes, and F2 fails geometrically with `OBJECT_UNSUPPORTED` and
    `SEAT_NO_BEARING_FACE`.
    - The distinction is kept: a box at z = 3000 directly above a piece has a candidate face under it, so the same rule
      gives `SEAT_GAP` instead.
    - Neither case is an input-range refusal. That is only `OBJECT_OUT_OF_RANGE`, outside [−2000, 4000]. (Accepted in the
      milestone 3 review.)
  - `world_range()` equals the value derived from `COORD_MAX_MM` and `MAX_THICKNESS_MM`, and changes if they change. This is
    tested by patching the constants.
- F10, value limits: `box_mm` 1 is accepted and 0.99 refused; `clearance_mm` 5 is accepted and 5.01 refused, as is −0.01. A
  missing `up_axis` or `support` is refused.
- F11, `support: "none"` with a floating box: F1 runs, and support is `not_checked`. A string scan of the API response and the
  rendered UI finds no "supported", "resting" or "held".
- F12: with up = −z and a hanging configuration, the bottom face is at `at[z] + box[z]`. The hand values are checked.

**Stages (G).**
- G1: a design with no joints is `not_declared` and never reaches `joints_verified`.
- G2: `resolve_stage` refuses C6 as passed while any declared joint failed.
- G3: the client guards refuse `assembly_checked` and unknown stages.
- G4: `structural` is always `not_assessed`.
- G5: the "not checked" list is present and complete on every verified result.

**Mutation script.** New cases, each of which must be caught:
- dropping the sweep term;
- negating the seat normal σ;
- counting union support twice;
- using C5's 1 mm³ inside C6;
- skipping the mouth condition;
- using the slot clearance as the object clearance;
- using only the partner as the scene obstacle set, caught by X4 and X6;
- requiring the two scene directions to agree, caught by X4;
- passing a joint on pairwise results alone, caught by X4.

**Build and e2e (E).**
- E1: the lock module, tested for acquire, busy (exit 75 with no wait), stale with a dead pid (renamed, kept, reacquired),
  foreign host (refused), unparsable lock (refused), and two processes recovering at once (one wins).
- E2: `next.config` throws in every writing phase when there is no nonce or a wrong nonce. It accepts the correct nonce, and it
  rejects a distDir other than the two allowed.
- E3: `pnpm build` and `pnpm dev`, run at the same time, give one success and one exit 75.
- E4: `pnpm test:e2e` while `pnpm dev` holds `.next.lock` runs normally, because the directories are separate.
- E5: `playwright test` run directly fails at web-server start with the lock message.
- E6: a direct `node node_modules/next/dist/bin/next build` fails, and no file under `.next` or `.next-e2e` changes. This is
  checked by comparing the tree before and after: paths, sizes, modification times and BUILD_ID.
- E7: the full Playwright suite, through `pnpm test:e2e`, run twice from a deleted `.next-e2e`. Each run gets a new BUILD_ID, and
  the build manifest probe passes.

**Regression (every phase).**
- The 176 baseline tests;
- the full backend suite;
- the golden test;
- the mutation script;
- Vitest, `tsc` and `next build` (through the wrapper);
- Playwright through the wrapper.

The prototype hashes are checked against `$env:TEMP\proto_hashes_before.txt` before and after.

## 9. Compatibility changes for the changelog

- **Schema and IDs:**
  - `flat-sheet/2` slots: `width` removed and `id` added.
  - `ID_VERSION` incremented, so every v2 design ID changes. Saved rows keep `legacy_design_id`.
- **Stock:**
  - Stock groups are per stock class.
  - Placement is restricted to the bound class.
  - `MaterialIn.fit_clearance_mm` is ignored by v2 slot derivation.
- **Stages and storage:**
  - `assembly_checked` is replaced by `joints_verified`.
  - Saved batches are now version 4. v3 rows are converted on read, not rewritten.
- **Build:**
  - The e2e build directory is now `.next-e2e`.
  - Every `next` command goes through the build lock, and a direct `next` call is refused by `next.config`.
