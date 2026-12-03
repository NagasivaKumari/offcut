---
inclusion: always
---
# Technical architecture

- Backend: Python 3.12, **Starlette 1.10** (not FastAPI, version conflict), Pydantic 2, Shapely 2.2, Uvicorn. Stateless. Pinned in `backend/requirements.txt`.
- Frontend: Next.js 15 app router, React 19, TypeScript 5. `/api/*` is rewritten to the backend (`OFFCUT_API_URL`, default `http://localhost:8000`).
- Persistence: one IndexedDB database `offcut` (see `frontend/lib/storage/db.ts`). Stores: `scraps`, `images`, `meta`, `projects`, `activity`. Schema upgrades only add stores; never delete stores or records. Every row read back is validated by a parser. No database server, no auth, until a multi-device requirement exists.
- All storage access goes through `openOffcutStore()` in `frontend/lib/storage/index.ts`. UI components never touch IndexedDB or localStorage directly.
- Migrations are one-time, single-transaction, flagged in `meta`, and never modify or delete their source data.
- `fabrication/parts.py` is the geometry source of truth for the phone stand. New code in `backend/offcut/` wraps it. Do not move or rename `fabrication/`.
- Generated designs (`backend/offcut/generators.py`) build `Part` geometry from parameters encoded in the design ID. IDs from the network are parsed with a strict pattern and range-checked. A generated design is shown as an idea only if the placer and validator accept it on the user's scraps.
- Design templates are `DesignTemplate` objects in a registry (`backend/offcut/templates.py`). Routes and UI read the registry and never hard-code part IDs.
- Existing v1 endpoints stay unchanged. New endpoints live under `/api/v2/`.
- Placement results are only trusted after the independent validator (`backend/offcut/validation.py`) recomputes shape match, containment, overlap, clearance and completeness from the output coordinates.
- Combined SVG sheets are generated only from complete, validated placements and real part outlines.
- Units: millimetres everywhere in data and API. Display conversion happens only in the UI.
- Run frontend tooling with pnpm or `node node_modules/<pkg>/...`. `npm` is broken on the development machine (see docs/audit-and-plan.md).
