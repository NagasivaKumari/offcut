# Product architecture: requirements

Status: **implemented**, with gaps listed below.

| # | Requirement | Status |
|---|---|---|
| 1 | Routes: `/` Overview, `/scraps`, `/designs`, `/designs/[id]`, `/workspace`, `/projects`, `/projects/[id]`, `/fabrication`, `/settings`. Old routes `/template`, `/assembly`, `/downloads`, `/materials`, `/dashboard` redirect. | Implemented |
| 2 | Documentation page. | **Not implemented** (listed in UI steering, not in the product brief; pending decision) |
| 3 | Sidebar at 1024 px and wider; top bar with drawer below. | Implemented |
| 4 | Every view has loading, error and empty states with a next action. | Implemented |
| 5 | A root error boundary catches render failures. | **Not implemented** |
| 6 | One IndexedDB database behind repositories, with safe versioned migrations. | Implemented |
| 7 | Backend unreachable: an engine status indicator, and API errors explain the problem with retry. Pages that need no engine keep working. | Implemented |
| 8 | Existing v1 API endpoints keep their behaviour. | Implemented |
