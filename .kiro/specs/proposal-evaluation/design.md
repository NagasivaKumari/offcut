# Proposal evaluation: design

## Flow
```
JSON proposals ──► per-item Pydantic parse ──► compile_proposal ──► check_compatibility (placer + validator)
   (schema stage)         (compile stage)                                   (material stage)
```
Every stage adds findings; the first failing stage decides the status, but earlier stages report all of their findings.

## Response
```
{
  "provenance": {"kind": "imported", "note": "<claimed by importer>", "statement": "..."},
  "counts": {"proposed": n, "schema_valid": n, "compiled": n, "accepted": n,
             "rejected": {"schema": n, "compile": n, "material": n}},
  "results": [{
     "index": 0, "name": "...", "status": "accepted" | "rejected", "stage": "schema"|"compile"|"material"|"accepted",
     "design_id": "proposal:..." | null,
     "findings": [{"code","severity","message","part_id","data"}],
     "compatibility": {verdict, summary, findings[...]} | null,
     "design": <design summary> | null,
     "proposal": <the validated proposal, echoed> | null
  }]
}
```
The echoed proposal lets the client store and resend it with `design_id` for compatibility, placement and SVG calls.

## Provenance
- Response model `Provenance.kind` is `Literal["imported"]` for this endpoint. Adding another value requires a code change and a steering update; there is no request path that can set it.
- Request models use `extra="forbid"`, so a body containing `"source": "gemini"` gets HTTP 422.

## Integration with existing endpoints
`PlanRequest` gains `proposal: Optional[Proposal] = None`. A helper in `api.py` resolves the design: if `proposal` is present it compiles it and requires `design_id` to match the compiled ID (HTTP 409 otherwise); compile errors return 422 with findings. Without `proposal` the old path runs unchanged. The sheet SVG route still refuses unless placement is complete and validated.

## Frontend
- `lib/api.ts`: types and one function `evaluateProposals`. Types for proposal findings live there.
- Storage: imported batches are kept in the existing `meta` store under a versioned key through `openOffcutStore()`; no new object store, so no schema upgrade. Rows are validated on read.
- Page `/proposals`: import (paste JSON or load sample), report, per-card actions.
- Accepted cards link to `/proposals/[id]` which reuses `LayoutCanvas`, `AssembledView`, `SvgViewer`.

## Decisions
- The `design` field of an accepted result is the detail form of the design (`/api/v2/designs/{id}` shape, including `assembly_steps` and `constraints`), because proposal IDs cannot be fetched from the design endpoint; they exist only inside the request that carries the proposal.
- Imported only. No provider code exists; adding one later reuses `evaluate` unchanged and adds a second provenance kind in a reviewed change.
- Findings are data first (`data` object), text second.
- Cap of 10 proposals because each runs the placer; a request above the cap is refused with 422, not truncated silently.
