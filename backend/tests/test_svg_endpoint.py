"""
/api/svg/{part_id} must be generated per request (never served from a stale
cache file) while keeping its original response contract.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_ROOT / "fabrication"))
sys.path.insert(0, str(_ROOT / "backend"))

import main  # noqa: E402
from parts import all_parts  # noqa: E402
from svg_export import part_fab_svg  # noqa: E402

client = TestClient(main.app)


@pytest.mark.parametrize("part", all_parts(), ids=lambda p: p.part_id)
def test_body_equals_generator_output(part):
    r = client.get(f"/api/svg/{part.part_id}")
    assert r.status_code == 200
    assert r.content.decode("utf-8") == part_fab_svg(part)


@pytest.mark.parametrize("pid", ["S1", "S2", "B1", "K1"])
def test_contract_headers_unchanged(pid):
    r = client.get(f"/api/svg/{pid}")
    assert r.headers["content-type"].startswith("image/svg+xml")
    assert r.headers["content-disposition"] == f'attachment; filename="{pid}_fab.svg"'
    assert r.headers["cache-control"] == "no-cache"


def test_not_served_from_disk_cache(monkeypatch):
    """If the generator output changes, the endpoint must reflect it."""
    monkeypatch.setattr(main, "part_fab_svg", lambda part: "<svg>generated-now</svg>")
    r = client.get("/api/svg/S1")
    assert r.text == "<svg>generated-now</svg>"


def test_request_does_not_write_into_fabrication_dir():
    fab = _ROOT / "fabrication"
    before = {p.name: p.stat().st_mtime_ns for p in fab.glob("*.svg")}
    for pid in ("S1", "S2", "B1", "K1"):
        client.get(f"/api/svg/{pid}")
    after = {p.name: p.stat().st_mtime_ns for p in fab.glob("*.svg")}
    assert before == after


def test_unknown_part_still_404_with_error_key():
    r = client.get("/api/svg/ZZ")
    assert r.status_code == 404
    assert "error" in r.json()
