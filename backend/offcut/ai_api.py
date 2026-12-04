"""
AI design discovery from the web app (discover-v2 through the free-only router)
================================================================================
AI proposes one design; Offcut's deterministic engine decides whether it fits. Routes:

  POST /api/v2/ai/discover/preview   the exact request for the chosen inventory, the route, each provider's free-tier
                                     decision, the approval hash and whether a live run is allowed. NEVER calls a provider.
  POST /api/v2/ai/discover/run       ONE live router run, only when every gate in ``blocked_reasons`` holds. The only route
                                     in the app that can reach a provider.
  GET  /api/v2/ai/runs               summaries of the recorded router runs on this machine.
  POST /api/v2/ai/runs/evaluate      re-checks the proposal of one recorded run on the given inventory with the existing
                                     ``evaluate_batch`` pipeline. Provenance kind "ai", mode "recorded" ("recorded, not live").

Gates for a live run (all must hold; checked before anything is reserved or sent):
  1. ``OFFCUT_AI_APP_LIVE=1`` in the engine's environment: the operator's opt-in, off by default and in every test;
  2. a valid free-only router configuration (``RouterConfig.from_env``), with each called provider's key set on the engine;
  3. at least one provider is free-tier ATTESTED (documented evidence plus the owner's attestation; not provider-confirmed);
  4. ``OFFCUT_AI_APPROVED_SHA256`` on the engine equals the approval hash of this exact request and routing, and the request
     body carries the same hash (the one the page showed). Constant-time, full-length comparison;
  5. that approval has not been used: it is marked used on disk BEFORE the run, so each approval allows one run;
  6. the request comes from this machine (loopback client), and no other live run is in progress;
  7. the daily request limit is not reached (usage ledger, reservations before each call).

Provenance: a proposal from a run is labelled with the provider, model, UTC time, request and response hashes and token
usage of the recorded call. A recorded run re-checked later is labelled "recorded, not live". The proposal used is always
re-parsed from the recorded raw response, whose hash must match the record; nothing the model says about its own design
is used, and a failed run never produces a proposal.

Limitations (stated explicitly):
  * The loopback check is not an access control for a deployment behind a proxy on the same machine. Do not set
    ``OFFCUT_AI_APP_LIVE`` on a public deployment; the judge-facing demo replays a recorded run.
  * The live route writes files in a request handler (usage ledger, used approvals, run record), against the coding
    standard's default, because spend control and the audit trail must be durable.
  * The Next.js proxy waits at most ``ENGINE_TIMEOUT_MS.aiRun``; a run that takes longer still finishes and is recorded.
"""
from __future__ import annotations

import hashlib
import hmac
import importlib
import json
import os
import re
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from . import ai_providers as R
from .ai_discovery import (MAX_CONCEPTS_V3, PROMPT_VERSION_V3, AiDiscoveryError, build_request_v2, build_request_v3, estimate_tokens_in_v2,
                           parse_reply_v2, parse_reply_v3, request_hash_v2)
from .discovery_report import find_duplicates, inventory_report
from .api import _detail, _error, _read_json_limited, _safe
from .models import CompileOptions, MaterialIn, PlanSettings
from .proposal_eval import EvaluateRequest, ProposalContext, _check_materials, evaluate_batch, evaluate_one
from .stages import rank

ROOT = Path(__file__).resolve().parents[2]
RUNS_DIR = ROOT / "submission" / "ai-runs"
LEDGER_PATH = R.DEFAULT_LEDGER_PATH
USED_APPROVALS_PATH = ROOT / ".offcut-private" / "ai-approvals-used.jsonl"
LIVE_VAR, APPROVED_VAR = "OFFCUT_AI_APP_LIVE", "OFFCUT_AI_APPROVED_SHA256"
# OFFCUT_AI_APPROVAL=page (the owner's choice, 2026-12-04, for a local demo): the tick on the page, which sends back the approval hash of
# the exact request the page showed, is the approval. No hash is set on the engine and no restart is needed, and the same request may be
# run again. Everything else still holds: live mode, free-only routing, keys, attestations, loopback client, one run at a time, the daily
# limit, and the engine's verification of every design. Unset (the default), both approvals are required as before.
APPROVAL_MODE_VAR = "OFFCUT_AI_APPROVAL"


