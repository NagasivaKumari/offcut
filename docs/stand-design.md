# OFFCUT Phone Stand — Design Proposal

**Status:** Experimental — not physically validated
**Version:** 0.2 (revised pre-implementation)

> All angle presets and all physical-performance assumptions in this document are **unverified**. No physical prototype has been built or tested. Claims about stability, friction, rigidity, and minimum dimensions are informed estimates that require physical testing before the application can present them as reliable.

---

## 1. Design concept

The stand holds a phone at a fixed viewing angle using **four flat cardboard parts** that slot together without adhesive. Two identical side panels form the structural frame. Two rectangular rails span between them: a base rail at the bottom and a back rail near the top rear. All joints are cross-lap (halving) joints: each mating pair is slotted halfway through its own rail-height, so the parts interlock flush.

The phone rests at the viewing angle against the angled front face of each side panel. Its bottom edge sits in a small rectangular notch — the **cradle lip** — cut into the front face of each side panel. The cradle lip is the only horizontal surface supporting the phone. It is integral to the side panel; no additional part is required.

The design uses no adhesive. Friction in the cross-lap joints holds the assembly together. Whether friction is sufficient under phone weight is **unverified** and requires physical testing.

---

## 2. Coordinate convention

All coordinates are in millimetres. The positive x-axis runs **front-to-back** (front = toward the viewer, back = toward the table rear). The positive y-axis runs **bottom-to-top**. The z-axis runs **left-to-right** across the stand width.

Component-local coordinates place the origin at the **bottom-left corner of the component's bounding rectangle** unless otherwise stated.

---

## 3. Parameters

### 3.1 Input parameters

| Symbol | Name | Typical | Bounds | Note |
|--------|------|---------|--------|------|
| `t` | Cardboard thickness | 3–5 mm | 2–8 mm | Measured; user enters |
| `c` | Slot clearance | 0.1–0.3 mm | 0–1 mm | Chosen after fit-test coupon |
| `θ` | Viewing angle from vertical | 15°, 25°, 35° | Preset only | **Unverified** |
| `H` | Side-panel height | 80–120 mm | 60–150 mm | Adapts to scrap |
| `D` | Side-panel depth (front-to-back) | 65–100 mm | 50–120 mm | Adapts to scrap |
| `W_i` | Inner face-to-face spacing | 68–85 mm | ≥ `W_p + 2·P_mg` | Adapts to scrap and phone |
| `H_r` | Rail height (both rails) | 20–30 mm | ≥ `2·mw` | Adapts to scrap |
| `W_p` | Phone width | 68–80 mm | Provided by user | Constrains `W_i` |
| `P_th` | Phone body thickness | 7–13 mm | Provided by user | Constrains cradle-lip geometry |
| `L` | Cradle-lip height | 5–12 mm | 4–15 mm | Adapts; must be ≥ `P_th` to retain phone bottom |

### 3.2 Derived quantities

| Symbol | Formula | Description |
|--------|---------|-------------|
| `sw` | `t + c` | Slot width (slot accepts a panel of thickness `t` with clearance `c`) |
| `sd` | `H_r / 2` | Slot depth in each half of a cross-lap joint |
| `W_r` | `W_i + 2·t` | Rail length (spans outer face to outer face) |
| `P_mg` | 2 mm (minimum) | Side clearance between phone and inner face of panel |
| `mw` | 10 mm (fixed) | Minimum web width — material remaining around any slot |
| `A` | `H · tan(θ)` | Horizontal set-back of side-panel front-top corner from front-bottom |

### 3.3 Slot clearance note

