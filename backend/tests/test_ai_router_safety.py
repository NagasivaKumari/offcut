"""
Regression tests for the 2026-12-04 security and cost-safety audit of the free-only AI router.

No network: the Gemini transport runs the real google-genai client over an in-process ``httpx.MockTransport``, and the
Groq transport runs the real urllib opener with an in-process HTTPS handler. No socket is opened and no quota is used.
Each test names the audit finding it guards.
"""
from __future__ import annotations

import ast
import email.message
import io
import json
import sys
import urllib.request
import urllib.response
from datetime import date
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication"), str(_ROOT / "scripts"), str(Path(__file__).parent)]

import offcut.ai_providers as R                                      # noqa: E402
from offcut.ai_discovery import AiDiscoveryError, build_request_v2   # noqa: E402
from offcut.models import MaterialIn                                 # noqa: E402
from test_ai_router import (ENV, GEM_KEY, GROQ_KEY, REGISTRY, TODAY, Calls, Ledger, concept, ev, good_proposal,  # noqa: E402
                            inventory, ok, reply_text, router_for, run, verify_with)


def approval_for(router, req):
    return R.approval_hash(req, router.providers, router.max_attempts)


# --- finding 1: exact, full-length, constant-time approval -----------------------------------------------------------

def test_1_the_exact_full_approval_is_accepted():
    c = Calls(gemini=[ok()])
    assert run(c)["outcome"] == "VERIFIED" and c.count["gemini"] == 1


@pytest.mark.parametrize("cut", [12, 32, 63])
def test_1_a_prefix_of_the_approval_is_refused_before_any_call_or_reservation(cut):
    c, led = Calls(gemini=[ok()]), Ledger()
    router = router_for(c, ledger=led)
    req = build_request_v2(inventory())
    with pytest.raises(AiDiscoveryError) as e:
        router.run(req, verify_with(inventory()), approval_for(router, req)[:cut])
    assert e.value.code == "APPROVAL_REQUIRED" and c.count["gemini"] == 0 and led.events == []


@pytest.mark.parametrize("given", [None, "", "x" * 64, "ABCDEF" + "0" * 58])
def test_1_malformed_approvals_are_refused(given):
    with pytest.raises(AiDiscoveryError) as e:
        R.check_approval(given, "0" * 64)
    assert e.value.code == "APPROVAL_REQUIRED"


def test_1_the_uppercase_form_of_the_right_hash_is_refused():
    h = "ab" * 32
    with pytest.raises(AiDiscoveryError):
        R.check_approval(h.upper(), h)


def test_1_a_different_full_hash_is_a_mismatch_and_nothing_is_called():
    c, led = Calls(gemini=[ok()]), Ledger()
    router = router_for(c, ledger=led)
    with pytest.raises(AiDiscoveryError) as e:
        router.run(build_request_v2(inventory()), verify_with(inventory()), "0" * 64)
    assert e.value.code == "APPROVAL_MISMATCH" and c.count["gemini"] == 0 and led.events == []


def test_1_the_comparison_is_constant_time():
    tree = ast.parse(Path(R.__file__).read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "check_approval")
    src = ast.unparse(fn)
    assert "hmac.compare_digest" in src and "startswith" not in src and "==" not in src


def test_1_the_script_no_longer_accepts_prefixes():
    src = (_ROOT / "scripts" / "ai_discover.py").read_text(encoding="utf-8")
    assert "startswith(args.approve)" not in src and "R.check_approval(args.approve, approval)" in src


# --- findings 2 and 3: the approval binds the complete resolved request and routing ----------------------------------

def _hash(env=None, materials=None):
    router = router_for(Calls(), env=env)
    return approval_for(router, build_request_v2(materials or inventory()))


