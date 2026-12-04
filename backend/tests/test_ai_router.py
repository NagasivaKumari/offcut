"""
Free-only AI routing (discover-v2): Gemini primary, Groq fallback, and the deterministic verifier as the only judge.

No network and no SDK. Each transport is a hand-written function defined here and passed explicitly; it returns real reply
strings, which go through the real parser and then through the real ``evaluate_one`` pipeline on the real L-shaped demo
scrap. Nothing here consumes provider quota.
"""
from __future__ import annotations

import ast
import copy
import json
import sys
from datetime import date
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication")]

import offcut.ai_providers as R                                      # noqa: E402
from offcut.ai_discovery import (CONCEPT_KEYS, AiDiscoveryError, PROMPT_VERSION_V2, SYSTEM_PROMPT, SYSTEM_PROMPT_V2,  # noqa: E402
                                 build_request_v2, parse_reply_v2, request_hash_v2)
from offcut.models import MaterialIn, PlanSettings                   # noqa: E402
from offcut.proposal_eval import ProposalContext, evaluate_one       # noqa: E402
from offcut.stock_groups import stock_class_id                       # noqa: E402

TODAY = date(2026, 12, 4)
GEM_KEY, GROQ_KEY = "gem-key-DO-NOT-LEAK-111", "groq-key-DO-NOT-LEAK-222"
SC = stock_class_id("corrugated_cardboard", 4.0)
L = [[0, 0], [420, 0], [420, 150], [200, 150], [200, 297], [0, 297]]
HOLE = [[30, 30], [60, 30], [60, 60], [30, 60]]
DAMAGE = [[380, 0], [420, 0], [420, 30], [380, 30]]
DIVIDER = json.loads((_ROOT / "prototype" / "pen-brush-divider" / "proposal.json").read_text(encoding="utf-8"))

ENV = {"OFFCUT_AI_FREE_ONLY": "true", "OFFCUT_AI_PROVIDER": "gemini", "OFFCUT_AI_FALLBACK_PROVIDER": "groq",
       "OFFCUT_AI_GEMINI_MODEL": "gemini-free", "OFFCUT_AI_GROQ_MODEL": "groq-free", "GEMINI_API_KEY": GEM_KEY,
       "GROQ_API_KEY": GROQ_KEY, "OFFCUT_AI_GEMINI_ACCOUNT_TIER": "free", "OFFCUT_AI_GROQ_ACCOUNT_TIER": "free",
       "OFFCUT_AI_MAX_ATTEMPTS": "2", "OFFCUT_AI_MAX_OUTPUT_TOKENS": "8000", "OFFCUT_AI_DAILY_REQUEST_LIMIT": "5"}


def ev(provider, model, free=True, checked="2026-12-01", limit=None, expires="2026-12-31"):
    return R.FreeTierEvidence(provider, model, free, checked, expires, ("https://example.invalid/pricing",), "check the console", limit)


REGISTRY = {"max_age_days": 30, "entries": {
    ("google-gemini", "gemini-free"): ev("google-gemini", "gemini-free"),
    ("groq", "groq-free"): ev("groq", "groq-free", limit=8000),
    ("google-gemini", "gemini-paid"): ev("google-gemini", "gemini-paid", free=False),
    ("groq", "groq-old"): ev("groq", "groq-old", checked="2026-09-01"),
}}


def inventory():
    return [MaterialIn(id="demo-L", name="Moving-box offcut, private name", category="corrugated_cardboard", length_mm=420,
                       width_mm=297, thickness_mm=4.0, quantity=1, outline_mm=L, damaged_mm=[HOLE, DAMAGE], flute_dir="length")]


def concept(proposal):
    return {"title": "Pen divider", "intended_use": "split a pot", "why_useful": "uses the large lobe",
            "inventory_pieces_used": ["demo-L"], "proposal": proposal, "utilization_note": "two strips",
            "remnants_note": "most of the L remains", "assumptions": ["thickness as typed"], "risks": ["slot fit untested"]}