def page_approval(env: Mapping[str, str]) -> bool:
    return (env.get(APPROVAL_MODE_VAR) or "").strip().lower() == "page"
_RUN_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}Z-[0-9a-f]{12}$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}
_RUN_LOCK = threading.Lock()


def load_transports() -> Dict[str, R.Transport]:
    """The real provider adapters from ``scripts/``. Called only by ``ai_run`` after every gate holds."""
    scripts = str(ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    gem = importlib.import_module("gemini_transport")
    groq = importlib.import_module("groq_transport")
    return {"gemini": gem.gemini_router_transport, "groq": groq.groq_router_transport}


# --- request bodies ------------------------------------------------------------------------------------------------

class AiInventoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    materials: List[MaterialIn] = Field(..., min_length=1, max_length=50)
    settings: PlanSettings = Field(default_factory=PlanSettings)
    approval: Optional[str] = None
    # 1 asks for exactly one concept (discover-v2, unchanged). 2 or 3 ask for up to that many different concepts, or for none
    # with a reason (discover-v3).
    concepts: int = Field(1, ge=1, le=MAX_CONCEPTS_V3)

    @field_validator("approval")
    @classmethod
    def _approval(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not _SHA_RE.fullmatch(v):
            raise ValueError("approval must be the full 64-character lowercase sha256")
        return v

    @model_validator(mode="after")
    def _inventory(self) -> "AiInventoryRequest":
        _check_materials(self.materials)
        return self


class AiRunEvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str
    materials: List[MaterialIn] = Field(..., min_length=1, max_length=50)
    settings: PlanSettings = Field(default_factory=PlanSettings)
    compile_options: Optional[CompileOptions] = None

    @field_validator("run_id")
    @classmethod
    def _run_id(cls, v: str) -> str:
        if not _RUN_ID_RE.fullmatch(v):
            raise ValueError("run_id is not a recorded run id")
        return v

    @model_validator(mode="after")
    def _inventory(self) -> "AiRunEvaluateRequest":
        _check_materials(self.materials)
        return self


# --- gates ---------------------------------------------------------------------------------------------------------

def _config_for_hash(env: Mapping[str, str]):
    """The routing configuration. Keys are not part of the approval, so a missing key is replaced by a placeholder here
    only to compute the route and hash; the run itself uses the real environment."""
    filled = dict(env)
    for var in R.KEY_VAR.values():
        filled[var] = filled.get(var) or "unset"
    return R.RouterConfig.from_env(filled)


def _used_approvals(path: Path) -> set:
    if not path.exists():
        return set()
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.add(json.loads(line)["approval_sha256"])
        except (ValueError, KeyError, TypeError):
            continue
    return out


def _mark_used(path: Path, approval: str, utc: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"approval_sha256": approval, "used_utc": utc}) + "\n")
        f.flush()
        os.fsync(f.fileno())


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def plan(materials: List[MaterialIn], env: Mapping[str, str], concepts: int = 1, edge_margin_mm: float = 5.0) -> Dict[str, Any]:
    """The request, the route and the approval for this inventory and environment. Pure apart from reading the ledger
    and the used-approvals file; never calls a provider. ``concepts`` 1 is discover-v2; more is discover-v3."""
    req = build_request_v2(materials) if concepts == 1 else build_request_v3(materials, concepts, edge_margin_mm)
    out: Dict[str, Any] = {"req": req, "cfg": None, "providers": [], "approval": None, "config_error": None}
    try:
        cfg = _config_for_hash(env)
    except AiDiscoveryError as e:
        out["config_error"] = f"{e.code}: {e.message}"
        return out
    providers = R.build_providers(cfg, R.FreeOnlyPolicy(R.load_registry(), datetime.now(timezone.utc).date()), {})
    out.update(cfg=cfg, providers=providers, approval=R.approval_hash(req, providers, cfg.max_attempts))
    return out