`sw = t + c` applies to slots that accept a cardboard panel of thickness `t`. The cross-lap slots in the rails accept the panel edge-on. The cross-lap slots in the side panels accept the rail edge-on; the rail is `H_r` tall, but the slot that accepts the rail is only `sw` wide (the rail's thickness is `t`). Do not confuse slot width (accepts the thickness of a mating part) with slot depth (how far the cut goes into the receiving part).

---

## 4. Components

### 4.1 Side panel — parts S1 and S2 (quantity: 2, identical)

#### 4.1.1 Outline

The side panel is a pentagon (five vertices). The cradle lip is a rectangular notch cut into the angled front face.

Component-local origin: bottom-left of bounding rectangle, which is the **rear-bottom corner** of the panel (rear edge is vertical, so it aligns with the left edge of the bounding box).

**Bounding rectangle:** width = `D`, height = `H`.

The x-axis here runs left (rear) to right (front). The y-axis runs bottom to top.

**Vertices of the outer outline, before the cradle notch:**

```
V0 = (0,   0)       rear-bottom  (on table, rear edge)
V1 = (D,   0)       front-bottom (on table, front edge)
V2 = (D,   L)       front, top of cradle lip
V3 = (D-A, H)       front-top    (A = H·tan(θ), the angled-face set-back)
V4 = (0,   H)       rear-top
```

Wait — the angled face connects V1 (front-bottom) to V3 (front-top). But V2 is the cradle lip interrupt. The outline with the cradle lip integrated is:

```
V0 = (0,         0)      rear-bottom
V1 = (D,         0)      front-bottom   ← phone bottom rests here on the lip
V2 = (D,         L)      front, cradle lip top-corner (vertical front face up to lip height)
V3 = (D - A_L,   L)      lip-back-corner (horizontal lip surface, depth = A_L)
V4 = (D - A,     H)      front-top      (continuing up the angled face)
V5 = (0,         H)      rear-top
```

Where:
- `A = H · tan(θ)` — total horizontal set-back of the angled face over full height H
- `A_L = L · tan(θ)` — set-back of the angled face at height L (lip surface is perpendicular to the angled face, so it is **not** horizontal)

**Problem with that:** a horizontal lip would be simpler and more reliable for holding a phone. A lip surface that follows the angled face is not horizontal, so the phone would tend to slide down. The correct construction is:

> The cradle lip is a **horizontal step** cut into the angled front face at height `L`. The lip surface is level (horizontal). The phone's bottom edge sits on this horizontal surface.

This changes the geometry: the angled face from V1 to the lip is replaced by a vertical front edge up to `L`, then a horizontal step back, then the angled face continues to the top.

**Revised vertices (5-sided polygon, component-local, origin at rear-bottom):**

```
V0 = (0,                0)    rear-bottom
V1 = (D,                0)    front-bottom
V2 = (D,                L)    front face, top of vertical lip section
V3 = (D - x_step,       L)    back of horizontal lip surface
V4 = (D - A,            H)    front-top of angled face
V5 = (0,                H)    rear-top
```

Where `x_step` is the horizontal depth of the lip surface. For the angled face from height `L` to height `H` to remain a single straight line (the simplest cut), `x_step` must place V3 on the same line as V1→V4 extended downward. That line passes through `(D, 0)` with slope `(D - A - D) / H = -A/H`. At height `L`, the angled line is at x = `D - A·L/H`.

So:

```
V3 = (D - A·L/H,   L)
```

This means the lip surface (V2→V3) has depth `A·L/H`, which is the same as `L·tan(θ)`. For θ = 25°, L = 10 mm: depth = 10 × 0.466 = 4.7 mm. This is enough to support a phone bottom edge — **unverified**.

The angled face then runs as a single straight line from V1=(D, 0) through V3=(D − A·L/H, L) through V4=(D − A, H). These three points are collinear by construction, so the angled face is uninterrupted. The only change from the original four-vertex outline is the addition of the horizontal lip step V2 and V3, with V2 sitting on the vertical line x = D and V3 sitting on the angled line.

**Final 6-vertex outline:**

| Vertex | x | y | Description |
|--------|---|---|-------------|
| V0 | 0 | 0 | rear-bottom |
| V1 | D | 0 | front-bottom |
| V2 | D | L | lip front corner (vertical front face ends here) |
| V3 | D − A·L/H | L | lip back corner (horizontal lip surface ends here) |
| V4 | D − A | H | front-top |
| V5 | 0 | H | rear-top |

Edges:
- V0→V1: bottom edge (rests on table), horizontal, length D
- V1→V2: vertical front face of lip, height L
- V2→V3: horizontal lip surface (phone bottom sits here), depth A·L/H
- V3→V4: angled face (phone back rests here), length = √((A − A·L/H)² + (H − L)²)
- V4→V5: top edge, horizontal, length D − A
- V5→V0: rear edge, vertical, height H

The angled face V1→V2→V3→V4 (reading V1 as the base, the whole right-side profile) is a single straight line interrupted only by the lip. The vertical lip section (V1→V2) is perpendicular to the table surface, providing a positive forward stop for the phone's bottom. The horizontal lip surface (V2→V3) supports the phone's bottom edge from below. **Whether this geometry is sufficient to prevent the phone from sliding forward or tilting under its own weight is unverified and requires physical testing.**

#### 4.1.2 Slots in the side panel

**Base-rail slot (B-slot):**
- Opens from the **bottom edge** (V0→V1) downward (i.e., the slot is a rectangular notch cut into the bottom edge, open toward the bottom).
- Slot width: `sw = t + c` (accepts the thickness of rail B1)
- Slot depth: `sd = H_r / 2`
- Centre x-position: `x_B` (measured from rear edge, V0)
- Constraint: `x_B − sw/2 ≥ mw` (web between slot and rear edge) AND `D − (x_B + sw/2) ≥ mw` (web between slot and front face)
- Default: `x_B = D / 2` (centred front-to-back), subject to the above constraints.

**Back-rail slot (K-slot):**
- Opens from the **rear edge** (V0→V5) inward (slot is a rectangular notch cut into the rear edge, open toward the rear).
- Slot width: `sw = t + c` (accepts the thickness of rail K1)
- Slot depth: `sd = H_r / 2`
- Centre y-position: `y_K` (measured from bottom, V0)
- Constraint: `y_K − sw/2 ≥ mw` (web between slot and bottom edge) AND `H − (y_K + sw/2) ≥ mw` (web between slot and top edge)
- Default: `y_K = H / 2` (centred vertically), subject to constraints. Must be `> L + mw` to avoid proximity to the cradle lip zone.
- Additional constraint: `y_K + sw/2 + mw ≤ H` (web to top edge).

#### 4.1.3 Bounding rectangle for placement

The side panel fits in a bounding rectangle of width `D` × height `H`. Both S1 and S2 are cut from this same bounding rectangle (they are identical).

---

### 4.2 Base rail — part B1 (quantity: 1)

#### 4.2.1 Outline

Component-local origin: bottom-left of the bounding rectangle.

**Shape:** Rectangle, width `W_r`, height `H_r`.

| Vertex | x | y |
|--------|---|---|
| V0 | 0 | 0 |
| V1 | W_r | 0 |
| V2 | W_r | H_r |
| V3 | 0 | H_r |

#### 4.2.2 Slots in B1

B1 has two slots, one at each end, opening from the **top edge** (y = H_r).

The slots accept the bottom edge of each side panel, so their width = `sw = t + c`.

**Left slot (mates with S1 B-slot):**
- Opens from top edge downward
- Slot width: `sw`
- Slot depth: `sd = H_r / 2`
- Slot centre x: `t / 2` (the slot sits at the left end of the rail, with the outer face of S1 flush with the left end of the rail). More precisely: S1's outer face aligns with x = 0 on the rail. The slot centre is at `t / 2` from the left end, so the slot occupies x ∈ [0, t + c] from the left end, i.e., x_centre = `sw / 2 = (t + c) / 2`.

  Actually the slot width is `sw = t + c`, so with the outer face of S1 at the rail end, the slot occupies x from 0 to `sw`. The slot centre is at `sw/2` from the left end.

  Web between this slot and the right edge of the slot to the nearest inner edge of S1: this is managed by `W_i` — the inner spacing between the panels is `W_i`, so the web between the left slot and the right slot is `W_i` (clear span of unslotted rail between the two slots).

- Remaining web to the left end of the rail: 0 (the slot starts at the left end, the rail end is flush with the outer face of the side panel). This is acceptable because the slot does not need a web on the outer side — the side panel's own material closes the joint.

**Right slot (mates with S2 B-slot):**
- Identical, mirrored at the right end.
- Slot centre x: `W_r − sw/2`
- Slot occupies x ∈ [W_r − sw, W_r]

**Web between the two slots:**

```
W_i = W_r − 2·t − 2·c = W_r − 2·sw
```

Wait — `W_r = W_i + 2·t` (rail spans outer face to outer face, and each panel is `t` thick). So:

```
W_i = W_r − 2·t
```

The gap between the two slots (each slot width = sw = t + c) is:

```
W_r − 2·sw = (W_i + 2·t) − 2·(t + c) = W_i − 2·c
```

This is the unslotted span of the rail between the two half-lap joints. It must be ≥ 0, which is satisfied as long as `W_i ≥ 2·c`, which is always true for practical values.

There is no minimum-web constraint on the ends because the outer face of each side panel is flush with the rail end — the panel closes the joint. The web that matters is on the **side panel** (checked in §4.1.2).

#### 4.2.3 Cross-lap joint geometry

The B1 slot (depth `H_r/2`, opening from top) mates with the S-panel B-slot (depth `H_r/2`, opening from bottom). When assembled:
- B1 slots upward into both side panels simultaneously.
- The joint surface is at mid-height of the rail: each part contributes `H_r/2` of depth.
- The assembled bottom of B1 is flush with the bottom of the side panels (all three sit on the table together).
- The top of B1 is at `H_r` above the table, fully inside the side panels.

This requires that the B-slot in the side panel is located at `x_B` from the rear and that B1 is inserted from below. The side panel's B-slot opens downward; B1's slots open upward; they interlock.

---

### 4.3 Back rail — part K1 (quantity: 1)

#### 4.3.1 Outline

Component-local origin: bottom-left of the bounding rectangle.

**Shape:** Rectangle, width `W_r`, height `H_r`. (Same length as B1, same height.)

| Vertex | x | y |
|--------|---|---|
| V0 | 0 | 0 |
| V1 | W_r | 0 |
| V2 | W_r | H_r |
| V3 | 0 | H_r |

#### 4.3.2 Orientation in the assembly

K1 stands **vertically** in the assembly, like B1. Its long axis (W_r) runs left-to-right (the z-axis of the stand). Its height (`H_r`) runs front-to-back — K1 is horizontal when assembled, lying in the x-z plane at height `y_K` on the side panels.

Restate: in the assembled stand, B1 is a **vertical plate** spanning left-to-right at the bottom, with its height `H_r` running vertically. K1 is a **horizontal plate** spanning left-to-right at height `y_K`, with its height `H_r` running front-to-back (depth direction).

This distinction matters for the slot openings.

#### 4.3.3 Slots in K1

K1 has two slots, one at each end, opening from the **front face** (the face that, when assembled, faces toward the front of the stand).

In component-local coordinates, define the "front face" as the face at y = 0 (K1's local y axis runs front-to-back in the assembly). So:

**Left slot (mates with S1 K-slot):**
- Opens from the face at y = 0 (front face in assembly), going inward (toward y = H_r)
- Slot width: `sw = t + c`
- Slot depth: `sd = H_r / 2`
- Slot centre x: `sw / 2` from the left end (same flush arrangement as B1)

**Right slot (mates with S2 K-slot):**
- Same, mirrored at x = W_r − sw/2.

#### 4.3.4 Cross-lap joint geometry

The K1 slot (depth H_r/2, opening from front face in assembly) mates with the S-panel K-slot (depth H_r/2, opening from rear edge of side panel). When assembled:
- K1 slides inward from behind, horizontally, until its slots engage the K-slots of both side panels.
- The joint surface is at mid-depth of K1: each part contributes H_r/2 of depth.
- In the assembled stand, the rear face of K1 is flush with the rear edges of the side panels.

#### 4.3.5 K1 insertion direction note

K1 slides from the rear toward the front. Its slots open toward the front. The side panels' K-slots open toward the rear. The insertion direction is: **K1 moves in the −x direction** (front-to-back axis, toward the front of the stand), engaging both side panels simultaneously at height `y_K`.

---

## 5. Phone cross-section — support and retention

The following cross-section is viewed from the side (the x-y plane, z-axis into the page). It shows how the phone contacts the stand.

```
                    y (up)
                    │
         ───────────┤ H (rear-top V5)
        │           │
        │  SIDE     │                    ┌──────┐  ← phone back face
        │  PANEL    │                   /│      │
        │  (S)     ─┤ y_K (K1 centre)  / │      │  phone body
        │           │                 /  │      │  thickness P_th
        │           │                /   └──────┘
        │           │               /         ↑ phone bottom edge
        │           │              /    ───────┤ L (lip surface)
        │           │             /    ←──────→ lip depth = A·L/H
─ ─ ─ ─┼─ ─ ─ ─ ─ ─┤─ ─ ─ ─ ─ ─/─ ─ ─ ─ ─ ─ table surface
        │           │            │
        │   B1      │
        └───────────┘
        0           D    (x, front-to-back)
```

**Contact surfaces (geometric, not physically validated):**

1. **Lip surface** (V2→V3 on the side panel, horizontal): supports the phone's bottom edge from below. Required lip depth (A·L/H) is determined by the angle and lip height. The phone's weight component along the angled face is opposed by this horizontal surface.

2. **Angled face** (V3→V4 on the side panel): the phone's back face rests against this surface. The face is a straight line. Contact is along a line (the edge of the side panel's angled face), not a surface — the phone rests on the two side panels' angled edges.

3. **Vertical lip front** (V1→V2 on the side panel): provides a forward stop. The phone's bottom front corner contacts this face if the phone is pushed forward.

**Phone dimensions and their effect on stand dimensions:**

| Phone dimension | Symbol | Effect on stand |
|----------------|--------|-----------------|
| Phone width | `W_p` | Sets minimum `W_i ≥ W_p + 2·P_mg` |
| Phone thickness | `P_th` | Lip height must be `L ≥ P_th`; otherwise the phone's bottom corner clears the lip |
| Phone height | `P_h` | Informational; stand height H should give a comfortable viewing angle, but H does not mechanically constrain phone retention |

**Why L ≥ P_th matters:** If the lip height L is less than the phone's body thickness, the phone's screen face can ride up over the lip front face (V1→V2). The lip only provides retention if it is tall enough to contact the bottom edge of the phone body, not just its corner. This is a **geometric constraint** (checkable by software), not a physical assumption.

---

## 6. Slot dimension relationships

### 6.1 Slot width (all slots)

```
sw = t + c
```

This applies to every slot in the design. All slots accept a mating cardboard panel of thickness `t`; clearance `c` is added for fit.

### 6.2 Slot depth — cross-lap joints

Each cross-lap joint has two halves. Each half has a slot of depth `sd`:

```
sd = H_r / 2
```

The two halves together account for the full rail height `H_r`:

```
sd_B1 + sd_S = H_r/2 + H_r/2 = H_r   ✓ (the rail sits flush, neither protruding nor recessed)
```

The minimum web remaining in the rail after slotting:

```
web_rail = H_r − sd = H_r − H_r/2 = H_r/2
```

For the web to meet the minimum-web constraint:

```
H_r/2 ≥ mw   →   H_r ≥ 2·mw = 20 mm
```

With `mw = 10 mm`, `H_r ≥ 20 mm`. This is a **hard geometric constraint** enforced by the validator.

The minimum web remaining in the side panel around the B-slot:

- Left web (rear side of slot): `x_B − sw/2`
- Right web (front side of slot): `D − x_B − sw/2`
- Each must be ≥ `mw`.

The minimum web in the side panel around the K-slot:

- Bottom web: `y_K − sw/2 ≥ mw`
- Top web: `H − y_K − sw/2 ≥ mw`

### 6.3 What the old formula was wrong about

The old formula `sd = max(2t, t + mw)` was designed to ensure the slot is deep enough for structural engagement and leaves enough web. For the cross-lap geometry used here, it produces sd = 14 mm when `t = 4 mm`, but the rail is only `H_r = 16 mm` tall, leaving 2 mm of web — far below `mw = 10 mm`.

The correct formula for a cross-lap is `sd = H_r / 2`, which always leaves exactly `H_r / 2` as web. The constraint on `H_r` (`≥ 2·mw`) ensures the web is acceptable. The old formula has been removed.

---

## 7. Coupled constraints and parameter domain

The following constraints must all be simultaneously satisfied. The geometry engine must reject any parameter set that violates any of these.

### 7.1 Angle and depth

```
(C1)   H · tan(θ) < D
```

If this is violated, the front-top corner (V4) of the side panel falls behind the rear edge, which is geometrically impossible. This is the most critical coupled constraint.

Equivalent: `D > H · tan(θ)`.

### 7.2 Cradle lip

```
(C2)   L ≥ P_th          (lip tall enough to retain phone body)
(C3)   L < H             (lip must not exceed panel height)
(C4)   A·L/H ≥ 2 mm      (lip surface must have non-trivial depth; 2 mm is a minimum, unverified)
```

C4 is derived from C1 and L ≥ 4 mm and θ ≥ 15°: at 15°, A/H = tan(15°) ≈ 0.268, so L=4 → depth ≈ 1.1 mm. The minimum lip depth needs physical testing. The 2 mm value here is a provisional check.

### 7.3 Panel slot webs

```
(C5)   x_B − sw/2 ≥ mw          (B-slot rear web in side panel)
(C6)   D − x_B − sw/2 ≥ mw      (B-slot front web in side panel)
(C7)   y_K − sw/2 ≥ mw          (K-slot bottom web in side panel)
(C8)   H − y_K − sw/2 ≥ mw      (K-slot top web in side panel)
(C9)   y_K − sw/2 ≥ L + mw      (K-slot must clear the cradle-lip zone)
```

C9 ensures the K-slot does not intrude into the region near the bottom where the cradle lip is. The cradle lip extends to height L; a margin of `mw` above that is required before the K-slot can begin.

### 7.4 Rail geometry

```
(C10)  H_r ≥ 2 · mw = 20 mm      (each half of the cross-lap has web ≥ mw)
(C11)  W_r = W_i + 2 · t          (rail length derivation)
(C12)  W_i ≥ W_p + 2 · P_mg       (inner spacing ≥ phone width + side margins)
```

### 7.5 Panel height

```
(C13)  H ≥ 60 mm        (minimum viable height, unverified)
(C14)  H ≤ 150 mm       (maximum before top-heaviness, unverified)
(C15)  D ≥ 50 mm        (minimum base depth for stability, unverified)
(C16)  D ≤ 120 mm
(C17)  t ∈ [2, 8] mm
```

### 7.6 Summary table

| ID | Constraint | Type |
|----|-----------|------|
| C1 | H·tan(θ) < D | Geometric (hard) |
| C2 | L ≥ P_th | Geometric (hard) |
| C3 | L < H | Geometric (hard) |
| C4 | A·L/H ≥ 2 mm | Geometric (provisional) |
| C5–C6 | B-slot webs ≥ mw | Geometric (hard) |
| C7–C8 | K-slot webs ≥ mw | Geometric (hard) |
| C9 | K-slot clears cradle zone | Geometric (hard) |
| C10 | H_r ≥ 2·mw | Geometric (hard) |
| C11 | W_r = W_i + 2t | Derivation |
| C12 | W_i ≥ W_p + 2·P_mg | Geometric (hard, from phone size) |
| C13–C14 | H range | Provisional (unverified physical) |
| C15–C16 | D range | Provisional (unverified physical) |
| C17 | t range | Practical limits |

---

## 8. Assembly sequence

1. Hold S1 and S2 upright, inner faces facing each other, separated by `W_i`.
2. Slide B1 upward, engaging both B-slots simultaneously. B1's slots open upward; the side panels' B-slots open downward. The joint is complete when B1 is flush — the bottom of B1 and the bottom of both side panels are level.
3. Slide K1 inward from the rear, horizontally, engaging both K-slots simultaneously. K1's slots open toward the front; the side panels' K-slots open toward the rear. The joint is complete when the rear face of K1 is flush with the rear edges of the side panels.
4. Place the assembled stand on a flat surface.
5. Rest the phone against the angled faces, bottom edge forward, seated into the cradle lip.

> **Unverified:** Steps 2 and 3 require engaging two slots simultaneously. Whether this is straightforward in practice depends on the slot clearance and cardboard rigidity. Physical testing is required.

---

## 9. What can change

| Parameter | Changes to fit | Hard limits |
|-----------|---------------|-------------|
| H | Scrap height | 60–150 mm; must satisfy C1 |
| D | Scrap depth | 50–120 mm; must satisfy C1, C5, C6 |
| W_i | Phone width + scrap width | Must satisfy C12 |
| H_r | Scrap height for rails | Must satisfy C10 |
| L | Phone thickness + scrap | Must satisfy C2–C4 |
| t | Measured input | 2–8 mm |
| c | Fit-test result | 0–1 mm |

When the placer searches for a valid layout, it varies H, D, W_i, and H_r within their bounds, checking all constraints, to find combinations where all four component bounding rectangles fit on the available scraps.

---

## 10. What must stay fixed

- The topology: 2 side panels + 2 rails, cross-lap joints, horizontal cradle lip.
- Angle presets: {15°, 25°, 35°} from vertical only.
- mw = 10 mm minimum web width.
- The relationship `sd = H_r / 2` for all cross-lap slots.
- The relationship `sw = t + c` for all slot widths.
- The relationship `W_r = W_i + 2t`.
- Phone dimensions (W_p, P_th) as inputs that constrain W_i and L from below; they cannot be overridden to achieve a better packing.

---

## 11. What requires physical testing

The following cannot be determined from geometry:

1. **Friction-fit adequacy** — Whether cross-lap joints with `c = 0–0.3 mm` hold under phone weight without adhesive. Depends on cardboard type, humidity, cutting tool.
2. **Minimum web width** — Whether `mw = 10 mm` prevents tearing. The first prototype should test 6, 8, 10, 12 mm to establish a defensible value.
3. **Angle presets** — Whether 15°, 25°, 35° produce stable and comfortable viewing angles. Depends on phone centre-of-mass height, screen size, and table surface friction.
4. **Cradle-lip depth adequacy** — Whether `A·L/H` mm of lip depth is sufficient to retain the phone against forward sliding under vibration or tapping. Depends on table friction and phone weight distribution.
5. **L ≥ P_th sufficiency** — Whether matching lip height to phone thickness is sufficient, or whether additional margin is needed.
6. **Rail height** — Whether `H_r = 20 mm` (the minimum) provides adequate rigidity. Might need 25–30 mm in practice.
7. **Stability under load** — Whether `D = 50 mm` provides enough base depth to prevent tip-forward with a heavy phone.
8. **Top-heaviness** — Whether `H = 150 mm` is a practical maximum. Depends on phone weight and angle.
9. **Cardboard deformation** — Whether repeated loading bows the side panels or loosens the cross-lap joints over time.
10. **Simultaneous insertion** — Whether aligning two rail slots at once (assembly steps 2 and 3) is practical without tools.

---

## 12. Geometric checks (software-verifiable)

The following are deterministic checks the geometry engine must perform. They do not require physical testing:

1. All six constraints C1–C9 on slot positions and dimensions.
2. C10: `H_r ≥ 2·mw`.
3. C11: `W_r = W_i + 2·t` (exact).
4. C12: `W_i ≥ W_p + 2·P_mg`.
5. L ≥ P_th (cradle lip height ≥ phone thickness).
6. All component outlines are valid polygons (non-self-intersecting, positive area).
7. The front-top vertex V4 = (D − H·tan(θ), H) has x > 0 (front face does not cross the rear edge).
8. All cross-lap slot widths equal `t + c` (within floating-point tolerance).
9. All cross-lap slot depths equal `H_r / 2` (within floating-point tolerance).
10. Mating slot centres align: the x-centre of the B-slot in S matches the x-centre of the slot in B1 for that side.

---

## 13. Worked example with dimensional checks

**Input parameters:**
```
t = 4.0 mm
c = 0.2 mm
θ = 25°   →   tan(25°) = 0.4663
H = 100 mm
D = 80 mm
W_i = 72 mm    (phone width 68 mm + 2 mm margin each side)
H_r = 24 mm    (> 2·mw = 20 mm ✓)
L = 10 mm
W_p = 68 mm    (example phone)
P_th = 9 mm    (example phone body thickness)
P_mg = 2 mm
```

**Derived values:**
```
sw  = t + c           = 4.0 + 0.2 = 4.2 mm
sd  = H_r / 2         = 24 / 2    = 12 mm
A   = H · tan(θ)      = 100 · 0.4663 = 46.6 mm
A_L = A · L / H       = 46.6 · 10 / 100 = 4.66 mm   (lip surface depth)
W_r = W_i + 2·t       = 72 + 8    = 80 mm
```

**Constraint checks:**

| Check | Calculation | Result |
|-------|-------------|--------|
| C1: H·tan(θ) < D | 46.6 < 80 | ✓ |
| C2: L ≥ P_th | 10 ≥ 9 | ✓ |
| C3: L < H | 10 < 100 | ✓ |
| C4: A·L/H ≥ 2 mm | 4.66 ≥ 2 | ✓ |
| C10: H_r ≥ 2·mw | 24 ≥ 20 | ✓ |
| C12: W_i ≥ W_p + 2·P_mg | 72 ≥ 68 + 4 = 72 | ✓ (equality) |

**Side panel S vertices:**
```
V0 = (0,         0  )    rear-bottom
V1 = (80,        0  )    front-bottom
V2 = (80,        10 )    lip front corner
V3 = (80 − 4.66, 10 ) = (75.34, 10)    lip back corner
V4 = (80 − 46.6, 100) = (33.4,  100)   front-top
V5 = (0,         100)    rear-top
```

Collinearity check on the angled face (V1, V3, V4 must be collinear):
```
V1 = (80,     0  )
V3 = (75.34,  10 )
V4 = (33.4,   100)

Slope V1→V4: (33.4 − 80) / (100 − 0) = −46.6 / 100 = −0.466
Slope V1→V3: (75.34 − 80) / (10 − 0) = −4.66 / 10  = −0.466   ✓ collinear
```

**B-slot in side panel (default centred):**
```
x_B    = D / 2 = 40 mm
Rear web:  x_B − sw/2 = 40 − 2.1 = 37.9 mm ≥ mw ✓
Front web: D − x_B − sw/2 = 80 − 40 − 2.1 = 37.9 mm ≥ mw ✓
Slot depth: sd = 12 mm (opens from bottom of panel)
```

**K-slot in side panel (default centred vertically):**
```
y_K    = H / 2 = 50 mm
Bottom web: y_K − sw/2 = 50 − 2.1 = 47.9 mm ≥ mw ✓
Top web:    H − y_K − sw/2 = 100 − 50 − 2.1 = 47.9 mm ≥ mw ✓
C9: y_K − sw/2 ≥ L + mw → 47.9 ≥ 10 + 10 = 20 ✓
Slot depth: sd = 12 mm (opens from rear edge of panel)
```

**Rail B1:**
```
Width  = W_r = 80 mm
Height = H_r = 24 mm
Left slot:  centre x = sw/2 = 2.1 mm, depth = 12 mm, opens from top (y = 24)
Right slot: centre x = 80 − 2.1 = 77.9 mm, depth = 12 mm, opens from top (y = 24)
Remaining web in B1 after slotting: H_r/2 = 12 mm ≥ mw ✓
```

**Rail K1:**
```
Width  = W_r = 80 mm
Height = H_r = 24 mm
Left slot:  centre x = sw/2 = 2.1 mm, depth = 12 mm, opens from front face (y = 0 in K1 local coords)
Right slot: centre x = 80 − 2.1 = 77.9 mm, depth = 12 mm, opens from front face
Remaining web in K1 after slotting: H_r/2 = 12 mm ≥ mw ✓
```

**Cross-lap alignment check (B1 ↔ S-panel):**

In the assembly, S1's outer face is at z = 0, inner face at z = t = 4 mm. B1's left slot occupies x ∈ [0, sw] = [0, 4.2 mm] from B1's left end. B1's left end is at z = 0. The slot accepts the side panel material at z ∈ [0, t] = [0, 4 mm], which fits within [0, 4.2 mm] with 0.2 mm clearance = c. ✓

**Component bounding rectangles:**
```
S1, S2 each: 80 × 100 mm
B1:          80 × 24 mm
K1:          80 × 24 mm
```

**Minimum single-scrap footprint (all four parts, no rotation, with 5 mm spacing):**
```
Two side panels stacked: 80 × (100 + 100 + 5) = 80 × 205 mm
Plus two rails: 80 × (24 + 24 + 5) = 80 × 53 mm
Total if on one column: 80 × (205 + 53 + 5) = 80 × 263 mm
```
A single 80 × 270 mm scrap would fit all four parts with 5 mm margins and spacing. This is the minimum guidance to show users.

---

## 14. Unresolved design questions

The following questions require a decision before implementation (T-03) or physical testing before the application can present values as reliable:

1. **Lip depth adequacy (C4 threshold).** The 2 mm provisional minimum for lip surface depth (A·L/H) is a guess. At θ = 15° and L = 4 mm, the depth is 1.1 mm — probably insufficient. The minimum useful lip depth needs physical testing. *Blocker for setting the C4 threshold.*

2. **K-slot insertion practicality.** K1 slides horizontally into the rear of the assembled B1+S1+S2 frame. If B1 is already in place, it stiffens the frame and may resist the slight spreading needed to engage K1. Whether this sequence is practical without spreading the panels, or whether K1 should be inserted before B1, needs a physical test. *Affects assembly instructions.*

3. **Rail height value.** H_r ≥ 20 mm is the geometric minimum. A practical value (25–30 mm) needs to be chosen before the default is set. The default affects how much scrap is consumed by the rails. *Requires physical testing for rigidity.*

4. **P_mg value.** The 2 mm side clearance between phone and inner face of panel is a provisional minimum. Too small and the phone binds; too large and the stand is unnecessarily wide. *Provisional — requires physical testing.*

5. **Slot-opening direction for K1 on thin cardboard.** K1's slots open from the front face. If the cardboard is thin (t = 2–3 mm), the slot width sw = 2.2–3.3 mm is narrow and the slot may be hard to cut accurately. This needs practical assessment. *Affects minimum t bound.*

6. **Whether L ≥ P_th is sufficient or whether L ≥ P_th + margin is needed.** If the phone body has rounded corners, the effective contact height of the lip is less than P_th. A margin may be needed. *Requires physical testing with real phones.*

7. **C4 value at steep angles.** At θ = 35°, A/H = tan(35°) = 0.700, so the lip depth at L = 10 mm is 7.0 mm — generous. At 15°, it is 2.7 mm for L = 10 mm. The concern is primarily the shallow preset. *Design choice contingent on physical testing.*

8. **Single-scrap minimum footprint display.** The worked example gives 80 × 270 mm. This should be computed and displayed dynamically for each parameter set. *Implementation question for T-03/T-13.*

---

*See `docs/stand-diagram.svg` for a labelled diagram of the separate parts, slot positions, and assembled relationship.*
