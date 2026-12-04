"""
Free-only AI provider routing for discovery (Gemini primary, Groq fallback)
==========================================================================
AI proposes; it decides nothing. This module chooses which provider may be asked, asks at most once per provider, and
hands the reply to the strict parser. Verification is done by the caller's ``verify`` function (the existing
``evaluate_one`` pipeline), and nothing here can change its verdict.

Free-only policy (central, ``FreeOnlyPolicy``):
  * ``OFFCUT_AI_FREE_ONLY`` must be ``true``. There is no paid mode.
  * A provider may be called only if BOTH hold:
      1. its model is listed with ``free_tier: true`` in ``ai_free_tier.json``, the evidence has not passed its
         ``expires_utc`` date and is younger than ``max_age_days`` (the provider's own documentation, re-checked by a person);
      2. the OWNER ATTESTS that the account is on the free tier (``OFFCUT_AI_GEMINI_ACCOUNT_TIER=free`` /
         ``OFFCUT_AI_GROQ_ACCOUNT_TIER=free``).
    The attestation is the owner's statement. It is NOT confirmed by the provider: neither provider reports the account
    tier through its API, so this code cannot check it. Every label here says "attested", never "verified".
  * A model listed with ``free_tier: false`` is refused (``FREE_ONLY_REJECTED``). An unlisted model is never called.
  * Quota, billing and payment-required errors stop that provider. The fallback is tried only if it is attested free.
  * No retries and no redirects: each provider is called at most once per run, at most ``OFFCUT_AI_MAX_ATTEMPTS`` (1 or 2)
    calls are made, and the transports refuse redirects.
  * Every provider call is reserved in a usage ledger BEFORE it is made (``FileUsageLedger``). The daily limit counts
    reservations, so failed, fallback and interrupted calls all count.
  * A live run needs the exact approval hash (``approval_hash``) of the complete resolved request and routing settings.

Fallback is used only for provider-side unavailability (quota, billing, model unavailable, transient server error,
timeout). It is never used for invalid input, a malformed or incomplete reply, a redirect, or a verification result.

Limitations (stated explicitly):
  * "Free" means the provider's documented free tier on an account the owner attests is free. If the attestation is
    wrong (for example a Gemini key whose project has billing linked), the provider may charge; this code cannot detect it.
  * Token estimates before a call are characters / 3. Recorded usage is what the provider reports.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from .ai_discovery import (PROMPT_VERSION_V3, AiDiscoveryError, ProposalRequest, estimate_tokens_in_v2, parse_reply_for, parse_reply_v2,
                           request_hash_v2)
from .models import MaterialIn

REGISTRY_PATH = Path(__file__).with_name("ai_free_tier.json")
PROVIDERS = ("gemini", "groq")
PROVIDER_ID = {"gemini": "google-gemini", "groq": "groq"}
KEY_VAR = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY"}
MODEL_VAR = {"gemini": "OFFCUT_AI_GEMINI_MODEL", "groq": "OFFCUT_AI_GROQ_MODEL"}
TIER_VAR = {"gemini": "OFFCUT_AI_GEMINI_ACCOUNT_TIER", "groq": "OFFCUT_AI_GROQ_ACCOUNT_TIER"}
MAX_OUTPUT_TOKENS_RANGE = (256, 16000)
DAILY_LIMIT_RANGE = (1, 50)
TIMEOUT_RANGE_S = (5.0, 300.0)
REQUEST_HEADROOM_TOKENS = 200       # kept free under a per-request token limit for message framing
APPROVAL_VERSION = "approval-v1"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

# Failure kinds a transport reports. Only the first five allow the fallback.
QUOTA, BILLING, MODEL_UNAVAILABLE, TRANSIENT, TIMEOUT = "QUOTA", "BILLING", "MODEL_UNAVAILABLE", "TRANSIENT", "TIMEOUT"
AUTH, INVALID_REQUEST, SDK_MISSING, REDIRECT_REFUSED = "AUTH", "INVALID_REQUEST", "SDK_MISSING", "REDIRECT_REFUSED"
FALLBACK_KINDS = frozenset({QUOTA, BILLING, MODEL_UNAVAILABLE, TRANSIENT, TIMEOUT})

# Free-tier decision codes (attestation, never verification)
FREE_TIER_ATTESTED = "FREE_TIER_ATTESTED"
NO_FREE_TIER_EVIDENCE = "NO_FREE_TIER_EVIDENCE"
FREE_TIER_EVIDENCE_EXPIRED = "FREE_TIER_EVIDENCE_EXPIRED"
ACCOUNT_TIER_NOT_ATTESTED = "ACCOUNT_TIER_NOT_ATTESTED"
FREE_ONLY_REJECTED = "FREE_ONLY_REJECTED"
COST_STATUS = "expected $0 if the owner's free-tier attestation is correct; not confirmed by the provider"


class ProviderFailure(Exception):
    """Raised by a transport. ``message`` never contains the key or the provider's raw body."""

    def __init__(self, kind: str, message: str, http_status: Optional[int] = None):
        super().__init__(f"{kind}: {message}")
        self.kind, self.message, self.http_status = kind, message, http_status