def good_proposal():
    p = copy.deepcopy(DIVIDER)
    p["stock_group"] = SC
    return p


def reply_text(proposal=None, concepts=None):
    return json.dumps({"concepts": concepts if concepts is not None else [concept(proposal or good_proposal())]})


class Calls:
    """Counts calls per provider; each provider answers from its own script of outcomes."""

    def __init__(self, gemini=None, groq=None):
        self.script = {"gemini": list(gemini or []), "groq": list(groq or [])}
        self.count = {"gemini": 0, "groq": 0}
        self.keys = []
        self.payloads = {}

    def transport(self, name):
        def call(payload, api_key):
            self.count[name] += 1
            self.keys.append(api_key)
            self.payloads[name] = payload
            item = self.script[name].pop(0)
            if isinstance(item, BaseException):       # includes KeyboardInterrupt, to simulate an interrupted run
                raise item
            return item
        return call

    def transports(self):
        return {"gemini": self.transport("gemini"), "groq": self.transport("groq")}


def ok(text=None, finish="STOP"):
    return R.ProviderReply(text=text if text is not None else reply_text(), tokens_in=900, tokens_visible=1500,
                           tokens_thinking=300, finish_reason=finish)


def verify_with(materials):
    from offcut.api import _detail
    ctx = ProposalContext(materials, PlanSettings(), None)

    def verify(proposal):
        e = evaluate_one(0, proposal, ctx, _detail)
        err = next((f for f in e["findings"] if f["severity"] == "error"), None)
        return {"status": e["status"], "stage": e["verification"]["stage"], "label": e["verification"]["label"],
                "failed_at": e.get("failed_at"), "first_error": err and {"check": err["check"], "code": err["code"]}}
    return verify


class Ledger:
    """In-memory usage ledger for the router tests (the file ledger has its own tests below)."""

    def __init__(self, reserved_today=0):
        self.events = [{"event": "reserved", "id": f"old{i}", "utc": "2026-12-04T08:00:00Z"} for i in range(reserved_today)]

    def calls_on(self, day):
        return sum(1 for e in self.events if e["event"] == "reserved" and e["utc"].startswith(day))

    def reserve(self, utc, provider, model, request_sha256):
        rid = f"r{len(self.events)}"
        self.events.append({"event": "reserved", "id": rid, "utc": utc, "provider": provider, "model": model})
        return rid

    def settle(self, rid, utc, status):
        self.events.append({"event": "settled", "id": rid, "utc": utc, "status": status})


def router_for(calls, env=None, registry=REGISTRY, ledger=None, today=TODAY):
    cfg = R.RouterConfig.from_env({**ENV, **(env or {})})
    providers = R.build_providers(cfg, R.FreeOnlyPolicy(registry, today), calls.transports())
    return R.ProviderRouter(providers, cfg.max_attempts, cfg.daily_request_limit, ledger if ledger is not None else Ledger(),
                            now=lambda: "2026-12-04T11:00:00Z")


def run(calls, env=None, registry=REGISTRY, calls_today=0, materials=None, ledger=None, verify=None):
    mats = materials or inventory()
    router = router_for(calls, env, registry, ledger if ledger is not None else Ledger(calls_today))
    req = build_request_v2(mats)
    return router.run(req, verify or verify_with(mats), R.approval_hash(req, router.providers, router.max_attempts))


# --- routing --------------------------------------------------------------------------------------------------------

def test_gemini_primary_success_is_verified_by_the_pipeline_and_groq_is_not_called():
    c = Calls(gemini=[ok()])
    r = run(c)
    assert r["outcome"] == "VERIFIED"
    assert r["generated_by"] == {"provider": "google-gemini", "model": "gemini-free"}
    assert r["verification"]["stage"] in ("layout_verified", "joints_verified")
    assert c.count == {"gemini": 1, "groq": 0}
    a = r["attempts"][0]
    assert a["usage"] == {"tokens_in": 900, "tokens_visible": 1500, "tokens_thinking": 300}
    assert a["cost_status"] == R.COST_STATUS and "not confirmed by the provider" in a["cost_status"] and "latency_ms" in a and a["finish_reason"] == "STOP"


