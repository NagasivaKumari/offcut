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

from .discovery_report import any_derived, inventory_report, measurement_phrase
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
    lines = [("Inventory (millimetres; how each piece's size was obtained is given per piece; measurement confidence unknown):"
              if any_derived(materials) else "Inventory (millimetres; measurements typed by the user, measurement confidence unknown):")]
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
        if any_derived(materials):
            bits.append(measurement_phrase(m))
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


def _parse_json_object(text: str) -> Dict[str, Any]:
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
    if not isinstance(obj, dict):
        raise _reject("the reply must be a JSON object")
    return obj


def parse_reply(text: str, inventory_ids: Sequence[str]) -> List[Dict[str, Any]]:
    """Strict. Returns the concepts (proposal left raw for the verification pipeline). Raises ``REPLY_REJECTED``."""
    obj = _parse_json_object(text)
    if set(obj) != {"concepts"}:
        raise _reject("the reply must be an object with exactly one key, 'concepts'")
    return _parse_concepts(obj["concepts"], inventory_ids, CONCEPT_KEYS, TEXT_LIMITS, 1, MAX_CONCEPTS)


def _parse_concepts(items: Any, inventory_ids: Sequence[str], keys: set, limits: Mapping[str, int], lo: int, hi: int) -> List[Dict[str, Any]]:
    if not isinstance(items, list) or not (lo <= len(items) <= hi):
        raise _reject(f"'concepts' must be a list of {lo} to {hi} items")
    known = set(inventory_ids)
    out: List[Dict[str, Any]] = []
    for i, c in enumerate(items, start=1):
        if not isinstance(c, dict):
            raise _reject(f"concept {i} is not an object")
        if set(c) != keys:
            diff = sorted(set(c) ^ keys)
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
            **{k: _text(c[k], k, lim) for k, lim in limits.items()},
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
    the engine package. This v1 function is used only by ``scripts/ai_discover.py``; the only engine route that can reach a
    provider is the gated discover-v2 route in ``ai_api.py``, which loads the ``scripts/`` transports after every gate holds.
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


# --- discover-v2: one concept, real outline and excluded regions, a complete flat-sheet/2 schema --------------------
# Added 2026-12-04 beside v1 (v1 is unchanged). Provider-neutral: the provider adapters in ``ai_providers`` turn a
# ``ProposalRequest`` into a Gemini or Groq call. Limits: the inventory model has no condition field, so condition is not
# sent; holes travel as excluded regions (``damaged_mm``), which is how the web app sends them.

PROMPT_VERSION_V2 = "discover-v2"

SYSTEM_PROMPT_V2 = SYSTEM_PROMPT.replace(
    f"Give {MIN_CONCEPTS_ASKED} to {MAX_CONCEPTS} concepts that serve genuinely different purposes (a different function, not a different\n"
    "size of the same thing). Fewer is better than a duplicate or a design that cannot fit the material.",
    "Give exactly 1 concept. Prefer a simple design that certainly fits over an ambitious one that might not.\n"
    "A part may only lie on material that exists: inside the piece's outline and clear of every excluded region.")


@dataclass(frozen=True)
class ProposalRequest:
    """What any provider is asked. Holds no key and no provider setting."""
    prompt_version: str
    system: str
    user: str
    response_schema: Dict[str, Any]
    inventory_ids: tuple
    stock_class_ids: tuple
    # How many concepts the reply may hold (discover-v3). 1 is discover-v2's exactly-one contract.
    max_concepts: int = 1


def _pts(points: Sequence[Sequence[float]]) -> str:
    return "[" + ", ".join(f"[{float(x):g},{float(y):g}]" for x, y in points) + "]"


