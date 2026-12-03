You are my senior full-stack engineer, computational-geometry developer, and product designer.

Build OFFCUT: a working web application for Kiroween 2026.

PRODUCT
Offcut turns discarded cardboard into useful objects by adapting a supported design to the actual cardboard pieces a user has.

Tagline:
“Useful designs. Unexpected second lives.”

The first supported object is a small tabletop phone stand.

The defining feature is MATERIAL-FIRST DESIGN:
The object’s component dimensions change within supported limits to fit the available scraps. Do not merely resize an image or place an unchanged template on a photograph.

Build a real, testable MVP. Do not build only a landing page, mock results, fake analysis, or an AI chat interface.

WORKING STYLE
1. Inspect the existing repository before modifying anything.
2. Create a clear implementation plan and begin building.
3. Use small, working increments.
4. Run tests after significant changes.
5. Report unsupported functionality honestly.
6. If a feature is technically uncertain, implement a transparent fallback rather than fabricate a result.
7. Do not pause for ordinary stack or styling decisions. Make reasonable choices and document them.
8. Ask before paid services, external writes, deployments, or destructive actions.
9. Never claim physical validation based only on software tests.

SCOPE
Build one complete flow:
Capture → Confirm material → Choose stand dimensions → Adapt design → Validate → Export → Assemble.

Do not add:
- Social features
- Payments
- User accounts
- Marketplaces
- General-purpose text-to-object generation
- Furniture
- Structural safety certification
- Multiple object types before the stand works
- An LLM dependency for geometric decisions

STACK
Prefer:
- Frontend: Next.js, TypeScript, Tailwind CSS
- Editor and cutting-pattern preview: SVG
- Backend: Python FastAPI
- Geometry: Shapely
- Image processing: OpenCV
- Export: SVG and PDF
- Tests: pytest, Hypothesis, frontend unit tests, Playwright where practical

Use the current stable versions compatible with the environment. Pin dependencies and document setup.

Keep the architecture simple. No Kubernetes, microservices, or unnecessary databases.

PROJECT STRUCTURE
Use a structure similar to:

/
  frontend/
  backend/
    app/
      api/
      geometry/
      templates/
      imaging/
      exports/
    tests/
  fixtures/
  docs/
  .kiro/
    specs/
    steering/
    hooks/
  README.md
  LICENSE
  .env.example

Adapt if the repository already has a reasonable structure.

FIRST PRIORITY: A REAL DESIGN ENGINE
Before building photo detection or elaborate visuals:
1. Implement manual entry of scrap polygons in millimeters.
2. Implement a parameterized phone-stand design.
3. Generate components from its parameters.
4. Find valid parameter combinations and placements.
5. Export correctly scaled cutting patterns.
6. Test with representative fixtures.

Do not choose a physically implausible stand simply because its polygons pack well.

DESIGN TEMPLATE
Develop a simple interlocking tabletop stand with a small number of components, such as two side supports and connecting pieces.

Before implementation:
- Draw its component geometry.
- Explain the assembly.
- Identify supporting surfaces and connections.
- Define thickness-aware slot relationships.
- Define conservative parameter bounds.
- Separate geometric feasibility from physical performance.

Store this explanation in docs/stand-design.md.

If the proposed topology cannot be justified coherently, simplify or revise it before continuing.

Parameters may include:
- Support height
- Base depth
- Connector span
- Phone width and thickness
- Cardboard thickness
- Slot clearance
- Supported viewing-angle presets

Use a finite set of tested angle presets rather than unconstrained angles.

Parameters that affect stability must remain inside documented limits. Do not shrink safety-relevant features arbitrarily to achieve a fit.

Call initial designs “experimental, not physically validated.”

MANUAL MATERIAL EDITOR
Provide a usable SVG editor where users can:
- Add rectangular scraps by width and height.
- Draw or edit polygon vertices.
- Enter dimensions in millimeters.
- Mark damaged regions and holes.
- Rotate the displayed scrap.
- Delete and undo edits.
- Enter cardboard thickness.
- Optionally mark flute/grain direction.

Reject self-intersecting, zero-area, or malformed polygons with useful messages.

Use a consistent coordinate system in millimeters.