def test_gemini_quota_exhaustion_falls_back_to_groq_and_the_record_says_groq_generated_it():
    c = Calls(gemini=[R.ProviderFailure(R.QUOTA, "RESOURCE_EXHAUSTED", 429)], groq=[ok()])
    r = run(c)
    assert r["outcome"] == "VERIFIED"
    assert r["generated_by"]["provider"] == "groq"
    assert [a["status"] for a in r["attempts"]] == ["failed", "replied"]
    assert r["attempts"][0]["error_kind"] == "QUOTA" and r["provider_calls"] == 2


@pytest.mark.parametrize("kind", [R.TRANSIENT, R.TIMEOUT, R.MODEL_UNAVAILABLE, R.BILLING])
def test_provider_side_unavailability_falls_back_once(kind):
    c = Calls(gemini=[R.ProviderFailure(kind, "x", 503)], groq=[ok()])
    r = run(c)
    assert r["outcome"] == "VERIFIED" and r["generated_by"]["provider"] == "groq"
    assert c.count == {"gemini": 1, "groq": 1}


def test_both_providers_unavailable_returns_free_tier_unavailable_and_nothing_paid_is_tried():
    c = Calls(gemini=[R.ProviderFailure(R.TRANSIENT, "500", 500)], groq=[R.ProviderFailure(R.TIMEOUT, "slow")])
    r = run(c)
    assert r["outcome"] == "FREE_TIER_UNAVAILABLE" and "nothing paid" in r["rejection"]["message"]
    assert r["generated_by"] is None and r["concept"] is None


def test_quota_on_both_including_groq_returns_free_quota_exhausted():
    c = Calls(gemini=[R.ProviderFailure(R.QUOTA, "429", 429)], groq=[R.ProviderFailure(R.QUOTA, "429", 429)])
    r = run(c)
    assert r["outcome"] == "FREE_QUOTA_EXHAUSTED"
    assert c.count == {"gemini": 1, "groq": 1}


def test_groq_as_primary_with_quota_exhausted_and_no_fallback():
    c = Calls(groq=[R.ProviderFailure(R.QUOTA, "429", 429)])
    r = run(c, env={"OFFCUT_AI_PROVIDER": "groq", "OFFCUT_AI_FALLBACK_PROVIDER": ""})
    assert r["outcome"] == "FREE_QUOTA_EXHAUSTED" and c.count["groq"] == 1


# --- free-only policy -----------------------------------------------------------------------------------------------

def test_a_paid_model_is_refused_by_free_only_and_never_called():
    c = Calls(gemini=[ok()], groq=[R.ProviderFailure(R.QUOTA, "429", 429)])
    r = run(c, env={"OFFCUT_AI_GEMINI_MODEL": "gemini-paid"})
    assert r["attempts"][0]["status"] == "not_called" and r["attempts"][0]["error_kind"] == "FREE_ONLY_REJECTED"
    assert c.count["gemini"] == 0


def test_an_unknown_model_is_unverified_and_never_called():
    c = Calls(groq=[ok()])
    r = run(c, env={"OFFCUT_AI_GEMINI_MODEL": "gemini-something-new"})
    assert r["attempts"][0]["error_kind"] == R.NO_FREE_TIER_EVIDENCE and c.count["gemini"] == 0
    assert r["generated_by"]["provider"] == "groq"


def test_no_provider_is_called_when_the_account_tier_is_not_attested():
    c = Calls(gemini=[ok()], groq=[ok()])
    r = run(c, env={"OFFCUT_AI_GEMINI_ACCOUNT_TIER": "", "OFFCUT_AI_GROQ_ACCOUNT_TIER": "paid"})
    assert c.count == {"gemini": 0, "groq": 0}
    assert r["outcome"] == "FREE_TIER_UNAVAILABLE" and r["provider_calls"] == 0


