---
inclusion: always
---
# Testing requirements

- Never claim a test passed unless it was executed in this session. Quote counts from the output.
- Baseline: 176 existing tests must pass before and after every phase.
- New backend code needs pytest tests for: template loading, compatibility results (pass, thickness mismatch, too small, quantity), placement failure, containment, overlap, clearance, SVG dimensions and viewBox, API validation and error responses.
- Frontend: Vitest component tests for storage repositories, forms and validation. Playwright for the journey: add material, select design, check compatibility, view layout, save project, reopen project, download fabrication files.
- Tests must assert real geometry (coordinates, areas), not mocked results.
- No physical validation claims without a physical prototype.