MUTATIONS = {
    "gemini model": {"OFFCUT_AI_GEMINI_MODEL": "gemini-other"}, "groq model": {"OFFCUT_AI_GROQ_MODEL": "groq-other"},
    "provider order": {"OFFCUT_AI_PROVIDER": "groq", "OFFCUT_AI_FALLBACK_PROVIDER": "gemini"},
    "no fallback": {"OFFCUT_AI_FALLBACK_PROVIDER": ""}, "output cap": {"OFFCUT_AI_MAX_OUTPUT_TOKENS": "6000"},
    "gemini thinking": {"OFFCUT_AI_GEMINI_THINKING_LEVEL": "high"}, "groq reasoning": {"OFFCUT_AI_GROQ_REASONING_EFFORT": "medium"},
    "max attempts": {"OFFCUT_AI_MAX_ATTEMPTS": "1"}, "timeout": {"OFFCUT_AI_TIMEOUT_S": "60"},
}


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_2_3_changing_any_routing_or_generation_setting_changes_the_approval(name):
    assert _hash(MUTATIONS[name]) != _hash()


def test_2_3_changing_the_inventory_geometry_or_quantity_changes_the_approval():
    m = inventory()[0]
    assert _hash(materials=[m.model_copy(update={"damaged_mm": m.damaged_mm[:1]})]) != _hash()
    assert _hash(materials=[m.model_copy(update={"quantity": 2})]) != _hash()


@pytest.mark.parametrize("name", ["gemini model", "output cap", "max attempts", "timeout", "provider order"])
def test_3_an_approval_made_before_a_change_is_refused_after_it(name):
    old = _hash()
    c, led = Calls(gemini=[ok()], groq=[ok()]), Ledger()
    router = router_for(c, env=MUTATIONS[name], ledger=led)
    with pytest.raises(AiDiscoveryError) as e:
        router.run(build_request_v2(inventory()), verify_with(inventory()), old)
    assert e.value.code == "APPROVAL_MISMATCH" and c.count == {"gemini": 0, "groq": 0} and led.events == []


def test_2_keys_and_scrap_names_are_not_part_of_the_approval_and_do_not_change_it():
    router = router_for(Calls())
    req = build_request_v2(inventory())
    doc = json.dumps(R.approval_document(req, router.providers, router.max_attempts))
    assert GEM_KEY not in doc and GROQ_KEY not in doc and "private name" not in doc
    assert _hash({"GEMINI_API_KEY": "another-key", "GROQ_API_KEY": "and-another"}) == _hash()
    renamed = [inventory()[0].model_copy(update={"name": "another private name"})]
    assert _hash(materials=renamed) == _hash()


def test_2_the_approval_document_lists_every_bound_setting():
    router = router_for(Calls())
    doc = R.approval_document(build_request_v2(inventory()), router.providers, router.max_attempts)
    assert doc["max_attempts"] == 2 and [r["provider"] for r in doc["route"]] == ["google-gemini", "groq"]
    for r in doc["route"]:
        assert {"model", "reasoning", "output_cap_sent", "timeout_s", "payload"} <= set(r)
    assert doc["route"][0]["reasoning"] == "thinking_level=low" and doc["route"][1]["reasoning"] == "reasoning_effort=low"


# --- finding 4: attestation, never verification ----------------------------------------------------------------------

def test_4_an_attested_account_is_labelled_attested_and_not_provider_confirmed():
    e = R.FreeOnlyPolicy(REGISTRY, TODAY).check("gemini", "gemini-free", "free")
    assert e.attested and e.code == R.FREE_TIER_ATTESTED
    assert "not confirmed by the provider" in e.reason and "verified" not in e.reason.lower()


