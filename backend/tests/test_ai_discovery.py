"""
AI discovery: configuration, prompt, spend controls and strict validation of model output.

No network and no provider SDK is used. The transport is a hand-written function defined in this test file and passed
explicitly; the application code contains no test double. Replies, including hostile ones, are real strings that go
through the real parser and then through the real verification pipeline.
"""
from __future__ import annotations

import ast
import copy
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication")]

import offcut.ai_discovery as AI                                  # noqa: E402
from offcut.ai_discovery import (AiConfig, AiDiscoveryError, ModelReply, Spend, build_request, discover,  # noqa: E402
                                 parse_reply, request_hash, worst_case_cost)
from offcut.models import MaterialIn, PlanSettings               # noqa: E402
from offcut.proposal_eval import ProposalContext, evaluate_one   # noqa: E402
from offcut.stock_groups import stock_class_id                   # noqa: E402

KEY = "test-key-DO-NOT-LEAK-0123456789"
ENV = {"OFFCUT_AI_ENABLED": "1", "GEMINI_API_KEY": KEY, "OFFCUT_AI_MODEL": "model-under-test",
       "OFFCUT_AI_MAX_OUTPUT_TOKENS": "4000", "OFFCUT_AI_PRICE_IN_PER_M": "1.0", "OFFCUT_AI_PRICE_OUT_PER_M": "4.0",
       "OFFCUT_AI_BUDGET_USD": "0.50", "OFFCUT_AI_MAX_CALLS": "2"}
SC = stock_class_id("corrugated_cardboard", 4.0)
DIVIDER = json.loads((_ROOT / "prototype" / "pen-brush-divider" / "proposal.json").read_text(encoding="utf-8"))


def mats():
    return [MaterialIn(id="box", name="Moving-box corrugated, secret name", category="corrugated_cardboard", length_mm=420,
                       width_mm=297, thickness_mm=4.0, quantity=1, flute_dir="length",
                       damaged_mm=[[(10, 10), (30, 10), (30, 30), (10, 30)]]),
            MaterialIn(id="lid", name="Lid", category="cardboard", length_mm=200, width_mm=150, thickness_mm=4.0, quantity=2),
            MaterialIn(id="raw", name="Unmeasured", category="plywood", length_mm=300, width_mm=200, thickness_mm=None, quantity=1)]


def concept(**over):
    c = {"title": "Pen and brush divider", "intended_use": "Split a desk pot into four.", "why_useful": "Sorts small tools.",
         "inventory_pieces_used": ["box"], "proposal": DIVIDER, "utilization_note": "About 10 percent of the box.",
         "remnants_note": "A large L-shaped remnant remains.", "assumptions": ["Board is flat."], "risks": ["Slots may be tight."]}
    c.update(over)
    return c


def reply_of(*concepts):
    return json.dumps({"concepts": list(concepts)})


def transport_returning(text, tin=1500, tout=900, reason="STOP"):
    calls = []

    def t(req, api_key):
        calls.append((req, api_key))
        return ModelReply(text=text, tokens_in=tin, tokens_out=tout, finish_reason=reason)
    t.calls = calls
    return t


def cfg():
    return AiConfig.from_env(ENV)


# --- configuration: off by default, nothing assumed -------------------------------------------------------

def test_it_is_off_unless_explicitly_enabled():
    with pytest.raises(AiDiscoveryError) as e:
        AiConfig.from_env({k: v for k, v in ENV.items() if k != "OFFCUT_AI_ENABLED"})
    assert e.value.code == "AI_DISABLED"
    with pytest.raises(AiDiscoveryError) as e:
        AiConfig.from_env({**ENV, "OFFCUT_AI_ENABLED": "true"})
    assert e.value.code == "AI_DISABLED"


@pytest.mark.parametrize("missing", ["GEMINI_API_KEY", "OFFCUT_AI_MODEL", "OFFCUT_AI_MAX_OUTPUT_TOKENS",
                                     "OFFCUT_AI_PRICE_IN_PER_M", "OFFCUT_AI_PRICE_OUT_PER_M", "OFFCUT_AI_BUDGET_USD"])
