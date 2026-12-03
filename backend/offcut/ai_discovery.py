"""
Inventory-conditioned AI discovery (provider call, prompt, strict validation, spend controls)
============================================================================================
AI proposes. This module only builds the request, makes at most one bounded call, and turns the reply into candidate
``flat-sheet/2`` proposals. It decides nothing about manufacturability: every candidate goes through the same
compile and verification ladder as an imported proposal (``evaluate_one``) and is labelled by its stage.

Safety properties (each is tested):
  * Off by default. A call needs ``OFFCUT_AI_ENABLED=1`` and every setting below, set explicitly. There is no default
    model, no default price and no default budget: the approver of the spend chooses them.
  * The key is read from ``GEMINI_API_KEY`` on the server only. It is never put in a record, a log line or an error.
  * The worst-case cost of a call is computed BEFORE the call from the real prompt size estimate, the output token cap
    and the configured prices. A call whose worst case would exceed the remaining budget is refused.
  * One attempt per call: the transport is built with retries disabled, so a failure never repeats silently.
  * The reply must be one JSON object with exactly the expected keys. Fences, prose, extra keys, wrong types, unknown
    inventory ids, over-long strings and too many concepts are rejected, and the rejection is reported.
  * A test double can only be passed in explicitly as ``transport``. Nothing here constructs one, and this module has no
    network or SDK code at all: the provider adapter is ``scripts/gemini_transport.py``.
  * Provenance is recorded for every call: provider, model, prompt version, UTC time, request hash, response hash,
    token usage, estimated cost. Only a recorded real call may be labelled with the model.

Limitations (stated explicitly):
  * Token counts before the call are an estimate (characters / 3). The recorded usage is what the provider reports.
  * The cost is an estimate from the configured per-million-token prices. It is not a bill. Free-tier status of the key's
    project is not known to this code: the worst case assumes the paid prices.
  * The model may return nothing useful, or proposals that fail verification. Both are reported, never hidden.
  * Images are not sent. Only the measurements the user entered are sent. Measurement confidence is not part of the
    inventory model today, so the prompt says it is unknown.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from .models import MaterialIn
from .stock_groups import SLOT_CLEARANCE_TOTAL_MM, stock_groups

PROVIDER = "google-gemini"
PROMPT_VERSION = "discover-v1"
MAX_CONCEPTS = 5
MIN_CONCEPTS_ASKED = 2
MAX_OUTPUT_TOKENS_HARD_CAP = 16000
CHARS_PER_TOKEN_ESTIMATE = 3.0
RESPONSE_CHAR_LIMIT = 400_000
TEXT_LIMITS = {"title": 80, "intended_use": 200, "why_useful": 400, "utilization_note": 200, "remnants_note": 200}
LIST_LIMIT, ITEM_LIMIT = 6, 200
CONCEPT_KEYS = {"title", "intended_use", "why_useful", "inventory_pieces_used", "proposal", "utilization_note",
                "remnants_note", "assumptions", "risks"}
_ID_RE = re.compile(r"^[A-Za-z0-9_.#/-]{1,64}$")


class AiDiscoveryError(Exception):
    """A refusal or failure with a user-safe message. Never contains a key or a stack trace."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


