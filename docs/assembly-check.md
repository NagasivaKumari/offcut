# Assembly Geometry Check

**Status:** Pre-implementation proof-of-assembly  
**Version:** 0.1  
**Purpose:** Verify geometric consistency of the four-part stand before any code is written.  
**Physical validation status:** None. No prototype exists. All claims are geometric, not physical.

---

## Coordinate system (global)

```
x  front-to-back  (x=0 at front face of side panel, x increases toward rear)
y  bottom-to-top  (y=0 at table surface)
z  left-to-right  (z=0 at outer face of S1, z increases toward S2)
```

The side panels (S1, S2) stand in the x-y plane.  
The base rail (B1) stands in the z-y plane.  
The back rail (K1) lies in the x-z plane at height y_K.

---

## Worked example — numerical values

```
t     =  4.0 mm   cardboard thickness
c     =  0.2 mm   slot clearance
θ     = 25°       viewing angle from vertical   [UNVERIFIED PRESET]
H     = 100 mm    side-panel height
D     =  80 mm    side-panel depth (front-to-back)
H_r   =  24 mm    rail height
L     =  10 mm    cradle-lip height
W_p   =  71 mm    phone width
P_th  =   9 mm    phone body thickness
```

Derived:
```
sw    = t + c           =  4.2 mm   slot width
sd    = H_r / 2         = 12.0 mm   slot depth (each cross-lap half)
A     = H · tan(25°)    = 46.6 mm   angled-face set-back
A_L   = A · L / H       =  4.66 mm  lip surface depth
W_i   = W_p - 2t        = 63.0 mm   inner spacing (see §1 for derivation)
W_r   = W_i + 2t        = 71.0 mm   rail length
mw    = 10 mm           minimum web width (provisional, unverified)
```

---

## 1. Support spacing — front view (z-y plane)

### 1.1 Contradiction in prior specification

The previous rule `W_i ≥ W_p + 2·P_mg` placed the inner faces of the side panels *outside* the phone width (phone sits between the panels). With the panels outside the phone, the cradle lip surfaces — which are the top faces of the cardboard at height y = L — are laterally clear of the phone's bottom edge. The phone's bottom edge would have no material under it. This was a contradiction.

### 1.2 Correct topology

For the phone's bottom to rest on the side panels, the phone must be **wider than the inner spacing**. The phone's bottom surface must overhang the top of each panel.

```
      z-axis (left to right)
      ←─────────────────────────────────────────────→
      0    t         t+W_i        t+W_i+t=W_r
      │◄──►│         │◄────W_i────►│         │◄──►│
      │ S1 │◄──────────────────────────────►│ S2 │
      └────┘    phone bottom surface        └────┘
      outer     ↓ rests on top of S1 and S2  outer
      face                                   face
```

The phone's bottom surface spans z ∈ [0, W_p] when the phone's outer left edge is flush with S1's outer face (z=0). With W_p = W_r = 71 mm, the phone is exactly as wide as the rail length. The phone bottom surface overlaps the top face of S1 over z ∈ [0, t] = [0, 4] mm, and the top face of S2 over z ∈ [t+W_i, W_r] = [67, 71] mm.

**Contact width per side = t = 4 mm.**

### 1.3 Revised spacing rule

```
W_i  = W_p - 2t                      (phone flush with outer faces, nominal)
W_r  = W_i + 2t  =  W_p              (rail length equals phone width at nominal)
```

The contact width on each side is t (the cardboard thickness). This is the minimum possible horizontal bearing surface. Whether t = 4 mm of bearing width is sufficient to support a phone without cracking the cardboard edge is **unverified — requires physical testing**.

For a wider contact, reduce W_i below W_p - 2t (phone overhangs outer faces):
```
W_i  = W_p - 2t - 2·extra_ov
contact width per side  =  t + extra_ov
```

The worked example uses `extra_ov = 0` (phone flush). This is the minimum contact case.

### 1.4 Front-view dimensioned layout (z-axis)

