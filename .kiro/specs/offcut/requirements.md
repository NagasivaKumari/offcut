> **STATUS: FUTURE / NOT IMPLEMENTED.** This specification describes a planned *adaptive stand generator* (parametric geometry, constraints C1-C12, fit coupon, photo input). None of this exists in the current product. The implemented product uses fixed geometry from `fabrication/parts.py`. See `docs/audit-and-plan.md` and the feature specs in `.kiro/specs/*/` for current work. Do not treat requirements below as existing functionality.

# OFFCUT — Requirements

**Status:** Draft  
**Scope:** Phone-stand design engine, MVP web application  
**Physical validation status:** None yet. All physical-performance claims are unverified.

---

## 1. Functional requirements

### 1.1 Material input

| ID | Requirement |
|----|-------------|
| M-01 | The user can enter one or more rectangular scraps by width and height in millimetres. |
| M-02 | The user can enter or edit polygon vertices for irregular scraps. |
| M-03 | The user can mark rectangular or polygonal excluded regions (damage, holes) within a scrap. |
| M-04 | The user can enter cardboard thickness in millimetres. |
| M-05 | The user can optionally mark flute/grain direction on each scrap. |
| M-06 | The system rejects self-intersecting, zero-area, and malformed polygons with a human-readable message. |
| M-07 | A scrap can be rotated in the display. |
| M-08 | Scraps and excluded regions can be deleted; deletions can be undone. |
| M-09 | All coordinates are stored and displayed in millimetres with a consistent origin. |

### 1.2 Photo-assisted input (Phase 3)

| ID | Requirement |
|----|-------------|
| P-01 | The user can upload a JPEG or PNG overhead photo of scraps. |
| P-02 | A downloadable calibration sheet is provided with a marker of known size. |
| P-03 | The system uses the detected marker to derive scale; it does not assign scale from pixels without user confirmation. |
| P-04 | The user confirms or corrects detected boundaries before they are used. |
| P-05 | Manual four-corner calibration is available as a fallback when marker detection fails. |
| P-06 | Manual outline tracing is available as a fallback when contour detection fails. |
| P-07 | The system does not infer cardboard thickness from a photo. |
| P-08 | Unsupported file formats are rejected with guidance. |
| P-09 | File size and image dimensions are validated before processing. |

### 1.3 Stand design engine

| ID | Requirement |
|----|-------------|
| D-01 | The engine accepts a parameterised phone-stand design and generates concrete component geometry from the parameters. |
| D-02 | The engine searches a bounded parameter space to find valid parameter combinations that fit the available scraps. |
| D-03 | Different scrap shapes must be able to produce different valid component dimensions, not just different placements of identical components. |
| D-04 | The engine uses a deterministic, documented heuristic for placement; it does not claim globally optimal placement. |
| D-05 | Grain-direction restrictions are enforced when enabled. |
| D-06 | Edge margins and minimum spacing between parts are enforced. |
| D-07 | The engine distinguishes: invalid input / unsupported dimensions / proven area insufficiency / search budget exhausted / valid layout found. It does not label heuristic failure "mathematically impossible." |
| D-08 | The template enforces constraint C1 (`H·tan(θ) < D`) and raises a parameter error if violated. |
| D-09 | Phone dimensions (`W_p`, `P_th`) are user inputs; the engine must not reduce `W_i` below `W_p + 2·P_mg` or `L` below `P_th` to satisfy a packing constraint. |
| D-10 | Slot depth is computed as `H_r / 2` for all cross-lap joints. The validator confirms rail web (`H_r/2`) is ≥ `mw` for every layout. |
| D-11 | The side-panel cradle lip is a horizontal step (integral to the panel outline); it is not a separate part. The lip surface depth is `A·L/H` where `A = H·tan(θ)`. |
| D-12 | Rail length `W_r` is derived as `W_i + 2·t`; the validator confirms this relationship holds in every generated layout. |

### 1.4 Independent validator

