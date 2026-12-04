"""
OFFCUT_AI_APPROVAL=page: the tick on the page is the approval (the owner's choice for a local demo, 2026-12-04).

Proved here, with no network (fixture transports from test_ai_router):
  * a run needs no hash set on the engine and no restart, and the same request can be run again;
  * the page must still send the approval hash of the exact request it showed, so a request the user did not see is refused;
  * every other gate still refuses: live mode off, a foreign client, an unconfigured router, the daily limit;
  * without the setting the old two-approval rule is unchanged.
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication"), str(Path(__file__).parent)]

from starlette.testclient import TestClient                          # noqa: E402

import main                                                          # noqa: E402
import offcut.ai_api as A                                            # noqa: E402
from test_ai_api import BODY, Env, client, env                       # noqa: E402,F401  (fixtures)
from test_ai_router import Calls, ok                                 # noqa: E402

PREVIEW, RUN = "/api/v2/ai/discover/preview", "/api/v2/ai/discover/run"


def page_mode(env, **over):
    env.configure(**over)
    env.mp.setenv(A.LIVE_VAR, "1")
    env.mp.setenv(A.APPROVAL_MODE_VAR, "page")


def test_the_page_tick_is_enough_and_the_same_request_can_run_again(env, client):
    page_mode(env)
    j = client.post(PREVIEW, json=BODY).json()
    assert j["live"] == {"allowed": True, "blocked": []}                     # no hash on the engine, no restart
    env.transports(Calls(gemini=[ok(), ok()]))
    for _ in range(2):
        r = client.post(RUN, json={**BODY, "approval": j["approval_sha256"]})
        assert r.status_code == 200 and r.json()["record"]["outcome"] == "VERIFIED"
    assert env.calls.count == {"gemini": 2, "groq": 0}


def test_the_page_must_still_send_the_hash_of_the_request_it_showed(env, client):
    page_mode(env)
    env.transports(Calls(gemini=[ok()]))
    for bad in (None, "0" * 64):
        body = {**BODY, **({"approval": bad} if bad else {})}
        r = client.post(RUN, json=body)
        assert r.status_code == 403 and r.json()["code"] == "AI_BLOCKED"
    assert env.calls.count == {"gemini": 0, "groq": 0}


def test_every_other_gate_still_refuses_in_page_mode(env, client):
    page_mode(env)
    approval = client.post(PREVIEW, json=BODY).json()["approval_sha256"]
    env.transports(Calls(gemini=[ok()]))
    env.mp.setenv(A.LIVE_VAR, "0")                                           # live mode off
    assert client.post(RUN, json={**BODY, "approval": approval}).status_code == 403
    env.mp.setenv(A.LIVE_VAR, "1")
    remote = TestClient(main.app, client=("203.0.113.7", 50000))              # not this machine
    r = remote.post(RUN, json={**BODY, "approval": approval})
    assert r.status_code == 403 and any("only from this machine" in b for b in r.json()["blocked"])
    env.mp.setenv("OFFCUT_AI_FREE_ONLY", "false")                             # no paid mode, ever
    assert client.post(RUN, json={**BODY, "approval": approval}).status_code == 403
    assert env.calls.count == {"gemini": 0, "groq": 0}


def test_the_daily_limit_still_stops_runs_in_page_mode(env, client):
    page_mode(env, OFFCUT_AI_DAILY_REQUEST_LIMIT="1")
    approval = client.post(PREVIEW, json=BODY).json()["approval_sha256"]
    env.transports(Calls(gemini=[ok(), ok()]))
    assert client.post(RUN, json={**BODY, "approval": approval}).status_code == 200
    r = client.post(RUN, json={**BODY, "approval": approval})
    assert r.status_code == 403 and any("daily request limit" in b for b in r.json()["blocked"])
    assert env.calls.count == {"gemini": 1, "groq": 0}


def test_without_the_setting_the_engine_approval_is_still_required(env, client):
    env.configure()
    env.mp.setenv(A.LIVE_VAR, "1")
    j = client.post(PREVIEW, json=BODY).json()
    assert j["live"]["allowed"] is False and any("No approval is set on the engine" in b for b in j["live"]["blocked"])
