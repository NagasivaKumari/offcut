# Design compiler: tasks

> **SUPERSEDED on 2026-12-01 by `.kiro/specs/proposal-pipeline/tasks.md`.** Kept for traceability. Not deleted. Its tasks are
> carried into W1b to W2d there.

Status: **proposed, awaiting approval.** Each task ends with its tests passing. Each phase ends
with the full regression (A12) and a report of the changed files and test counts.

## Phase 2a
- [ ] 1. `proposal_schema.py` with C1 rules; tests for every C1 code and limit (A4, A9)
- [ ] 2. `compiler.py`: slots to `Cutout`, C2 and C3 checks; tests with real polygons (A4, A5)
- [ ] 3. `DesignTemplate` construction, design ID hash, determinism (A6)
- [ ] 4. Phone-stand sample and equivalence tests (A1, A2, A3)
- [ ] 5. C4 and C9 through the existing compatibility, placer and validator (A8)
- [ ] 6. Samples, including the deliberately infeasible one (A10)
- [ ] 7. API routes, body limit, error responses, additive `source` field (A7, A9)
- [ ] 8. No-provider import test (A11)
- [ ] 9. Docs (A13), full regression (A12), review gate

## Phase 2b (only after approval of 2a)
- [ ] 10. `assembly_check.py`: parallel and perpendicular exact volumes (B3)
- [ ] 11. C5–C8 codes and the phone-stand pass (B1, B2, B4, B5)
- [ ] 12. `makeable` stage (B6), docs, full regression, review gate