def classify_http(status: Optional[int], text: str = "") -> str:
    """Map a provider HTTP status (and short error text) to a failure kind. Pure, shared by both transports."""
    t = (text or "").lower()
    if status is not None and 300 <= status <= 399:
        return REDIRECT_REFUSED
    if status == 402 or "billing" in t or "payment" in t or "prepay" in t:
        return BILLING
    if status == 429 or "resource_exhausted" in t or "quota" in t or "rate limit" in t:
        return QUOTA
    if status in (401, 403) or "api_key_invalid" in t or "api key not valid" in t or "invalid api key" in t:
        return AUTH
    if status == 404 or "not found" in t or "model_not_found" in t or "decommissioned" in t:
        return MODEL_UNAVAILABLE
    if status in (408, 504):
        return TIMEOUT
    if status is not None and 500 <= status <= 599:
        return TRANSIENT
    return INVALID_REQUEST


@dataclass(frozen=True)
class ProviderReply:
    text: str
    tokens_in: int
    tokens_visible: int
    tokens_thinking: int
    finish_reason: str              # normalised: "STOP" when complete
    http_status: Optional[int] = 200


# A transport receives the provider-specific payload and the key, makes ONE attempt (no retry, no redirect), and returns
# a reply or raises ProviderFailure. The real ones are scripts/gemini_transport.py and scripts/groq_transport.py.
Transport = Callable[[Dict[str, Any], str], ProviderReply]


# --- evidence and policy -------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class FreeTierEvidence:
    provider: str
    model: str
    free_tier: bool
    checked_utc: str
    expires_utc: Optional[str]
    sources: tuple
    account_check: str
    max_request_tokens: Optional[int]

    def age_days(self, today: date) -> int:
        return (today - date.fromisoformat(self.checked_utc)).days


def load_registry(path: Path = REGISTRY_PATH) -> Dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    entries = {}
    for e in raw["models"]:
        entries[(e["provider"], e["model"])] = FreeTierEvidence(
            e["provider"], e["model"], bool(e["free_tier"]), e["checked_utc"], e.get("expires_utc"),
            tuple(s["url"] for s in e.get("evidence", [])), e.get("account_check", ""), e.get("max_request_tokens"))
    return {"max_age_days": int(raw["max_age_days"]), "entries": entries}


@dataclass(frozen=True)
class Eligibility:
    attested: bool                  # True only with current documented evidence AND the owner's attestation
    code: str
    reason: str
    evidence: Optional[FreeTierEvidence] = None


