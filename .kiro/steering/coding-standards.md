---
inclusion: always
---
# Coding standards

Python:
- Type hints on public functions. Pydantic models at API boundaries. Return `{"error": str}` or `{"detail": [...]}` with the correct status. Never leak stack traces.
- Pure functions for geometry. No file writes in request handlers.
- Read and write files as UTF-8 explicitly.
- Follow the style of `backend/placement.py`: module docstring stating limitations.

TypeScript:
- Strict mode. No `any`. Validate everything read from localStorage or the network.
- Server data types live in `lib/api.ts`. Storage logic lives in `lib/storage/`. UI components hold no persistence logic.
- Function components, small files, one responsibility per component.
- Every async call handles loading, error and empty states.

General:
- No new dependencies without the user's approval.
- No unrequested refactors. No dead code or placeholder controls.
- Document compatibility changes in `docs/audit-and-plan.md` or a changelog entry.