def test_stale_evidence_blocks_the_call_until_it_is_rechecked():
    c = Calls(gemini=[R.ProviderFailure(R.QUOTA, "429", 429)], groq=[ok()])
    r = run(c, env={"OFFCUT_AI_GROQ_MODEL": "groq-old"})
    assert r["attempts"][1]["error_kind"] == R.FREE_TIER_EVIDENCE_EXPIRED and "re-check" in r["attempts"][1]["free_tier"]["reason"]
    assert c.count["groq"] == 0 and r["outcome"] == "FREE_QUOTA_EXHAUSTED"


@pytest.mark.parametrize("value", ["false", "", "TRUE-ish", "0"])
def test_free_only_must_be_true(value):
    with pytest.raises(AiDiscoveryError) as e:
        R.RouterConfig.from_env({**ENV, "OFFCUT_AI_FREE_ONLY": value})
    assert e.value.code == "FREE_ONLY_REQUIRED"


def test_a_missing_primary_key_is_a_configuration_error():
    with pytest.raises(AiDiscoveryError) as e:
        R.RouterConfig.from_env({**ENV, "GEMINI_API_KEY": ""})
    assert e.value.code == "MISSING_KEY"


def test_a_missing_fallback_key_disables_the_fallback_without_calling_it():
    c = Calls(gemini=[R.ProviderFailure(R.QUOTA, "429", 429)], groq=[ok()])
    r = run(c, env={"GROQ_API_KEY": ""})
    assert r["attempts"][1]["error_kind"] == "MISSING_KEY" and c.count["groq"] == 0


@pytest.mark.parametrize("bad", [{"OFFCUT_AI_MAX_ATTEMPTS": "3"}, {"OFFCUT_AI_MAX_ATTEMPTS": "0"},
                                 {"OFFCUT_AI_MAX_OUTPUT_TOKENS": "99999"}, {"OFFCUT_AI_DAILY_REQUEST_LIMIT": "0"},
                                 {"OFFCUT_AI_PROVIDER": "bedrock"}, {"OFFCUT_AI_FALLBACK_PROVIDER": "gemini"},
                                 {"OFFCUT_AI_GEMINI_MODEL": ""}, {"OFFCUT_AI_GEMINI_THINKING_LEVEL": "minimal"}])
def test_unreasonable_or_missing_settings_are_refused_at_startup(bad):
    with pytest.raises(AiDiscoveryError):
        R.RouterConfig.from_env({**ENV, **bad})


# --- replies and verification ---------------------------------------------------------------------------------------

def test_malformed_json_is_rejected_and_does_not_trigger_the_fallback():
    c = Calls(gemini=[ok(text="```json\n{\"concepts\": []}\n```")], groq=[ok()])
    r = run(c)
    assert r["outcome"] == "REPLY_REJECTED" and c.count["groq"] == 0


def test_a_truncated_reply_is_not_used_and_does_not_trigger_the_fallback():
    c = Calls(gemini=[ok(text=reply_text()[:400], finish="MAX_TOKENS")], groq=[ok()])
    r = run(c)
    assert r["outcome"] == "REPLY_INCOMPLETE" and r["concept"] is None and c.count["groq"] == 0


def test_an_incomplete_proposal_is_rejected_by_the_pipeline_not_accepted():
    p = good_proposal()
    del p["parts"]
    r = run(Calls(gemini=[ok(text=reply_text(p))]))
    assert r["outcome"] == "REJECTED_BY_VERIFIER"
    assert r["verification"]["status"] == "rejected" and r["rejection"]["code"] == "VERIFICATION_REJECTED"