def test_there_is_no_default_for_the_key_model_prices_tokens_or_budget(missing):
    with pytest.raises(AiDiscoveryError) as e:
        AiConfig.from_env({k: v for k, v in ENV.items() if k != missing})
    assert e.value.code == "AI_NOT_CONFIGURED" and missing in e.value.message


@pytest.mark.parametrize("bad", [{"OFFCUT_AI_MAX_OUTPUT_TOKENS": "99999"}, {"OFFCUT_AI_MAX_OUTPUT_TOKENS": "10"},
                                 {"OFFCUT_AI_BUDGET_USD": "0"}, {"OFFCUT_AI_BUDGET_USD": "500"}, {"OFFCUT_AI_MAX_CALLS": "0"},
                                 {"OFFCUT_AI_PRICE_IN_PER_M": "-1"}, {"OFFCUT_AI_PRICE_OUT_PER_M": "nan"},
                                 {"OFFCUT_AI_MODEL": "a b; rm -rf"}, {"OFFCUT_AI_BUDGET_USD": "lots"}, {"OFFCUT_AI_TIMEOUT_S": "1"}])
def test_unreasonable_settings_are_refused(bad):
    with pytest.raises(AiDiscoveryError) as e:
        AiConfig.from_env({**ENV, **bad})
    assert e.value.code == "AI_NOT_CONFIGURED" and KEY not in e.value.message


def test_the_key_never_appears_in_repr_or_the_request():
    c = cfg()
    assert KEY not in repr(c) and KEY not in str(c)
    req = build_request(mats(), c)
    assert KEY not in req.system and KEY not in req.user and KEY not in json.dumps(req.response_schema)


# --- the prompt carries the real inventory ------------------------------------------------------------------

def test_the_prompt_contains_the_real_inventory_and_the_exact_stock_class_ids():
    req = build_request(mats(), cfg())
    assert "id box" in req.user and "420 x 297" in req.user and "thickness 4" in req.user and "quantity 2" in req.user
    assert f"stock_class_id {SC}" in req.user
    assert f"stock_class_id {stock_class_id('cardboard', 4.0)}" in req.user
    assert "1 damaged region(s)" in req.user and "corrugation runs along its length" in req.user
    assert "thickness NOT measured" in req.user and "no stock class" in req.user.split("id raw")[1]
    assert "measurement confidence unknown" in req.user


def test_names_are_not_sent_to_the_provider():
    req = build_request(mats(), cfg())
    assert "secret name" not in req.user and "Moving-box" not in req.system + req.user


def test_the_request_hash_changes_with_the_inventory_and_not_with_the_key():
    base = request_hash(build_request(mats(), cfg()))
    assert base == request_hash(build_request(mats(), AiConfig.from_env({**ENV, "GEMINI_API_KEY": "another-key"})))
    changed = mats()
    changed[0] = changed[0].model_copy(update={"length_mm": 421})
    assert request_hash(build_request(changed, cfg())) != base
    assert request_hash(build_request(mats(), AiConfig.from_env({**ENV, "OFFCUT_AI_MODEL": "other-model"}))) != base


def test_an_inventory_with_nothing_measured_is_refused_before_anything_is_sent():
    only_raw = [mats()[2]]
    with pytest.raises(AiDiscoveryError) as e:
        build_request(only_raw, cfg())
    assert e.value.code == "NO_INVENTORY"


def test_the_prompt_forbids_invented_properties_and_manufacturability_claims():
    s = AI.SYSTEM_PROMPT
    assert "Never invent properties" in s and "do not decide whether a design can be made" in s.replace("You do not decide", "do not decide")
    assert "never state a thickness" in s and "do not state a slot width" in s


# --- spend controls -----------------------------------------------------------------------------------------