def blocked_reasons(p: Mapping[str, Any], env: Mapping[str, str], body_approval: Optional[str] = None,
                    client_host: Optional[str] = None, for_run: bool = False) -> List[str]:
    reasons: List[str] = []
    if env.get(LIVE_VAR) != "1":
        reasons.append(f"Live AI discovery is off on this engine ({LIVE_VAR} is not 1).")
    if p["config_error"]:
        reasons.append(f"The AI router is not configured on the engine: {p['config_error']}")
        return reasons
    cfg = p["cfg"]
    for prov in p["providers"]:
        if not env.get(R.KEY_VAR[prov.provider_name]):
            reasons.append(f"{R.KEY_VAR[prov.provider_name]} is not set on the engine, so {prov.provider_name} cannot be called.")
    if not any(prov.is_free_tier_attested for prov in p["providers"]):
        reasons.append("No provider is free-tier attested: " + " ".join(prov.eligibility.reason for prov in p["providers"]))
    if not page_approval(env):
        approved = env.get(APPROVED_VAR) or ""
        if not approved:
            reasons.append(f"No approval is set on the engine ({APPROVED_VAR}). Approve the hash shown here and restart the engine with it.")
        elif not (_SHA_RE.fullmatch(approved) and hmac.compare_digest(approved.encode(), p["approval"].encode())):
            reasons.append(f"The approval set on the engine ({APPROVED_VAR}) is not the approval of this exact request and routing.")
        if p["approval"] in _used_approvals(USED_APPROVALS_PATH):
            reasons.append("This approval has already been used for a run. A new run needs a new dry run and a new approval.")
    if R.FileUsageLedger(LEDGER_PATH).calls_on(_utc()[:10]) >= cfg.daily_request_limit:
        reasons.append(f"The daily request limit ({cfg.daily_request_limit}) is reached.")
    if for_run:
        if client_host not in _LOOPBACK:
            reasons.append("Live AI discovery is accepted only from this machine.")
        try:
            R.check_approval(body_approval, p["approval"])
        except AiDiscoveryError as e:
            reasons.append(f"The page's approval does not match: {e.message}")
    return reasons


# --- provenance ----------------------------------------------------------------------------------------------------

def ai_provenance(record: Mapping[str, Any], run_id: str, mode: str) -> Dict[str, Any]:
    replied = next(a for a in record["attempts"] if a.get("status") == "replied")
    day = str(record["started_utc"])[:10]
    statement = (f"Proposed by {replied['model']} ({replied['provider']}) in one real call on {day} UTC (run {run_id}). "
                 "Offcut checked it with its deterministic engine; nothing the model says about its own design is used.")
    if mode == "recorded":
        statement += " Recorded, not live."
    return {"kind": "ai", "claimed_origin": "", "statement": statement, "mode": mode, "run_id": run_id,
            "provider": replied["provider"], "model": replied["model"], "prompt_version": record["prompt_version"],
            "requested_utc": record["started_utc"], "request_sha256": record["request_sha256"],
            "response_sha256": replied["response_sha256"], "usage": replied["usage"]}


def _evaluation(proposal: Any, materials: List[MaterialIn], settings: PlanSettings, compile_options: Optional[CompileOptions],
                provenance: Dict[str, Any]) -> Dict[str, Any]:
    req = EvaluateRequest(materials=materials, settings=settings, proposals=[proposal], compile_options=compile_options)
    out = evaluate_batch(req, _detail)
    out["provenance"] = provenance
    return out


def _evaluation_many(proposals: List[Any], materials: List[MaterialIn], settings: PlanSettings, provenance: Dict[str, Any]) -> Dict[str, Any]:
    """One ``evaluate_batch`` over every concept's proposal, in order: ``results[i]`` is concept ``i``."""
    req = EvaluateRequest(materials=materials, settings=settings, proposals=proposals, compile_options=None)
    out = evaluate_batch(req, _detail)
    out["provenance"] = provenance
    return out