```
z=0          z=4         z=67        z=71
  │◄── t=4 ──►│           │◄── t=4 ──►│
  ┌───────────┐◄── W_i ──►┌───────────┐
  │     S1    │  = 63 mm  │     S2    │
  │  (t=4mm)  │           │  (t=4mm)  │
  └───────────┘           └───────────┘
  ↕contact=t  ↕ phone bottom surface  ↕contact=t

Phone outer edges: z=0 and z=71 (W_p=71=W_r, flush)
S1 inner face: z=4    S1 outer face: z=0
S2 inner face: z=67   S2 outer face: z=71
Phone bottom surface at y=L=10 mm rests on S1 top (z∈[0,4]) and S2 top (z∈[67,71])
Phone body hangs in mid-air over z∈[4,67] (the W_i=63 mm inner gap)
```

### 1.5 Phone lateral constraint

With W_i = 63 mm and W_p = 71 mm, the phone's side faces (at z=0 and z=71) are flush with the panel outer faces. The phone is not laterally constrained by the inner faces. Lateral retention relies on:
- The cradle lip catching the phone corners (front stop, see §2).
- Friction between phone bottom and cardboard top surface.

**Both are unverified.** The phone can slide sideways off the panels if not constrained. This is a **design concern requiring physical testing**.

---

## 2. Cradle geometry — side-view cross-section (x-y plane)

### 2.1 Three distinct dimensions

| Symbol | Definition | Worked example |
|--------|-----------|----------------|
| L | Cradle-lip height: vertical distance from table to lip surface | 10 mm |
| `A_L = A·L/H` | Lip surface depth: horizontal (x) extent of horizontal ledge V2→V3 | 4.66 mm |
| P_th | Phone body thickness (input) | 9 mm |

These are independent. The constraint `L ≥ P_th` ensures the lip front face (V1→V2) is tall enough to contact the full thickness of the phone body, not just its front corner.

### 2.2 Side-panel 6-vertex outline (component-local: x front-to-back, y bottom-to-top)

```
V0 = (  0.00,   0.00)   rear-bottom
V1 = ( 80.00,   0.00)   front-bottom
V2 = ( 80.00,  10.00)   lip front corner   ← vertical front face ends
V3 = ( 75.34,  10.00)   lip back corner    ← horizontal lip surface ends
V4 = ( 33.40, 100.00)   front-top
V5 = (  0.00, 100.00)   rear-top
```

Collinearity of V1, V3, V4 (all on the angled face line):
```
Slope V1→V4:  (33.40 − 80.00) / (100 − 0) = −46.6 / 100 = −0.466
Slope V1→V3:  (75.34 − 80.00) / ( 10 − 0) =  −4.66 /  10 = −0.466  ✓
```

Edges:
```
V0→V1  bottom, horizontal,       length = D = 80 mm
V1→V2  lip front face, vertical, length = L = 10 mm
V2→V3  lip surface, horizontal,  length = A·L/H = 4.66 mm
V3→V4  angled face,              length = √(41.94² + 90²) = √(1759 + 8100) = √9859 = 99.3 mm
V4→V5  top, horizontal,          length = D − A = 80 − 46.6 = 33.4 mm
V5→V0  rear, vertical,           length = H = 100 mm
```

### 2.3 Phone as a rotated rectangle in side view

The phone body appears in the x-y side-view cross-section as a rectangle of width P_th = 9 mm and height P_h (taken as 150 mm for this check). The phone leans at angle θ = 25° from vertical, back face against the angled face of the panel.

**Phone body axes:**

The angled face direction (unit vector along V1→V4):
```
face_dir = (33.40 − 80.00, 100 − 0) / 99.3 = (−46.6, 100) / 99.3 = (−0.469, 1.007) / 1 ≈ (−0.4229, 0.9063)
```
*(normalised: √(0.466² + 1²) / ... using exact: magnitude = √(0.466² + 1) = √(0.217 + 1) = √1.217 = 1.1032, unit = (−0.466/1.1032, 1/1.1032) = (−0.4225, 0.9065))*

