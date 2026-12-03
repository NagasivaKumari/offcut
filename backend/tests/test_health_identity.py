"""
GET /api/health is the engine's identity for the e2e runner (frontend/scripts/engine-identity.mjs): a server on
port 8000 is reused only if it answers exactly this body. Changing the body makes every e2e run refuse port 8000,
so the two must change together.
"""
from __future__ import annotations

from starlette.testclient import TestClient

from backend.main import app

client = TestClient(app)


def test_health_body_is_the_exact_identity_the_e2e_runner_expects() -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.json() == {"status": "ok", "service": "offcut-api"}