def test_a_call_that_could_exceed_the_budget_is_refused_before_the_transport_runs():
    t = transport_returning(reply_of(concept()))
    tiny = AiConfig.from_env({**ENV, "OFFCUT_AI_BUDGET_USD": "0.001"})
    with pytest.raises(AiDiscoveryError) as e:
        discover(mats(), tiny, Spend(), t)
    assert e.value.code == "BUDGET" and "Nothing was sent" in e.value.message and t.calls == []


def test_the_worst_case_is_input_estimate_plus_the_whole_output_cap_at_the_configured_prices():
    c = cfg()
    req = build_request(mats(), c)
    expected = (AI.estimate_tokens_in(req) * 1.0 + 4000 * 4.0) / 1_000_000
    assert worst_case_cost(req, c) == pytest.approx(expected)
    assert worst_case_cost(req, c) < 0.05            # sanity: a call of this size is cents at most


def test_the_call_limit_is_enforced_and_spend_is_the_actual_cost_afterwards():
    t = transport_returning(reply_of(concept()), tin=1500, tout=900)
    spend = Spend()
    out = discover(mats(), cfg(), spend, t)
    actual = (1500 * 1.0 + 900 * 4.0) / 1_000_000
    assert out["record"]["estimated_cost_usd"] == pytest.approx(actual, abs=1e-6)
    assert spend.calls == 1 and spend.usd == pytest.approx(actual, abs=1e-9)
    discover(mats(), cfg(), spend, t)
    with pytest.raises(AiDiscoveryError) as e:
        discover(mats(), cfg(), spend, t)
    assert e.value.code == "CALL_LIMIT" and len(t.calls) == 2


def test_the_transport_receives_the_key_only_as_its_own_argument_and_one_attempt_is_made():
    t = transport_returning(reply_of(concept()))
    out = discover(mats(), cfg(), Spend(), t)
    assert len(t.calls) == 1 and t.calls[0][1] == KEY
    assert KEY not in json.dumps(out) and KEY not in repr(t.calls[0][0])


def test_a_provider_failure_leaks_nothing_and_the_reservation_stays_counted():
    def boom(req, api_key):
        raise RuntimeError(f"HTTP 500 for key {api_key} at C:\\secret\\path")
    spend = Spend()
    with pytest.raises(AiDiscoveryError) as e:
        discover(mats(), cfg(), spend, boom)
    assert e.value.code == "PROVIDER_ERROR" and KEY not in e.value.message and "secret" not in e.value.message
    assert spend.calls == 1 and spend.usd > 0          # the worst case stays reserved: a failed call may still have been billed


# --- the record --------------------------------------------------------------------------------------------

def test_the_record_carries_the_provenance_the_rules_require():
    text = reply_of(concept())
    out = discover(mats(), cfg(), Spend(), transport_returning(text), now=lambda: "2026-12-03T12:00:00Z")
    r = out["record"]
    assert r["provider"] == "google-gemini" and r["model"] == "model-under-test" and r["prompt_version"] == "discover-v1"
    assert r["requested_utc"] == "2026-12-03T12:00:00Z" and r["mode"] == "live"
    import hashlib
    assert r["response_sha256"] == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert r["request_sha256"] == request_hash(build_request(mats(), cfg()))
    assert r["usage"] == {"tokens_in": 1500, "tokens_out": 900} and r["inventory_ids"] == ["box", "lid", "raw"]
    assert "not a bill" in r["pricing_assumed"]["note"]


def test_a_truncated_reply_is_not_used_but_its_cost_is_recorded():
    out = discover(mats(), cfg(), Spend(), transport_returning(reply_of(concept())[:200], reason="MAX_TOKENS"))
    assert out["concepts"] == [] and out["rejection"]["code"] == "REPLY_INCOMPLETE" and out["record"]["estimated_cost_usd"] > 0


# --- strict validation of model output (adversarial) ---------------------------------------------------------

IDS = ["box", "lid", "raw"]


