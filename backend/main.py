"""
OFFCUT backend API
==================
Starlette app exposing the fabrication module.
(Starlette 1.10.0 is used directly because the installed FastAPI 0.115.6
 is incompatible with the installed Starlette 1.10.0.)

Run from d:/offcut:
    uvicorn backend.main:app --reload --port 8000
"""

from __future__ import annotations

import contextlib
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).parent.parent
_FAB_DIR = _ROOT / "fabrication"
sys.path.insert(0, str(_FAB_DIR))
# Make backend/ importable so `uvicorn backend.main:app` works from the root too
sys.path.insert(0, str(Path(__file__).parent))

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from pydantic import ValidationError

from parts import all_parts, MATERIAL_THICKNESS_MM
from placement import (
    place_parts,
    PlacementRequest,
    PlacementResponse,
    EDGE_MARGIN_MM,
    PART_SPACING_MM,
)
from svg_export import part_fab_svg, preview_svg
from offcut.api import routes as v2_routes
from offcut.ai_api import routes as ai_routes


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _json_resp(data: dict, status: int = 200) -> JSONResponse:
    return JSONResponse(content=data, status_code=status)


def _error(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse(content={"error": message}, status_code=status)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

async def health(request: Request) -> JSONResponse:
    return _json_resp({"status": "ok", "service": "offcut-api"})


async def get_parts(request: Request) -> JSONResponse:
    """Returns actual component geometry from fabrication/parts.py."""
    parts = all_parts()
    return _json_resp({
        "material_thickness_mm": MATERIAL_THICKNESS_MM,
        "disclaimer": "Experimental prototype — physical performance unverified.",
        "parts": [
            {
                "part_id": p.part_id,
                "label": p.label,
                "perimeter": p.perimeter,
                "cutouts": [
                    {
                        "x_lo": c.x_lo,
                        "x_hi": c.x_hi,
                        "y_lo": c.y_lo,
                        "y_hi": c.y_hi,
                        "width": c.width,
                        "height": c.height,
                    }
                    for c in p.cutouts
                ],
                "bbox_width": p.bbox_width,
                "bbox_height": p.bbox_height,
            }
            for p in parts
        ],
    })


async def get_template(request: Request) -> JSONResponse:
    """Returns fixed template dimensions and limitations."""
    return _json_resp({
        "material_thickness_mm": MATERIAL_THICKNESS_MM,
        "note": (
            "Template dimensions are fixed. Cardboard thickness and slot fit "
            "must be verified physically before cutting."
        ),
        "limitations": [
            "Physical performance is unverified — no prototype has been tested.",
            "Slot clearance is 0.2 mm; actual cardboard thickness varies.",
            "Design is not adaptive — no dimension changes are implemented.",
            "A layout fit does not establish physical stability.",
        ],
        "parts": {
            "S1": {
                "label": "Side panel S1",
                "bbox_width_mm": 80.0,
                "bbox_height_mm": 100.0,
                "cutouts": [
                    {"name": "B-slot", "width_mm": 4.2, "depth_mm": 12.0,
                     "opens_from": "bottom edge"},
                    {"name": "K-slot", "width_mm": 4.2, "depth_mm": 12.0,
                     "opens_from": "rear edge"},
                ],
            },
            "S2": {
                "label": "Side panel S2",
                "bbox_width_mm": 80.0,
                "bbox_height_mm": 100.0,
                "note": "Identical geometry to S1.",
                "cutouts": [
                    {"name": "B-slot", "width_mm": 4.2, "depth_mm": 12.0,
                     "opens_from": "bottom edge"},
                    {"name": "K-slot", "width_mm": 4.2, "depth_mm": 12.0,
                     "opens_from": "rear edge"},
                ],
            },
            "B1": {
                "label": "Base rail B1",
                "bbox_width_mm": 71.0,
                "bbox_height_mm": 24.0,
                "note": "Half-lap connector. End tabs slot into B-slots of S1 and S2.",
            },
            "K1": {
                "label": "Back rail K1",
                "bbox_width_mm": 71.0,
                "bbox_height_mm": 24.0,
                "note": "Half-lap connector. End tabs slot into K-slots of S1 and S2.",
            },
        },
    })


async def run_placement(request: Request) -> JSONResponse:
    """
    Rectangular bounding-box placement check.
    Accepts JSON body matching PlacementRequest.
    """
    try:
        body = await request.json()
    except Exception:
        return _error("Invalid JSON body", 400)

    try:
        req = PlacementRequest.model_validate(body)
    except ValidationError as e:
        # Pydantic v2 error ctx may contain non-serialisable objects (e.g. ValueError).
        # Sanitise recursively before passing to JSONResponse.
        def _safe(obj):
            if isinstance(obj, dict):
                return {k: _safe(v) for k, v in obj.items()}
            if isinstance(obj, (list, tuple)):
                return [_safe(v) for v in obj]
            if isinstance(obj, (str, int, float, bool, type(None))):
                return obj
            return str(obj)

        safe_errors = [_safe(err) for err in e.errors()]
        return JSONResponse(
            content={"detail": safe_errors},
            status_code=422,
        )

    result = place_parts(req)
    return _json_resp(result.model_dump())


async def download_svg(request: Request) -> Response:
    """Returns the fabrication SVG for the given part_id."""
    part_id = request.path_params["part_id"]
    valid_ids = {"S1", "S2", "B1", "K1"}
    if part_id not in valid_ids:
        return _error(
            f"Unknown part ID '{part_id}'. Valid IDs: {sorted(valid_ids)}",
            status=404,
        )

    # Generated from parts.py on every request, so the response can never be
    # stale. Nothing is read from or written to fabrication/ (the committed
    # *_fab.svg files there are static artifacts used only by the test suite).
    part = next(p for p in all_parts() if p.part_id == part_id)
    return Response(
        content=part_fab_svg(part).encode("utf-8"),
        media_type="image/svg+xml",
        headers={
            "Content-Disposition": f'attachment; filename="{part_id}_fab.svg"',
            "Cache-Control": "no-cache",
        },
    )


async def download_preview(request: Request) -> Response:
    """Returns the multi-part preview SVG. Not to fabrication scale."""
    parts = all_parts()
    svg_content = preview_svg(parts)
    return Response(
        content=svg_content,
        media_type="image/svg+xml",
        headers={"Cache-Control": "no-cache"},
    )


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

routes = [
    Route("/api/health", health, methods=["GET"]),
    Route("/api/parts", get_parts, methods=["GET"]),
    Route("/api/template", get_template, methods=["GET"]),
    Route("/api/placement", run_placement, methods=["POST"]),
    Route("/api/svg/preview/all", download_preview, methods=["GET"]),
    Route("/api/svg/{part_id}", download_svg, methods=["GET"]),
    *v2_routes,
    *ai_routes,
]

middleware = [
    Middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
]

@contextlib.asynccontextmanager
async def lifespan(_app):
    # Start the idea-search worker processes in the background (best effort)
    from offcut.generators import warm_up
    warm_up()
    yield


app = Starlette(routes=routes, middleware=middleware, lifespan=lifespan)
