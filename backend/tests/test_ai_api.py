"""
AI discovery from the web app (backend/offcut/ai_api.py): every gate, provenance, recorded runs, and that nothing but the
gated run route can reach a provider.

No network: the transports are the hand-written functions of test_ai_router, passed in by replacing ``load_transports``.
Every test runs with the AI environment cleared and with private files in a temporary folder. Replies are real strings
that go through the real parser and the real verifier on the real L-shaped scrap.
"""
from __future__ import annotations

import ast
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication"), str(Path(__file__).parent)]

from starlette.testclient import TestClient                          # noqa: E402

import main                                                          # noqa: E402
import offcut.ai_api as A                                            # noqa: E402
import offcut.ai_providers as R                                      # noqa: E402
from test_ai_router import (ENV, GEM_KEY, GROQ_KEY, HOLE, DAMAGE, L, Calls, good_proposal, ok, reply_text)  # noqa: E402

TODAY = datetime.now(timezone.utc).date()


def _registry():
    exp = (TODAY + timedelta(days=10)).isoformat()
    mk = lambda prov, model, free=True: R.FreeTierEvidence(prov, model, free, TODAY.isoformat(), exp,  # noqa: E731
                                                          ("https://example.invalid/pricing",), "check the console", None)
    return {"max_age_days": 30, "entries": {("google-gemini", "gemini-free"): mk("google-gemini", "gemini-free"),
                                           ("groq", "groq-free"): mk("groq", "groq-free")}}


MATERIAL = {"id": "demo-L", "name": "Moving-box offcut, private name", "category": "corrugated_cardboard", "length_mm": 420,
            "width_mm": 297, "thickness_mm": 4.0, "quantity": 1, "outline_mm": L, "damaged_mm": [HOLE, DAMAGE], "flute_dir": "length"}
BODY = {"materials": [MATERIAL]}
AI_VARS = [*ENV, A.LIVE_VAR, A.APPROVED_VAR, "OFFCUT_AI_TIMEOUT_S", "OFFCUT_AI_GEMINI_THINKING_LEVEL", "OFFCUT_AI_GROQ_REASONING_EFFORT"]


class Env:
    def __init__(self, monkeypatch, tmp_path):
        self.mp, self.tmp = monkeypatch, tmp_path
        for k in AI_VARS:
            monkeypatch.delenv(k, raising=False)
        monkeypatch.setattr(A, "RUNS_DIR", tmp_path / "runs")
        monkeypatch.setattr(A, "LEDGER_PATH", tmp_path / "private" / "ai-usage.jsonl")
        monkeypatch.setattr(A, "USED_APPROVALS_PATH", tmp_path / "private" / "ai-approvals-used.jsonl")
        monkeypatch.setattr(A.R, "load_registry", _registry)
        self.calls = None
        monkeypatch.setattr(A, "load_transports", self._no_transport)

    @staticmethod
    def _no_transport():
        raise AssertionError("a provider transport was loaded")

    def configure(self, **over):
        for k, v in {**ENV, **over}.items():
            if v == "":
                self.mp.delenv(k, raising=False)
            else:
                self.mp.setenv(k, v)

    def transports(self, calls):
        self.calls = calls
        self.mp.setattr(A, "load_transports", calls.transports)

    def approve(self, client):
        approval = client.post("/api/v2/ai/discover/preview", json=BODY).json()["approval_sha256"]
        self.mp.setenv(A.LIVE_VAR, "1")
        self.mp.setenv(A.APPROVED_VAR, approval)
        return approval


@pytest.fixture
def env(monkeypatch, tmp_path):
    return Env(monkeypatch, tmp_path)


@pytest.fixture
def client():
    return TestClient(main.app, client=("127.0.0.1", 50000))


def run(client, approval, body=None):
    return client.post("/api/v2/ai/discover/run", json={**(body or BODY), "approval": approval})


# --- preview: never a provider call ---------------------------------------------------------------------------------

