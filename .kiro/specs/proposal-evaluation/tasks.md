# Proposal evaluation: tasks

- [x] 1. `proposal_eval.py`: staged evaluation, counts, provenance model
- [x] 2. Route `POST /api/v2/proposals/evaluate`, size and count limits, error format
- [x] 3. `PlanRequest.proposal` and design resolution in compatibility, placement and sheet.svg routes
- [x] 4. API tests: accepted, schema reject, compile reject, material reject (thickness, too large), provenance cannot be set, `gemini` never produced, no network client code in the engine, body limits, existing endpoints unchanged
- [x] 5. Prompt export helper and its test (no names, ids or keys; example in the prompt compiles)
- [x] 6. Frontend types, `evaluateProposals`, runtime guards tested against a real engine response captured as a fixture
- [x] 7. `/proposals` page: inventory choice, prompt, paste or load samples, report, loading, error and empty states
- [x] 8. `/proposals/[id]` page: layout, assembled view, cutting sheet download, assembly steps and constraints
- [x] 9. Demo inventory and sample proposals (labelled as written during development with the Kiro coding assistant; two deliberately infeasible)
- [x] 10. Playwright journey against the real engine and a fresh browser profile
- [x] 11. README claims corrected; `docs/audit-and-plan.md` section 10 written

Found while testing: `POST /api/v2/sheet.svg` called the placer directly, so a sheet whose thickness the design cannot use was not excluded, and a cutting sheet could be produced for material the design does not fit. It now runs the compatibility check first and refuses with 409 unless the verdict is compatible. See the changelog.

Result when finished: `test_proposal_api.py` 21 passed; Vitest 134 passed (20 new); Playwright 16 passed (3 new).
