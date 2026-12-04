# Technical architecture

```
 scraps (IndexedDB)  ->  prompt  ->  [external proposer]  ->  flat-sheet/2 JSON
                                                                    |
 POST /api/v2/proposals/evaluate | verify  (Starlette, stateless)  v
   schema (Pydantic) -> compile (stock-class binding, inventory revision, C1-C5)
   -> fit to stock (C4) -> assembly collision (C5) -> joints (C6) -> connectivity (C7)
   -> object fit (C8, reported on its own) -> cut layout + independent validator (C9)
                                                                    |
 only if verified:  POST /api/v2/sheet.svg  ->  cutting sheet (mm, viewBox = mm, 50 mm calibration line)
```

| Part | Where | Notes |
|---|---|---|
| Frontend | `frontend/` (Next.js 15, React 19, TypeScript strict) | `/api/*` is rewritten to the engine. Inventory in one IndexedDB database `offcut` via `lib/storage/` |
| Backend | `backend/` (Python 3.12, Starlette 1.10, Pydantic 2, Shapely 2.2) | Stateless. No file writes in request handlers |
| Proposal schema | `backend/offcut/proposal_schema_v2.py` | `flat-sheet/2` is frozen. No thickness (it comes from the stock class), no slot width (derived: mate thickness + 0.2 mm process clearance), stable slot ids. Unsupported joint kinds and fields are refused, not ignored |
| Compiler | `proposals_v2.py`, `stock_groups.py` | Stock class id = hash of category, thickness and process. A display label such as G1 is valid only with the inventory revision it was read from |
| Verification | `joints.py` (C6), `objectfit.py` (C8), `validation.py` (C9), `assembly.py` (C5), `stages.py` | Stage ladder: rejected, compiled, parts_fit_stock, layout_verified, joints_verified. Status is decided in one place |
| Fabrication | `sheet_svg.py`, `sheet_geometry.py` | SVG only from a complete, validated placement |
| AI discovery | optional, gated, off by default | `backend/offcut/ai_api.py` (`/api/v2/ai/*`). Needs `OFFCUT_AI_APP_LIVE=1`, an approval hash and a local request. No SDK in the engine package. Recorded runs can be listed and re-checked without a key |
| Prototype tooling | `prototype/pen-brush-divider/generate_sheet.py` | Calls the same endpoints in process. Writes no sheet unless the engine verified the layout |

## Limitations of the engine
- 2.5D only: flat parts of constant thickness, axis-aligned planes. No arbitrary 3D.
- Joints: `notch` and `cross_lap`. Each is checked on its own. No assembly order is searched.
- The 0.2 mm slot clearance and the other tolerances are provisional defaults, not measurements.
- Strength, stability and load capacity are never assessed.
- Placement is a heuristic and is not claimed optimal. Multi-product allocation over shared inventory (up to 4 products, `backend/offcut/allocation.py`) is also a heuristic.
- Slot width depends on the board: the divider's fixed assembly offsets verified for 3.8 to 4.2 mm and were refused at 3.7 and 4.3 mm (probed in 0.1 mm steps, pinned in tests).