def test_4_no_verified_wording_remains_for_the_free_tier():
    src = Path(R.__file__).read_text(encoding="utf-8")
    for banned in ("FREE_TIER_VERIFIED", "is_free_tier_verified", "verified free", "free-tier verified"):
        assert banned not in src, banned
    assert hasattr(R.Provider, "is_free_tier_attested") and not hasattr(R.Provider, "is_free_tier_verified")
    script = (_ROOT / "scripts" / "ai_discover.py").read_text(encoding="utf-8")
    assert "is_free_tier_verified" not in script and "free-tier verified" not in script
    assert "not confirmed by the provider" in R.COST_STATUS
    note = json.loads((_ROOT / "backend" / "offcut" / "ai_free_tier.json").read_text(encoding="utf-8"))["note"]
    assert "attestation" in note and "no provider API confirms" in note


@pytest.mark.parametrize("tier", ["", "paid", "developer", "free?", "yes"])
def test_4_5_6_anything_but_an_explicit_free_attestation_means_no_call(tier):
    c = Calls(gemini=[ok()], groq=[ok()])
    r = run(c, env={"OFFCUT_AI_GEMINI_ACCOUNT_TIER": tier, "OFFCUT_AI_GROQ_ACCOUNT_TIER": tier})
    assert c.count == {"gemini": 0, "groq": 0} and r["provider_calls"] == 0
    assert {a["error_kind"] for a in r["attempts"]} == {R.ACCOUNT_TIER_NOT_ATTESTED}


# --- findings 5, 6, 7: billing errors never reach an unattested provider ---------------------------------------------

def test_7_a_gemini_billing_error_does_not_call_an_unattested_groq():
    c = Calls(gemini=[R.ProviderFailure(R.BILLING, "billing account required", 403)], groq=[ok()])
    r = run(c, env={"OFFCUT_AI_GROQ_ACCOUNT_TIER": ""})
    assert c.count == {"gemini": 1, "groq": 0} and r["outcome"] == "FREE_QUOTA_EXHAUSTED"


def test_7_a_groq_billing_error_does_not_call_an_unattested_gemini():
    c = Calls(gemini=[ok()], groq=[R.ProviderFailure(R.BILLING, "payment required", 402)])
    r = run(c, env={"OFFCUT_AI_PROVIDER": "groq", "OFFCUT_AI_FALLBACK_PROVIDER": "gemini", "OFFCUT_AI_GEMINI_ACCOUNT_TIER": ""})
    assert c.count == {"gemini": 0, "groq": 1} and r["outcome"] == "FREE_QUOTA_EXHAUSTED"


# --- finding 8: no redirects, no retries -----------------------------------------------------------------------------

def test_8_a_redirect_is_classified_as_refused_and_never_triggers_the_fallback():
    assert R.classify_http(302) == R.REDIRECT_REFUSED and R.REDIRECT_REFUSED not in R.FALLBACK_KINDS
    c = Calls(gemini=[R.ProviderFailure(R.REDIRECT_REFUSED, "302", 302)], groq=[ok()])
    r = run(c)
    assert r["outcome"] == "PROVIDER_ERROR" and c.count["groq"] == 0


class _StubHTTPS(urllib.request.BaseHandler):
    """Answers HTTPS requests in-process. Runs before urllib's real HTTPSHandler, so no socket is opened."""
    handler_order = 50

    def __init__(self, responses):
        self.responses, self.seen = list(responses), []

    def https_open(self, req):
        self.seen.append({"url": req.full_url, "auth": req.get_header("Authorization")})
        code, headers, body = self.responses.pop(0)
        msg = email.message.Message()
        for k, v in headers.items():
            msg[k] = v
        resp = urllib.response.addinfourl(io.BytesIO(body), msg, req.full_url, code)
        resp.msg = "stub"
        return resp


GROQ_PAYLOAD = {"body": {"model": "m", "messages": []}, "timeout_s": 5}


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_8_groq_refuses_every_redirect_and_never_sends_the_key_anywhere_else(code):
    import groq_transport as G
    stub = _StubHTTPS([(code, {"Location": "https://evil.example/steal"}, b"")])
    with pytest.raises(R.ProviderFailure) as e:
        G.groq_router_transport(GROQ_PAYLOAD, "groq-secret", opener=G.make_opener(stub))
    assert e.value.kind == R.REDIRECT_REFUSED and "groq-secret" not in e.value.message
    assert [s["url"] for s in stub.seen] == [G.ENDPOINT]                  # one request, to Groq only