def inventory_block_v2(materials: Sequence[MaterialIn]) -> List[str]:
    """The measurements, never names. An irregular piece is sent as its outline, not its bounding box."""
    groups = stock_groups(list(materials))
    class_of = {mid: c for c in groups.classes for mid in c.material_ids}
    mixed = any_derived(materials)
    lines = [("Inventory (millimetres; how each piece's size was obtained is given per piece; measurement confidence unknown; condition "
              "not recorded)." if mixed else "Inventory (millimetres; typed by the user, measurement confidence unknown; condition not recorded)."),
             "Coordinates are in each piece's own frame, x along its length, y along its width."]
    for m in materials:
        cls = class_of.get(m.id)
        head = [f"id {m.id}", m.category.value.replace("_", " "),
                f"thickness {m.thickness_mm:g}" if m.thickness_mm is not None else "thickness NOT measured (cannot be used)",
                f"quantity {m.quantity}"]
        if m.flute_dir:
            head.append(f"corrugation runs along its {m.flute_dir} ({'x' if m.flute_dir == 'length' else 'y'})")
        head.append(f"stock_class_id {cls.stock_class_id}" if cls else "no stock class (cannot be used)")
        if mixed:
            head.append(measurement_phrase(m))
        lines.append("- " + "; ".join(head))
        if m.is_rectangle:
            lines.append(f"  shape: rectangle {m.length_mm:g} x {m.width_mm:g}, outline {_pts([(0, 0), (m.length_mm, 0), (m.length_mm, m.width_mm), (0, m.width_mm)])}")
        else:
            lines.append(f"  outline (simple polygon; the only material that exists): {_pts(m.outline_mm or [])}")
            lines.append(f"  The outline is NOT its {m.length_mm:g} x {m.width_mm:g} bounding box: material outside the polygon does not exist.")
        for i, r in enumerate(m.damaged_mm, start=1):
            lines.append(f"  excluded region {i} (a hole or damage; no part may overlap it): {_pts(r)}")
    return lines


def response_schema_v2(inventory_ids: Sequence[str], stock_class_ids: Sequence[str]) -> Dict[str, Any]:
    """A complete flat-sheet/2 structure with every property required, so both providers' constrained decoding can
    enforce it. Lengths and numeric ranges are not in the schema (providers strip or penalise them); ``parse_reply`` and the
    compiler enforce them. Optional flat-sheet/2 fields (functional_checks, function, grain, holes) are left out."""
    s = {"type": "string"}
    num = {"type": "number"}
    pt = {"type": "array", "items": num, "minItems": 2, "maxItems": 2}
    slot = {"type": "object", "properties": {"id": s, "edge": {"type": "string", "enum": ["u_min", "u_max", "v_min", "v_max"]},
            "at_mm": num, "depth_mm": num}, "required": ["id", "edge", "at_mm", "depth_mm"]}
    part = {"type": "object", "properties": {"id": s, "label": s, "quantity": {"type": "integer"},
            "outline_mm": {"type": "array", "items": pt}, "slots": {"type": "array", "items": slot}},
            "required": ["id", "label", "quantity", "outline_mm", "slots"]}
    axis = {"type": "string", "enum": ["x", "y", "z"]}
    asm = {"type": "object", "properties": {"instance": s, "u_axis": axis, "v_axis": axis, "n_axis": axis,
           "u_offset_mm": num, "v_offset_mm": num, "n_offset_mm": num},
           "required": ["instance", "u_axis", "v_axis", "n_axis", "u_offset_mm", "v_offset_mm", "n_offset_mm"]}
    dirn = {"type": "string", "enum": ["+x", "-x", "+y", "-y", "+z", "-z"]}
    cross = {"type": "object", "properties": {"id": s, "type": {"type": "string", "enum": ["cross_lap"]}, "a": s, "b": s,
             "seat": {"type": "string", "enum": ["mutual_bottoms"]}, "insert": dirn},
             "required": ["id", "type", "a", "b", "seat", "insert"]}
    notch = {"type": "object", "properties": {"id": s, "type": {"type": "string", "enum": ["notch"]}, "host": s, "guest": s,
             "seat": {"type": "string", "enum": ["slot_bottom"]}, "insert": dirn},
             "required": ["id", "type", "host", "guest", "seat", "insert"]}
    proposal = {"type": "object", "properties": {
        "schema": {"type": "string", "enum": ["flat-sheet/2"]}, "name": s, "purpose": s,
        "stock_group": {"type": "string", "enum": list(stock_class_ids)},
        "parts": {"type": "array", "items": part}, "assembly": {"type": "array", "items": asm},
        "joints": {"type": "array", "items": {"anyOf": [cross, notch]}},
        "assembly_steps": {"type": "array", "items": s}, "assumptions": {"type": "array", "items": s}},
        "required": ["schema", "name", "purpose", "stock_group", "parts", "assembly", "joints", "assembly_steps", "assumptions"]}
    lst = {"type": "array", "items": s}
    concept = {"type": "object", "properties": {
        "title": s, "intended_use": s, "why_useful": s,
        "inventory_pieces_used": {"type": "array", "items": {"type": "string", "enum": list(inventory_ids)}},
        "proposal": proposal, "utilization_note": s, "remnants_note": s, "assumptions": lst, "risks": lst},
        "required": sorted(CONCEPT_KEYS)}
    return {"type": "object", "properties": {"concepts": {"type": "array", "items": concept, "minItems": 1, "maxItems": 1}},
            "required": ["concepts"]}