# --- configuration -------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class AiConfig:
    api_key: str = ""
    model: str = ""
    max_output_tokens: int = 0
    price_in_per_m: float = 0.0
    price_out_per_m: float = 0.0
    budget_usd: float = 0.0
    max_calls: int = 1
    timeout_s: float = 60.0
    temperature: float = 0.7

    def __repr__(self) -> str:                         # never print the key
        return (f"AiConfig(model={self.model!r}, max_output_tokens={self.max_output_tokens}, budget_usd={self.budget_usd}, "
                f"max_calls={self.max_calls}, key={'set' if self.api_key else 'missing'})")

    @staticmethod
    def from_env(env: Optional[Mapping[str, str]] = None) -> "AiConfig":
        e = os.environ if env is None else env
        if e.get("OFFCUT_AI_ENABLED") != "1":
            raise AiDiscoveryError("AI_DISABLED", "AI discovery is off. It is enabled only by the person who approved the spend.")
        missing = [k for k in ("GEMINI_API_KEY", "OFFCUT_AI_MODEL", "OFFCUT_AI_MAX_OUTPUT_TOKENS", "OFFCUT_AI_PRICE_IN_PER_M",
                               "OFFCUT_AI_PRICE_OUT_PER_M", "OFFCUT_AI_BUDGET_USD") if not e.get(k)]
        if missing:
            raise AiDiscoveryError("AI_NOT_CONFIGURED", "AI discovery is not configured. Missing: " + ", ".join(missing))
        try:
            cfg = AiConfig(api_key=e["GEMINI_API_KEY"], model=e["OFFCUT_AI_MODEL"].strip(),
                           max_output_tokens=int(e["OFFCUT_AI_MAX_OUTPUT_TOKENS"]),
                           price_in_per_m=float(e["OFFCUT_AI_PRICE_IN_PER_M"]), price_out_per_m=float(e["OFFCUT_AI_PRICE_OUT_PER_M"]),
                           budget_usd=float(e["OFFCUT_AI_BUDGET_USD"]), max_calls=int(e.get("OFFCUT_AI_MAX_CALLS", "1")),
                           timeout_s=float(e.get("OFFCUT_AI_TIMEOUT_S", "60")))
        except ValueError:
            raise AiDiscoveryError("AI_NOT_CONFIGURED", "AI settings must be numbers where numbers are expected.") from None
        if not re.fullmatch(r"[A-Za-z0-9._-]{3,64}", cfg.model):
            raise AiDiscoveryError("AI_NOT_CONFIGURED", "OFFCUT_AI_MODEL is not a plausible model id.")
        if not (256 <= cfg.max_output_tokens <= MAX_OUTPUT_TOKENS_HARD_CAP):
            raise AiDiscoveryError("AI_NOT_CONFIGURED", f"OFFCUT_AI_MAX_OUTPUT_TOKENS must be 256 to {MAX_OUTPUT_TOKENS_HARD_CAP}.")
        if not (cfg.price_in_per_m >= 0 and cfg.price_out_per_m >= 0 and math.isfinite(cfg.price_in_per_m + cfg.price_out_per_m)):
            raise AiDiscoveryError("AI_NOT_CONFIGURED", "Token prices must be finite and not negative.")
        if not (0 < cfg.budget_usd <= 50 and 1 <= cfg.max_calls <= 20 and 5 <= cfg.timeout_s <= 300):
            raise AiDiscoveryError("AI_NOT_CONFIGURED", "Budget must be above 0 and at most 50 USD, calls 1 to 20, timeout 5 to 300 s.")
        return cfg


# --- request -------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class ModelRequest:
    model: str
    system: str
    user: str
    max_output_tokens: int
    temperature: float
    timeout_s: float
    response_schema: Dict[str, Any]


@dataclass(frozen=True)
class ModelReply:
    text: str
    tokens_in: int
    tokens_out: int                # candidates plus thinking tokens: what the provider bills as output
    finish_reason: str


Transport = Callable[[ModelRequest, str], ModelReply]       # (request, api_key) -> reply; raises AiDiscoveryError


def response_schema() -> Dict[str, Any]:
    """A hint to the provider, limited to the JSON Schema subset its documentation lists (types, properties, required,
    items). Lengths and counts are enforced by ``parse_reply``, which is the real contract."""
    text = {"type": "string"}
    lst = {"type": "array", "items": text}
    concept = {
        "type": "object",
        "properties": {
            "title": text, "intended_use": text, "why_useful": text, "inventory_pieces_used": lst,
            "proposal": {"type": "object", "description": "a flat-sheet/2 proposal"},
            "utilization_note": text, "remnants_note": text, "assumptions": lst, "risks": lst,
        },
        "required": sorted(CONCEPT_KEYS),
    }
    return {"type": "object", "properties": {"concepts": {"type": "array", "items": concept}}, "required": ["concepts"]}