class FreeOnlyPolicy:
    """The single place that decides whether a provider/model may be called."""

    def __init__(self, registry: Mapping[str, Any], today: date):
        self.registry, self.today = registry, today

    def check(self, provider: str, model: str, account_tier: str) -> Eligibility:
        ev = self.registry["entries"].get((PROVIDER_ID[provider], model))
        if ev is None:
            return Eligibility(False, NO_FREE_TIER_EVIDENCE, f"{model} has no free-tier evidence on record; it is not called.")
        if not ev.free_tier:
            return Eligibility(False, FREE_ONLY_REJECTED, f"{model} is recorded as having no free tier; free-only refuses it.", ev)
        if not ev.expires_utc:
            return Eligibility(False, FREE_TIER_EVIDENCE_EXPIRED, f"the free-tier evidence for {model} has no expiry date; "
                               "add expires_utc after re-checking the provider's pricing page.", ev)
        age = ev.age_days(self.today)
        if self.today > date.fromisoformat(ev.expires_utc) or age < 0 or age > self.registry["max_age_days"]:
            return Eligibility(False, FREE_TIER_EVIDENCE_EXPIRED,
                               f"the free-tier evidence for {model} (checked {ev.checked_utc}, expires {ev.expires_utc}) is not "
                               f"current; re-check the provider's pricing page and update ai_free_tier.json before calling it.", ev)
        if account_tier != "free":
            return Eligibility(False, ACCOUNT_TIER_NOT_ATTESTED,
                               f"the owner has not attested a free account ({TIER_VAR[provider]}=free); first confirm: {ev.account_check}", ev)
        return Eligibility(True, FREE_TIER_ATTESTED,
                           f"documented free tier (evidence checked {ev.checked_utc}, expires {ev.expires_utc}); account tier "
                           f"attested free by the owner, not confirmed by the provider", ev)


# --- providers -----------------------------------------------------------------------------------------------------

_GROQ_UNSUPPORTED = ("minItems", "maxItems")


def _strict_groq(schema: Any) -> Any:
    """Groq strict mode: additionalProperties false on every object (every property is already required), and no array
    bounds, which Groq's strict schema subset does not list. The bounds stay enforced locally by ``parse_reply_v2``
    (exactly one concept) and by the flat-sheet/2 model (points are 2 numbers)."""
    if isinstance(schema, dict):
        out = {k: _strict_groq(v) for k, v in schema.items() if k not in _GROQ_UNSUPPORTED}
        if out.get("type") == "object":
            out["additionalProperties"] = False
        return out
    if isinstance(schema, list):
        return [_strict_groq(v) for v in schema]
    return schema


@dataclass
class Provider:
    provider_name: str              # "gemini" | "groq"
    model_id: str
    api_key: str = field(repr=False)
    max_output_tokens: int
    timeout_s: float
    eligibility: Eligibility
    transport: Optional[Transport] = field(default=None, repr=False)
    usage_metadata: Optional[Dict[str, Any]] = None

    @property
    def is_free_tier_attested(self) -> bool:
        return self.eligibility.attested

    def reasoning_setting(self) -> str:   # pragma: no cover - overridden
        return ""

    def output_cap(self, req: ProposalRequest) -> int:
        """The output cap actually sent: the configured cap, lowered to fit a per-request token limit if the free tier has one."""
        cap = self.max_output_tokens
        limit = self.eligibility.evidence.max_request_tokens if self.eligibility.evidence else None
        if limit:
            cap = min(cap, limit - estimate_tokens_in_v2(req) - REQUEST_HEADROOM_TOKENS)
        return cap

    def payload(self, req: ProposalRequest) -> Dict[str, Any]:   # pragma: no cover - overridden
        raise NotImplementedError

    def generate_proposal(self, req: ProposalRequest) -> ProviderReply:
        if not self.is_free_tier_attested:
            raise AiDiscoveryError(self.eligibility.code, self.eligibility.reason)
        if self.transport is None:
            raise AiDiscoveryError("NO_TRANSPORT", f"no transport is configured for {self.provider_name}")
        reply = self.transport(self.payload(req), self.api_key)
        self.usage_metadata = {"tokens_in": reply.tokens_in, "tokens_visible": reply.tokens_visible,
                               "tokens_thinking": reply.tokens_thinking}
        return reply


