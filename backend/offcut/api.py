"""
Offcut v2 API routes (Starlette)
================================
Mounted by ``backend/main.py``. Existing /api/* v1 routes are untouched.

  GET  /api/v2/designs
  GET  /api/v2/designs/{design_id}
  GET  /api/v2/designs/{design_id}/parts/{part_id}/svg   per-part SVG, generated in memory
  POST /api/v2/compatibility                              thickness, size, area, placement
  POST /api/v2/placement                                  shape-aware placement + validation
  POST /api/v2/discover                                   verdict for every registered design
  POST /api/v2/sheet.svg?sheet=0&download=1               combined cutting sheet (validated only)
  POST /api/v2/proposals/evaluate                         imported proposals: schema, compile, material stages
  POST /api/v2/proposals/prompt                           text to paste into an assistant (measurements only)

``/compatibility``, ``/placement`` and ``/sheet.svg`` accept an optional ``proposal`` next to
``design_id``; the server compiles it and requires the IDs to match.

The API is stateless. The client sends its materials; the server recomputes
everything, so a client cannot submit coordinates and have them trusted.
"""
from __future__ import annotations

import json
from typing import Any, List, Tuple, Union

from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import _FAB_DIR  # noqa: F401
from svg_export import part_fab_svg

from .compatibility import check_compatibility
from .generators import Unavailable, suggest_ideas
from .models import PlanRequest
from .placement_shape import place_design
from .models import CompileOptions, MaterialIn, PlanSettings
from .proposal_eval import (
    MAX_BODY_BYTES, CompileRequest, EvaluateRequest, PromptRequest, ProposalContext, StockGroupsRequest, VerifyRequest,
    bind_stock_class, class_materials, stale_inventory_error,
    build_prompt, compile_one, evaluate_batch, verify_single,
)
from .proposal_schema_v2 import ProposalV2
from .proposals import compile_proposal
from .proposals_v2 import compile_v2
from .stock_groups import SLOT_CLEARANCE_BASIS, SLOT_CLEARANCE_TOTAL_MM, stock_groups
from .sheet_svg import sheet_svg
from .allocation_api import allocation_plan
from .templates import DesignTemplate, get_template, list_templates