def build_request_v2(materials: Sequence[MaterialIn]) -> ProposalRequest:
    usable = [m for m in materials if m.thickness_mm is not None]
    if not usable:
        raise AiDiscoveryError("NO_INVENTORY", "Record at least one piece with a measured thickness before asking for ideas.")
    classes = [c.stock_class_id for c in stock_groups(list(materials)).classes]
    if not classes:
        raise AiDiscoveryError("NO_INVENTORY", "No piece belongs to a stock class, so no proposal could name one.")
    ids = tuple(m.id for m in materials)
    user = "\n".join([*inventory_block_v2(materials), "",
                      "Propose exactly ONE useful object that can be cut from this inventory, using at most 4 part kinds. "
                      "Use one of the stock_class_id values above as stock_group."])
    return ProposalRequest(PROMPT_VERSION_V2, SYSTEM_PROMPT_V2, user, response_schema_v2(ids, classes), ids, tuple(classes))


def request_hash_v2(req: ProposalRequest) -> str:
    body = {"prompt_version": req.prompt_version, "system": req.system, "user": req.user, "schema": req.response_schema}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def estimate_tokens_in_v2(req: ProposalRequest) -> int:
    return math.ceil((len(req.system) + len(req.user) + len(json.dumps(req.response_schema))) / CHARS_PER_TOKEN_ESTIMATE)


def parse_reply_v2(text: str, inventory_ids: Sequence[str]) -> Dict[str, Any]:
    """``parse_reply`` unchanged, plus: exactly one concept."""
    concepts = parse_reply(text, inventory_ids)
    if len(concepts) != 1:
        raise _reject(f"exactly 1 concept was asked for; the reply has {len(concepts)}")
    return concepts[0]


# --- discover-v3: several scrap-conditioned concepts per run ------------------------------------------------------------
# Added beside v2 (v2 is unchanged and still used when one concept is asked for). v3 asks for 1 to ``MAX_CONCEPTS_V3``
# concepts that serve different functions, each with the problem it solves and why THIS inventory suits it, or for no concept
# at all with a stated reason. It adds computed facts (usable area, what is unknown) to the inventory the model is shown.
# Nothing in the reply decides manufacturability: every concept goes through the same compile and verification ladder.
PROMPT_VERSION_V3 = "discover-v3"
MAX_CONCEPTS_V3 = 3
CONCEPT_KEYS_V3 = CONCEPT_KEYS | {"problem_solved", "why_this_scrap"}
TEXT_LIMITS_V3 = {**TEXT_LIMITS, "problem_solved": 300, "why_this_scrap": 400}
NO_RESULT_LIMIT = 400


def _must_replace(text: str, old: str, new: str) -> str:
    """``str.replace`` that refuses to do nothing: a prompt edit that silently misses would change what the model is told."""
    if old not in text:
        raise RuntimeError("the v1 system prompt no longer contains the text discover-v3 replaces")
    return text.replace(old, new)


def _count_text(n: int) -> str:
    if n == 1:
        return "Give exactly 1 concept."
    return (f"Give 1 to {n} concepts. Each must serve a genuinely different function (not a different size, count or arrangement of the same "
            "thing). Fewer is better than a duplicate or a design that cannot fit the material.")


