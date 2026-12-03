"""API tests for proposal evaluation, provenance and proposal-backed plan endpoints. Real engine, no mocks."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError
from starlette.testclient import TestClient

_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_ROOT / "fabrication"))
sys.path.insert(0, str(_ROOT / "backend"))

import main  # noqa: E402
from offcut import proposal_eval  # noqa: E402
from offcut.proposal_eval import Provenance  # noqa: E402
from offcut.proposal_schema import Proposal  # noqa: E402
from offcut.proposals import canonical_design_id, compile_proposal  # noqa: E402

from .test_proposals import cross_raw  # noqa: E402

client = TestClient(main.app)

CARD = {"id": "card", "name": "Shoebox lid", "category": "cardboard", "length_mm": 300, "width_mm": 200,
        "thickness_mm": 4.0, "quantity": 1}
PLY = {"id": "ply", "name": "Plywood offcut", "category": "plywood", "length_mm": 300, "width_mm": 200,
       "thickness_mm": 6.0, "quantity": 1}


def cross_with(t: float, length: float = 100.0, height: float = 40.0) -> dict:
    """The half-lap cross scaled to thickness ``t`` and strip length ``length``."""
    raw = cross_raw()
    raw["name"] = f"Cross {t:g} mm x {length:g}"
    raw["thickness_mm"] = t
    c = length / 2
    for part, edge in zip(raw["parts"], ("top", "bottom")):
        part["width_mm"], part["height_mm"] = length, height
        part["slots"] = [{"x_mm": c, "edge": edge, "width_mm": round(t + 0.2, 4), "depth_mm": height / 2}]
    raw["placements"][0]["n_offset_mm"] = c - t / 2
    raw["placements"][1]["n_offset_mm"] = c - t / 2
    return raw


def evaluate(proposals, materials=None, **extra):
    body = {"materials": materials or [CARD], "proposals": proposals, **extra}
    return client.post("/api/v2/proposals/evaluate", json=body)


@pytest.fixture(scope="module")
def mixed():
    bad_slot = cross_raw()
    bad_slot["name"] = "Wrong slot"
    bad_slot["parts"][0]["slots"][0]["width_mm"] = 3.0
    r = evaluate([cross_raw(), bad_slot, cross_with(6.0), cross_with(4.0, length=400), {"name": "x"}],
                 origin_note="written by hand for the test")
    assert r.status_code == 200, r.text
    return r.json()


def test_counts_come_from_the_run(mixed):
    c = mixed["counts"]
    assert c["proposed"] == 5
    assert c["schema_valid"] == 4
    assert c["compiled"] == 3
    assert c["verified"] == 1
    assert c["rejected"] == {"schema": 1, "compile": 1, "material": 2}
    # compiled means "reached the compiled stage or higher": the verified one and the two that fail on the stock
    assert c["compiled"] == 3
    assert c["by_stage"] == {"rejected": 2, "compiled": 2, "parts_fit_stock": 0, "layout_verified": 1, "joints_verified": 0}
    assert c["verified"] + sum(c["rejected"].values()) == c["proposed"]


def test_provenance_is_always_imported(mixed):
    prov = mixed["provenance"]
    assert prov["kind"] == "imported"
    assert prov["claimed_origin"] == "written by hand for the test"
    assert "did not generate" in prov["statement"]
    assert "gemini" not in json.dumps(mixed).lower()


def test_client_cannot_set_provenance_or_extra_fields():
    for extra in ({"provenance": {"kind": "gemini"}}, {"source": "gemini"}, {"kind": "gemini"}):
        r = evaluate([cross_raw()], **extra)
        assert r.status_code == 422, extra
    tagged = cross_raw()
    tagged["source"] = "gemini"
    r = evaluate([tagged]).json()
    assert r["results"][0]["status"] == "rejected" and r["results"][0]["failed_at"] == "schema"


def test_provenance_model_cannot_be_anything_but_imported():
    with pytest.raises(ValidationError):
        Provenance(kind="gemini")
    with pytest.raises(ValidationError):
        Provenance(kind="ai")


def test_no_network_client_code_in_the_engine():
    """No provider integration exists: the engine package imports no HTTP or socket client."""
    banned = ("import requests", "import httpx", "import urllib.request", "from urllib.request", "import socket",
              "import aiohttp", "google.generativeai", "from google import genai", "import openai", "import anthropic")
    for path in (_ROOT / "backend").glob("**/*.py"):
        if "tests" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        for needle in banned:
            assert needle not in text, f"{path.name} contains {needle!r}"


def test_verified_proposal_has_validated_placement_and_design(mixed):
    r = mixed["results"][0]
    assert r["status"] == "verified" and r["failed_at"] is None
    assert r["verification"]["stage"] == "layout_verified" and r["verification"]["label"] == "Layout verified"
    assert r["source"] == "imported" and r["design"]["source"] == "imported"
    assert r["design_id"] == canonical_design_id(Proposal.model_validate(cross_raw()))
    place = r["compatibility"]["placement"]
    assert place["success"] and place["status"] == "complete"
    assert place["validation"]["passed"] and place["validation"]["all_parts_placed"]
    assert {p["part_id"] for p in place["placed"]} == {"A", "B"}
    sheet = place["sheets"][0]
    assert (sheet["width_mm"], sheet["height_mm"]) == (300, 200)
    # part area in the response is the real outline area: 100 x 40 minus a 4.2 x 20 slot, twice
    assert sheet["part_area_mm2"] == pytest.approx(2 * (4000 - 84), abs=0.5)
    assert r["design"]["assembled_size_mm"] == {"width": 100.0, "depth": 100.0, "height": 40.0}
    assert len(r["design"]["assembly"]) == 2
    assert r["proposal"]["name"] == "Test cross"
    titles = [s["title"] for s in r["design"]["assembly_steps"]]
    assert titles[0] == "Cut and label the parts" and "Join the parts" in titles
    cut = r["design"]["assembly_steps"][0]["body"]
    assert "1 x A (100 x 40 mm)" in cut and "1 x B (100 x 40 mm)" in cut
    assert any("not a general 3D check" in c for c in r["design"]["constraints"])


def test_compile_rejection_gives_the_numbers(mixed):
    r = mixed["results"][1]
    assert (r["status"], r["failed_at"], r["design_id"]) == ("rejected", "compile", None)
    assert r["verification"]["stage"] == "rejected" and r["verification"]["failed_checks"] == ["C3"]
    f = next(f for f in r["findings"] if f["code"] == "SLOT_WIDTH")
    assert f["data"]["proposed_mm"] == 3.0 and f["data"]["required_mm"] == pytest.approx(4.2)
    assert r["design"] is None and r["proposal"] is None


def test_thickness_mismatch_is_rejected_on_the_stock(mixed):
    r = mixed["results"][2]
    assert (r["status"], r["failed_at"]) == ("rejected", "material")
    assert r["verification"]["stage"] == "compiled" and "C4" in r["verification"]["failed_checks"]
    assert r["design_id"].startswith("imported:")
    f = next(f for f in r["findings"] if f["code"] == "THICKNESS_TOO_THIN")
    assert "4 mm" in f["message"] and "5.7 mm" in f["message"]
    assert r["compatibility"]["verdict"] == "incompatible" and r["compatibility"]["placement"] is None


def test_part_too_large_is_rejected_with_sizes(mixed):
    r = mixed["results"][3]
    assert (r["status"], r["failed_at"]) == ("rejected", "material")
    f = next(f for f in r["findings"] if f["code"] == "PART_TOO_LARGE")
    assert "400 x 40 mm" in f["message"] and "290 x 190 mm" in f["message"]


def test_schema_rejection_names_the_fields(mixed):
    r = mixed["results"][4]
    assert (r["status"], r["failed_at"]) == ("rejected", "schema")
    assert r["verification"]["stage"] == "rejected" and r["verification"]["failed_checks"] == ["C1"]
    paths = {f["data"]["path"] for f in r["findings"]}
    assert "schema" in paths and "thickness_mm" in paths and "parts" in paths
    assert "Traceback" not in json.dumps(r)


def test_mixed_inventory_accepts_on_the_right_sheet():
    r = evaluate([cross_raw()], materials=[PLY, CARD]).json()["results"][0]
    assert r["status"] == "verified"
    used = {p["sheet_index"] for p in r["compatibility"]["placement"]["placed"]}
    sheets = r["compatibility"]["placement"]["sheets"]
    assert all(sheets[i]["material_id"] == "card" for i in used)
    excluded = [f for f in r["findings"] if f["code"] == "THICKNESS_TOO_THICK"]
    assert excluded and excluded[0]["severity"] == "warning"


def test_limits_and_malformed_requests():
    assert evaluate([cross_raw()] * 11).status_code == 422
    assert client.post("/api/v2/proposals/evaluate", content=b"not json",
                       headers={"content-type": "application/json"}).status_code == 400
    assert client.post("/api/v2/proposals/evaluate", json={"proposals": [cross_raw()]}).status_code == 422
    big = {"materials": [CARD], "proposals": [{"name": "x" * 300_000}]}
    assert client.post("/api/v2/proposals/evaluate", json=big).status_code == 413
    r = evaluate([cross_raw()], materials=[CARD, {**CARD}])           # duplicate material ids
    assert r.status_code == 422 and "detail" in r.json()


def test_evaluation_is_deterministic():
    a = evaluate([cross_raw(), cross_with(6.0)]).json()
    b = evaluate([cross_raw(), cross_with(6.0)]).json()
    assert a == b


# --- proposal-backed plan endpoints -------------------------------------------------------------

def plan_body(raw=None, **over):
    raw = raw or cross_raw()
    body = {"design_id": canonical_design_id(Proposal.model_validate(raw)), "materials": [CARD], "proposal": raw}
    body.update(over)
    return body


def test_compatibility_and_placement_accept_a_proposal():
    r = client.post("/api/v2/compatibility", json=plan_body())
    assert r.status_code == 200 and r.json()["verdict"] in ("compatible", "compatible_with_warnings")
    r = client.post("/api/v2/placement", json=plan_body())
    assert r.status_code == 200 and r.json()["success"] is True


def test_proposal_id_must_match_and_geometry_is_never_taken_from_the_client():
    r = client.post("/api/v2/placement", json=plan_body(design_id="imported:0000000000000000"))
    assert r.status_code == 409 and "does not match" in r.json()["error"]
    tampered = plan_body()
    tampered["proposal"]["parts"][0]["width_mm"] = 120          # id was computed for the 100 mm version
    assert client.post("/api/v2/placement", json=tampered).status_code == 409


def test_uncompilable_proposal_is_422_with_findings():
    raw = cross_raw()
    raw["parts"][0]["slots"][0]["width_mm"] = 3.0
    r = client.post("/api/v2/placement", json=plan_body(raw))
    assert r.status_code == 422
    assert any(f["code"] == "SLOT_WIDTH" for f in r.json()["findings"])


def test_sheet_svg_for_a_verified_proposal():
    r = client.post("/api/v2/sheet.svg?sheet=0", json=plan_body())
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert 'id="part-A"' in r.text and 'id="part-B"' in r.text and "viewBox" in r.text


def test_sheet_svg_refused_when_the_layout_is_not_complete():
    r = client.post("/api/v2/sheet.svg?sheet=0", json=plan_body(cross_with(6.0)))   # 4 mm cardboard cannot hold it
    assert r.status_code == 409


def test_sheet_svg_refuses_material_the_design_cannot_use_for_existing_designs():
    """Found while testing proposals: the placer alone ignores thickness, so a cutting sheet used to be
    produced for 6 mm plywood against a 4 mm phone stand. The compatibility check now runs first."""
    body = {"design_id": "phone-stand", "materials": [PLY]}
    r = client.post("/api/v2/sheet.svg?sheet=0", json=body)
    assert r.status_code == 409
    assert "cutting sheet cannot be generated" in r.json()["error"]
    ok = client.post("/api/v2/sheet.svg?sheet=0", json={"design_id": "phone-stand", "materials": [CARD]})
    assert ok.status_code == 200 and "viewBox" in ok.text


def test_existing_designs_still_work_without_a_proposal():
    body = {"design_id": "phone-stand", "materials": [CARD]}
    r = client.post("/api/v2/placement", json=body)
    assert r.status_code == 200 and r.json()["success"] is True and len(r.json()["placed"]) == 4
    assert client.post("/api/v2/placement", json={**body, "design_id": "nope"}).status_code == 404


# --- prompt export --------------------------------------------------------------------------------

def test_prompt_contains_measurements_and_no_identifiers():
    r = client.post("/api/v2/proposals/prompt", json={"materials": [CARD, PLY]})
    assert r.status_code == 200
    text = r.json()["prompt"]
    assert "300 x 200 mm, 4 mm thick, quantity 1" in text and "6 mm thick" in text
    assert "Shoebox" not in text and "Plywood offcut" not in text and '"card"' not in text
    assert "thickness_mm + 0.2" in text and "flat-sheet/1" in text


def test_prompt_example_is_a_valid_proposal():
    example = json.loads(proposal_eval._EXAMPLE)
    assert compile_proposal(Proposal.model_validate(example)).ok