@dataclass
class GeminiProvider(Provider):
    thinking_level: str = "low"

    def reasoning_setting(self) -> str:
        return f"thinking_level={self.thinking_level}"

    def payload(self, req: ProposalRequest) -> Dict[str, Any]:
        return {"model": self.model_id, "system": req.system, "user": req.user, "response_json_schema": req.response_schema,
                "max_output_tokens": self.output_cap(req), "thinking_level": self.thinking_level, "timeout_s": self.timeout_s}


@dataclass
class GroqProvider(Provider):
    reasoning_effort: str = "low"

    def reasoning_setting(self) -> str:
        return f"reasoning_effort={self.reasoning_effort or 'not sent'}"

    def payload(self, req: ProposalRequest) -> Dict[str, Any]:
        body = {"model": self.model_id,
                "messages": [{"role": "system", "content": req.system}, {"role": "user", "content": req.user}],
                "response_format": {"type": "json_schema", "json_schema": {"name": "offcut_concepts", "strict": True,
                                                                           "schema": _strict_groq(req.response_schema)}},
                "max_completion_tokens": self.output_cap(req), "stream": False, "n": 1, "include_reasoning": False}
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        return {"body": body, "timeout_s": self.timeout_s}


# --- configuration -------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class RouterConfig:
    primary: str
    fallback: Optional[str]
    max_attempts: int
    max_output_tokens: int
    daily_request_limit: int
    timeout_s: float
    models: Dict[str, str]
    keys: Dict[str, str] = field(repr=False)
    account_tiers: Dict[str, str]
    thinking_level: str
    reasoning_effort: str

    def __repr__(self) -> str:      # keys are never shown
        return (f"RouterConfig(primary={self.primary}, fallback={self.fallback}, models={self.models}, max_attempts={self.max_attempts}, "
                f"max_output_tokens={self.max_output_tokens}, daily_request_limit={self.daily_request_limit}, timeout_s={self.timeout_s}, "
                f"keys={ {p: ('set' if self.keys.get(p) else 'missing') for p in self.keys} })")

    @staticmethod
    def from_env(env: Mapping[str, str]) -> "RouterConfig":
        def need(name: str) -> str:
            v = (env.get(name) or "").strip()
            if not v:
                raise AiDiscoveryError("AI_NOT_CONFIGURED", f"{name} is not set.")
            return v

        def integer(name: str, lo: int, hi: int) -> int:
            v = need(name)
            if not v.isdigit() or not lo <= int(v) <= hi:
                raise AiDiscoveryError("AI_NOT_CONFIGURED", f"{name} must be a whole number from {lo} to {hi}.")
            return int(v)

        if (env.get("OFFCUT_AI_FREE_ONLY") or "").strip().lower() != "true":
            raise AiDiscoveryError("FREE_ONLY_REQUIRED", "OFFCUT_AI_FREE_ONLY must be 'true'. Offcut has no paid AI mode.")
        primary = need("OFFCUT_AI_PROVIDER").lower()
        if primary not in PROVIDERS:
            raise AiDiscoveryError("AI_NOT_CONFIGURED", f"OFFCUT_AI_PROVIDER must be one of {', '.join(PROVIDERS)}.")
        fallback = (env.get("OFFCUT_AI_FALLBACK_PROVIDER") or "").strip().lower() or None
        if fallback is not None and (fallback not in PROVIDERS or fallback == primary):
            raise AiDiscoveryError("AI_NOT_CONFIGURED", "OFFCUT_AI_FALLBACK_PROVIDER must be the other provider, or empty.")
        used = [p for p in (primary, fallback) if p]
        models = {p: need(MODEL_VAR[p]) for p in used}
        keys = {p: (env.get(KEY_VAR[p]) or "").strip() for p in used}
        if not keys[primary]:
            raise AiDiscoveryError("MISSING_KEY", f"{KEY_VAR[primary]} is not set for the primary provider.")
        thinking = (env.get("OFFCUT_AI_GEMINI_THINKING_LEVEL") or "low").strip().lower()
        if thinking not in ("low", "medium", "high"):
            raise AiDiscoveryError("AI_NOT_CONFIGURED", "OFFCUT_AI_GEMINI_THINKING_LEVEL must be low, medium or high.")
        effort = (env.get("OFFCUT_AI_GROQ_REASONING_EFFORT") or "low").strip().lower()
        if effort not in ("low", "medium", "high", "none"):
            raise AiDiscoveryError("AI_NOT_CONFIGURED", "OFFCUT_AI_GROQ_REASONING_EFFORT must be none, low, medium or high.")
        raw_timeout = (env.get("OFFCUT_AI_TIMEOUT_S") or "90").strip()
        try:
            timeout = float(raw_timeout)
        except ValueError:
            timeout = math.nan
        if not (math.isfinite(timeout) and TIMEOUT_RANGE_S[0] <= timeout <= TIMEOUT_RANGE_S[1]):
            raise AiDiscoveryError("AI_NOT_CONFIGURED", f"OFFCUT_AI_TIMEOUT_S must be a number of seconds from "
                                                        f"{TIMEOUT_RANGE_S[0]:g} to {TIMEOUT_RANGE_S[1]:g}.")
        return RouterConfig(
            primary=primary, fallback=fallback, max_attempts=integer("OFFCUT_AI_MAX_ATTEMPTS", 1, 2),
            max_output_tokens=integer("OFFCUT_AI_MAX_OUTPUT_TOKENS", *MAX_OUTPUT_TOKENS_RANGE),
            daily_request_limit=integer("OFFCUT_AI_DAILY_REQUEST_LIMIT", *DAILY_LIMIT_RANGE), timeout_s=timeout,
            models=models, keys=keys, account_tiers={p: (env.get(TIER_VAR[p]) or "").strip().lower() for p in used},
            thinking_level=thinking, reasoning_effort="" if effort == "none" else effort)