PHOTO INPUT
Add photo-assisted input after manual geometry works.

Use a printable calibration marker of a known size.
- Include a downloadable calibration sheet.
- Provide a clearly defined overhead capture workflow.
- Require scraps to be separated on a contrasting background.
- Ask the user to confirm boundaries and scale.
- Allow manual four-corner calibration if automatic marker detection fails.
- Provide manual outline tracing as a fallback.

Only apply a shared planar perspective correction under the stated assumption that scraps lie flat on the same surface.

Do not claim to infer cardboard thickness from a photo.
Do not silently assign absolute scale from pixels.
Do not present automatic outlines as exact.

Support ordinary JPEG and PNG uploads.
Reject unsupported formats with clear guidance.
Validate file size and dimensions.

GEOMETRY AND PLACEMENT
Represent:
- Scrap outer boundaries
- Excluded/damaged regions
- Part outlines
- Slots and internal cuts
- Allowed part orientations
- Material thickness and clearance settings

For placement:
- Search a bounded range of design parameters.
- Generate complete component sets.
- Try feasible rotations and placements using a deterministic heuristic.
- Respect grain restrictions if enabled.
- Enforce edge margins and spacing between parts.
- Validate placements independently after generation.

A heuristic may fail to find a solution even when one exists.
Therefore distinguish:
- Invalid input
- Unsupported dimensions/material
- Proven failure of a specific necessary condition, such as insufficient total area
- No layout found within the search budget
- Valid geometric layout found

Never label heuristic search failure “mathematically impossible.”

The essential adaptation feature:
Use at least two fixtures where different scrap shapes cause different valid component dimensions—not just different placements of the same components.

Avoid claiming a globally optimal solution.

INDEPENDENT VALIDATOR
Implement a validation function separate from the placement algorithm.

Check:
- Every component is contained in usable material.
- No component intersects excluded regions.
- Components have required spacing.
- Polygon geometry is valid.
- All required components are present exactly once.
- All dimensions lie inside template bounds.
- Slots and mating components use consistent thickness parameters.
- No feature falls below supported minimum dimensions.
- Export coordinates preserve real-world scale.

A layout cannot be exported as valid unless this validator passes.

FIT AND THICKNESS
Slot fit depends on material and fabrication.

Include a printable fit-test coupon with several slot clearances.
Let users select the fit that works with their cardboard.
Explain that corrugated cardboard may compress or vary in thickness.

Do not assume one default clearance fits every material.

OUTPUTS
Generate:
1. Cutting-plan preview
2. Full-scale SVG in millimeters
3. Printable PDF with A4/Letter selection
4. Numbered parts
5. Cut-line and annotation legend
6. Required dimensions and calibration check
7. Assembly instructions
8. Validation report
9. Material-used and leftover-area estimates, with their calculation defined

For oversized layouts:
- Tile pages with registration marks and overlap.
- Or explicitly restrict the MVP to layouts that fit supported page sizes.
- Never silently shrink to fit the page.

Print instructions must say:
“Print at 100% / Actual size. Disable Fit to page. Measure the calibration line before cutting.”

Differentiate:
- Through-cuts
- Slot cuts
- Labels
- Optional reference lines

Avoid ambiguous cut paths.

ASSEMBLY EXPERIENCE
Show numbered, illustrated assembly steps.
An SVG step-through is sufficient; do not build elaborate 3D before correctness.

Preserve consistent part IDs between:
- Editor
- Cutting plan
- PDF
- Assembly guide

Include:
- Materials and tools
- Thickness/fit-test instructions
- Assembly sequence
- Troubleshooting
- Limitations
- Safe cutting guidance

Do not advertise the stand as certified, load-rated, or suitable for valuable devices without physical testing.

UI / DESIGN
Create a polished, accessible “workshop after dark” aesthetic.

Theme:
Discarded fragments receiving a second life.

Suggested direction:
- Warm charcoal backgrounds
- Cardboard-tan surfaces
- Restrained spectral-green highlights
- Clear typography
- Subtle assembly transitions

Spooky visuals must explain the workflow:
- Scrap outlines become numbered parts.
- Parts move into the assembly.
- Invalid regions are visibly excluded.
- Successful geometric checks illuminate the plan.