The phone thickness direction (unit vector perpendicular to face, pointing away from panel toward front):
```
thick_dir = (0.9065, 0.4225)   (rotated 90° CCW from face_dir)
```

**Anchor point:** The phone's back face contacts the angled face at V3 (the lip back corner), which is where the phone bottom-back corner rests. In global assembly coordinates with S1 at z=0:
```
Anchor (global) = (x=75.34,  y=10.00,  z=t=4.0)   [inner face of S1]
```
In the x-y side view:
```
Anchor_2D = (75.34, 10.00)
```

**Phone corner coordinates in side view:**

```
Bottom-back  P_bb = (75.34,  10.00)              = anchor
Bottom-front P_bf = P_bb + P_th · thick_dir
                  = (75.34 + 9·0.9065,  10.00 + 9·0.4225)
                  = (75.34 + 8.16,      10.00 + 3.80)
                  = (83.50,  13.80)
Top-back     P_tb = P_bb + P_h · face_dir
                  = (75.34 + 150·(−0.4225),  10.00 + 150·0.9065)
                  = (75.34 − 63.37,           10.00 + 135.97)
                  = (11.97,  145.97)
Top-front    P_tf = P_bf + P_h · face_dir
                  = (83.50 − 63.37,  13.80 + 135.97)
                  = (20.13,  149.77)
```

### 2.4 Contact and clearance checks

**Check A — Phone bottom-front corner vs. stand:**

P_bf = (83.50, 13.80). The panel's front face at y = 13.80 is at x = D − A·y/H = 80 − 46.6·13.80/100 = 80 − 6.43 = 73.57 mm. P_bf.x = 83.50 > 73.57, so P_bf is **in front of the panel** (outside the panel material). No intersection. ✓

**Check B — Phone back face vs. panel material:**

The phone back face lies along the angled face line, with its lowest point at V3 = (75.34, 10). The panel material is *behind* the angled face (smaller x for a given y above V3). The phone back face is *on* the angled face line, so there is zero clearance — the phone back face is flush with the panel edge. This is intended: the phone's back rests against the panel edge (the edge of the cardboard, not a broad flat face).

**Check C — Lip surface support:**

The horizontal lip surface V2→V3 is at y = 10. The phone bottom-back corner P_bb is at (75.34, 10) = V3. The phone's bottom surface is *the face between P_bb and P_bf*. P_bf is at y=13.80 — above the lip. The phone bottom face (from P_bb to P_bf) starts at y=10 (at V3) and rises to y=13.80 (at P_bf). The lip surface is exactly at y=10. The phone makes point contact with the lip at P_bb = V3. The lip does not support the phone bottom face continuously — it makes **edge contact at one point per side panel**.

This is a concern: single-point contact per side may be less stable than a broad surface. It is a consequence of the phone's bottom being angled (the phone is a tilted rectangle; its lowest point when tilted is P_bb). Whether point contact is sufficient is **unverified — requires physical testing**.

**Check D — Lip front face vs. phone:**

The vertical lip face (V1→V2) runs from (80, 0) to (80, 10). The phone bottom-front corner P_bf = (83.50, 13.80). The phone front face passes through P_bf and P_tf; at y = 0 to 10 (the lip height range), the phone front face is at:

At y = 0: phone front face x = 83.50 + (0 − 13.80) · (−0.4225/0.9065) · ... 

Easier: parameterise the phone front face from P_bf downward. Direction along phone long axis reversed (downward) = −face_dir = (0.4225, −0.9065). Moving from P_bf = (83.50, 13.80) downward along the phone's front face:

The phone's front bottom corner is below P_bf but the phone doesn't extend below P_bf (P_bf is the bottom-front corner). So the phone's front face does not exist below y = 13.80. At y = 10 (top of lip face), the phone has no material at x = 80. The phone front face is at x = 83.50 − (13.80 − y) · (−0.4225/0.9065) for y ≤ 13.80... this gives x = 80 at y = 13.80 − 3.5·(0.9065/0.4225) = no, let me just note:

