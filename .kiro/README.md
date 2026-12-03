# `.kiro/` — how this project is steered, specified and checked

This folder is committed on purpose. It is the working contract between the developer and Kiro.

```
.kiro/
├── steering/   rules Kiro loads into every relevant conversation
├── specs/      requirements, design and task list per feature
└── hooks/      automatic checks on save and before risky edits
```

## Steering

| File | Loaded | Purpose |
|---|---|---|
| `product-vision.md` | always | Material first; no fake statistics; label features Implemented, Experimental or Planned; no physical-performance claims |
| `technical-architecture.md` | always | Starlette not FastAPI, IndexedDB persistence, `parts.py` as geometry source of truth, `/api/v2/` for new endpoints, validator before trust |
| `coding-standards.md` | always | Typed boundaries, validated storage reads, no new dependencies without approval |
| `testing-requirements.md` | always | 176-test baseline must stay green; tests assert real geometry, never mocks; no "passed" claims without a run |
| `provenance.md` | always | Server-set source on every design; nothing labelled `gemini` or AI without a recorded, authorised provider call; samples labelled as written with the Kiro coding assistant; never "Assembly checked", "makeable" or "accepted" while joint and object-fit checks do not exist; no provider call without separate approval of the exact request |
| `geometry-preservation.md` | when editing geometry files | Never change vertices, slots or protected tests to make something pass |
| `ui-ux-standards.md` | when editing frontend files | Layout, accessibility, loading/error/empty states, backend-only geometry views |

## Specs

`offcut/` is the original adaptive-generator vision and is marked **future, not implemented**. The others describe what was built, with each requirement marked Implemented, Partial or Not implemented, and an honest task list. `proposal-pipeline/` also contains designed but unbuilt requirements, marked Planned.

| Spec | Feature |
|---|---|
| `material-management/` | My Scraps inventory, photos, migrations |
| `design-library/` | Discover Designs and design details |
| `material-compatibility/` | Compatibility engine and verdicts |
| `workspace/` | The five-step workspace |
| `fabrication/` | Shape-aware placement, independent validator, Fabrication Studio |
| `project-management/` | Projects, statuses, history |
| `product-architecture/` | Shell, routes, storage, error handling |
| `proposal-pipeline/` | **Authoritative (approved 2026-12-01).** `flat-sheet/2` schema, compiler checks C1 to C9, the verification stage ladder, evaluation, provenance, API, UI. W1a implemented for v1 proposals |
| `proposal-compiler/` | Frozen v1 (`flat-sheet/1`): schema and compiler. Implemented. Amended: consolidated into `proposal-pipeline/` |
| `proposal-evaluation/` | Frozen v1: staged evaluation, provenance, prompt export, report UI. Implemented. Amended: "accepted" now means the stage `layout_verified` |
| `design-compiler/` | **Superseded** by `proposal-pipeline/`. Never implemented. Kept for traceability |

## Hooks

| Hook | Trigger | Action |
|---|---|---|
| `backend-regression-on-save.json` | Save a `.py` file in `fabrication/`, `backend/` or `geometry_check/` | Runs the full backend suite (`pytest`, about 3 s) |
| `frontend-typecheck-on-save.json` | Save a `.ts`/`.tsx` file in `frontend/app`, `components` or `lib` | Runs `tsc --noEmit` |
| `frontend-tests-on-save.json` | Save a `.ts`/`.tsx` file in `frontend/components` or `lib` | Runs Vitest (about 4 s) |
| `guard-geometry-source.json` | Before any file write | `guard_geometry.py` asks for confirmation if the write touches `parts.py` or a protected geometry test |

Test the guard by hand:

```
echo {"tool_input":{"path":"fabrication/parts.py"}} | python .kiro/hooks/guard_geometry.py
```

It prints an `"ask"` decision for protected paths and nothing for any other path.