Avoid:
- Floating ghosts everywhere
- Horror stock images
- Excessive neon
- Fake terminal logs
- Long decorative loading screens

Support:
- Keyboard controls
- Visible focus states
- Readable contrast
- Reduced motion
- Non-color-only validation messages
- Desktop-first responsive layout

SCREENS
1. Home / project start
2. Material capture or manual entry
3. Outline and scale confirmation
4. Stand configuration
5. Layout results and validation
6. Cutting-plan export
7. Assembly guide

Persist a project locally so a refresh does not discard work.

Provide sample projects labeled “Sample geometry.”
Never disguise samples as live image analysis.

PRIVACY AND SECURITY
- Process uploads locally on the backend where practical.
- No third-party AI API is necessary for the core workflow.
- Do not retain images by default.
- Document temporary-file handling.
- Limit image size and processing time.
- Use safe parsing and file handling.
- Restrict development CORS appropriately.
- Do not commit secrets.
- Do not deploy uploaded assets publicly.

KIRO DEVELOPMENT ARTIFACTS
Maintain a root-level .kiro directory and do not gitignore it.

Create:
- Specs for requirements, design, tasks, and acceptance criteria.
- Steering covering geometry correctness, accessibility, architecture, testing, and honest claims.
- Supported development hooks to run relevant checks after geometry changes.

Read the installed Kiro documentation/configuration schema before creating executable hooks. Do not invent hook configuration.

Distinguish:
- Kiro development hooks
- Runtime application jobs

Do not add MCP or multi-agent features merely for appearances.
If used, document the actual benefit.

Maintain docs/kiro-usage.md with factual examples of:
- What Kiro helped implement
- Which specs guided work
- Which checks were automated
- Which bugs were caught
- Which outputs required human correction

Do not fabricate development history.

TESTS
Include unit and property-based tests for:
- Polygon validation
- Exclusion-region handling
- Containment
- Part separation
- Rotation and translation
- Thickness-aware slots
- Template parameter bounds
- Export scaling
- Fit-test coupon dimensions
- Clear failure states

Add regression fixtures for:
1. Large rectangular material
2. Multiple small scraps
3. Irregular scraps
4. Damaged regions
5. Insufficient total area
6. Adequate area but awkward shapes
7. Invalid polygons
8. Unsupported thickness
9. Two cases requiring different design dimensions

Avoid the vacuous test “all generated valid layouts pass” if the engine never generates any layouts.
Include positive fixtures that must succeed.

Where feasible, run an end-to-end test:
Enter material → generate design → inspect validation → download export.

PHYSICAL VALIDATION
Create docs/physical-test-log.md as an empty, clearly marked human-testing worksheet.

Include fields for:
- Template version
- Cardboard thickness
- Clearance selected
- Calibration measurement
- Cutting errors
- Assembly fit
- Observed wobble
- Test object dimensions
- Photos
- Outcome and changes required

Do not pre-fill successful test results.
The app must distinguish geometric validation from human-confirmed physical testing.

IMPLEMENTATION ORDER
Phase 1:
Manual geometry, parameterized stand, independent validator, full-scale SVG export, tests.

Phase 2:
Working UI, manual editor, PDF export, assembly guide, persistence.

Phase 3:
Photo calibration, contour assistance, correction workflow.

Phase 4:
Polish, accessibility, regression testing, documentation, demo preparation.

If time is limited, ship a dependable manual/correctable workflow rather than fake photo automation.

DELIVERABLES
Provide:
- Working source code
- Installation and run commands
- Pinned dependencies
- Automated tests and results
- Sample geometry fixtures
- SVG/PDF output examples
- README
- MIT license unless the repository already specifies another license
- Honest limitations
- Kiro development artifacts
- Physical-testing worksheet
- A three-minute demo outline with physical cutting footage clearly separated from live software execution

START NOW
First inspect the repository.
Then write the initial requirements, stand geometry proposal, implementation tasks, and acceptance criteria.
Proceed immediately to Phase 1.

At the end of each phase, state:
- What works
- What was tested
- What remains unverified
- What comes next These is the prompt you have given