The phone bottom-front corner P_bf = (83.50, 13.80) is 3.5 mm in front of the panel edge (x=80) and 3.80 mm above the lip top. The vertical lip face (at x=80, y ∈ [0,10]) does not contact P_bf. The lip front face is intended to be a forward stop for the phone's bottom-front corner. With P_bf at y = 13.80, it is **above the lip** (lip top is at y=10 = L). The lip provides no forward stop for P_bf.

**This is a geometric failure.** The lip front face (height L=10mm) is shorter than the y-coordinate of P_bf (13.80mm). The phone's bottom-front corner clears the top of the lip vertically. The forward-stop function of V1→V2 does not apply to the phone's front face — the phone can slide forward freely over the top of the lip.

The only contact is at P_bb = V3 (the bottom-back corner of the phone on the lip surface). The phone rests on this single point per side panel and leans against the angled face.

**Is L ≥ P_th the right constraint?** No. The issue is that P_bf.y = L + P_th·sin(θ)·... more precisely:

```
P_bf.y = L + P_th · thick_dir.y = L + P_th · sin(θ) · ... 
```

Using thick_dir = (cos θ, sin θ) in the conventional sense (θ from vertical):
```
thick_dir.y = sin(θ) = sin(25°) = 0.4226
P_bf.y      = L + P_th · sin(θ) = 10 + 9 · 0.4226 = 10 + 3.80 = 13.80
```

For the lip front face to contact P_bf, we need L ≥ P_bf.y, i.e.:
```
L ≥ L + P_th · sin(θ)
```
This simplifies to `0 ≥ P_th · sin(θ)`, which is never true for positive P_th and θ.

**The lip front face can never be tall enough to contact the phone's bottom-front corner at any non-zero angle.** The phone's bottom-front corner is always above the lip top. The lip front face is therefore **not a forward stop** for the phone face — it can only act as a stop for the phone's bottom-back edge as the phone slides downward along the angled face, not as a stop against forward (x-direction) sliding.

The phone's bottom-back corner P_bb rests on the lip surface at V3. This single contact point is the only support per side panel. The phone's back face rests against the angled face edges of S1 and S2. These two constraints together (bottom-back corner on lip, back face on angled edges) define the phone's equilibrium position geometrically. Whether it is stable is **unverified**.

**Summary of contact per side panel:**
1. Phone bottom-back corner at V3: **point contact on the horizontal lip surface** (supports phone weight component perpendicular to angled face).
2. Phone back face against angled panel edge: **line contact along the panel edge** (panel edge pushes back against phone back face).
3. No contact at the lip front face.

### 2.5 Revised constraint on L

The constraint `L ≥ P_th` is **incorrect** for the stated purpose ("lip tall enough to contact the full thickness of the phone body"). As shown above, the lip front face never contacts the phone front face regardless of L.

The correct role of L is to position V3 (the lip back corner) at a height where the phone's bottom-back corner can rest:

- V3 is at y = L on the angled face.
- The phone rests with its bottom-back corner at V3.
- For the phone to sit above the table surface, L must satisfy y_P_bf > 0, i.e., the phone bottom-front corner must not go below the table: P_bf.y = L + P_th·sin(θ) > 0, which is always satisfied for L > 0.
- For V3 to be above the table surface: L > 0 (trivially satisfied).
- The functional constraint is simply L > 0 and L < H (lip exists within the panel height).

The minimum L is determined by: how much clearance is needed between P_bf and the table surface.

```
P_bf.y  = L + P_th · sin(θ)
```

For P_bf to clear the table (P_bf.y > 0): always true if L > 0.

For the phone bottom-front corner to clear the front edge of the table or be comfortable: L is a user-facing dimension choice, not constrained by P_th.

**Recommendation:** Remove the constraint `L ≥ P_th`. Replace with `L > 0` and `L < H − mw` (lip must leave web above). The minimum L should be set by the desired height of the phone off the table (a usability judgment, not a geometric necessity). **Mark as unverified.**