def build_providers(cfg: RouterConfig, policy: FreeOnlyPolicy, transports: Mapping[str, Transport]) -> List[Provider]:
    out: List[Provider] = []
    for p in [cfg.primary] + ([cfg.fallback] if cfg.fallback else []):
        elig = policy.check(p, cfg.models[p], cfg.account_tiers.get(p, ""))
        if elig.attested and not cfg.keys.get(p):
            elig = Eligibility(False, "MISSING_KEY", f"{KEY_VAR[p]} is not set, so {p} cannot be used.", elig.evidence)
        common = dict(provider_name=p, model_id=cfg.models[p], api_key=cfg.keys.get(p, ""), max_output_tokens=cfg.max_output_tokens,
                      timeout_s=cfg.timeout_s, eligibility=elig, transport=transports.get(p))
        out.append(GeminiProvider(**common, thinking_level=cfg.thinking_level) if p == "gemini"
                   else GroqProvider(**common, reasoning_effort=cfg.reasoning_effort))
    return out


# --- approval ------------------------------------------------------------------------------------------------------

def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def approval_document(req: ProposalRequest, providers: Sequence[Provider], max_attempts: int) -> Dict[str, Any]:
    """Everything an approval binds: the request hash and, for every provider in route order, its model and the exact
    payload it would be sent (prompt, schema, output cap, reasoning setting, timeout). Holds no key."""
    return {"version": APPROVAL_VERSION, "request_sha256": request_hash_v2(req), "prompt_version": req.prompt_version,
            "inventory_ids": list(req.inventory_ids), "max_attempts": max_attempts,
            "route": [{"provider": PROVIDER_ID[p.provider_name], "model": p.model_id, "reasoning": p.reasoning_setting(),
                       "output_cap_sent": p.output_cap(req), "timeout_s": p.timeout_s, "payload": p.payload(req)} for p in providers]}


def approval_hash(req: ProposalRequest, providers: Sequence[Provider], max_attempts: int) -> str:
    return hashlib.sha256(_canonical(approval_document(req, providers, max_attempts))).hexdigest()