SYSTEM_PROMPT = f"""You help people make useful objects from sheet material they already own.
You propose designs. You do not decide whether a design can be made: a separate deterministic checker does, and it rejects
any design that breaks a rule, with numbers. Do not claim that anything is strong, safe, tested or ready to cut.
Never invent properties of the material that are not given. If something is unknown, say so in "assumptions".

Reply with ONE JSON object and nothing else (no markdown, no prose): {{"concepts": [ ... ]}}.
Give {MIN_CONCEPTS_ASKED} to {MAX_CONCEPTS} concepts that serve genuinely different purposes (a different function, not a different
size of the same thing). Fewer is better than a duplicate or a design that cannot fit the material. Each concept is an object
with exactly these keys: title, intended_use, why_useful, inventory_pieces_used (ids from the inventory), proposal,
utilization_note, remnants_note, assumptions (list), risks (list: the reasons this design might fail).

"proposal" uses the schema flat-sheet/2, an object with these keys (no others):
  schema "flat-sheet/2"; name; purpose; use_context (optional); function (optional: {{"action","objects":[...]}}); rationale (optional);
  stock_group: the exact stock_class_id of ONE class from the inventory (it fixes the material and thickness; never state a thickness);
  parts: [{{"id" (capital letter first, then capitals, digits or _; at most 16 characters), "label", "quantity" (1 to 20),
    "outline_mm": [[x,y],...] a simple polygon in the part's own plane, millimetres, x right, y up, coordinates 0 to 2000, 3 to 200 points,
    "slots": [{{"id" (like s1), "edge" ("u_min"|"u_max"|"v_min"|"v_max" = a bounding-box edge of the part), "at_mm" (position along that edge),
      "depth_mm"}}]}}]   (do not state a slot width: it is derived as thickness + {SLOT_CLEARANCE_TOTAL_MM:g} mm; do not give holes);
  assembly: [{{"instance": "ID" (or "ID#2" for the second of a part with quantity 2), "u_axis","v_axis","n_axis" (a permutation of "x","y","z":
    the part's x maps to u_axis, its y to v_axis, its thickness direction to n_axis), "u_offset_mm","v_offset_mm","n_offset_mm"}}]
    (every physical piece needs exactly one entry; pieces must not overlap in volume, and slots must let crossing parts pass);
  joints (optional): [{{"id":"j1","type":"cross_lap","a":"ID/s1","b":"ID/s1","seat":"mutual_bottoms","insert":"-y"}}] or
    {{"type":"notch","host":"ID/s1","guest":"ID","seat":"slot_bottom","insert":"-y"}}; insert is the direction (+x,-x,+y,-y,+z,-z) the moving part travels;
  functional_checks (optional): [{{"id":"f1","kind":"object_fits","object":"label","box_mm":[x,y,z],"at_mm":[x,y,z],"up_axis":"+y","support":"below"|"none"}}];
  assembly_steps (list of short strings); assumptions (list).
Rules the checker enforces: every part must fit on one piece of the chosen class, with a 5 mm margin to each edge and 3 mm between parts;
parts of the same object must touch to form one connected object; slot depth between twice the thickness and half the part extent;
minimum feature width equal to the thickness; flat parts only (no curves in 3D, no bends, no glue, no screws); at most 12 part kinds and 64 pieces.
"""


def _inventory_block(materials: Sequence[MaterialIn]) -> List[str]:
    groups = stock_groups(list(materials))
    class_of = {mid: c for c in groups.classes for mid in c.material_ids}
    lines = ["Inventory (millimetres; measurements typed by the user, measurement confidence unknown):"]
    for m in materials:
        cls = class_of.get(m.id)
        shape = "rectangle" if m.is_rectangle else f"irregular outline with {len(m.outline_mm or [])} vertices (bounding box shown)"
        bits = [f"id {m.id}", m.category.value.replace("_", " "), f"{m.length_mm:g} x {m.width_mm:g}", shape,
                f"thickness {m.thickness_mm:g}" if m.thickness_mm is not None else "thickness NOT measured (cannot be used)",
                f"quantity {m.quantity}"]
        if m.damaged_mm:
            bits.append(f"{len(m.damaged_mm)} damaged region(s) that must not be used")
        if m.flute_dir:
            bits.append(f"corrugation runs along its {m.flute_dir}")
        bits.append(f"stock_class_id {cls.stock_class_id}" if cls else "no stock class")
        lines.append("- " + "; ".join(bits))
    return lines


