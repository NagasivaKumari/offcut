"""
POST /api/v2/allocation/plan
============================
Plans 1 to 4 imported proposals on one inventory without using any material twice (see ``allocation.py``).

Each proposal is first run through the normal verification ladder on the full inventory (``evaluate_one``). Only a
proposal that reaches at least ``layout_verified`` is allocated; any other is returned unallocated with its stage and
first error. The AI, if one proposed it, has no say. Fabrication files are not produced here: the response gives, per
allocated product, the exact request (``sheet_request``) for the existing ``/api/v2/sheet.svg`` route, which refuses
anything that is not a complete validated layout.

The response is recomputed from scratch on every call. The server stores nothing. Remnants exist only in the response,
and the client decides whether to keep them.
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from .allocation import DEFAULT_MAX_SECONDS, MAX_PRODUCTS, Product, allocate, root_pieces
from .allocation_check import check_allocation
from .models import CompileOptions, MaterialIn, PlanRequest, PlanSettings
from .proposal_eval import ProposalContext, _check_materials, evaluate_one, stale_inventory_error

LADDER_OK = ("layout_verified", "joints_verified")

METHOD = ("Sequential placement with the shape-aware placer. With 2 to 4 products the orders are evaluated (all of them unless the time "
          "limit stops the search; the response says how many) and the best by (products allocated, eligible remnant area) is chosen. "
          "This is the best among the evaluated orders, not a proven optimum.")
NOT_CLAIMED = [
    "Global optimality of the material use.",
    "That the planned cutting order is physically possible for a piece that is cut more than once.",
    "That remnant dimensions are measured: they are derived from the cut layout.",
    "Strength, stability or durability of any product.",
]


class AllocationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    materials: List[MaterialIn] = Field(..., min_length=1, max_length=50)
    proposals: List[Any] = Field(..., min_length=1, max_length=MAX_PRODUCTS)
    settings: PlanSettings = Field(default_factory=PlanSettings)
    compile_options: CompileOptions | None = None
    search: Literal["all_orders", "given_order"] = "all_orders"
    max_seconds: float = Field(DEFAULT_MAX_SECONDS, ge=1.0, le=120.0)

    @model_validator(mode="after")
    def check(self) -> "AllocationRequest":
        _check_materials(self.materials)
        return self


def plan_allocation(req: AllocationRequest) -> Dict[str, Any]:
    from .api import _detail, _plan_design              # imported here: api.py imports this module's route
    ctx = ProposalContext(req.materials, req.settings, req.compile_options)
    products: List[Product] = []
    slots: List[Dict[str, Any]] = []                       # one entry per requested proposal, in the user's order
    compiled: Dict[int, dict] = {}
    for i, raw in enumerate(req.proposals):
        ev = evaluate_one(i, raw, ctx, _detail)
        v = ev["verification"]
        entry = {"index": i, "label": ev.get("name") or f"Proposal {i + 1}", "design_id": ev.get("design_id"),
                 "verification": {"stage": v["stage"], "label": v["label"], "status": ev["status"]}}
        err = next((f for f in ev["findings"] if f["severity"] == "error"), None)
        if v["stage"] not in LADDER_OK or ev["status"] != "verified":
            entry.update(allocated=False, reason=f"not allocated: verification stopped at '{v['label']}'"
                                                 + (f" ({err['check']} {err['code']}: {err['message'][:200]})" if err else ""),
                         piece_ids=[], materials_used=[], parts_placed=0)
            slots.append(entry)
            continue
        plan = PlanRequest(design_id=ev["design_id"], materials=req.materials, settings=req.settings,
                           proposal=ev["proposal"], compile_options=req.compile_options)
        planned = _plan_design(plan)
        if isinstance(planned, JSONResponse):
            entry.update(allocated=False, reason="not allocated: the design could not be prepared for placement",
                         piece_ids=[], materials_used=[], parts_placed=0)
            slots.append(entry)
            continue
        template, class_mats = planned
        compiled[len(products)] = ev["proposal"]
        entry["_product_index"] = len(products)
        products.append(Product(label=entry["label"], design_id=ev["design_id"], template=template,
                                allowed_material_ids={m.id for m in class_mats}))
        slots.append(entry)

    out: Dict[str, Any] = {"method": METHOD, "not_claimed": NOT_CLAIMED, "settings": req.settings.model_dump(mode="json")}
    if not products:
        # Nothing could be allocated, but the inventory ledger is still returned: the user's pieces are untouched and available.
        roots = root_pieces(req.materials)
        out.update(products=[{k: v for k, v in s.items() if not k.startswith("_")} for s in slots],
                   pieces=[p.to_json() for p in roots], operations=[], orders_evaluated=[], chosen_order=[],
                   search={"mode": req.search, "orders_possible": 0, "orders_evaluated": 0, "stopped_by_time_limit": False,
                           "max_seconds": req.max_seconds, "seconds": 0.0, "objective": "no product was verified, so nothing was searched"},
                   unused_stock=[{"id": p.id, "root_id": p.root_id, "parent_id": None, "usable_area_mm2": round(p.usable_area(), 3),
                                  "length_mm": p.length_mm, "width_mm": p.width_mm} for p in roots],
                   summary=[], check={"passed": True, "violations": [], "checks": "nothing was allocated"})
        return out
    best, report, search_info = allocate(req.materials, products, req.settings, search=req.search, max_seconds=req.max_seconds)
    pieces = [p.to_json() for p in best.pieces]
    ops = [o.to_json() for o in best.operations]
    violations = check_allocation([m.model_dump(mode="json") for m in req.materials], pieces, ops, req.settings.clearance_mm,
                                edge_margin_mm=req.settings.edge_margin_mm)
    result_products = []
    for s in slots:
        pi = s.pop("_product_index", None)
        if pi is not None:
            o = best.outcomes[pi].to_json()
            s.update(allocated=o["allocated"], reason=o["reason"], piece_ids=o["piece_ids"],
                     materials_used=o["materials_used"], parts_placed=o["parts_placed"])
            if o["allocated"]:
                s["sheet_request"] = {"design_id": s["design_id"], "materials": o["materials_used"], "proposal": compiled[pi],
                                    "settings": req.settings.model_dump(mode="json")}
        result_products.append(s)
    roots = [p for p in best.pieces if p.parent_id is None]
    summary = []
    for r in roots:
        members = [p for p in best.pieces if p.root_id == r.id]
        rem_ops = [o for o in best.operations if next(p for p in best.pieces if p.id == o.piece_id).root_id == r.id]
        summary.append({
            "root_id": r.id, "name": r.name, "usable_area_mm2": round(r.usable_area(), 3),
            "parts_area_mm2": round(sum(o.parts_area_mm2 for o in rem_ops), 3),
            "kerf_area_mm2": round(sum(o.kerf_area_mm2 for o in rem_ops), 3),
            "available_area_mm2": round(sum(p.usable_area() for p in members if p.status == "available"), 3),
            "ineligible_area_mm2": round(sum(p.usable_area() for p in members if p.status == "ineligible"), 3),
            "operations": [o.id for o in rem_ops],
        })
    out.update(
        products=result_products, pieces=pieces, operations=ops, orders_evaluated=report, search=search_info,
        chosen_order=[req_label for req_label in (products[i].label for i in best.order)],
        unused_stock=[{"id": p.id, "root_id": p.root_id, "parent_id": p.parent_id, "usable_area_mm2": round(p.usable_area(), 3),
                       "length_mm": p.length_mm, "width_mm": p.width_mm}
                      for p in best.pieces if p.status == "available"],
        summary=summary, check={"passed": not violations, "violations": violations,
                                "checks": "A1 to A9, recomputed from the output coordinates (allocation_check.py)"},
    )
    return out


async def allocation_plan(request: Request) -> JSONResponse:
    from .api import _read_json_limited, _safe
    body = await _read_json_limited(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        req = AllocationRequest.model_validate(body)
    except ValidationError as e:
        return JSONResponse({"detail": [_safe(err) for err in e.errors()]}, status_code=422)
    stale = stale_inventory_error(ProposalContext(req.materials, req.settings, req.compile_options))
    if stale is not None:
        return JSONResponse(stale, status_code=409)
    return JSONResponse(await run_in_threadpool(plan_allocation, req))
