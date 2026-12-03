# Proposal compiler: tasks

- [x] 1. `proposal_schema.py` with strict Pydantic models and limits
- [x] 2. `proposals.py`: part and slot compilation, canonical ID, slot checks (width, depth, bounds, spacing)
- [x] 3. Placement coverage and axis checks
- [x] 4. 2.5D collision and connectivity checks, with tests on known geometry (crossing half-lap passes, solid crossing collides with overlap box, loose piece detected, parallel plates collide or touch by slab overlap)
- [x] 5. Template output (assembly, steps, constraints) and a test that the compiled template round-trips through `check_compatibility` and `place_design`
- [x] 6. Seeded randomized tests: translating a whole assembly by random offsets never changes the verdict (25 trials, valid and colliding); any slot width outside tolerance is always rejected (40 trials). Not a property-based testing library.
- [x] 7. Documented in `docs/audit-and-plan.md` section 10; statuses in `requirements.md` updated to what passed

Result when finished: `backend/tests/test_proposals.py` 20 passed; full backend suite 370 passed.