def limits_text() -> str:
    """The lengths ``parse_reply_v3`` enforces, stated to the model from the same constants so the two cannot disagree."""
    per = "; ".join(f"{k} {v}" for k, v in TEXT_LIMITS_V3.items())
    return (f"Length limits (one longer value makes the whole reply invalid), in characters: {per}; no_result_reason {NO_RESULT_LIMIT}. "
            f"assumptions and risks: at most {LIST_LIMIT} items of at most {ITEM_LIMIT} characters each. No control characters. "
            f"inventory_pieces_used lists ids from the inventory only.")


def system_prompt_v3(n: int) -> str:
    s = _must_replace(
        SYSTEM_PROMPT,
        f"Give {MIN_CONCEPTS_ASKED} to {MAX_CONCEPTS} concepts that serve genuinely different purposes (a different function, not a different\n"
        "size of the same thing). Fewer is better than a duplicate or a design that cannot fit the material.",
        f"{_count_text(n)} Start from what the inventory makes possible: the actual shape, size, thickness, quantity, material and grain of\n"
        "the pieces, and what is excluded. Work out what would be useful and could be made from exactly that, then draw its parts. Do not name a\n"
        "product first and look for material to suit it, and do not reuse a stock design that ignores the pieces. Prefer a simple design that\n"
        "certainly fits over an ambitious one that might not. A part may only lie on material that exists: inside the piece's outline and clear\n"
        "of every excluded region. If nothing useful can be made, give an empty concepts list and say why in no_result_reason.")
    s = _must_replace(s, "with exactly these keys: title, intended_use,",
                      "with exactly these keys: title, problem_solved (the everyday problem it solves), why_this_scrap (why THIS inventory "
                      "suits it: cite piece ids, shape, size, thickness and material), intended_use,")
    s = _must_replace(s, '{"concepts": [ ... ]}', '{"concepts": [ ... ], "no_result_reason": "" }')
    return s + ("\nIn this version every part has one more key, grain, besides those listed above: \"any\", or \"along_u\" / \"along_v\" when the "
                "corrugation or grain of the piece must run along the part's x or y axis (a strip that must resist bending, a fold line). "
                "The checker places the part so that it holds, and cannot check it on a piece whose direction is not recorded.\n"
                "Every part also has sources: the ids of the inventory pieces it may be cut from (one or more, all of the proposal's "
                "stock class). Each copy of the part is cut from exactly one of them, so the parts of one object may come from "
                "different pieces of the same class. Never name a piece of another class: one object never mixes materials or "
                "thicknesses, because no joint between them has been validated. The checker places each part only on its sources "
                "and refuses the design if they cannot hold it.\n" + limits_text() + "\n")


def response_schema_v3(inventory_ids: Sequence[str], stock_class_ids: Sequence[str], n: int) -> Dict[str, Any]:
    """v2's schema with the two extra concept texts, up to ``n`` concepts, and ``no_result_reason``."""
    schema = json.loads(json.dumps(response_schema_v2(inventory_ids, stock_class_ids)))
    arr = schema["properties"]["concepts"]
    concept = arr["items"]
    concept["properties"]["problem_solved"] = {"type": "string"}
    concept["properties"]["why_this_scrap"] = {"type": "string"}
    concept["required"] = sorted(CONCEPT_KEYS_V3)
    part = concept["properties"]["proposal"]["properties"]["parts"]["items"]
    part["properties"]["grain"] = {"type": "string", "enum": ["any", "along_u", "along_v"]}
    part["properties"]["sources"] = {"type": "array", "items": {"type": "string", "enum": list(inventory_ids)}}
    part["required"] = [*part["required"], "grain", "sources"]
    arr["minItems"], arr["maxItems"] = 0, n
    schema["properties"]["no_result_reason"] = {"type": "string"}
    schema["required"] = ["concepts", "no_result_reason"]
    return schema


