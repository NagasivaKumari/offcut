"""
The Groq request names its client in the User-Agent header.

Found in the first live run (2026-12-04, run 2026-12-04T18-41-27Z-ed50e1d7cc6b): Groq's Cloudflare front answered urllib's default
"Python-urllib/3.x" with HTTP 403 before the request reached the API, so every Groq attempt failed as AUTH. A request without a key and
with a named User-Agent got Groq's own 401 "Invalid API Key" instead, which shows the API was reached. No socket is opened here.
"""
from __future__ import annotations

import email.message
import io
import json
import sys
import urllib.request
import urllib.response
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication"), str(_ROOT / "scripts")]

import groq_transport as G                                           # noqa: E402

REPLY = {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}


class _Capture(urllib.request.BaseHandler):
    handler_order = 50

    def __init__(self):
        self.headers = None

    def https_open(self, req):
        self.headers = {k.lower(): v for k, v in req.header_items()}
        msg = email.message.Message()
        resp = urllib.response.addinfourl(io.BytesIO(json.dumps(REPLY).encode()), msg, req.full_url, 200)
        resp.msg = "stub"
        return resp


def test_the_request_sends_a_named_user_agent_and_never_the_python_default():
    cap = _Capture()
    G.groq_router_transport({"body": {"model": "m", "messages": []}, "timeout_s": 5}, "k", opener=G.make_opener(cap))
    ua = cap.headers.get("user-agent", "")
    assert ua == G.USER_AGENT and not ua.lower().startswith("python-urllib")
    assert cap.headers["authorization"] == "Bearer k"