---

## 3. Joint geometry — exact slot locations and orientations

### 3.1 Assembly coordinate frame

All positions below are in the global (x, y, z) system defined at the top.

```
S1 occupies: z ∈ [0, t]        = [0, 4]      x ∈ [0, D]  = [0, 80]   y ∈ [0, H] = [0, 100]
S2 occupies: z ∈ [t+W_i, W_r]  = [67, 71]    (same x and y as S1)
B1 occupies: z ∈ [0, W_r]      = [0, 71]     x ∈ [x_B−sw/2, x_B+sw/2]  y ∈ [0, H_r] = [0, 24]
K1 occupies: z ∈ [0, W_r]      = [0, 71]     x ∈ [0, H_r] = [0, 24]    y ∈ [y_K−t/2, y_K+t/2] = [48, 52]
```

Where:
```
x_B  = D/2 = 40 mm      (B-slot x-position on side panel, chosen centred)
y_K  = H/2 = 50 mm      (K-slot y-position on side panel, chosen centred)
```

### 3.2 B1 joint (base rail ↔ side panels)

#### Parts and planes

B1 is a vertical plate in the z-y plane. S1 and S2 are vertical plates in the x-y plane. They meet at right angles at the bottom of the stand.

#### Slot in side panel S (B-slot)

Cuts from the **bottom edge** of S (y = 0), oriented in the x-direction:
```
Width:   sw = 4.2 mm   in x  (accepts B1 thickness t=4 mm with clearance c=0.2 mm)
Depth:   sd = 12 mm    in y  (upward from y=0)
z-span:  full thickness of S, i.e., z ∈ [0, t] for S1, z ∈ [t+W_i, W_r] for S2
Centre x: x_B = 40 mm

Remaining web (x-direction):
  Rear web:   x_B − sw/2 = 40 − 2.1 = 37.9 mm  ≥ mw ✓
  Front web:  D − x_B − sw/2 = 80 − 40 − 2.1 = 37.9 mm  ≥ mw ✓

Remaining web (y-direction):
  Below slot: none (slot opens to bottom edge — intentional)
  Above slot: H − sd = 100 − 12 = 88 mm  ≥ mw ✓
```

#### Slot in B1 (at each end)

Cuts from the **top edge** of B1 (y = H_r = 24), oriented in the z-direction:
```
Width:   sw = 4.2 mm   in z  (accepts S thickness t=4 mm with clearance c=0.2 mm)
Depth:   sd = 12 mm    in y  (downward from y=H_r, i.e., y ∈ [12, 24])
x-span:  full thickness of B1, i.e., x ∈ [x_B−sw/2, x_B+sw/2] = [37.9, 42.1]

Left slot  (mates with S1): z ∈ [0, sw] = [0, 4.2]
Right slot (mates with S2): z ∈ [W_r−sw, W_r] = [66.8, 71]

Remaining web (y-direction in B1):
  Above slot: none (slot opens to top edge — intentional)
  Below slot: H_r − sd = 24 − 12 = 12 mm  ≥ mw ✓

Remaining web (z-direction in B1):
  Inner span between slots: W_r − 2·sw = 71 − 8.4 = 62.6 mm  (= W_i − 2c = 63 − 0.4 = 62.6 mm)  ≥ 0 ✓
  Outer end (z < 0 or z > W_r): 0 mm — slots start at rail ends (outer faces of S flush with rail ends). 
  No outer web needed: S panel material closes the joint from outside.
```

#### Cross-lap engagement

```
S B-slot depth   = 12 mm upward from y=0
B1 slot depth    = 12 mm downward from y=24

When assembled (y_bottom of B1 = 0):
  B1 slot accepts S bottom edge downward to y=12 (B1 contributes sd=12mm)
  S B-slot accepts B1 top edge upward to y=12 (S contributes sd=12mm)
  Joint line at y=12. Each part retains H_r/2 = 12mm of unslotted material. ✓
  B1 bottom (y=0) and S bottom (y=0) both at table surface. ✓
  B1 top (y=24) inside S (S height = 100mm). ✓
```

