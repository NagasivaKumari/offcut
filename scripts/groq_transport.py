"""
The Groq provider adapter for discovery (fallback). OpenAI-compatible chat completions over HTTPS, standard library only
(no SDK, no new dependency). One attempt, no retries, NO REDIRECTS, a timeout. Imported only by ``scripts/ai_discover.py``;
it lives outside ``backend/`` so the engine package contains no network client code.

The key is sent only in the Authorization header of the one request to ``ENDPOINT``. Redirects are refused, so the key is
never forwarded to another URL (urllib's default handler would follow a 301/302/303 and copy the Authorization header).
It is never logged, and it is scrubbed from any error text.
"""
from __future__ import annotations

import json
import socket
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "backend"), str(Path(__file__).resolve().parents[1] / "fabrication")]

from offcut.ai_providers import (REDIRECT_REFUSED, TIMEOUT, TRANSIENT, ProviderFailure, ProviderReply, classify_http)   # noqa: E402

ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
USER_AGENT = "offcut-discovery/1.0"


class RefuseRedirects(urllib.request.HTTPRedirectHandler):
    """Never builds a follow-up request. urllib then raises HTTPError with the 3xx status, and nothing else is sent."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def make_opener(*extra_handlers) -> urllib.request.OpenerDirector:
    """The opener the transport uses: urllib's defaults with the redirect handler replaced by ``RefuseRedirects``."""
    return urllib.request.build_opener(RefuseRedirects(), *extra_handlers)


def groq_router_transport(payload: dict, api_key: str, *, opener: urllib.request.OpenerDirector | None = None) -> ProviderReply:
    data = json.dumps(payload["body"]).encode("utf-8")
    # A named User-Agent: Groq's Cloudflare front refuses urllib's default "Python-urllib/3.x" with HTTP 403 (Cloudflare 1xxx) before the
    # request reaches the API. Found in the first live run, 2026-12-04 (run 2026-12-04T18-41-27Z-ed50e1d7cc6b).
    req = urllib.request.Request(ENDPOINT, data=data, method="POST", headers={
        "Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "Accept": "application/json", "User-Agent": USER_AGENT})
    try:
        with (opener or make_opener()).open(req, timeout=payload["timeout_s"]) as resp:
            status = resp.status
            if 300 <= status <= 399:                       # defensive: a 3xx that reached here is refused too
                raise ProviderFailure(REDIRECT_REFUSED, f"Groq answered with a redirect (HTTP {status}); it was not followed", status)
            body = json.loads(resp.read().decode("utf-8"))
    except ProviderFailure:
        raise
    except urllib.error.HTTPError as e:
        if 300 <= e.code <= 399:
            raise ProviderFailure(REDIRECT_REFUSED, f"Groq answered with a redirect (HTTP {e.code}); it was not followed", e.code) from None
        try:
            detail = json.loads(e.read().decode("utf-8", "replace")).get("error", {})
            text = f"{detail.get('type', '')} {detail.get('code', '')} {str(detail.get('message', ''))[:200]}"
        except Exception:
            text = ""
        text = text.replace(api_key, "[key]") if api_key else text
        raise ProviderFailure(classify_http(e.code, text), f"Groq refused (HTTP {e.code}) {text.strip()[:160]}", e.code) from None
    except (socket.timeout, TimeoutError):
        raise ProviderFailure(TIMEOUT, "Groq did not answer within the timeout") from None
    except urllib.error.URLError as e:
        kind = TIMEOUT if "timed out" in str(e.reason).lower() else TRANSIENT
        raise ProviderFailure(kind, "Groq could not be reached") from None
    choice = (body.get("choices") or [{}])[0]
    usage = body.get("usage") or {}
    thinking = int(((usage.get("completion_tokens_details") or {}).get("reasoning_tokens")) or 0)
    reason = str(choice.get("finish_reason") or "")
    return ProviderReply(text=(choice.get("message") or {}).get("content") or "", tokens_in=int(usage.get("prompt_tokens") or 0),
                         tokens_visible=max(0, int(usage.get("completion_tokens") or 0) - thinking), tokens_thinking=thinking,
                         finish_reason="STOP" if reason == "stop" else (reason.upper() or "UNKNOWN"), http_status=status)