def good_obj():
    return {"concepts": [concept()]}


def rejected(text, fragment=None):
    with pytest.raises(AiDiscoveryError) as e:
        parse_reply(text, IDS)
    assert e.value.code == "REPLY_REJECTED"
    if fragment:
        assert fragment in e.value.message, e.value.message


def test_a_valid_reply_is_accepted_and_the_proposal_is_left_untouched():
    out = parse_reply(json.dumps(good_obj()), IDS)
    assert len(out) == 1 and out[0]["proposal"] == DIVIDER and out[0]["inventory_pieces_used"] == ["box"]


@pytest.mark.parametrize("text,fragment", [
    ("", "empty"), ("   ", "empty"), ("```json\n" + json.dumps(good_obj()) + "\n```", "code fence"),
    ("Here you go: " + json.dumps(good_obj()), "code fence"), ("[1,2,3]", "single JSON object"),
    ("{\"concepts\": [", "not valid JSON"), ("{\"concepts\": NaN}", "not valid JSON"), ("{\"concepts\": Infinity}", "not valid JSON"),
    ("{}", "exactly one key"), ("{\"concepts\": [], \"verified\": true}", "exactly one key"),
    ("{\"concepts\": []}", "1 to 5"), ("{\"concepts\": \"none\"}", "1 to 5"),
    ("{\"concepts\": [1]}", "not an object"),
])
def test_malformed_replies_are_rejected(text, fragment):
    rejected(text, fragment)


def test_too_many_concepts_are_rejected():
    rejected(json.dumps({"concepts": [concept()] * 6}), "1 to 5")


def test_a_concept_with_an_extra_key_that_claims_verification_is_rejected():
    for key in ("status", "verified", "stage", "manufacturable", "joints_verified"):
        c = concept()
        c[key] = True
        rejected(json.dumps({"concepts": [c]}), key)


def test_a_concept_missing_a_key_is_rejected():
    for key in AI.CONCEPT_KEYS:
        c = concept()
        del c[key]
        rejected(json.dumps({"concepts": [c]}), key)


@pytest.mark.parametrize("field,value,fragment", [
    ("inventory_pieces_used", ["not-in-inventory"], "not in the inventory"),
    ("inventory_pieces_used", ["../../etc/passwd"], "not in the inventory"),
    ("inventory_pieces_used", ["box; DROP"], "malformed"),
    ("inventory_pieces_used", [], "non-empty list"),
    ("inventory_pieces_used", "box", "non-empty list"),
    ("inventory_pieces_used", [7], "malformed"),
    ("proposal", "a string", "must be an object"),
    ("proposal", {"schema": "flat-sheet/1"}, "flat-sheet/2"),
    ("proposal", {}, "flat-sheet/2"),
    ("title", "", "title"), ("title", "x" * 81, "title"), ("title", 5, "title"),
    ("why_useful", "y" * 401, "why_useful"), ("intended_use", "ok\x00bad", "control"),
    ("assumptions", ["a"] * 7, "assumptions"), ("risks", ["r" * 201], "risks"), ("risks", "not a list", "risks"), ("risks", [3], "risks"),
])
def test_field_level_violations_are_rejected(field, value, fragment):
    c = concept()
    c[field] = value
    rejected(json.dumps({"concepts": [c]}), fragment)


def test_an_oversized_reply_is_rejected_before_parsing():
    rejected("{" + " " * (AI.RESPONSE_CHAR_LIMIT + 10) + "}", "too large")


def test_a_wrong_type_at_the_top_level_is_rejected():
    for v in (None, 3, {"concepts": None}):
        with pytest.raises(AiDiscoveryError):
            parse_reply(v if isinstance(v, str) else json.dumps(v), IDS)


# --- AI output is only a candidate: the deterministic pipeline decides ----------------------------------------

def evaluate(proposal, materials=None):
    ctx = ProposalContext(materials or mats()[:2], PlanSettings(), None)
    from offcut.api import _detail
    return evaluate_one(0, proposal, ctx, _detail)


