"""
The one real provider adapter: Google Gemini through the official ``google-genai`` SDK.

It lives outside ``backend/`` on purpose: the engine package contains no network or provider client code, and a test
guards that. This file is imported only by ``scripts/ai_discover.py``. One attempt, retries disabled, a timeout, no logging
of the key. It returns what the provider reports as usage; the caller computes cost from the approved prices.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "backend"), str(Path(__file__).resolve().parents[1] / "fabrication")]

from offcut.ai_discovery import AiDiscoveryError, ModelReply, ModelRequest   # noqa: E402


def gemini_transport(req: ModelRequest, api_key: str) -> ModelReply:
    """The real provider call, through the official SDK, one attempt, with a timeout. Imported lazily: nothing else here
    needs the SDK."""
    try:
        from google import genai
        from google.genai import types
    except ImportError:
        raise AiDiscoveryError("SDK_MISSING", "The google-genai package is not installed.") from None
    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(
        timeout=int(req.timeout_s * 1000), retry_options=types.HttpRetryOptions(attempts=1)))
    try:
        resp = client.models.generate_content(
            model=req.model, contents=req.user,
            config=types.GenerateContentConfig(system_instruction=req.system, response_mime_type="application/json",
                                               response_json_schema=req.response_schema, max_output_tokens=req.max_output_tokens,
                                               temperature=req.temperature, candidate_count=1))
    except Exception as e:
        status = getattr(e, "code", None)
        raise AiDiscoveryError("PROVIDER_ERROR", f"The provider call failed{f' (HTTP {status})' if isinstance(status, int) else ''}.") from None
    u = resp.usage_metadata
    tin = int(getattr(u, "prompt_token_count", 0) or 0)
    tout = int(getattr(u, "response_token_count", 0) or getattr(u, "candidates_token_count", 0) or 0) + int(getattr(u, "thoughts_token_count", 0) or 0)
    cands = resp.candidates or []
    reason = str(getattr(cands[0], "finish_reason", "") or "") if cands else ""
    reason = reason.split(".")[-1]
    return ModelReply(text=resp.text or "", tokens_in=tin, tokens_out=tout, finish_reason=reason)


# The SDK's timeout is per network operation (connect, each read), not for the whole call, so a reply that arrives slowly never
# trips it: the first live run (2026-12-04, request d25ba83d...) waited more than 180 s against a 90 s setting. This deadline bounds
# the whole call. When it passes, the call is reported as TIMEOUT, which the router treats as provider-side unavailability (so the
# free fallback, if configured, is tried). The abandoned worker thread is a daemon and ends with the process.
DEADLINE_GRACE_S = 10.0


class _DeadlineExceeded(Exception):
    pass


def _within_deadline(fn, seconds: float):
    import threading
    box: dict = {}

    def run():
        try:
            box["value"] = fn()
        except BaseException as e:                       # re-raised in the caller's thread below
            box["error"] = e

    worker = threading.Thread(target=run, name="gemini-call", daemon=True)
    worker.start()
    worker.join(seconds)
    if worker.is_alive():
        raise _DeadlineExceeded()
    if "error" in box:
        raise box["error"]
    return box["value"]


def router_http_options(timeout_s: float, extra_client_args: dict | None = None):
    """HTTP options for the router transport: one attempt (``attempts=1`` is ``stop_after_attempt(1)`` in the SDK) and NO
    redirects. The SDK defaults ``follow_redirects`` to True, and httpx strips only ``Authorization`` on a cross-origin
    redirect, so ``x-goog-api-key`` would be forwarded; ``follow_redirects=False`` overrides that default."""
    from google.genai import types
    client_args = {**(extra_client_args or {}), "follow_redirects": False}
    return types.HttpOptions(timeout=int(timeout_s * 1000), retry_options=types.HttpRetryOptions(attempts=1),
                             client_args=client_args)


def gemini_router_transport(payload: dict, api_key: str, *, extra_client_args: dict | None = None):
    """discover-v2 transport for ``offcut.ai_providers.GeminiProvider``: structured JSON, a thinking level, one attempt, no
    redirects, visible and thinking tokens recorded separately. Raises ``ProviderFailure`` with a classified kind.
    ``extra_client_args`` exists only so the offline tests can pass an in-process httpx transport; it can never turn
    redirects back on."""
    from offcut.ai_providers import REDIRECT_REFUSED, TIMEOUT, ProviderFailure, ProviderReply, SDK_MISSING, classify_http
    try:
        from google import genai
        from google.genai import types
    except ImportError:
        raise ProviderFailure(SDK_MISSING, "the google-genai package is not installed") from None
    client = genai.Client(api_key=api_key, http_options=router_http_options(payload["timeout_s"], extra_client_args))
    call = lambda: client.models.generate_content(  # noqa: E731
        model=payload["model"], contents=payload["user"],
        config=types.GenerateContentConfig(
            system_instruction=payload["system"], response_mime_type="application/json",
            response_json_schema=payload["response_json_schema"], max_output_tokens=payload["max_output_tokens"],
            candidate_count=1, thinking_config=types.ThinkingConfig(thinking_level=payload["thinking_level"], include_thoughts=False)))
    try:
        resp = _within_deadline(call, payload["timeout_s"] + DEADLINE_GRACE_S)
    except _DeadlineExceeded:
        raise ProviderFailure(TIMEOUT, f"Gemini gave no complete answer within {payload['timeout_s'] + DEADLINE_GRACE_S:g} s") from None
    except Exception as e:
        status = getattr(e, "code", None)
        status = status if isinstance(status, int) else None
        text = f"{getattr(e, 'status', '')} {type(e).__name__} {str(e)[:300]}".replace(api_key, "[key]") if api_key else str(e)[:300]
        if status is not None and 300 <= status <= 399:
            raise ProviderFailure(REDIRECT_REFUSED, f"Gemini answered with a redirect (HTTP {status}); it was not followed", status) from None
        kind = TIMEOUT if "timeout" in text.lower() or "timed out" in text.lower() else classify_http(status, text)
        raise ProviderFailure(kind, f"Gemini refused or failed ({type(e).__name__}{f', HTTP {status}' if status else ''})", status) from None
    u = resp.usage_metadata
    cands = resp.candidates or []
    reason = str(getattr(cands[0], "finish_reason", "") or "").split(".")[-1] if cands else ""
    return ProviderReply(text=resp.text or "", tokens_in=int(getattr(u, "prompt_token_count", 0) or 0),
                         tokens_visible=int(getattr(u, "candidates_token_count", 0) or 0),
                         tokens_thinking=int(getattr(u, "thoughts_token_count", 0) or 0),
                         finish_reason="STOP" if reason.upper() in ("STOP", "FINISH_REASON_STOP") else (reason or "UNKNOWN"),
                         http_status=200)