def _error(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def _safe(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_safe(v) for v in obj]
    if isinstance(obj, (str, int, float, bool, type(None))):
        return obj
    return str(obj)


async def _parse_plan(request: Request) -> Union[PlanRequest, JSONResponse]:
    try:
        body = await request.json()
    except Exception:
        return _error("Invalid JSON body", 400)
    try:
        return PlanRequest.model_validate(body)
    except ValidationError as e:
        return JSONResponse({"detail": [_safe(err) for err in e.errors()]}, status_code=422)


def _design_or_404(design_id: str) -> Union[DesignTemplate, JSONResponse]:
    t = get_template(design_id)
    if t is None:
        known = sorted(x.id for x in list_templates())
        return _error(f"Unknown design '{design_id}'. Known designs: {known}", 404)
    return t


def _plan_design(plan: PlanRequest) -> Union[Tuple[DesignTemplate, List[MaterialIn]], JSONResponse]:
    """The design a plan refers to, and the materials it may be placed on.

    A registered or generated design, or an imported proposal compiled here, by its own schema: flat-sheet/1 by
    ``compile_proposal`` (all materials, as before W1d), flat-sheet/2 by ``compile_v2`` for the stock class it binds
    (``bind_stock_class``). A v2 design is placed only on scraps of that class. There is no conversion between schemas.
    """
    if plan.proposal is None:
        t = _design_or_404(plan.design_id)
        return t if isinstance(t, JSONResponse) else (t, plan.materials)
    materials = plan.materials
    if isinstance(plan.proposal, ProposalV2):
        options = plan.compile_options or CompileOptions()
        ctx = ProposalContext(plan.materials, plan.settings, options)
        stale = stale_inventory_error(ctx)
        if stale is not None:
            return JSONResponse(stale, status_code=409)
        cls, problem = bind_stock_class(plan.proposal.stock_group, ctx.groups, options)
        if cls is None:
            return JSONResponse({"error": problem.message, "findings": [problem.to_json()]}, status_code=422)
        outcome = compile_v2(plan.proposal, cls.thickness_mm, SLOT_CLEARANCE_TOTAL_MM, options.min_feature_mm,
                             cls.stock_class_id, SLOT_CLEARANCE_BASIS)
        materials, _excluded = class_materials(plan.materials, ctx.groups, cls)
    else:
        outcome = compile_proposal(plan.proposal)
    if not outcome.ok:
        return JSONResponse({"error": "The proposal does not compile.",
                             "findings": [f.to_json() for f in outcome.findings]}, status_code=422)
    if plan.design_id != outcome.template.id:
        return _error(f"design_id does not match the proposal; expected '{outcome.template.id}'.", 409)
    return outcome.template, materials


def _summary(t: DesignTemplate) -> dict:
    parts = t.instances()
    return {
        "id": t.id,
        "source": t.source,
        "name": t.name,
        "summary": t.summary,
        "status": t.status,
        "complexity": t.complexity,
        "category": t.category,
        "generated": t.id not in {x.id for x in list_templates()},
        "thickness_mm": t.thickness_mm,
        "min_thickness_mm": t.min_thickness_mm,
        "max_thickness_mm": t.max_thickness_mm,
        "recommended_categories": list(t.recommended_categories),
        "part_count": len(parts),
        "parts": [
            {"instance_id": iid, "part_id": p.part_id, "label": p.label,
             "bbox_width_mm": p.bbox_width, "bbox_height_mm": p.bbox_height}
            for iid, p in parts
        ],
        "geometry": [
            {
                "instance_id": iid, "part_id": p.part_id, "label": p.label,
                "perimeter": p.perimeter,
                "cutouts": [{"x_lo": c.x_lo, "x_hi": c.x_hi, "y_lo": c.y_lo, "y_hi": c.y_hi,
                             "width": c.width, "height": c.height} for c in p.cutouts],
                "bbox_width_mm": p.bbox_width, "bbox_height_mm": p.bbox_height,
                "solid_area_mm2": round(p.solid_area, 3),
            }
            for iid, p in parts
        ],
        "total_part_area_mm2": round(t.total_part_area_mm2(), 3),
        "assembled_size_mm": t.assembled_size_mm(),
        "assembly": _assembly(t),
        "disclaimer": t.disclaimer,
    }


def _assembly(t: DesignTemplate) -> List[dict]:
    """Each part's real cut outline (perimeter minus slots) and where it sits when built."""
    pmap = dict(t.instances())
    out = []
    for a in t.assembly:
        solid = pmap[a.instance_id].shapely_solid()
        out.append({
            "instance_id": a.instance_id,
            "outline": [list(p) for p in list(solid.exterior.coords)[:-1]],
            "u_axis": a.u_axis, "v_axis": a.v_axis, "n_axis": a.n_axis,
            "n_range": [a.n_offset, a.n_offset + t.thickness_mm],
            "offset": [a.u_offset, a.v_offset],
        })
    return out


def _detail(t: DesignTemplate) -> dict:
    d = _summary(t)
    parts = t.instances()
    d.update({
        "description": t.description,
        "slot_clearance_mm": t.slot_clearance_mm,
        "total_bbox_area_mm2": round(t.total_bbox_area_mm2(), 3),
        "largest_part_mm": [
            max(p.bbox_width for _, p in parts),
            max(p.bbox_height for _, p in parts),
        ],
        "assembly_steps": [{"title": a, "body": b} for a, b in t.assembly_steps],
        "constraints": list(t.constraints),
    })
    return d


async def list_designs(request: Request) -> JSONResponse:
    return JSONResponse({"designs": [_summary(t) for t in list_templates()]})


async def get_design(request: Request) -> JSONResponse:
    t = _design_or_404(request.path_params["design_id"])
    if isinstance(t, JSONResponse):
        return t
    return JSONResponse(_detail(t))


async def design_part_svg(request: Request) -> Response:
    t = _design_or_404(request.path_params["design_id"])
    if isinstance(t, JSONResponse):
        return t
    part_id = request.path_params["part_id"]
    part = t.part_map().get(part_id)
    if part is None:
        return _error(f"Unknown part '{part_id}' in design '{t.id}'", 404)
    headers = {"Cache-Control": "no-cache"}
    if request.query_params.get("download") == "1":
        headers["Content-Disposition"] = f'attachment; filename="{part_id}_fab.svg"'
    return Response(part_fab_svg(part), media_type="image/svg+xml", headers=headers)


async def compatibility(request: Request) -> JSONResponse:
    plan = await _parse_plan(request)
    if isinstance(plan, JSONResponse):
        return plan
    planned = _plan_design(plan)
    if isinstance(planned, JSONResponse):
        return planned
    t, materials = planned
    return JSONResponse(check_compatibility(t, materials, plan.settings).model_dump(mode="json"))


async def placement(request: Request) -> JSONResponse:
    plan = await _parse_plan(request)
    if isinstance(plan, JSONResponse):
        return plan
    if isinstance(plan.proposal, ProposalV2):
        # This endpoint places parts without checking thickness (its v1 behaviour is kept unchanged). A v2 proposal's
        # layout is only meaningful together with the thickness checks, so it is refused here rather than half done.
        return _error("/api/v2/placement does not check material thickness, so it does not accept flat-sheet/2 proposals. "
                      "Use /api/v2/proposals/verify (the full ladder) or /api/v2/compatibility.", 422)
    planned = _plan_design(plan)
    if isinstance(planned, JSONResponse):
        return planned
    t, materials = planned
    return JSONResponse(place_design(t, materials, plan.settings).model_dump(mode="json"))


async def discover(request: Request) -> JSONResponse:
    plan = await _parse_plan_any_design(request)
    if isinstance(plan, JSONResponse):
        return plan
    results: List[dict] = []
    for t in list_templates():
        r = check_compatibility(t, plan.materials, plan.settings)
        results.append({
            "design_id": t.id, "name": t.name, "verdict": r.verdict, "summary": r.summary,
            "findings": [f.model_dump(mode="json") for f in r.findings],
        })
    return JSONResponse({"results": results})


async def _parse_plan_any_design(request: Request) -> Union[PlanRequest, JSONResponse]:
    """/discover ignores design_id; accept requests that omit it."""
    try:
        body = await request.json()
    except Exception:
        return _error("Invalid JSON body", 400)
    if isinstance(body, dict) and "design_id" not in body:
        body = {**body, "design_id": "*"}
    try:
        return PlanRequest.model_validate(body)
    except ValidationError as e:
        return JSONResponse({"detail": [_safe(err) for err in e.errors()]}, status_code=422)


async def sheet_svg_route(request: Request) -> Response:
    plan = await _parse_plan(request)
    if isinstance(plan, JSONResponse):
        return plan
    planned = _plan_design(plan)
    if isinstance(planned, JSONResponse):
        return planned
    t, materials = planned
    try:
        idx = int(request.query_params.get("sheet", "0"))
    except ValueError:
        return _error("Query parameter 'sheet' must be an integer", 422)
    # The compatibility check runs first so that sheets whose thickness the design cannot use are
    # excluded before placement. Calling the placer alone would cut parts from unusable material.
    compat = check_compatibility(t, materials, plan.settings)
    result = compat.placement
    if result is None or not result.success or compat.verdict not in ("compatible", "compatible_with_warnings"):
        message = result.message if result is not None else compat.summary
        violations = result.validation.violations if result is not None else []
        return JSONResponse(
            {"error": "No valid placement; a cutting sheet cannot be generated.",
             "message": message, "violations": violations},
            status_code=409,
        )
    try:
        svg = sheet_svg(result, idx)
    except ValueError as e:
        return _error(str(e), 404)
    headers = {"Cache-Control": "no-cache"}
    if request.query_params.get("download") == "1":
        headers["Content-Disposition"] = f'attachment; filename="offcut_{t.id}_sheet_{idx + 1}.svg"'
    return Response(svg, media_type="image/svg+xml", headers=headers)


async def ideas(request: Request) -> JSONResponse:
    """What the user can make from their materials: generated designs sized from them, plus registered designs."""
    plan = await _parse_plan_any_design(request)
    if isinstance(plan, JSONResponse):
        return plan
    key = plan.model_dump_json(exclude={"design_id"})
    cached = _IDEAS_CACHE.get(key)
    if cached is not None:
        return JSONResponse(cached)
    # CPU-bound search: run off the event loop so other requests stay responsive
    found, unavailable = await run_in_threadpool(suggest_ideas, plan.materials, plan.settings)
    out = []
    for i in found:
        out.append(_idea_json(i.template, i.kind, i.result))
    for t in list_templates():
        # Only the verdict and the materials used reach the response (_idea_json), so offcuts are not computed.
        r = check_compatibility(t, plan.materials, plan.settings, layout_extras=False)
        if r.verdict in ("compatible", "compatible_with_warnings"):
            out.insert(0, _idea_json(t, "fixed", r))
        else:
            unavailable.insert(0, Unavailable("fixed", t.name, r.summary))
    body = {
        "ideas": out,
        "unavailable": [{"kind": u.kind, "name": u.name, "reason": u.reason} for u in unavailable],
    }
    _IDEAS_CACHE[key] = body
    while len(_IDEAS_CACHE) > 64:
        _IDEAS_CACHE.pop(next(iter(_IDEAS_CACHE)))
    return JSONResponse(body)


# Results depend only on the request, so identical requests are served from memory.
_IDEAS_CACHE: dict = {}


def _idea_json(t: DesignTemplate, kind: str, r) -> dict:
    p = r.placement
    used = sorted({s.material_name for s in p.sheets if s.parts_placed}) if p else []
    return {
        "kind": kind,
        "generated": kind != "fixed",
        "design": _summary(t),
        "verdict": r.verdict,
        "summary": r.summary,
        "uses": used,
        "sheets_used": len({q.sheet_index for q in p.placed}) if p else 0,
        "material_ids": sorted({s.material_id for s in p.sheets if s.parts_placed}) if p else [],
    }


async def _read_json_limited(request: Request) -> Union[Any, JSONResponse]:
    """Body of at most MAX_BODY_BYTES, parsed as JSON. Errors are returned as responses."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        return _error(f"Request body is larger than {MAX_BODY_BYTES // 1024} KB", 413)
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        return _error(f"Request body is larger than {MAX_BODY_BYTES // 1024} KB", 413)
    try:
        return json.loads(raw)
    except Exception:
        return _error("Invalid JSON body", 400)


async def evaluate_proposals(request: Request) -> JSONResponse:
    """Evaluate imported proposals on the user's inventory. Provenance is always 'imported'."""
    body = await _read_json_limited(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        req = EvaluateRequest.model_validate(body)
    except ValidationError as e:
        return JSONResponse({"detail": [_safe(err) for err in e.errors()]}, status_code=422)
    stale = stale_inventory_error(ProposalContext(req.materials, req.settings, req.compile_options))
    if stale is not None:
        return JSONResponse(stale, status_code=409)
    # CPU-bound (placer + validator per proposal): keep the event loop free
    result = await run_in_threadpool(evaluate_batch, req, _detail)
    return JSONResponse(result)


async def proposal_prompt(request: Request) -> JSONResponse:
    """Text to paste into any assistant. Measurements only; no names, ids, photos or keys."""
    body = await _read_json_limited(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        req = PromptRequest.model_validate(body)
    except ValidationError as e:
        return JSONResponse({"detail": [_safe(err) for err in e.errors()]}, status_code=422)
    return JSONResponse({"prompt": build_prompt(req.materials)})


async def _validated(request: Request, model):
    body = await _read_json_limited(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        return model.model_validate(body)
    except ValidationError as e:
        return JSONResponse({"detail": [_safe(err) for err in e.errors()]}, status_code=422)


async def proposal_stock_groups(request: Request) -> JSONResponse:
    """The stock groups a flat-sheet/2 proposal can name for this inventory. Derived here, never by the client."""
    req = await _validated(request, StockGroupsRequest)
    if isinstance(req, JSONResponse):
        return req
    return JSONResponse(stock_groups(req.materials).to_json())


async def compile_proposal_route(request: Request) -> JSONResponse:
    """Compile one proposal without the stock checks. The highest stage it can report is 'compiled'."""
    req = await _validated(request, CompileRequest)
    if isinstance(req, JSONResponse):
        return req
    ctx = ProposalContext(req.materials, PlanSettings(), req.compile_options)
    stale = stale_inventory_error(ctx)
    if stale is not None:
        return JSONResponse(stale, status_code=409)
    return JSONResponse(await run_in_threadpool(compile_one, req.proposal, ctx, _detail))


async def verify_proposal(request: Request) -> JSONResponse:
    """The full ladder for one proposal, recomputed from scratch on every call. The server stores nothing."""
    req = await _validated(request, VerifyRequest)
    if isinstance(req, JSONResponse):
        return req
    stale = stale_inventory_error(ProposalContext(req.materials, req.settings, req.compile_options))
    if stale is not None:
        return JSONResponse(stale, status_code=409)
    result = await run_in_threadpool(verify_single, req, _detail)
    if result["design_id_matches"] is False:
        return JSONResponse({"error": "design_id does not match the proposal for this inventory and these options; "
                                      f"it compiles to '{result['design_id']}' now.",
                             "expected_design_id": result["design_id"]}, status_code=409)
    return JSONResponse(result)


routes = [
    Route("/api/v2/proposals/evaluate", evaluate_proposals, methods=["POST"]),
    Route("/api/v2/proposals/prompt", proposal_prompt, methods=["POST"]),
    Route("/api/v2/proposals/stock-groups", proposal_stock_groups, methods=["POST"]),
    Route("/api/v2/proposals/compile", compile_proposal_route, methods=["POST"]),
    Route("/api/v2/proposals/verify", verify_proposal, methods=["POST"]),
    Route("/api/v2/designs", list_designs, methods=["GET"]),
    Route("/api/v2/ideas", ideas, methods=["POST"]),
    Route("/api/v2/designs/{design_id}", get_design, methods=["GET"]),
    Route("/api/v2/designs/{design_id}/parts/{part_id}/svg", design_part_svg, methods=["GET"]),
    Route("/api/v2/compatibility", compatibility, methods=["POST"]),
    Route("/api/v2/placement", placement, methods=["POST"]),
    Route("/api/v2/discover", discover, methods=["POST"]),
    Route("/api/v2/allocation/plan", allocation_plan, methods=["POST"]),
    Route("/api/v2/sheet.svg", sheet_svg_route, methods=["POST"]),
]
