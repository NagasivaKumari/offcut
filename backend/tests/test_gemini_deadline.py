"""
The Gemini transport bounds the whole call, not only each network read (scripts/gemini_transport.py, DEADLINE_GRACE_S).

The SDK's timeout applies per operation, so a slow reply can run past it: the first live run of 2026-12-04 waited more than 180 s against
a 90 s setting and recorded nothing. Here a call that never finishes is reported as TIMEOUT within the deadline, which the router treats
as provider-side unavailability and answers with the free fallback. No network: the SDK client is replaced by a stand-in.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication"), str(_ROOT / "scripts"), str(Path(__file__).parent)]

import gemini_transport as T                                         # noqa: E402
import offcut.ai_providers as R                                      # noqa: E402
from test_ai_router import Calls, inventory, ok, router_for, verify_with   # noqa: E402
from offcut.ai_discovery import build_request_v2                     # noqa: E402

PAYLOAD = {"model": "gemini-free", "system": "s", "user": "u", "response_json_schema": {"type": "object"}, "max_output_tokens": 1000,
           "thinking_level": "low", "timeout_s": 0.2}


class _HangingClient:
    """Stands in for genai.Client: generate_content blocks until released, as a reply that never completes would."""
    release = threading.Event()

    def __init__(self, **_):
        self.models = self

    def generate_content(self, **_):
        self.release.wait(30)
        raise RuntimeError("released")


def test_a_call_that_never_finishes_is_reported_as_timeout_within_the_deadline(monkeypatch):
    from google import genai
    monkeypatch.setattr(genai, "Client", _HangingClient)
    monkeypatch.setattr(T, "DEADLINE_GRACE_S", 0.3)
    t0 = time.monotonic()
    try:
        with pytest.raises(R.ProviderFailure) as e:
            T.gemini_router_transport(PAYLOAD, "k")
    finally:
        _HangingClient.release.set()
    took = time.monotonic() - t0
    assert e.value.kind == R.TIMEOUT and "within 0.5 s" in e.value.message and took < 3
    assert e.value.kind in R.FALLBACK_KINDS                              # the router will try the fallback


def test_the_deadline_returns_the_value_and_re_raises_the_error_of_a_call_that_finishes():
    assert T._within_deadline(lambda: 42, 1) == 42
    with pytest.raises(ValueError):
        T._within_deadline(lambda: (_ for _ in ()).throw(ValueError("x")), 1)
    with pytest.raises(T._DeadlineExceeded):
        T._within_deadline(lambda: time.sleep(1), 0.05)


def test_a_gemini_timeout_hands_the_same_request_to_groq_once():
    c = Calls(gemini=[R.ProviderFailure(R.TIMEOUT, "Gemini gave no complete answer within 100 s")], groq=[ok()])
    router = router_for(c)
    req = build_request_v2(inventory())
    r = router.run(req, verify_with(inventory()), R.approval_hash(req, router.providers, router.max_attempts))
    assert c.count == {"gemini": 1, "groq": 1} and r["generated_by"]["provider"] == "groq" and r["outcome"] == "VERIFIED"
    assert [a["status"] for a in r["attempts"]] == ["failed", "replied"] and r["attempts"][0]["error_kind"] == "TIMEOUT"