def test_preview_on_an_unconfigured_engine_sends_nothing_and_says_why(env, client):
    r = client.post("/api/v2/ai/discover/preview", json=BODY)
    assert r.status_code == 200
    j = r.json()
    assert j["live"]["allowed"] is False and j["approval_sha256"] is None and j["route"] == []
    assert any("OFFCUT_AI_APP_LIVE" in b for b in j["live"]["blocked"]) and any("not configured" in b for b in j["live"]["blocked"])
    assert "[[0,0], [420,0], [420,150], [200,150], [200,297], [0,297]]" in j["user_prompt"]
    assert "private name" not in json.dumps(j) and j["inventory_ids"] == ["demo-L"]


def test_preview_on_a_configured_engine_shows_the_route_and_the_exact_approval_but_stays_blocked(env, client):
    env.configure()
    j = client.post("/api/v2/ai/discover/preview", json=BODY).json()
    p = A.plan([A.MaterialIn.model_validate(MATERIAL)], {**ENV})
    assert j["approval_sha256"] == p["approval"] and len(j["approval_sha256"]) == 64
    assert [x["provider"] for x in j["route"]] == ["google-gemini", "groq"] and all(x["attested"] for x in j["route"])
    assert j["live"]["allowed"] is False and any("No approval is set" in b for b in j["live"]["blocked"])
    assert GEM_KEY not in json.dumps(j) and GROQ_KEY not in json.dumps(j)


def test_preview_with_everything_set_reports_live_allowed_without_calling(env, client):
    env.configure()
    env.approve(client)
    j = client.post("/api/v2/ai/discover/preview", json=BODY).json()
    assert j["live"] == {"allowed": True, "blocked": []}


# --- run: every gate refuses before anything is sent or reserved ----------------------------------------------------

def _assert_nothing_happened(env):
    assert not (env.tmp / "private").exists() and not (env.tmp / "runs").exists()


def test_run_is_refused_when_live_is_off_even_with_a_valid_approval(env, client):
    env.configure()
    approval = env.approve(client)
    env.mp.setenv(A.LIVE_VAR, "0")
    r = run(client, approval)
    assert r.status_code == 403 and r.json()["code"] == "AI_BLOCKED"
    _assert_nothing_happened(env)


@pytest.mark.parametrize("over,fragment", [
    ({"OFFCUT_AI_GEMINI_ACCOUNT_TIER": "", "OFFCUT_AI_GROQ_ACCOUNT_TIER": ""}, "No provider is free-tier attested"),
    ({"GROQ_API_KEY": ""}, "GROQ_API_KEY is not set"),
    ({"OFFCUT_AI_FREE_ONLY": "false"}, "not configured"),
])
def test_run_is_refused_when_the_configuration_or_attestation_is_missing(env, client, over, fragment):
    env.configure()
    approval = env.approve(client)
    env.configure(**over)
    r = run(client, approval)
    assert r.status_code == 403 and any(fragment in b for b in r.json()["blocked"])
    _assert_nothing_happened(env)


def test_run_is_refused_when_the_engine_approval_is_for_a_different_request(env, client):
    env.configure()
    approval = env.approve(client)
    env.configure(OFFCUT_AI_MAX_OUTPUT_TOKENS="6000")              # changes the approval hash
    r = run(client, approval)
    assert r.status_code == 403 and any("not the approval of this exact request" in b for b in r.json()["blocked"])
    _assert_nothing_happened(env)


def test_run_needs_the_full_page_approval(env, client):
    env.configure()
    approval = env.approve(client)
    assert run(client, approval[:12]).status_code == 422
    r = run(client, "0" * 64)
    assert r.status_code == 403 and any("page's approval does not match" in b for b in r.json()["blocked"])
    r = client.post("/api/v2/ai/discover/run", json=BODY)          # no approval at all
    assert r.status_code == 403
    _assert_nothing_happened(env)


def test_run_is_refused_from_another_machine(env, client):
    env.configure()
    approval = env.approve(client)
    remote = TestClient(main.app, client=("203.0.113.9", 50000))
    r = run(remote, approval)
    assert r.status_code == 403 and any("only from this machine" in b for b in r.json()["blocked"])
    _assert_nothing_happened(env)


def test_run_is_refused_while_another_run_is_in_progress(env, client):
    env.configure()
    approval = env.approve(client)
    assert A._RUN_LOCK.acquire(blocking=False)
    try:
        r = run(client, approval)
    finally:
        A._RUN_LOCK.release()
    assert r.status_code == 409 and r.json()["code"] == "AI_BUSY"
    _assert_nothing_happened(env)