def test_two_concepts_are_rejected_because_exactly_one_was_asked_for():
    two = [concept(good_proposal()), concept(good_proposal())]
    r = run(Calls(gemini=[ok(text=reply_text(concepts=two))]))
    assert r["outcome"] == "REPLY_REJECTED" and "exactly 1" in r["rejection"]["message"]


def test_a_part_that_fits_the_bounding_box_but_not_the_l_is_rejected_with_its_stage():
    p = good_proposal()
    p["parts"][0]["outline_mm"] = [[0, 0], [300, 0], [300, 200], [0, 200]]
    c = Calls(gemini=[ok(text=reply_text(p))], groq=[ok()])
    r = run(c)
    assert r["outcome"] == "REJECTED_BY_VERIFIER" and r["verification"]["stage"] == "compiled"
    assert r["rejection"]["stage"] == "compiled" and c.count["groq"] == 0      # a geometry rejection never falls back


def test_the_same_proposal_on_a_plain_420_by_297_sheet_passes_so_the_l_outline_is_what_rejected_it():
    p = good_proposal()
    p["parts"][0]["outline_mm"] = [[0, 0], [300, 0], [300, 200], [0, 200]]
    sheet = [MaterialIn(id="demo-L", name="sheet", category="corrugated_cardboard", length_mm=420, width_mm=297,
                        thickness_mm=4.0, quantity=1)]
    r = run(Calls(gemini=[ok(text=reply_text(p))]), materials=sheet)
    assert r["verification"]["stage"] != "compiled"


def test_a_model_cannot_claim_its_own_verification():
    c = concept(good_proposal())
    c["verified"] = True
    r = run(Calls(gemini=[ok(text=json.dumps({"concepts": [c]}))]))
    assert r["outcome"] == "REPLY_REJECTED"


# --- bounded usage --------------------------------------------------------------------------------------------------

def test_no_retry_each_provider_is_called_at_most_once_even_when_every_call_fails():
    c = Calls(gemini=[R.ProviderFailure(R.TRANSIENT, "500", 500)] * 5, groq=[R.ProviderFailure(R.TRANSIENT, "500", 500)] * 5)
    run(c)
    assert c.count == {"gemini": 1, "groq": 1}


def test_max_attempts_one_never_reaches_the_fallback():
    c = Calls(gemini=[R.ProviderFailure(R.QUOTA, "429", 429)], groq=[ok()])
    r = run(c, env={"OFFCUT_AI_MAX_ATTEMPTS": "1"})
    assert c.count == {"gemini": 1, "groq": 0} and r["attempts"][1]["error_kind"] == "MAX_ATTEMPTS"


def test_the_daily_limit_stops_before_any_call():
    c = Calls(gemini=[ok()])
    r = run(c, calls_today=5)
    assert r["outcome"] == "DAILY_LIMIT" and c.count["gemini"] == 0


def test_a_per_request_free_limit_lowers_the_groq_output_cap_to_fit():
    cfg = R.RouterConfig.from_env(ENV)
    groq = R.build_providers(cfg, R.FreeOnlyPolicy(REGISTRY, TODAY), {})[1]
    req = build_request_v2(inventory())
    cap = groq.output_cap(req)
    assert cap < 8000 and cap + R.estimate_tokens_in_v2(req) + R.REQUEST_HEADROOM_TOKENS == 8000


# --- payloads, keys, classification ----------------------------------------------------------------------------------

def test_payloads_use_structured_output_low_reasoning_and_never_contain_a_key():
    c = Calls(gemini=[R.ProviderFailure(R.QUOTA, "429", 429)], groq=[ok()])
    r = run(c)
    g, q = c.payloads["gemini"], c.payloads["groq"]
    assert g["thinking_level"] == "low" and g["response_json_schema"]["properties"]["concepts"]["maxItems"] == 1
    body = q["body"]
    assert body["response_format"]["type"] == "json_schema" and body["response_format"]["json_schema"]["strict"] is True
    assert body["reasoning_effort"] == "low" and body["include_reasoning"] is False and body["stream"] is False

    def objects(s):
        if isinstance(s, dict):
            if s.get("type") == "object":
                yield s
            for v in s.values():
                yield from objects(v)
        elif isinstance(s, list):
            for v in s:
                yield from objects(v)
    for o in objects(body["response_format"]["json_schema"]["schema"]):
        assert o["additionalProperties"] is False and set(o["required"]) == set(o["properties"])
    dumped = json.dumps([g, q, r])
    assert GEM_KEY not in dumped and GROQ_KEY not in dumped
    assert c.keys == [GEM_KEY, GROQ_KEY]                   # each key only reaches its own transport
    assert GEM_KEY not in repr(R.RouterConfig.from_env(ENV))


