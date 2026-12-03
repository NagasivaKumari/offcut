> **STATUS: FUTURE / NOT IMPLEMENTED.** This specification describes a planned *adaptive stand generator* (parametric geometry, constraints C1-C12, fit coupon, photo input). None of this exists in the current product. The implemented product uses fixed geometry from `fabrication/parts.py`. See `docs/audit-and-plan.md` and the feature specs in `.kiro/specs/*/` for current work. Do not treat requirements below as existing functionality.

# OFFCUT — System Design

**Status:** Draft — pre-implementation  
**Physical validation status:** None. All stability and angle assumptions are **unverified (experimental)**.

---

## 1. Architecture overview

```
Browser (Next.js / TypeScript / Tailwind)
  │
  │  REST (JSON + multipart)
  ▼
FastAPI backend (Python)
  ├── api/          — route handlers
  ├── geometry/     — parameterised stand, placement, validator
  ├── imaging/      — OpenCV contour detection, perspective correction
  ├── templates/    — stand parameter definitions and bounds
  └── exports/      — SVG and PDF generation (Shapely → SVG, reportlab/weasyprint → PDF)
```

No database is required for the MVP. Project state is a JSON blob persisted in `localStorage` on the client and optionally written to a temporary file on the backend during a session.

---

## 2. Stand design — parameterised model

See `docs/stand-design.md` for the full component geometry. Summary:

The stand has **four** components across three types:

| Part | Qty | Role |
|------|-----|------|
| Side panel (S) | 2 | Structural sides; 6-vertex profile with integral horizontal cradle lip |
| Base rail (B1) | 1 | Spans the two sides at the bottom; sets overall width; cross-lap joint |
| Back rail (K1) | 1 | Spans the two sides at height y_K; prevents racking; cross-lap joint |

All joints are **cross-lap (halving) joints**: each mating pair slots halfway through its own rail height, interlocking flush. No adhesive required (unverified friction fit).

### 2.1 Parameter table

| Parameter | Symbol | Typical value | Adjustable? | Bounds / notes |
|-----------|--------|---------------|-------------|----------------|
| Cardboard thickness | `t` | 3–5 mm | Input | 2–8 mm |
| Slot clearance | `c` | 0.1–0.3 mm | Chosen after fit test | 0–1 mm |
| Slot width (derived) | `sw = t + c` | — | Derived | — |
| Slot depth (derived) | `sd = H_r / 2` | — | Derived | Replaces old `max(2t, t+mw)` formula |
| Stand height | `H` | 80–120 mm | Yes | 60–150 mm; must satisfy C1 |
| Base depth | `D` | 65–100 mm | Yes | 50–120 mm; must satisfy C1 |
| Inner spacing (panel faces) | `W_i` | 68–85 mm | Yes | ≥ `W_p + 2·P_mg` |
| Rail length (derived) | `W_r = W_i + 2t` | — | Derived | Spans outer face to outer face |
| Rail height | `H_r` | 20–30 mm | Yes | ≥ `2·mw` = 20 mm |
| Cradle-lip height | `L` | 8–12 mm | Yes | ≥ `P_th`; 4–15 mm |
| Phone width | `W_p` | 68–80 mm | User input | Constrains `W_i` from below |
| Phone body thickness | `P_th` | 7–13 mm | User input | Constrains `L` from below |
| Viewing angle from vertical | `θ` | 15°, 25°, 35° | Preset only | **Unverified** |
| Minimum web width | `mw` | 10 mm | Fixed | Unverified threshold |
| Side margin phone↔panel | `P_mg` | 2 mm | Fixed minimum | Provisional |

### 2.2 Angle presets

Three presets are offered. **All are unverified — no physical testing has been done.**

| Preset | θ (from vertical) | Expected use (unverified) |
|--------|-------------------|--------------------------|
| Shallow | 15° | Landscape video |
| Medium | 25° | Portrait reading |
| Steep | 35° | Upright portrait |

The stand geometry is derived from the preset; intermediate angles are not supported in the MVP.

### 2.3 Coupled constraints enforced by the template

The template must enforce all constraints C1–C12 from `docs/stand-design.md` §7. The critical ones affecting parameter search are:

- **C1:** `H · tan(θ) < D` — the angled front face must not cross the rear edge.
- **C2:** `L ≥ P_th` — the cradle lip must be tall enough to retain the phone body.
- **C10:** `H_r ≥ 2·mw` — both cross-lap halves must have sufficient web.
- **C12:** `W_i ≥ W_p + 2·P_mg` — inner spacing must accommodate the phone width.

Phone dimensions (`W_p`, `P_th`) are user inputs that constrain W_i and L from below. The placer must not reduce these below the phone-driven minimums to achieve a better packing fit.

---

## 3. Geometry module design

### 3.1 Data structures