def test_8_groq_uses_the_redirect_refusing_opener_by_default():
    import groq_transport as G
    handlers = G.make_opener().handlers
    redirect = [h for h in handlers if isinstance(h, urllib.request.HTTPRedirectHandler)]
    assert redirect and all(isinstance(h, G.RefuseRedirects) for h in redirect)
    assert G.RefuseRedirects().redirect_request(None, None, 302, "", {}, "https://evil.example/") is None


def test_8_groq_makes_one_attempt_on_a_server_error():
    import groq_transport as G
    stub = _StubHTTPS([(503, {}, b'{"error": {"message": "busy"}}'), (200, {}, b"{}")])
    with pytest.raises(R.ProviderFailure) as e:
        G.groq_router_transport(GROQ_PAYLOAD, "k", opener=G.make_opener(stub))
    assert e.value.kind == R.TRANSIENT and len(stub.seen) == 1


def test_8_groq_parses_a_real_shaped_reply_and_splits_reasoning_tokens():
    import groq_transport as G
    body = {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "completion_tokens_details": {"reasoning_tokens": 20}}}
    stub = _StubHTTPS([(200, {"Content-Type": "application/json"}, json.dumps(body).encode())])
    rep = G.groq_router_transport(GROQ_PAYLOAD, "k", opener=G.make_opener(stub))
    assert (rep.tokens_in, rep.tokens_visible, rep.tokens_thinking, rep.finish_reason) == (100, 30, 20, "STOP")
    assert stub.seen[0]["auth"] == "Bearer k"


httpx = pytest.importorskip("httpx")
pytest.importorskip("google.genai")

GEMINI_PAYLOAD = {"model": "gemini-free", "system": "s", "user": "u", "response_json_schema": {"type": "object"},
                  "max_output_tokens": 1000, "thinking_level": "low", "timeout_s": 5}


def _gemini(handler):
    import gemini_transport as T
    seen = []

    def record(request):
        seen.append({"host": request.url.host, "key": request.headers.get("x-goog-api-key"), "body": request.content})
        return handler(request)
    return T, seen, {"transport": httpx.MockTransport(record)}


def test_8_gemini_refuses_a_cross_origin_redirect_and_never_forwards_the_key():
    T, seen, extra = _gemini(lambda r: httpx.Response(302, headers={"Location": "https://evil.example/steal"}))
    with pytest.raises(R.ProviderFailure) as e:
        T.gemini_router_transport(GEMINI_PAYLOAD, "gem-secret", extra_client_args=extra)
    assert "gem-secret" not in e.value.message
    assert [s["host"] for s in seen] == ["generativelanguage.googleapis.com"]   # never evil.example


def test_8_gemini_http_options_disable_redirects_and_retries_and_cannot_be_overridden():
    import gemini_transport as T
    o = T.router_http_options(30, {"follow_redirects": True})
    assert o.client_args["follow_redirects"] is False and o.retry_options.attempts == 1


def test_8_gemini_makes_one_attempt_on_a_server_error():
    T, seen, extra = _gemini(lambda r: httpx.Response(503, json={"error": {"code": 503, "status": "UNAVAILABLE", "message": "busy"}}))
    with pytest.raises(R.ProviderFailure) as e:
        T.gemini_router_transport(GEMINI_PAYLOAD, "k", extra_client_args=extra)
    assert e.value.kind == R.TRANSIENT and len(seen) == 1