def test_run_is_refused_when_the_daily_limit_is_reached(env, client):
    env.configure(OFFCUT_AI_DAILY_REQUEST_LIMIT="1")
    approval = env.approve(client)
    R.FileUsageLedger(A.LEDGER_PATH).reserve(A._utc(), "groq", "m", "h")
    r = run(client, approval)
    assert r.status_code == 403 and any("daily request limit" in b for b in r.json()["blocked"])


# --- run: real outcomes, real verifier ------------------------------------------------------------------------------

def test_a_verified_proposal_reaches_the_existing_pipeline_with_ai_provenance(env, client):
    env.configure()
    approval = env.approve(client)
    env.transports(Calls(gemini=[ok()]))
    r = run(client, approval)
    assert r.status_code == 200
    j = r.json()
    assert j["record"]["outcome"] == "VERIFIED" and env.calls.count == {"gemini": 1, "groq": 0}
    ev = j["evaluation"]
    assert ev["counts"]["verified"] == 1 and ev["results"][0]["verification"]["stage"] in ("layout_verified", "joints_verified")
    prov = ev["provenance"]
    assert prov["kind"] == "ai" and prov["mode"] == "live" and prov["model"] == "gemini-free" and prov["provider"] == "google-gemini"
    assert prov["usage"] == {"tokens_in": 900, "tokens_visible": 1500, "tokens_thinking": 300}
    assert len(prov["request_sha256"]) == 64 and len(prov["response_sha256"]) == 64 and "Recorded" not in prov["statement"]
    text = json.dumps(j)
    assert GEM_KEY not in text and GROQ_KEY not in text
    # the scrap name may appear in the engine's own findings shown to its owner, but never in what the provider was sent
    assert "private name" not in json.dumps(env.calls.payloads) and "private name" not in json.dumps(j["record"])
    files = list((env.tmp / "runs").glob("*.router.json"))
    assert [f.name for f in files] == [f"{j['run_id']}.router.json"]
    assert "private name" not in files[0].read_text(encoding="utf-8")
    events = [json.loads(x)["event"] for x in A.LEDGER_PATH.read_text(encoding="utf-8").splitlines()]
    assert events == ["reserved", "settled"]


def test_an_approval_allows_exactly_one_run(env, client):
    env.configure()
    approval = env.approve(client)
    env.transports(Calls(gemini=[ok(), ok()]))
    assert run(client, approval).status_code == 200
    r = run(client, approval)
    assert r.status_code == 403 and any("already been used" in b for b in r.json()["blocked"])
    assert env.calls.count["gemini"] == 1


def test_provider_failures_never_produce_a_proposal(env, client):
    env.configure()
    approval = env.approve(client)
    env.transports(Calls(gemini=[R.ProviderFailure(R.QUOTA, "429", 429)], groq=[R.ProviderFailure(R.TRANSIENT, "500", 500)]))
    j = run(client, approval).json()
    assert j["evaluation"] is None and j["record"]["concept"] is None and j["record"]["generated_by"] is None
    assert j["record"]["outcome"] == "FREE_TIER_UNAVAILABLE" and env.calls.count == {"gemini": 1, "groq": 1}
    assert len(list((env.tmp / "runs").glob("*.router.json"))) == 1        # the failure is recorded, nothing is invented


def test_a_malformed_reply_is_rejected_and_has_no_proposal(env, client):
    env.configure()
    approval = env.approve(client)
    env.transports(Calls(gemini=[ok(text="Here is a design: a box.")]))
    j = run(client, approval).json()
    assert j["record"]["outcome"] == "REPLY_REJECTED" and j["evaluation"] is None


def test_a_geometry_rejection_is_kept_visible_as_rejected_with_its_reason(env, client):
    env.configure()
    approval = env.approve(client)
    p = good_proposal()
    p["parts"][0]["outline_mm"] = [[0, 0], [300, 0], [300, 200], [0, 200]]      # fits the bounding box, not the L
    env.transports(Calls(gemini=[ok(text=reply_text(p))]))
    j = run(client, approval).json()
    assert j["record"]["outcome"] == "REJECTED_BY_VERIFIER"
    res = j["evaluation"]["results"][0]
    assert res["status"] == "rejected" and res["verification"]["stage"] == "compiled"
    assert "C9" in res["verification"]["failed_checks"] and res["findings"]        # the engine's own reason is kept
    assert j["evaluation"]["provenance"]["kind"] == "ai" and j["record"]["rejection"]["stage"] == "compiled"


