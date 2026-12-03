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