@pytest.mark.parametrize("status,text,kind", [
    (429, "RESOURCE_EXHAUSTED", R.QUOTA), (402, "", R.BILLING), (403, "billing account required", R.BILLING),
    (400, "API_KEY_INVALID", R.AUTH), (401, "", R.AUTH), (404, "model_not_found", R.MODEL_UNAVAILABLE),
    (500, "", R.TRANSIENT), (503, "", R.TRANSIENT), (504, "", R.TIMEOUT), (400, "schema too complex", R.INVALID_REQUEST)])
def test_http_errors_are_classified(status, text, kind):
    assert R.classify_http(status, text) == kind


def test_an_invalid_request_or_auth_error_does_not_fall_back():
    c = Calls(gemini=[R.ProviderFailure(R.AUTH, "bad key", 401)], groq=[ok()])
    r = run(c)
    assert r["outcome"] == "PROVIDER_ERROR" and c.count["groq"] == 0


# --- the v2 request -------------------------------------------------------------------------------------------------

def test_the_v2_prompt_sends_the_real_outline_and_every_excluded_region_not_just_the_bounding_box():
    req = build_request_v2(inventory())
    assert "[[0,0], [420,0], [420,150], [200,150], [200,297], [0,297]]" in req.user
    assert "[[30,30], [60,30], [60,60], [30,60]]" in req.user and "[[380,0], [420,0], [420,30], [380,30]]" in req.user
    assert "NOT its 420 x 297 bounding box" in req.user
    assert "private name" not in req.user and req.prompt_version == PROMPT_VERSION_V2 == "discover-v2"
    assert req.stock_class_ids == (SC,) and req.response_schema["properties"]["concepts"]["items"]["properties"][
        "proposal"]["properties"]["stock_group"]["enum"] == [SC]
    assert SYSTEM_PROMPT_V2 != SYSTEM_PROMPT and "exactly 1 concept" in SYSTEM_PROMPT_V2


def test_the_request_hash_ignores_keys_and_changes_with_the_inventory():
    a = build_request_v2(inventory())
    m = inventory()[0].model_copy(update={"damaged_mm": [HOLE]})
    assert request_hash_v2(a) == request_hash_v2(build_request_v2(inventory()))
    assert request_hash_v2(a) != request_hash_v2(build_request_v2([m]))


def test_parse_reply_v2_accepts_one_good_concept():
    got = parse_reply_v2(reply_text(), ["demo-L"])
    assert got["proposal"] == good_proposal() and set(got) == CONCEPT_KEYS


def test_the_routing_module_has_no_network_code_no_sdk_and_no_test_double():
    src = Path(R.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported = " ".join(ast.dump(n) for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)))
    for banned in ("urllib", "requests", "http", "socket", "genai", "google", "groq", "httpx"):
        assert banned not in imported, banned
    names = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    assert not any(w in n.lower() for n in names for w in ("fake", "mock", "stub", "replay", "dummy"))


def test_the_registry_shipped_in_the_repository_loads_and_records_its_sources():
    reg = R.load_registry()
    assert reg["max_age_days"] > 0 and reg["entries"]
    for e in reg["entries"].values():
        assert e.sources and all(u.startswith("https://") for u in e.sources) and e.account_check
        date.fromisoformat(e.checked_utc)