def inventory_block_v3(materials: Sequence[MaterialIn], edge_margin_mm: float) -> List[str]:
    """v2's block, then what Offcut computed from the geometry and what is not known. Names are never included."""
    rep = inventory_report(materials, edge_margin_mm)
    lines = inventory_block_v2(materials)
    lines += ["", "Facts Offcut computed from the geometry above (usable = outline minus excluded regions; placeable = usable minus "
                  f"a {edge_margin_mm:g} mm edge margin):"]
    for p in rep["pieces"]:
        lines.append(f"- id {p['id']}: bounding box {p['bbox_mm'][0]:g} x {p['bbox_mm'][1]:g}; usable area {p['usable_area_mm2']:.0f} mm2; "
                     f"placeable area {p['placeable_area_mm2']:.0f} mm2; {p['excluded_regions']} excluded region(s)")
    unknown = [(p["id"], u) for p in rep["pieces"] for u in p["unknowns"]]
    lines.append("Not known or not confirmed (do not assume them):" if unknown else "Nothing else is known to be missing.")
    lines += [f"- id {pid}: {u['message']}" for pid, u in unknown]
    proc = rep["process"]
    lines += ["", f"What the checker can judge ({proc['kind']}). Assumed, not measured:"]
    lines += [f"- {a}" for a in proc["assumed"]]
    lines.append("Not modelled, so no design may rely on it or claim it: " + "; ".join(proc["not_modelled"]) + ".")
    return lines


def build_request_v3(materials: Sequence[MaterialIn], n: int = MAX_CONCEPTS_V3, edge_margin_mm: float = 5.0) -> ProposalRequest:
    if not 1 <= n <= MAX_CONCEPTS_V3:
        raise AiDiscoveryError("INVALID_REQUEST", f"Ask for 1 to {MAX_CONCEPTS_V3} concepts.")
    if not [m for m in materials if m.thickness_mm is not None]:
        raise AiDiscoveryError("NO_INVENTORY", "Record at least one piece with a measured thickness before asking for ideas.")
    classes = [c.stock_class_id for c in stock_groups(list(materials)).classes]
    if not classes:
        raise AiDiscoveryError("NO_INVENTORY", "No piece belongs to a stock class, so no proposal could name one.")
    ids = tuple(m.id for m in materials)
    ask = ("Discover one useful object that can be cut from THIS inventory, using at most 4 part kinds." if n == 1 else
           f"Discover up to {n} useful objects that can be cut from THIS inventory, each serving a different function, using at most 4 part "
           "kinds each.")
    tail = (" Use one stock_class_id value above as stock_group." if n == 1 else
            " Use one stock_class_id value above as stock_group in each concept; different concepts may use different classes.")
    user = "\n".join([*inventory_block_v3(materials, edge_margin_mm), "",
                      ask + tail + " Start from what these pieces make possible, not from a product you already have in mind. "
                      "If nothing useful can be made, return an empty concepts list and give the reason."])
    return ProposalRequest(PROMPT_VERSION_V3, system_prompt_v3(n), user, response_schema_v3(ids, classes, n), ids, tuple(classes), n)


def parse_reply_v3(text: str, inventory_ids: Sequence[str], n: int) -> Dict[str, Any]:
    """Strict. ``{"concepts": [...], "no_result_reason": str | None}``. Zero concepts need a stated reason. Raises ``REPLY_REJECTED``."""
    obj = _parse_json_object(text)
    if set(obj) != {"concepts", "no_result_reason"}:
        raise _reject("the reply must be an object with exactly the keys 'concepts' and 'no_result_reason'")
    concepts = _parse_concepts(obj["concepts"], inventory_ids, CONCEPT_KEYS_V3, TEXT_LIMITS_V3, 0, n)
    reason = obj["no_result_reason"]
    if not isinstance(reason, str):
        raise _reject("no_result_reason must be a string")
    if concepts:
        return {"concepts": concepts, "no_result_reason": None}
    return {"concepts": [], "no_result_reason": _text(reason, "no_result_reason", NO_RESULT_LIMIT)}


def parse_reply_for(req: ProposalRequest, text: str) -> Dict[str, Any]:
    """Parses a reply by the request's prompt version. v2 replies hold exactly one concept."""
    if req.prompt_version == PROMPT_VERSION_V3:
        return parse_reply_v3(text, req.inventory_ids, req.max_concepts)
    return {"concepts": [parse_reply_v2(text, req.inventory_ids)], "no_result_reason": None}