def build_request(materials: Sequence[MaterialIn], cfg: AiConfig) -> ModelRequest:
    usable = [m for m in materials if m.thickness_mm is not None]
    if not usable:
        raise AiDiscoveryError("NO_INVENTORY", "Record at least one piece with a measured thickness before asking for ideas.")
    user = "\n".join([*_inventory_block(materials), "",
                      "Propose objects that can be made from this inventory. Use the stock_class_id values above in stock_group."])
    return ModelRequest(cfg.model, SYSTEM_PROMPT, user, cfg.max_output_tokens, cfg.temperature, cfg.timeout_s, response_schema())


def request_hash(req: ModelRequest) -> str:
    body = {"provider": PROVIDER, "prompt_version": PROMPT_VERSION, "model": req.model, "system": req.system, "user": req.user,
            "max_output_tokens": req.max_output_tokens, "temperature": req.temperature, "schema": req.response_schema}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


# --- cost ----------------------------------------------------------------------------------------------------------

def estimate_tokens_in(req: ModelRequest) -> int:
    chars = len(req.system) + len(req.user) + len(json.dumps(req.response_schema))
    return int(math.ceil(chars / CHARS_PER_TOKEN_ESTIMATE))


def cost_usd(tokens_in: int, tokens_out: int, cfg: AiConfig) -> float:
    return (tokens_in * cfg.price_in_per_m + tokens_out * cfg.price_out_per_m) / 1_000_000.0


def worst_case_cost(req: ModelRequest, cfg: AiConfig) -> float:
    """Input estimate plus the whole output cap, at the configured (paid) prices."""
    return cost_usd(estimate_tokens_in(req), req.max_output_tokens, cfg)


@dataclass
class Spend:
    """Spend so far in this process. In-memory: a restart resets it, so the budget is also bounded per call."""
    usd: float = 0.0
    calls: int = 0


# --- reply validation ----------------------------------------------------------------------------------------------

def _reject(why: str) -> AiDiscoveryError:
    return AiDiscoveryError("REPLY_REJECTED", why)


def _text(v: Any, name: str, limit: int) -> str:
    if not isinstance(v, str) or not v.strip():
        raise _reject(f"{name} must be a non-empty string")
    if len(v) > limit:
        raise _reject(f"{name} is longer than {limit} characters")
    if any(not ch.isprintable() and ch not in "\n\t" for ch in v):
        raise _reject(f"{name} contains control characters")
    return v.strip()


def _strings(v: Any, name: str) -> List[str]:
    if not isinstance(v, list) or len(v) > LIST_LIMIT:
        raise _reject(f"{name} must be a list of at most {LIST_LIMIT} strings")
    return [_text(x, f"{name} item", ITEM_LIMIT) for x in v]