| ID | Requirement |
|----|-------------|
| V-01 | A validation function separate from the placement algorithm checks every layout before export. |
| V-02 | Validation checks: all components are contained in usable material. |
| V-03 | Validation checks: no component intersects an excluded region. |
| V-04 | Validation checks: required inter-part spacing is maintained. |
| V-05 | Validation checks: polygon geometry is valid (no self-intersection, non-zero area). |
| V-06 | Validation checks: all required components are present exactly once. |
| V-07 | Validation checks: all dimensions are inside template bounds, including C1–C12 from stand-design.md. |
| V-08 | Validation checks: all slot widths equal `t + c`; all cross-lap slot depths equal `H_r / 2`; rail length equals `W_i + 2·t`. |
| V-09 | Validation checks: no feature falls below the minimum supported dimension (web ≥ mw, H_r ≥ 2·mw, L ≥ P_th). |
| V-10 | Validation checks: export coordinates preserve real-world scale. |
| V-11 | A layout cannot be exported unless the validator passes. |
| V-12 | Validation checks: V1, V3, V4 of each side-panel outline are collinear (the angled face is a single straight line interrupted only by the cradle lip). |

### 1.5 Fit-test coupon

| ID | Requirement |
|----|-------------|
| F-01 | The system generates a printable fit-test coupon containing slots at several clearance values. |
| F-02 | The user can select the clearance that fits their cardboard after a physical test. |
| F-03 | The system documents that corrugated cardboard may compress or vary in thickness. |

### 1.6 Export

| ID | Requirement |
|----|-------------|
| E-01 | Export produces a full-scale SVG in millimetres. |
| E-02 | Export produces a printable PDF with A4 and Letter options. |
| E-03 | Parts are numbered consistently across editor, cutting plan, PDF, and assembly guide. |
| E-04 | The cutting plan distinguishes through-cuts, slot cuts, labels, and optional reference lines. |
| E-05 | Print instructions state: "Print at 100% / Actual size. Disable Fit to page. Measure the calibration line before cutting." |
| E-06 | A required-dimensions and calibration-check section is included in the export. |
| E-07 | Material-used and leftover-area estimates are included, with their calculation documented. |
| E-08 | The layout is never silently shrunk to fit a page; oversized layouts are either tiled with registration marks or explicitly rejected with a message. |

### 1.7 Assembly guide

| ID | Requirement |
|----|-------------|
| A-01 | The assembly guide lists numbered, illustrated steps. |
| A-02 | Part IDs are consistent with the cutting plan and PDF. |
| A-03 | The guide includes: materials and tools, thickness/fit-test instructions, assembly sequence, troubleshooting, limitations, and safe-cutting guidance. |
| A-04 | The guide does not describe the stand as certified, load-rated, or suitable for valuable devices without physical testing. |

### 1.8 UI / screens

| ID | Requirement |
|----|-------------|
| U-01 | The application has screens: Home, Material capture/entry, Outline confirmation, Stand configuration, Layout results, Cutting-plan export, Assembly guide. |
| U-02 | Project state persists locally so a page refresh does not discard work. |
| U-03 | Sample geometry projects are provided; they are clearly labelled "Sample geometry" and do not simulate live image analysis. |
| U-04 | The UI supports keyboard navigation, visible focus states, readable contrast, reduced-motion preference, and non-colour-only validation messages. |
| U-05 | The layout is desktop-first responsive. |

---

## 2. Non-functional requirements

| ID | Requirement |
|----|-------------|
| NF-01 | Image uploads are processed locally on the backend; images are not retained by default. |
| NF-02 | No third-party AI API is required for the core geometry workflow. |
| NF-03 | Temporary file handling is documented. |
| NF-04 | CORS is restricted appropriately in development. |
| NF-05 | No secrets are committed to the repository. |
| NF-06 | Uploaded assets are not deployed publicly. |

---

## 3. Explicitly out of scope (MVP)

- Social features, payments, user accounts, marketplaces.
- Multiple object types before the stand works.
- General-purpose text-to-object generation.
- LLM dependency for geometric decisions.
- Structural safety certification.
- Furniture or large-format objects.

---

## 4. Physical validation boundary

The application separates geometric validation (automated) from physical performance (human-confirmed). Until a physical test log entry is completed, all angle presets, stability claims, and thickness-performance assumptions are marked **unverified (experimental)**.