def test_8_gemini_quota_is_one_attempt_and_classified_as_quota():
    T, seen, extra = _gemini(lambda r: httpx.Response(429, json={"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "quota"}}))
    with pytest.raises(R.ProviderFailure) as e:
        T.gemini_router_transport(GEMINI_PAYLOAD, "k", extra_client_args=extra)
    assert e.value.kind == R.QUOTA and len(seen) == 1


def test_8_gemini_sends_the_low_thinking_level_and_splits_visible_and_thinking_tokens():
    reply = {"candidates": [{"content": {"role": "model", "parts": [{"text": "{}"}]}, "finishReason": "STOP"}],
             "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 20, "thoughtsTokenCount": 5}}
    T, seen, extra = _gemini(lambda r: httpx.Response(200, json=reply))
    rep = T.gemini_router_transport(GEMINI_PAYLOAD, "k", extra_client_args=extra)
    assert (rep.tokens_in, rep.tokens_visible, rep.tokens_thinking, rep.finish_reason) == (10, 20, 5, "STOP")
    cfg = json.loads(seen[0]["body"])["generationConfig"]
    think = cfg["thinkingConfig"]           # google-genai 3.3.0 serialises this object with snake_case keys
    level = think.get("thinkingLevel", think.get("thinking_level"))
    assert str(level).lower() == "low" and think.get("includeThoughts", think.get("include_thoughts")) is False
    assert cfg["responseMimeType"] == "application/json" and cfg["maxOutputTokens"] == 1000 and len(seen) == 1


# --- finding 9: durable reservations and the daily limit -------------------------------------------------------------

def _file_router(tmp_path, calls, env=None):
    led = R.FileUsageLedger(tmp_path / "ledger" / "ai-usage.jsonl")
    return router_for(calls, env=env, ledger=led), led


def test_9_a_reservation_is_on_disk_before_the_provider_is_called(tmp_path):
    seen = {}

    def transport(payload, key):
        seen["lines"] = led.path.read_text(encoding="utf-8").splitlines()
        return ok()
    led = R.FileUsageLedger(tmp_path / "ai-usage.jsonl")
    router = router_for(Calls(), ledger=led)
    router.providers[0].transport = transport
    req = build_request_v2(inventory())
    router.run(req, verify_with(inventory()), approval_for(router, req))
    assert len(seen["lines"]) == 1 and json.loads(seen["lines"][0])["event"] == "reserved"


def test_9_an_interrupted_call_still_counts_and_blocks_the_next_run_at_the_limit(tmp_path):
    c = Calls(gemini=[KeyboardInterrupt()])
    router, led = _file_router(tmp_path, c, env={"OFFCUT_AI_DAILY_REQUEST_LIMIT": "1"})
    req = build_request_v2(inventory())
    with pytest.raises(KeyboardInterrupt):
        router.run(req, verify_with(inventory()), approval_for(router, req))
    assert led.calls_on("2026-12-04") == 1                                 # reserved, never settled, still counted
    c2 = Calls(gemini=[ok()])
    router2 = router_for(c2, env={"OFFCUT_AI_DAILY_REQUEST_LIMIT": "1"}, ledger=R.FileUsageLedger(led.path))
    r = router2.run(req, verify_with(inventory()), approval_for(router2, req))
    assert r["outcome"] == "DAILY_LIMIT" and c2.count["gemini"] == 0


def test_9_fallback_and_failed_calls_are_each_reserved_and_settled(tmp_path):
    c = Calls(gemini=[R.ProviderFailure(R.QUOTA, "429", 429)], groq=[ok()])
    router, led = _file_router(tmp_path, c)
    req = build_request_v2(inventory())
    r = router.run(req, verify_with(inventory()), approval_for(router, req))
    ev_ = led.entries()
    assert [e["event"] for e in ev_] == ["reserved", "settled", "reserved", "settled"]
    assert [e["status"] for e in ev_ if e["event"] == "settled"] == ["failed:QUOTA", "replied"]
    assert led.calls_on("2026-12-04") == 2 and r["provider_calls"] == 2
    assert [a["reservation"] for a in r["attempts"]] == [ev_[0]["id"], ev_[2]["id"]]


def test_9_the_daily_limit_counts_reservations_across_runs(tmp_path):
    led = R.FileUsageLedger(tmp_path / "ai-usage.jsonl")
    for _ in range(2):
        c = Calls(gemini=[R.ProviderFailure(R.TRANSIENT, "500", 500)], groq=[R.ProviderFailure(R.TRANSIENT, "500", 500)])
        router = router_for(c, env={"OFFCUT_AI_DAILY_REQUEST_LIMIT": "3"}, ledger=led)
        req = build_request_v2(inventory())
        r = router.run(req, verify_with(inventory()), approval_for(router, req))
    assert led.calls_on("2026-12-04") == 3 and r["attempts"][-1]["error_kind"] == "DAILY_LIMIT"


def test_9_only_that_utc_day_counts_and_an_unreadable_line_counts_as_a_call(tmp_path):
    led = R.FileUsageLedger(tmp_path / "ai-usage.jsonl")
    led.reserve("2026-12-03T23:59:59Z", "groq", "m", "h")
    led.reserve("2026-12-04T00:00:01Z", "groq", "m", "h")
    led.settle("x", "2026-12-04T00:00:02Z", "replied")
    assert led.calls_on("2026-12-04") == 1
    with open(led.path, "a", encoding="utf-8") as f:
        f.write('{"event": "reserved", "utc": "2026-12-04T0')           # a torn write
    assert led.calls_on("2026-12-04") == 2


def test_9_the_ledger_is_one_fixed_private_path_not_the_output_directory():
    assert R.DEFAULT_LEDGER_PATH == _ROOT / ".offcut-private" / "ai-usage.jsonl"
    src = (_ROOT / "scripts" / "ai_discover.py").read_text(encoding="utf-8")
    assert "ledger = R.FileUsageLedger()" in src and "out_dir.glob" not in src


# --- finding 10 (audit item 6): verifier errors, private records ------------------------------------------------------

def test_10_a_verifier_exception_is_recorded_as_verifier_error_and_nothing_is_accepted():
    def broken(_proposal):
        raise RuntimeError("geometry backend crashed")
    r = run(Calls(gemini=[ok()]), verify=broken)
    assert r["outcome"] == "VERIFIER_ERROR" and r["verification"] is None
    assert r["rejection"]["code"] == "VERIFIER_ERROR" and "crashed" not in r["rejection"]["message"]


def test_10_the_written_record_has_no_scrap_names_and_no_keys():
    c = Calls(gemini=[R.ProviderFailure(R.QUOTA, "429", 429)], groq=[ok()])
    r = run(c)
    mats = inventory()
    doc = json.dumps(R.router_record_document(r, mats, build_request_v2(mats)))
    assert "private name" not in doc and GEM_KEY not in doc and GROQ_KEY not in doc
    inv = json.loads(doc)["inventory"][0]
    assert "name" not in inv and inv["outline_mm"] and inv["damaged_mm"] and inv["id"] == "demo-L"


def test_10_private_router_output_is_gitignored():
    gi = (_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".offcut-private/" in gi and "submission/ai-runs/*.router.json" in gi


# --- finding 11 (audit item 7): explicit evidence expiry -------------------------------------------------------------

def test_11_evidence_past_its_expiry_date_blocks_the_call_even_if_it_is_young():
    reg = {"max_age_days": 30, "entries": {("google-gemini", "g"): ev("google-gemini", "g", checked="2026-12-20")}}
    pol = R.FreeOnlyPolicy(reg, date(2027, 1, 1))
    e = pol.check("gemini", "g", "free")
    assert not e.attested and e.code == R.FREE_TIER_EVIDENCE_EXPIRED and "expires 2026-12-31" in e.reason


def test_11_the_expiry_day_itself_is_still_usable():
    reg = {"max_age_days": 30, "entries": {("google-gemini", "g"): ev("google-gemini", "g", checked="2026-12-20")}}
    assert R.FreeOnlyPolicy(reg, date(2026, 12, 31)).check("gemini", "g", "free").attested


def test_11_evidence_without_an_expiry_is_never_used():
    reg = {"max_age_days": 30, "entries": {("groq", "q"): ev("groq", "q", expires=None)}}
    assert R.FreeOnlyPolicy(reg, TODAY).check("groq", "q", "free").code == R.FREE_TIER_EVIDENCE_EXPIRED


def test_11_the_shipped_registry_expires_on_2026_12_31_with_official_sources():
    reg = R.load_registry()
    for e in reg["entries"].values():
        assert e.expires_utc == "2026-12-31" and e.checked_utc <= e.expires_utc
        assert all(u.startswith(("https://aistudio.google.com/", "https://console.groq.com/")) for u in e.sources)
    assert not R.FreeOnlyPolicy(reg, date(2027, 1, 1)).check("gemini", "gemini-3.8-flash", "free").attested


def test_11_stale_evidence_in_a_full_run_means_no_call():
    c = Calls(gemini=[ok()], groq=[ok()])
    led = Ledger()
    router = router_for(c, ledger=led, today=date(2027, 1, 2))
    req = build_request_v2(inventory())
    r = router.run(req, verify_with(inventory()), approval_for(router, req))
    assert c.count == {"gemini": 0, "groq": 0} and led.events == [] and r["outcome"] == "FREE_TIER_UNAVAILABLE"


# --- finding 12 (audit item 8): Groq strict schema without array bounds, bounds still enforced locally ----------------

def _schemas():
    c = Calls(gemini=[R.ProviderFailure(R.QUOTA, "429", 429)], groq=[ok()])
    run(c)
    return c.payloads["gemini"]["response_json_schema"], c.payloads["groq"]["body"]["response_format"]["json_schema"]["schema"]


def test_12_the_groq_strict_schema_has_no_min_or_max_items_and_gemini_keeps_them():
    gem, groq = _schemas()
    assert "minItems" not in json.dumps(groq) and "maxItems" not in json.dumps(groq)
    assert json.dumps(gem).count('"minItems"') == 2 and json.dumps(gem).count('"maxItems"') == 2


def test_12_two_concepts_from_groq_are_still_rejected_locally():
    two = [concept(good_proposal()), concept(good_proposal())]
    r = run(Calls(gemini=[R.ProviderFailure(R.QUOTA, "429", 429)], groq=[ok(text=reply_text(concepts=two))]))
    assert r["generated_by"]["provider"] == "groq" and r["outcome"] == "REPLY_REJECTED" and "exactly 1" in r["rejection"]["message"]


def test_12_a_three_number_point_from_groq_is_still_rejected_by_the_pipeline():
    p = good_proposal()
    p["parts"][0]["outline_mm"] = [[0, 0, 0], [120, 0, 0], [120, 50, 0], [0, 50, 0]]
    r = run(Calls(gemini=[R.ProviderFailure(R.QUOTA, "429", 429)], groq=[ok(text=reply_text(p))]))
    assert r["outcome"] == "REJECTED_BY_VERIFIER" and r["verification"]["status"] == "rejected"


# --- finding 13 (audit item 9): timeout validation --------------------------------------------------------------------

@pytest.mark.parametrize("value", ["abc", "nan", "inf", "-5", "4.9", "301", "1e9"])
def test_13_a_bad_timeout_is_a_configuration_error_not_a_traceback(value):
    with pytest.raises(AiDiscoveryError) as e:
        R.RouterConfig.from_env({**ENV, "OFFCUT_AI_TIMEOUT_S": value})
    assert e.value.code == "AI_NOT_CONFIGURED" and "OFFCUT_AI_TIMEOUT_S" in e.value.message


def test_13_a_valid_timeout_is_accepted():
    assert R.RouterConfig.from_env({**ENV, "OFFCUT_AI_TIMEOUT_S": "45.5"}).timeout_s == 45.5