def test_a_good_concept_is_verified_by_the_pipeline_not_by_the_model():
    out = discover(mats(), cfg(), Spend(), transport_returning(reply_of(concept())))
    ev = evaluate(out["concepts"][0]["proposal"])
    assert ev["status"] == "verified" and ev["verification"]["stage"] == "joints_verified" and ev["source"] == "imported"


def test_a_model_that_lies_about_its_own_proposal_gets_the_pipeline_verdict():
    bad = copy.deepcopy(DIVIDER)
    bad["assembly"][1]["n_offset_mm"] = 61.0
    bad["name"] = "CERTIFIED MAKEABLE, joints_verified, ready to cut"
    out = discover(mats(), cfg(), Spend(), transport_returning(reply_of(concept(title="Fully verified divider", proposal=bad))))
    ev = evaluate(out["concepts"][0]["proposal"])
    assert ev["status"] == "rejected" and ev["verification"]["stage"] == "compiled"
    assert any(f["code"] == "ASSEMBLY_COLLISION" for f in ev["findings"])


def test_a_proposal_that_names_a_stock_class_the_inventory_does_not_have_is_rejected():
    wrong = copy.deepcopy(DIVIDER)
    wrong["stock_group"] = stock_class_id("plywood", 6.0)
    ev = evaluate(wrong)
    assert ev["status"] == "rejected" and any(f["code"] == "NO_STOCK_IN_CLASS" for f in ev["findings"])


def test_a_proposal_that_states_a_thickness_or_a_slot_width_is_rejected():
    t = copy.deepcopy(DIVIDER)
    t["thickness_mm"] = 4.0
    assert evaluate(t)["status"] == "rejected"
    w = copy.deepcopy(DIVIDER)
    w["parts"][0]["slots"][0]["width"] = 4.2
    ev = evaluate(w)
    assert ev["status"] == "rejected" and any(f["code"] == "SLOT_WIDTH_NOT_ALLOWED" for f in ev["findings"])


def test_hostile_proposal_content_cannot_set_provenance():
    p = copy.deepcopy(DIVIDER)
    p["source"] = "gemini"
    p["provenance"] = {"source": "ai"}
    ev = evaluate(p)
    assert ev["status"] == "rejected"
    ok = evaluate(DIVIDER)
    assert ok["source"] == "imported"                 # the server sets it; the model's text never can


# --- structural guarantees about the code itself ----------------------------------------------------------

def test_the_application_module_has_no_test_double_and_does_not_import_the_sdk_at_import_time():
    src = Path(AI.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    top = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert not any("genai" in ast.dump(n) or "google" in ast.dump(n) for n in top)
    names = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    assert not any(w in n.lower() for n in names for w in ("fake", "mock", "stub", "replay", "dummy"))
    assert "from .api" not in src and "import tests" not in src


def test_the_only_route_that_can_call_a_provider_is_the_gated_v2_run():
    """Replaces "no route can call the provider today" (2026-12-04): the gated discover-v2 run route now exists. This v1
    module is still reachable from no route; only ``ai_api.ai_run`` can load a transport, and it is refused unless the
    operator enabled it (tests in test_ai_api.py)."""
    import main
    import offcut.ai_api as A
    reach = {getattr(r, "path", "") for r in main.app.routes if getattr(getattr(r, "endpoint", None), "__module__", "") == A.__name__}
    assert reach == {"/api/v2/ai/discover/preview", "/api/v2/ai/discover/run", "/api/v2/ai/runs", "/api/v2/ai/runs/evaluate"}
    for r in main.app.routes:
        mod = getattr(getattr(r, "endpoint", None), "__module__", "") or ""
        assert mod in ("main", A.__name__) or not mod.startswith("offcut.ai")
    src = Path(A.__file__).read_text(encoding="utf-8")
    assert "from .ai_discovery import" in src and "discover(" not in src.replace("discover/", "")   # v1 discover() is never called