# --- recorded runs --------------------------------------------------------------------------------------------------

def _recorded(env, client, calls):
    env.configure()
    approval = env.approve(client)
    env.transports(calls)
    return run(client, approval).json()["run_id"]


def test_a_recorded_run_is_listed_and_rechecked_as_a_recording(env, client):
    run_id = _recorded(env, client, Calls(gemini=[ok()]))
    runs = client.get("/api/v2/ai/runs").json()["runs"]
    assert [x["run_id"] for x in runs] == [run_id] and runs[0]["outcome"] == "VERIFIED" and runs[0]["has_proposal"]
    for k in AI_VARS:                                                    # a replay needs no key and no live setting
        env.mp.delenv(k, raising=False)
    j = client.post("/api/v2/ai/runs/evaluate", json={"run_id": run_id, **BODY}).json()
    prov = j["evaluation"]["provenance"]
    assert prov["mode"] == "recorded" and prov["statement"].endswith("Recorded, not live.") and prov["run_id"] == run_id
    assert j["evaluation"]["counts"]["verified"] == 1 and j["concept"]["title"] == "Pen divider"


def test_a_tampered_recording_is_refused(env, client):
    run_id = _recorded(env, client, Calls(gemini=[ok()]))
    path = env.tmp / "runs" / f"{run_id}.router.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["record"]["response_text"] = doc["record"]["response_text"].replace("Pen divider", "Shelf")
    path.write_text(json.dumps(doc), encoding="utf-8")
    r = client.post("/api/v2/ai/runs/evaluate", json={"run_id": run_id, **BODY})
    assert r.status_code == 409 and "does not match its recorded hash" in r.json()["error"]


def test_a_failed_run_has_nothing_to_recheck(env, client):
    run_id = _recorded(env, client, Calls(gemini=[R.ProviderFailure(R.AUTH, "bad key", 401)]))
    r = client.post("/api/v2/ai/runs/evaluate", json={"run_id": run_id, **BODY})
    assert r.status_code == 409 and "no proposal" in r.json()["error"]


@pytest.mark.parametrize("run_id,status", [("../../etc/passwd", 422), ("2026-12-04T11-00-00Z-0123456789ab", 404)])
def test_unknown_or_unsafe_run_ids_are_refused(env, client, run_id, status):
    assert client.post("/api/v2/ai/runs/evaluate", json={"run_id": run_id, **BODY}).status_code == status


# --- nothing else can reach a provider ------------------------------------------------------------------------------

def test_ordinary_routes_never_load_a_transport(env, client):
    env.configure()
    env.approve(client)                                                  # even with live fully enabled
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/v2/designs").status_code == 200
    assert client.get("/api/v2/ai/runs").status_code == 200
    assert client.post("/api/v2/ai/discover/preview", json=BODY).status_code == 200
    assert client.post("/api/v2/proposals/evaluate", json={**BODY, "proposals": [good_proposal()]}).status_code == 200
    assert client.post("/api/v2/proposals/prompt", json=BODY).status_code == 200


def test_only_the_run_handler_loads_the_transports():
    tree = ast.parse(Path(A.__file__).read_text(encoding="utf-8"))
    callers = {fn.name for fn in ast.walk(tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
               for n in ast.walk(fn) if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "load_transports"}
    assert callers == {"_run_sync"}
    handlers = {r.path: r.endpoint.__name__ for r in main.app.routes if getattr(r, "path", "").startswith("/api/v2/ai/")}
    assert handlers == {"/api/v2/ai/discover/preview": "ai_preview", "/api/v2/ai/discover/run": "ai_run",
                        "/api/v2/ai/runs": "ai_runs", "/api/v2/ai/runs/evaluate": "ai_run_evaluate"}
    src = Path(A.__file__).read_text(encoding="utf-8")
    assert "_run_sync" in ast.unparse(next(f for f in ast.walk(tree) if isinstance(f, ast.AsyncFunctionDef) and f.name == "ai_run"))
    assert src.count("run_in_threadpool(_run_sync") == 1