def _candidates(judged: List[Mapping[str, Any]], evaluation: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """What the page needs next to ``evaluation.results[i]`` for concept ``i``: the model's own texts (labelled as its words
    by the page), whether the concept repeats an earlier one, and the engine's status. Nothing here is a verdict."""
    dups = find_duplicates([j["concept"] for j in judged])
    return [{"index": i, "concept": {k: v for k, v in j["concept"].items() if k != "proposal"}, "duplicate_of": dups[i],
             "design_id": evaluation["results"][i].get("design_id"), "status": evaluation["results"][i]["status"],
             "pieces": piece_use(j["concept"].get("inventory_pieces_used") or [], evaluation["results"][i])}
            for i, j in enumerate(judged)]


def piece_use(declared: List[str], result: Mapping[str, Any]) -> Dict[str, Any]:
    """The pieces the model said it would use, next to the pieces the engine's layout actually used. The model's list is a
    claim; only the layout counts. ``used`` is None when no layout exists (the proposal was not verified)."""
    placement = ((result.get("compatibility") or {}).get("placement")) if result.get("status") == "verified" else None
    used = None if placement is None else sorted({s["material_id"] for s in placement["sheets"] if s["parts_placed"] > 0})
    dec = list(dict.fromkeys(declared))
    return {"declared": dec, "used": used,
            "declared_not_used": [] if used is None else [d for d in dec if d not in used],
            "used_not_declared": [] if used is None else [u for u in used if u not in dec]}
def _verifier(materials: List[MaterialIn], settings: PlanSettings):
    ctx = ProposalContext(materials, settings, None)

    def verify(proposal: Dict[str, Any]) -> Dict[str, Any]:
        ev = evaluate_one(0, proposal, ctx, _detail)
        err = next((f for f in ev["findings"] if f["severity"] == "error"), None)
        return {"status": ev["status"], "stage": ev["verification"]["stage"], "label": ev["verification"]["label"],
                "design_id": ev.get("design_id"), "failed_at": ev.get("failed_at"),
                "first_error": {"check": err["check"], "code": err["code"], "message": err["message"][:300]} if err else None}
    return verify


def _public_route(p: Mapping[str, Any]) -> List[Dict[str, Any]]:
    req = p["req"]
    return [{"provider": R.PROVIDER_ID[x.provider_name], "model": x.model_id, "reasoning": x.reasoning_setting(),
             "output_cap": x.output_cap(req), "attested": x.is_free_tier_attested, "code": x.eligibility.code,
             "reason": x.eligibility.reason,
             "evidence_expires_utc": x.eligibility.evidence.expires_utc if x.eligibility.evidence else None} for x in p["providers"]]


# --- routes --------------------------------------------------------------------------------------------------------

async def _parse(request: Request, model):
    body = await _read_json_limited(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        return model.model_validate(body)
    except ValidationError as e:
        return JSONResponse({"detail": [_safe(err) for err in e.errors()]}, status_code=422)


async def ai_preview(request: Request) -> JSONResponse:
    body = await _parse(request, AiInventoryRequest)
    if isinstance(body, JSONResponse):
        return body
    report = inventory_report(body.materials, body.settings.edge_margin_mm)
    if not report["can_discover"]:
        return JSONResponse({"error": report["blocked_reason"], "code": "NO_INVENTORY", "inventory_report": report}, status_code=422)
    try:
        p = plan(body.materials, os.environ, body.concepts, body.settings.edge_margin_mm)
    except AiDiscoveryError as e:
        return JSONResponse({"error": e.message, "code": e.code, "inventory_report": report}, status_code=422)
    req = p["req"]
    blocked = blocked_reasons(p, os.environ)
    return JSONResponse({
        "prompt_version": req.prompt_version, "request_sha256": request_hash_v2(req), "inventory_ids": list(req.inventory_ids),
        "stock_class_ids": list(req.stock_class_ids), "estimated_tokens_in": estimate_tokens_in_v2(req), "user_prompt": req.user,
        "route": _public_route(p), "max_attempts": p["cfg"].max_attempts if p["cfg"] else None,
        "approval_sha256": p["approval"], "live": {"allowed": not blocked, "blocked": blocked},
        "concepts_asked": body.concepts, "inventory_report": report})


def _run_sync(body: AiInventoryRequest, p: Dict[str, Any]) -> Dict[str, Any]:
    env = os.environ
    cfg = R.RouterConfig.from_env(env)                     # the real keys; validated already by the gates
    providers = R.build_providers(cfg, R.FreeOnlyPolicy(R.load_registry(), datetime.now(timezone.utc).date()), load_transports())
    req = p["req"]
    router = R.ProviderRouter(providers, cfg.max_attempts, cfg.daily_request_limit, R.FileUsageLedger(LEDGER_PATH))
    result = router.run(req, _verifier(body.materials, body.settings), body.approval)
    run_id = f"{result['started_utc'].replace(':', '-')}-{result['request_sha256'][:12]}"
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    (RUNS_DIR / f"{run_id}.router.json").write_text(
        json.dumps(R.router_record_document(result, body.materials, req), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8", newline="\n")
    evaluation = None
    if result.get("concept") is not None:
        evaluation = _evaluation(result["concept"]["proposal"], body.materials, body.settings, None,
                                 ai_provenance(result, run_id, "live"))
    if req.prompt_version == PROMPT_VERSION_V3:
        judged = result.get("concepts") or []
        if judged and result["outcome"] != "VERIFIER_ERROR":
            evaluation = _evaluation_many([j["concept"]["proposal"] for j in judged], body.materials, body.settings,
                                          ai_provenance(result, run_id, "live"))
            return {"run_id": run_id, "record": result, "evaluation": evaluation, "candidates": _candidates(judged, evaluation)}
        return {"run_id": run_id, "record": result, "evaluation": None, "candidates": []}
    return {"run_id": run_id, "record": result, "evaluation": evaluation}


async def ai_run(request: Request) -> JSONResponse:
    body = await _parse(request, AiInventoryRequest)
    if isinstance(body, JSONResponse):
        return body
    report = inventory_report(body.materials, body.settings.edge_margin_mm)
    if not report["can_discover"]:
        return JSONResponse({"error": report["blocked_reason"], "code": "NO_INVENTORY", "inventory_report": report}, status_code=422)
    try:
        p = plan(body.materials, os.environ, body.concepts, body.settings.edge_margin_mm)
    except AiDiscoveryError as e:
        return JSONResponse({"error": e.message, "code": e.code}, status_code=422)
    host = request.client.host if request.client else None
    blocked = blocked_reasons(p, os.environ, body.approval, host, for_run=True)
    if blocked:
        return JSONResponse({"error": "Live AI discovery is blocked. Nothing was sent.", "code": "AI_BLOCKED", "blocked": blocked},
                            status_code=403)
    if not _RUN_LOCK.acquire(blocking=False):
        return JSONResponse({"error": "Another AI run is in progress. Nothing was sent.", "code": "AI_BUSY"}, status_code=409)
    try:
        if not page_approval(os.environ):
            if p["approval"] in _used_approvals(USED_APPROVALS_PATH):    # re-checked under the lock: a parallel request lost the race
                return JSONResponse({"error": "This approval has already been used. Nothing was sent.", "code": "AI_BLOCKED",
                                     "blocked": ["This approval has already been used for a run."]}, status_code=403)
        _mark_used(USED_APPROVALS_PATH, p["approval"], _utc())     # recorded before anything is sent, in either mode
        out = await run_in_threadpool(_run_sync, body, p)
    except AiDiscoveryError as e:
        return JSONResponse({"error": e.message, "code": e.code}, status_code=409)
    finally:
        _RUN_LOCK.release()
    return JSONResponse(out)


def _read_record(run_id: str) -> Optional[Dict[str, Any]]:
    path = RUNS_DIR / f"{run_id}.router.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _summary(run_id: str, doc: Mapping[str, Any]) -> Dict[str, Any]:
    rec = doc.get("record", {})
    ver = rec.get("verification") or {}
    many = [j.get("verification") or {} for j in rec.get("concepts") or []]
    if many:                                           # discover-v3: summarise by the best concept
        ver = max(many, key=lambda v: rank(v["stage"]) if v.get("stage") else -1)
    return {"run_id": run_id, "started_utc": rec.get("started_utc"), "outcome": rec.get("outcome"),
            "generated_by": rec.get("generated_by"), "inventory_ids": rec.get("inventory_ids", []),
            "has_proposal": rec.get("concept") is not None or bool(rec.get("concepts")), "stage": ver.get("stage"), "label": ver.get("label"),
            "concepts": len(rec.get("concepts") or [])}


async def ai_runs(request: Request) -> JSONResponse:
    runs, unreadable = [], 0
    if RUNS_DIR.is_dir():
        for path in sorted(RUNS_DIR.glob("*.router.json"), reverse=True):
            run_id = path.name[: -len(".router.json")]
            if not _RUN_ID_RE.fullmatch(run_id):
                continue
            try:
                runs.append(_summary(run_id, json.loads(path.read_text(encoding="utf-8"))))
            except (ValueError, OSError, AttributeError):
                unreadable += 1
    return JSONResponse({"runs": runs[:50], "unreadable": unreadable})


async def ai_run_evaluate(request: Request) -> JSONResponse:
    body = await _parse(request, AiRunEvaluateRequest)
    if isinstance(body, JSONResponse):
        return body
    try:
        doc = _read_record(body.run_id)
    except (ValueError, OSError):
        return _error("That run record could not be read.", 409)
    if doc is None:
        return _error("No recorded run has that id.", 404)
    rec = doc.get("record") or {}
    replied = next((a for a in rec.get("attempts", []) if a.get("status") == "replied"), None)
    text = rec.get("response_text")
    if replied is None or not isinstance(text, str):
        return _error("That run produced no reply, so there is no proposal to check.", 409)
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != replied.get("response_sha256"):
        return _error("The recorded reply does not match its recorded hash, so it is not used.", 409)
    if rec.get("prompt_version") == PROMPT_VERSION_V3:
        return await _recheck_many(body, rec, text)
    try:
        concept = parse_reply_v2(text, rec.get("inventory_ids", []))
    except AiDiscoveryError as e:
        return _error(f"That run's reply was rejected and has no proposal: {e.message}", 409)
    try:
        out = await run_in_threadpool(_evaluation, concept["proposal"], body.materials, body.settings, body.compile_options,
                                      ai_provenance(rec, body.run_id, "recorded"))
    except (KeyError, StopIteration):
        return _error("That run record is incomplete.", 409)
    return JSONResponse({"run_id": body.run_id, "concept": {k: v for k, v in concept.items() if k != "proposal"},
                         "evaluation": out})


async def _recheck_many(body: AiRunEvaluateRequest, rec: Mapping[str, Any], text: str) -> JSONResponse:
    """Re-checks every concept of a recorded discover-v3 run on the given inventory. Nothing is generated again."""
    n = rec.get("max_concepts")
    if not isinstance(n, int) or not 1 <= n <= MAX_CONCEPTS_V3:
        return _error("That run record is incomplete.", 409)
    try:
        parsed = parse_reply_v3(text, rec.get("inventory_ids", []), n)
    except AiDiscoveryError as e:
        return _error(f"That run's reply was rejected and has no proposal: {e.message}", 409)
    if not parsed["concepts"]:
        return _error(f"That run found no candidate. Its stated reason: {parsed['no_result_reason']}", 409)
    judged = [{"concept": c} for c in parsed["concepts"]]
    try:
        out = await run_in_threadpool(_evaluation_many, [c["proposal"] for c in parsed["concepts"]], body.materials, body.settings,
                                      ai_provenance(rec, body.run_id, "recorded"))
    except (KeyError, StopIteration):
        return _error("That run record is incomplete.", 409)
    return JSONResponse({"run_id": body.run_id, "concept": None, "evaluation": out, "candidates": _candidates(judged, out)})
routes = [
    Route("/api/v2/ai/discover/preview", ai_preview, methods=["POST"]),
    Route("/api/v2/ai/discover/run", ai_run, methods=["POST"]),
    Route("/api/v2/ai/runs", ai_runs, methods=["GET"]),
    Route("/api/v2/ai/runs/evaluate", ai_run_evaluate, methods=["POST"]),
]