#### Slot alignment check

The x-centre of the B-slot in S is x_B = 40 mm. B1's body in x spans [x_B − sw/2, x_B + sw/2] = [37.9, 42.1]. B1's slot (at each end) also spans this x-range. The x-span of B1 coincides exactly with the B-slot in S. ✓

The z-span of S's B-slot is [0, t]=4mm (full S thickness). B1's slot is sw=4.2mm wide in z, with 0.2mm clearance. ✓

#### Assembly path for B1

B1 moves in the **−y direction** (descending onto standing side panels from above):

1. Place S1 and S2 upright (or hold them) separated by W_i = 63 mm.
2. Hold B1 horizontally above, aligning its end-slots with the B-slot x-positions on S1 and S2.
3. Lower B1. S1 and S2 bottom edges slide into B1's end-slots (z-direction slots on B1). Simultaneously, B1's body slides into S1 and S2's B-slots (x-direction slot on S).
4. Joint is complete when y_bottom(B1) = 0 (B1 resting on table).

**Path obstruction check:** B1 descends through y ∈ [H_r, 0] = [24, 0]. Its x-extent is [37.9, 42.1]. The only material in this path is S1 and S2 panel material — but B1 slots accept S, so the slot regions are open. The unslotted regions of S at x ≠ [37.9, 42.1] are not in B1's path. ✓

**No uncut material obstruction. Assembly path is clear.**

---

### 3.3 K1 joint (back rail ↔ side panels)

#### Parts and planes

K1 is a horizontal plate in the x-z plane at height y_K = 50 mm. Its dimensions: z ∈ [0, W_r] = [0, 71], x ∈ [0, H_r] = [0, 24], y ∈ [y_K − t/2, y_K + t/2] = [48, 52].

S1 and S2 are vertical plates in the x-y plane (z ∈ [0,4] and z ∈ [67,71] respectively).

They meet at the rear edges of S1 and S2: at x = 0 (rear of S), y = y_K.

#### Slot in side panel S (K-slot)

Cuts from the **rear edge** of S (x = 0), oriented in the y-direction:
```
Width:   sw = 4.2 mm   in y  (accepts K1 thickness t=4 mm with clearance c=0.2 mm)
Depth:   sd = 12 mm    in x  (inward from x=0, i.e., x ∈ [0, 12])
z-span:  full S thickness z ∈ [0, t] for S1, z ∈ [t+W_i, W_r] for S2
Centre y: y_K = 50 mm

Remaining web (y-direction):
  Bottom web: y_K − sw/2 = 50 − 2.1 = 47.9 mm  ≥ mw ✓
  Top web:    H − y_K − sw/2 = 100 − 50 − 2.1 = 47.9 mm  ≥ mw ✓

Remaining web (x-direction):
  Behind slot: none (slot opens to rear edge — intentional, same logic as B-slot ends)
  In front of slot: D − sd = 80 − 12 = 68 mm  ≥ mw ✓

K-slot / B-slot separation in x:
  K-slot deepest point at x=12. B-slot centred at x=x_B=40, half-width sw/2=2.1.
  B-slot near edge at x = x_B − sw/2 = 37.9.
  Separation between K-slot front face and B-slot rear face: 37.9 − 12 = 25.9 mm  ≥ mw ✓
  The two slots do not interact. ✓
```

#### Slot in K1 (at each end)

K1 is horizontal (x-z plane). Its slots accept the side panels' rear edges (which approach in the x-direction). 