def parse_reply(text: str, inventory_ids: Sequence[str]) -> List[Dict[str, Any]]:
    """Strict. Returns the concepts (proposal left raw for the verification pipeline). Raises ``REPLY_REJECTED``."""
    if not isinstance(text, str) or not text.strip():
        raise _reject("the reply was empty")
    if len(text) > RESPONSE_CHAR_LIMIT:
        raise _reject("the reply is too large")
    s = text.strip()
    if not s.startswith("{"):
        raise _reject("the reply is not a single JSON object (it has text or a code fence around it)")
    try:
        obj = json.loads(s, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
    except ValueError:
        raise _reject("the reply is not valid JSON") from None
    if not isinstance(obj, dict) or set(obj) != {"concepts"}:
        raise _reject("the reply must be an object with exactly one key, 'concepts'")
    items = obj["concepts"]
    if not isinstance(items, list) or not (1 <= len(items) <= MAX_CONCEPTS):
        raise _reject(f"'concepts' must be a list of 1 to {MAX_CONCEPTS} items")
    known = set(inventory_ids)
    out: List[Dict[str, Any]] = []
    for i, c in enumerate(items, start=1):
        if not isinstance(c, dict):
            raise _reject(f"concept {i} is not an object")
        if set(c) != CONCEPT_KEYS:
            diff = sorted(set(c) ^ CONCEPT_KEYS)
            raise _reject(f"concept {i} has missing or extra keys: {', '.join(diff)[:120]}")
        used = c["inventory_pieces_used"]
        if not isinstance(used, list) or not used or len(used) > 50:
            raise _reject(f"concept {i}: inventory_pieces_used must be a non-empty list")
        for u in used:
            if not isinstance(u, str) or not _ID_RE.match(u):
                raise _reject(f"concept {i}: an inventory id is malformed")
            if u not in known:
                raise _reject(f"concept {i} names inventory id '{u[:40]}', which is not in the inventory")
        if not isinstance(c["proposal"], dict):
            raise _reject(f"concept {i}: proposal must be an object")
        if c["proposal"].get("schema") != "flat-sheet/2":
            raise _reject(f"concept {i}: proposal.schema must be 'flat-sheet/2'")
        out.append({
            **{k: _text(c[k], k, lim) for k, lim in TEXT_LIMITS.items()},
            "inventory_pieces_used": list(dict.fromkeys(used)), "proposal": c["proposal"],
            "assumptions": _strings(c["assumptions"], "assumptions"), "risks": _strings(c["risks"], "risks"),
        })
    return out


# --- the call ------------------------------------------------------------------------------------------------------

def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def discover(materials: Sequence[MaterialIn], cfg: AiConfig, spend: Spend, transport: Transport,
             now: Callable[[], str] = _utc_now) -> Dict[str, Any]:
    """One bounded call. Returns the record (provenance, usage, cost) and the validated concepts.
    ``transport`` is required and explicit. The real one, ``gemini_transport``, lives in ``scripts/gemini_transport.py``, outside
    the engine package, so nothing under ``backend/`` can reach a provider (``test_no_network_client_code_in_the_engine``).
    A test double exists only in tests."""
    req = build_request(materials, cfg)
    worst = worst_case_cost(req, cfg)
    if spend.calls >= cfg.max_calls:
        raise AiDiscoveryError("CALL_LIMIT", f"The limit of {cfg.max_calls} call(s) has been reached.")
    if spend.usd + worst > cfg.budget_usd:
        raise AiDiscoveryError("BUDGET", f"Worst-case cost ${worst:.4f} would exceed the remaining budget "
                                         f"${cfg.budget_usd - spend.usd:.4f}. Nothing was sent.")
    started = now()
    spend.calls += 1
    spend.usd += worst                                    # reserve the worst case; reduced to actual cost below
    try:
        reply = transport(req, cfg.api_key)
    except AiDiscoveryError:
        raise
    except Exception:                                      # never leak provider internals or the key
        raise AiDiscoveryError("PROVIDER_ERROR", "The provider call failed. Nothing was kept.") from None
    actual = cost_usd(reply.tokens_in, reply.tokens_out, cfg)
    spend.usd += actual - worst
    record = {
        "provider": PROVIDER, "model": cfg.model, "prompt_version": PROMPT_VERSION, "mode": "live",
        "requested_utc": started, "request_sha256": request_hash(req),
        "response_sha256": hashlib.sha256(reply.text.encode("utf-8")).hexdigest(),
        "usage": {"tokens_in": reply.tokens_in, "tokens_out": reply.tokens_out}, "finish_reason": reply.finish_reason,
        "estimated_cost_usd": round(actual, 6),
        "pricing_assumed": {"in_per_m_usd": cfg.price_in_per_m, "out_per_m_usd": cfg.price_out_per_m,
                            "note": "configured by the approver; an estimate, not a bill"},
        "limits": {"max_output_tokens": cfg.max_output_tokens, "budget_usd": cfg.budget_usd, "max_calls": cfg.max_calls},
        "inventory_ids": [m.id for m in materials],
    }
    # The complete request and the raw reply are returned so the caller can store them (the key is not part of either).
    full = {"request": {"model": req.model, "system": req.system, "user": req.user, "max_output_tokens": req.max_output_tokens,
                        "temperature": req.temperature, "response_schema": req.response_schema},
            "response_text": reply.text}
    if reply.finish_reason and reply.finish_reason.upper() not in ("STOP", "FINISH_REASON_STOP"):
        return {"record": record, "concepts": [], "rejection": {"code": "REPLY_INCOMPLETE",
                "message": f"the provider stopped with '{reply.finish_reason[:40]}', so the reply was not used"}, **full}
    try:
        concepts = parse_reply(reply.text, [m.id for m in materials])
    except AiDiscoveryError as e:
        return {"record": record, "concepts": [], "rejection": {"code": e.code, "message": e.message}, **full}
    return {"record": record, "concepts": concepts, "rejection": None, **full}