```python
# All units: millimetres, floats
@dataclass
class Polygon:
    vertices: list[tuple[float, float]]   # closed ring, CCW winding

@dataclass
class Scrap:
    outline: Polygon
    excluded: list[Polygon]               # damaged regions, holes
    thickness: float                      # mm
    grain_angle: float | None             # degrees from x-axis, or None

@dataclass
class StandParams:
    t: float          # cardboard thickness
    c: float          # slot clearance
    H: float          # side-panel height
    D: float          # side-panel depth (front-to-back)
    W_i: float        # inner face-to-face spacing (W_r = W_i + 2t is derived)
    H_r: float        # rail height (both rails identical)
    L: float          # cradle-lip height (must be >= P_th)
    theta: float      # viewing angle, degrees from vertical (preset only)
    W_p: float        # phone width (constrains W_i from below)
    P_th: float       # phone body thickness (constrains L from below)
    P_mg: float = 2.0 # side margin phone-to-panel (minimum 2 mm)

@dataclass
class Component:
    part_id: str      # e.g. "S1", "S2", "B1", "K1"
    outline: Polygon
    slots: list[Slot]
    label: str

@dataclass
class Slot:
    position: tuple[float, float]   # centre
    width: float                    # = t + c
    depth: float
    angle: float                    # degrees
    slot_type: str                  # "through" | "half_lap"

@dataclass
class PlacedComponent:
    component: Component
    scrap_id: str
    origin: tuple[float, float]
    rotation: float   # degrees (0, 90, 180, 270 in MVP)

@dataclass
class Layout:
    params: StandParams
    placements: list[PlacedComponent]
    validation_report: ValidationReport
```

### 3.2 Template module (`geometry/templates/stand.py`)

Implements `generate_components(params: StandParams) -> list[Component]`.

The function computes every vertex and slot position from the parameter values. It must:

- Enforce all constraints C1–C12 from `docs/stand-design.md` §7, raising a `ParameterError` with the violated constraint ID if any are not met.
- Compute the 6-vertex side-panel outline using the construction in §4.1.1 of `docs/stand-design.md`. V3 must be collinear with V1 and V4 (checked to floating-point tolerance).
- Set slot width = `params.t + params.c` everywhere.
- Set slot depth = `params.H_r / 2` for all cross-lap slots.
- Set rail length = `params.W_i + 2 * params.t`.
- Phone dimensions (`W_p`, `P_th`) are carried in `StandParams` and must not be altered by the template.

Component outlines are Shapely Polygons for downstream geometric operations.

### 3.3 Placement heuristic (`geometry/placer.py`)

1. Enumerate candidate parameter combinations within bounds (grid search, coarse step first).
2. For each candidate, call `generate_components`.
3. For each scrap, sort components by area descending.
4. Try placing each component at candidate positions on a coarse grid; test each of four rotations (0°, 90°, 180°, 270°) unless grain direction is restricted.
5. A placement is valid if the component outline is fully contained in the usable area of the scrap (outline minus excluded regions), it maintains the minimum edge margin, and it does not overlap any already-placed component on the same scrap (with minimum spacing).
6. If all components are placed, run the independent validator. If validation passes, return the layout.
7. If the search is exhausted, return the most informative failure reason.

The heuristic is first-fit-decreasing on area; it is not optimal.

### 3.4 Validator (`geometry/validator.py`)

Standalone function `validate(layout: Layout, scraps: list[Scrap]) -> ValidationReport`.

Checks every requirement in V-01 through V-10 (see requirements.md). Returns a report with a pass/fail per check and a human-readable description of each failure.

---

## 4. Imaging module design (Phase 3)

`imaging/calibration.py` — detects ArUco or simple square marker; derives pixels-per-mm.  
`imaging/contours.py` — finds scrap outlines via thresholding + contour detection.  
`imaging/perspective.py` — applies homography given four corner points.  

All imaging results are presented to the user for confirmation before they are used as geometry input.

---

## 5. Export module design

`exports/svg_export.py` — renders placed components as SVG paths in mm (`viewBox` in mm, 1 unit = 1 mm). Cut lines, slot cuts, labels, and reference lines use distinct stroke colours and a legend.

`exports/pdf_export.py` — wraps the SVG into a PDF at 1:1 scale with the calibration line and print instructions. Supports A4 and Letter.

Export is blocked unless `ValidationReport.passed == True`.

---

## 6. Frontend module design

| Screen | Key state | Key components |
|--------|-----------|----------------|
| Home | — | Project start, sample loader |
| Material entry | `scraps[]` | SVG polygon editor, dimension inputs |
| Outline confirmation (photo) | `photo`, `detected_scraps[]` | Overlay correction tool |
| Stand configuration | `params` | Angle preset selector, dimension sliders/inputs |
| Layout results | `layout` | SVG preview, validation report panel |
| Export | `layout` | SVG/PDF download, print instructions |
| Assembly guide | `layout` | Step-through SVG panels |

State persists to `localStorage` as a versioned JSON project file.

---

## 7. API surface (MVP)

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/scraps/validate` | Validate polygon input |
| POST | `/api/stand/generate` | Generate and place components |
| GET | `/api/stand/fit-coupon` | Return fit-test coupon SVG |
| POST | `/api/export/svg` | Return full-scale SVG |
| POST | `/api/export/pdf` | Return PDF |
| POST | `/api/imaging/calibrate` | Detect calibration marker (Phase 3) |
| POST | `/api/imaging/contours` | Detect scrap outlines (Phase 3) |

---

## 8. Testing strategy

- **Unit tests (pytest):** polygon validation, slot geometry, containment, spacing, rotation, validator checks, export scaling.
- **Property tests (Hypothesis):** randomised parameter ranges stay within bounds; generated slot widths always equal `t + c`.
- **Fixture tests:** nine named fixtures covering the cases in the requirements (large rect, multiple small, irregular, damaged, insufficient area, adequate-but-awkward, invalid polygon, unsupported thickness, two fixtures requiring different component dimensions).
- **Frontend unit tests:** editor polygon operations.
- **End-to-end (Playwright, Phase 2):** enter material → generate → validate → download.

---

## 9. Open design questions

See the summary at the bottom of `docs/stand-design.md`.