Cuts from the **front face** of K1 (the face at x = H_r = 24 in K1's local frame, which is the face pointing toward the front of the stand in assembly), oriented in the z-direction:
```
Width:   sw = 4.2 mm   in z  (accepts S thickness t=4 mm with clearance c=0.2 mm)
Depth:   sd = 12 mm    in x  (inward from K1 front face, i.e., from x=24 toward x=12)
y-span:  full K1 thickness y ∈ [y_K − t/2, y_K + t/2] = [48, 52]

Left slot  (mates with S1): z ∈ [0, sw] = [0, 4.2]
Right slot (mates with S2): z ∈ [W_r−sw, W_r] = [66.8, 71]

Remaining web (x-direction in K1):
  Front of slot: none (slot opens to K1 front face — intentional)
  Behind slot: H_r − sd = 24 − 12 = 12 mm  ≥ mw ✓

Remaining web (z-direction in K1):
  Inner span between slots: W_r − 2·sw = 62.6 mm  ≥ 0 ✓
```

#### Cross-lap engagement

```
S K-slot depth   = 12 mm inward from x=0 (rear edge), i.e., x ∈ [0, 12]
K1 slot depth    = 12 mm inward from K1 front face (x=24 in assembly), i.e., x ∈ [12, 24]

When assembled (K1 rear face at x=0, K1 front face at x=24):
  K1 slot accepts S rear edge inward to x=12 (K1 contributes sd=12mm from x=24 toward x=12)
  S K-slot accepts K1 front portion inward to x=12 (S contributes sd=12mm from x=0)
  Joint line at x=12. Each part retains H_r/2 = 12mm of unslotted material. ✓
  K1 rear face (x=0) flush with S rear edges. ✓
```

#### Slot alignment check

The y-centre of K1's slot in assembly is y_K = 50 mm. K1's body in y spans [48, 52]. The K-slot in S is sw = 4.2 mm wide in y, centred at y_K = 50, spanning y ∈ [47.9, 52.1]. K1's y-span [48, 52] fits within [47.9, 52.1] with 0.1mm clearance on each side (= c/2 = 0.1mm). ✓

#### Assembly path for K1

K1 moves in the **+x direction** (sliding forward from behind the rear edge of the frame):

1. After B1 is engaged, K1 approaches from behind (x < 0).
2. K1's front face (at x = H_r = 24 in K1-local, initially behind the panel rear edge) aligns with y_K.
3. K1 slides forward (+x). K1's end-slots (opening from x=24 side) accept S1 and S2's rear edges as K1 moves in.
4. Joint is complete when K1's rear face is at x = 0 (flush with panel rear edges). K1's front face is then at x = H_r = 24 (inside the panels, 24mm from the rear).

**Path obstruction check:**

K1 travels at y ∈ [48, 52], x sweeping from x = −H_r to x = H_r/2 = 12 (K1's front face moves from x=0 to x=24, so K1's body sweeps x ∈ [−24, 24]; the final position has x ∈ [0, 24]).

Does K1's insertion path intersect B1?
```
B1 occupies: x ∈ [37.9, 42.1], y ∈ [0, 24], z ∈ [0, 71]
K1 travels:  y ∈ [48, 52]
```
B1 ends at y = 24. K1 is at y ∈ [48, 52]. **No y-overlap.** K1 clears B1 completely. ✓

Does K1's body intersect S panel material during insertion (outside of slot regions)?
S panels span x ∈ [0, 80], y ∈ [0, 100], z ∈ [0, 4] (S1) and z ∈ [67, 71] (S2).
K1's body spans z ∈ [0, 71], y ∈ [48, 52].
At z ∈ [0, 4] (S1 z-range): K1 is there, and must pass through S1 material as it slides in.
K1's slot (z ∈ [0, 4.2]) accepts S1 — the slot is the opening. K1's slot is 4.2mm wide in z, S1 is 4mm thick in z. As K1 slides in (+x), S1's rear edge enters K1's end-slot. ✓

The portion of K1 at z ∈ [4.2, 66.8] (between the two end-slots) must not intersect S1 or S2 during travel. S1 ends at z = 4; K1's body at z > 4.2 does not overlap with S1's z-range. ✓ Similarly S2 starts at z = 67; K1 at z < 66.8 does not overlap S2. ✓

**No uncut material obstruction. Assembly path is clear.**

**However:** K1 must be inserted after B1, with S1 and S2 already held in position by B1. As K1 slides in, it must not require spreading S1 and S2 apart (which B1 prevents). K1 slides in the x-direction only; it exerts no z-force on the panels during insertion (the slots accept the panels without lateral force). ✓

---

## 4. Assembly path summary

| Step | Part | Motion | Direction | Obstruction | Clear? |
|------|------|--------|-----------|-------------|--------|
| 1 | S1, S2 | Stand upright, spaced W_i=63mm apart | Manual positioning | None | ✓ |
| 2 | B1 | Lower onto standing panels (or panels pressed down into B1) | −y (downward) | None (slots provide opening) | ✓ |
| 3 | K1 | Slide forward from rear | +x | B1 (y∈[0,24]) is below K1 (y∈[48,52]) | ✓ |

**Unresolved question:** Step 2 requires S1 and S2 to be held at correct spacing while B1 descends. Without a fixture or a third hand, this may be awkward. Whether one person can assemble this unaided is **unverified — requires physical testing**.

---

## 5. Remaining contradictions and open questions

### 5.1 Confirmed contradictions (corrected in this document)

| Issue | Old assumption | Correct geometry |
|-------|---------------|-----------------|
| Spacing rule | `W_i ≥ W_p + 2·P_mg` (phone between panels, no support) | `W_i = W_p − 2t` (phone wider than inner gap, rests on top of panels) |
| L constraint | `L ≥ P_th` (lip contacts full phone thickness) | Incorrect: lip front face never contacts phone front face. L is a free parameter (> 0) |
| Slot-depth formula | `max(2t, t+mw)` | `H_r / 2` (each cross-lap half; web = H_r/2 ≥ mw enforced by H_r ≥ 2·mw) |
| B1 slot orientation | Ambiguous ("sw in x" for a part that is itself t wide in x) | B1 slots are sw wide in z (accepts S thickness); S slots are sw wide in x (accepts B1 thickness) |

### 5.2 Remaining open questions

1. **Lateral phone retention.** The phone sits on top of the panels (overhanging each by t=4mm at nominal). Nothing constrains the phone from sliding sideways off the panels. The angled face supports the back but does not constrain lateral drift. A lateral constraint (a notch at V1→V2 that wraps around the phone corner, or end-stops on the rails) is not modelled. **Unresolved design gap.**

2. **Phone contact is point contact per side.** The phone's bottom-back corner (P_bb) makes point contact with the lip surface at V3. This is geometrically correct given the phone is a tilted rectangle. Whether point contact is structurally adequate is **unverified (physical test required)**.

3. **B1 insertion practicality.** Lowering B1 onto two upright panels requires holding both panels at exact spacing simultaneously. Whether a third-hand fixture is needed or the design can be self-jigging is **unresolved — physical test required**.

4. **Rail length derivation.** `W_r = W_i + 2t = W_p` at nominal. This means the rail is exactly as wide as the phone. If W_p is measured with any error, the rails will not align with the outer faces. A small tolerance margin (`W_r = W_p − ε` for ε ≈ 1mm) may be needed. **Requires decision before T-03.**

5. **K1 slot orientation.** This check established that K1's slots open from K1's front face in the x-direction, and are sw wide in z. The design spec (stand-design.md) must be updated to reflect this — the current description is consistent with this check but references to "front face at y=0 in K1 local coords" use a different local axis convention. **Requires spec update before T-03.**

6. **Contact width = t = 4mm.** The bearing surface per side is t = 4mm wide. This is narrow. Whether the cardboard edge crushes under phone weight is **unverified (physical test required)**.

7. **Lip geometry and phone retention.** The lip makes point contact at P_bb. The phone's back face rests against the angled edges of S1 and S2. This two-contact geometry (one point + one line per side) constrains the phone's position in the x-y plane but not in z or rotationally about z. **Unverified — physical testing required.**

---

*See `docs/assembly-check.svg` for front view, side view, and top view diagrams with consistent coordinates.*