def check_approval(given: Optional[str], expected: str) -> None:
    """Exact, full-length, constant-time. Raises ``APPROVAL_REQUIRED`` or ``APPROVAL_MISMATCH``."""
    if not isinstance(given, str) or not _SHA256_RE.fullmatch(given):
        raise AiDiscoveryError("APPROVAL_REQUIRED", "a live run needs the full 64-character lowercase approval sha256 "
                                                    "printed by the dry run; prefixes are not accepted.")
    if not hmac.compare_digest(given.encode("ascii"), expected.encode("ascii")):
        raise AiDiscoveryError("APPROVAL_MISMATCH", "the approval does not match this exact request and routing; "
                                                    "run the dry run again and approve the new hash.")


# --- usage ledger --------------------------------------------------------------------------------------------------

DEFAULT_LEDGER_PATH = Path(__file__).resolve().parents[2] / ".offcut-private" / "ai-usage.jsonl"


class FileUsageLedger:
    """Append-only JSON lines at one fixed path, independent of any output directory. A reservation is written and
    flushed to disk BEFORE a provider call, so a call counts even if the process dies during or after it."""

    def __init__(self, path: Path = DEFAULT_LEDGER_PATH):
        self.path = path

    def _append(self, entry: Dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(entry, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def entries(self) -> List[Dict[str, Any]]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                out.append({"event": "unreadable"})       # a torn line still counts as a possible call
        return out

    def calls_on(self, day: str) -> int:
        """Reservations made on ``day`` (YYYY-MM-DD, UTC). Settled or not: an interrupted call still counts. An
        unreadable line counts too, so damage to the ledger can only lower the remaining allowance."""
        return sum(1 for e in self.entries()
                   if e.get("event") == "unreadable" or (e.get("event") == "reserved" and str(e.get("utc", "")).startswith(day)))

    def reserve(self, utc: str, provider: str, model: str, request_sha256: str) -> str:
        rid = uuid.uuid4().hex
        self._append({"event": "reserved", "id": rid, "utc": utc, "provider": provider, "model": model,
                      "request_sha256": request_sha256})
        return rid

    def settle(self, rid: str, utc: str, status: str) -> None:
        self._append({"event": "settled", "id": rid, "utc": utc, "status": status})


# --- routing -------------------------------------------------------------------------------------------------------

def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class ProviderRouter:
    providers: List[Provider]
    max_attempts: int
    daily_request_limit: int
    ledger: Any                     # FileUsageLedger or anything with calls_on / reserve / settle
    clock: Callable[[], float] = time.monotonic
    now: Callable[[], str] = _utc_now

    def run(self, req: ProposalRequest, verify: Callable[[Dict[str, Any]], Dict[str, Any]], approval: Optional[str]) -> Dict[str, Any]:
        """At most ``max_attempts`` provider calls, each provider at most once, each reserved before it is made.
        Refuses to start unless ``approval`` is the exact approval hash of this request and routing."""
        check_approval(approval, approval_hash(req, self.providers, self.max_attempts))
        attempts: List[Dict[str, Any]] = []
        started = self.now()
        record: Dict[str, Any] = {
            "prompt_version": req.prompt_version, "request_sha256": request_hash_v2(req),
            "approval_sha256": approval, "started_utc": started, "estimated_tokens_in": estimate_tokens_in_v2(req),
            "inventory_ids": list(req.inventory_ids), "free_only": True, "attempts": attempts, "generated_by": None,
            "outcome": None, "rejection": None, "concept": None, "verification": None}
        day = started[:10]
        calls = 0
        for prov in self.providers:
            base = {"provider": PROVIDER_ID[prov.provider_name], "model": prov.model_id,
                    "free_tier": {"code": prov.eligibility.code, "reason": prov.eligibility.reason,
                                  "evidence_checked_utc": prov.eligibility.evidence.checked_utc if prov.eligibility.evidence else None,
                                  "evidence_expires_utc": prov.eligibility.evidence.expires_utc if prov.eligibility.evidence else None,
                                  "evidence_sources": list(prov.eligibility.evidence.sources) if prov.eligibility.evidence else []}}
            if not prov.is_free_tier_attested:
                attempts.append({**base, "status": "not_called", "error_kind": prov.eligibility.code})
                continue
            if calls >= self.max_attempts:
                attempts.append({**base, "status": "not_called", "error_kind": "MAX_ATTEMPTS"})
                break
            if self.ledger.calls_on(day) >= self.daily_request_limit:
                attempts.append({**base, "status": "not_called", "error_kind": "DAILY_LIMIT"})
                break
            if prov.output_cap(req) < 1000:
                attempts.append({**base, "status": "not_called", "error_kind": "REQUEST_TOO_LARGE_FOR_FREE_LIMIT"})
                continue
            calls += 1
            rid = self.ledger.reserve(self.now(), base["provider"], prov.model_id, record["request_sha256"])
            t0 = self.clock()
            try:
                reply = prov.generate_proposal(req)
            except ProviderFailure as e:
                self.ledger.settle(rid, self.now(), f"failed:{e.kind}")
                attempts.append({**base, "status": "failed", "reservation": rid, "error_kind": e.kind, "http_status": e.http_status,
                                 "message": e.message[:200], "latency_ms": round((self.clock() - t0) * 1000)})
                if e.kind in FALLBACK_KINDS:
                    continue
                return self._finish(record, "PROVIDER_ERROR", {"code": e.kind, "message": e.message[:200]})
            except AiDiscoveryError as e:
                self.ledger.settle(rid, self.now(), f"failed:{e.code}")
                attempts.append({**base, "status": "failed", "reservation": rid, "error_kind": e.code, "message": e.message[:200],
                                 "latency_ms": round((self.clock() - t0) * 1000)})
                return self._finish(record, "PROVIDER_ERROR", {"code": e.code, "message": e.message[:200]})
            except Exception:                                   # never leak provider internals or the key
                self.ledger.settle(rid, self.now(), "failed:PROVIDER_ERROR")
                attempts.append({**base, "status": "failed", "reservation": rid, "error_kind": "PROVIDER_ERROR",
                                 "latency_ms": round((self.clock() - t0) * 1000)})
                return self._finish(record, "PROVIDER_ERROR", {"code": "PROVIDER_ERROR", "message": "the provider call failed"})
            self.ledger.settle(rid, self.now(), "replied")
            attempt = {**base, "status": "replied", "reservation": rid, "http_status": reply.http_status,
                       "finish_reason": reply.finish_reason, "latency_ms": round((self.clock() - t0) * 1000),
                       "max_output_tokens_sent": prov.output_cap(req),
                       "usage": {"tokens_in": reply.tokens_in, "tokens_visible": reply.tokens_visible,
                                 "tokens_thinking": reply.tokens_thinking},
                       "response_sha256": hashlib.sha256(reply.text.encode("utf-8")).hexdigest(), "cost_status": COST_STATUS}
            attempts.append(attempt)
            record["generated_by"] = {"provider": base["provider"], "model": prov.model_id}
            record["response_text"] = reply.text
            if reply.finish_reason.upper() != "STOP":
                return self._finish(record, "REPLY_INCOMPLETE", {"code": "REPLY_INCOMPLETE",
                                    "message": f"the provider stopped with '{reply.finish_reason[:40]}', so the reply was not used"})
            if req.prompt_version == PROMPT_VERSION_V3:
                return self._judge_many(record, req, reply.text, verify)
            try:
                concept = parse_reply_v2(reply.text, req.inventory_ids)
            except AiDiscoveryError as e:
                return self._finish(record, "REPLY_REJECTED", {"code": e.code, "message": e.message})
            record["concept"] = concept
            try:
                v = verify(concept["proposal"])
            except Exception as e:                              # the verifier failed; nothing is accepted
                return self._finish(record, "VERIFIER_ERROR", {"code": "VERIFIER_ERROR",
                                    "message": f"the verification pipeline raised {type(e).__name__}; the proposal is not accepted"})
            record["verification"] = v
            ok = v.get("status") == "verified" and v.get("stage") in ("layout_verified", "joints_verified")
            return self._finish(record, "VERIFIED" if ok else "REJECTED_BY_VERIFIER", None if ok else {
                "code": "VERIFICATION_REJECTED", "stage": v.get("stage"), "failed_at": v.get("failed_at"), "first_error": v.get("first_error")})
        kinds = [a["error_kind"] for a in attempts]
        if any(k == "DAILY_LIMIT" for k in kinds):
            return self._finish(record, "DAILY_LIMIT", {"code": "DAILY_LIMIT", "message": "the daily request limit is reached"})
        called = [a for a in attempts if a["status"] == "failed"]
        if called and all(a["error_kind"] in (QUOTA, BILLING) for a in called):
            return self._finish(record, "FREE_QUOTA_EXHAUSTED", {"code": "FREE_QUOTA_EXHAUSTED",
                                "message": "every free provider that was tried refused for quota or billing; nothing paid was tried"})
        return self._finish(record, "FREE_TIER_UNAVAILABLE", {"code": "FREE_TIER_UNAVAILABLE",
                            "message": "no free-tier-attested provider could produce a reply; nothing paid was tried"})

    def _judge_many(self, record: Dict[str, Any], req: ProposalRequest, text: str,
                    verify: Callable[[Dict[str, Any]], Dict[str, Any]]) -> Dict[str, Any]:
        """discover-v3: parse up to ``req.max_concepts`` concepts and verify each one on its own. The run is VERIFIED when at
        least one concept reached a verified rung, NO_CANDIDATES when the model gave none and said why, and otherwise
        REJECTED_BY_VERIFIER. ``record["concepts"]`` holds every concept with its own verdict; ``concept`` stays empty."""
        record["max_concepts"] = req.max_concepts
        try:
            parsed = parse_reply_for(req, text)
        except AiDiscoveryError as e:
            return self._finish(record, "REPLY_REJECTED", {"code": e.code, "message": e.message})
        if not parsed["concepts"]:
            record["no_result_reason"] = parsed["no_result_reason"]
            return self._finish(record, "NO_CANDIDATES", {"code": "NO_CANDIDATES", "message": parsed["no_result_reason"]})
        judged = []
        for c in parsed["concepts"]:
            try:
                v = verify(c["proposal"])
            except Exception as e:                              # the verifier failed; nothing is accepted
                record["concepts"] = [{"concept": x, "verification": None} for x in parsed["concepts"]]
                return self._finish(record, "VERIFIER_ERROR", {"code": "VERIFIER_ERROR",
                                    "message": f"the verification pipeline raised {type(e).__name__}; no proposal is accepted"})
            judged.append({"concept": c, "verification": v})
        record["concepts"] = judged
        ok = [j for j in judged if j["verification"].get("status") == "verified"
              and j["verification"].get("stage") in ("layout_verified", "joints_verified")]
        if ok:
            return self._finish(record, "VERIFIED", None)
        first = judged[0]["verification"]
        return self._finish(record, "REJECTED_BY_VERIFIER", {
            "code": "VERIFICATION_REJECTED", "stage": first.get("stage"), "failed_at": first.get("failed_at"),
            "first_error": first.get("first_error"), "message": f"none of the {len(judged)} concept(s) passed the engine"})
    def _finish(self, record: Dict[str, Any], outcome: str, rejection: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        record["outcome"], record["rejection"], record["finished_utc"] = outcome, rejection, self.now()
        record["provider_calls"] = sum(1 for a in record["attempts"] if a["status"] in ("replied", "failed"))
        return record


def router_record_document(result: Mapping[str, Any], materials: Sequence[MaterialIn], req: ProposalRequest) -> Dict[str, Any]:
    """The file written for a router run. The inventory keeps ids and measurements only: scrap names are dropped (they
    are never sent to a provider either). No key is part of any input to this function."""
    return {"record": dict(result),
            "inventory": [m.model_dump(mode="json", exclude={"name"}) for m in materials],
            "request": {"system": req.system, "user": req.user, "response_schema": req.response_schema},
            "label": "recorded, not live: one real router run, replayed from this file"}
