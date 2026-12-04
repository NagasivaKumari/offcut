"""
Measurement provenance: a saved remnant's geometry is derived from a cut layout and is never described as measured or as typed by
the user; a piece the user entered is described as typed by them, with whether it was physically measured left unrecorded.

Checked on every place the engine describes a piece: the discovery prompt (v1, v2 and v3), the inventory report, the preview
route and the allocation engine's root pieces. No provider is called. An inventory of user-entered pieces only must produce
exactly the request it produced before, so every existing request hash and approval is unchanged.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication"), str(Path(__file__).parent)]

import offcut.ai_discovery as AI                                     # noqa: E402
import offcut.ai_providers as R                                      # noqa: E402
from offcut.allocation import root_pieces                            # noqa: E402
from offcut.discovery_report import inventory_report                 # noqa: E402
from offcut.models import MaterialIn                                 # noqa: E402
from test_ai_api import client                                       # noqa: E402,F401  (fixture)

SCRAP = {"id": "SCR-AAAAAA#1", "name": "scrap", "category": "cardboard", "length_mm": 300, "width_mm": 200, "thickness_mm": 4.0,
         "quantity": 1, "flute_dir": "length"}
REMNANT = {"id": "RMN-0000000000000a", "name": "remnant", "category": "cardboard", "length_mm": 200, "width_mm": 150, "thickness_mm": 4.0,
           "quantity": 1, "flute_dir": "length", "outline_mm": [[0, 0], [200, 0], [200, 70], [70, 70], [70, 150], [0, 150]],
           "measurement_source": "derived_from_cut_layout"}
DEMO_L = json.loads((_ROOT / "submission" / "demo" / "demo-L-inventory.json").read_text(encoding="utf-8"))
DERIVED_WORDS = "derived from a saved cut layout, not physically measured (measured: false)"


def mats(*raw):
    return [MaterialIn.model_validate(r) for r in raw]


def piece_line(user: str, pid: str) -> str:
    return next(line for line in user.splitlines() if line.startswith(f"- id {pid}"))


def test_the_field_defaults_to_user_entered_and_refuses_anything_else():
    assert MaterialIn.model_validate(SCRAP).measurement_source == "user_entered"
    assert MaterialIn.model_validate(REMNANT).measurement_source == "derived_from_cut_layout"
    with pytest.raises(Exception):
        MaterialIn.model_validate({**SCRAP, "measurement_source": "measured"})       # no client can claim a measurement


@pytest.mark.parametrize("version", ["v1", "v2", "v3"])
def test_the_prompt_says_a_remnant_is_derived_and_never_typed_or_measured(version):
    ms = mats(SCRAP, REMNANT)
    if version == "v1":
        user = "\n".join(AI._inventory_block(ms))
    elif version == "v2":
        user = AI.build_request_v2(ms).user
    else:
        user = AI.build_request_v3(ms, 3).user
    rem, scrap = piece_line(user, REMNANT["id"]), piece_line(user, SCRAP["id"])
    assert DERIVED_WORDS in rem and "typed by the user" not in rem
    assert "typed by the user" in scrap and "derived" not in scrap and "measured: false" not in scrap
    header = user.splitlines()[0]
    assert "typed by the user" not in header and "given per piece" in header     # the header no longer speaks for every piece


def test_the_v3_prompt_lists_the_derived_geometry_as_not_confirmed():
    user = AI.build_request_v3(mats(SCRAP, REMNANT), 3).user
    i = user.index("Not known or not confirmed")
    assert f"- id {REMNANT['id']}: its size, outline and excluded regions were derived from a saved cut layout" in user[i:]


def test_the_report_distinguishes_the_two_sources():
    rep = inventory_report(mats(SCRAP, REMNANT))
    p = {x["id"]: x for x in rep["pieces"]}
    assert p[REMNANT["id"]]["measurement"] == {"source": "derived_from_cut_layout", "measured": False,
                                               "note": "derived from a saved cut layout, not physically measured"}
    assert p[SCRAP["id"]]["measurement"]["source"] == "user_entered" and p[SCRAP["id"]]["measurement"]["measured"] is None
    assert "typed by the user" in p[SCRAP["id"]]["measurement"]["note"]
    assert "DIMENSIONS_DERIVED" in [u["code"] for u in p[REMNANT["id"]]["unknowns"]]
    assert "DIMENSIONS_DERIVED" not in [u["code"] for u in p[SCRAP["id"]]["unknowns"]]
    derived = next(u for u in p[REMNANT["id"]]["unknowns"] if u["code"] == "DIMENSIONS_DERIVED")
    assert derived["blocks"] is False                                             # it limits claims; the piece is still usable
    assert "derived from a cut layout" in rep["standing_note"] and "typed by you" in rep["standing_note"]
    assert all(x["measurement"]["measured"] is not True for x in rep["pieces"])  # nothing is ever reported as measured


def test_an_inventory_of_typed_pieces_is_described_exactly_as_before():
    rep = inventory_report(mats(SCRAP))
    assert rep["standing_note"].startswith("Dimensions, outline and thickness are typed by the user")
    user = AI.build_request_v2(mats(SCRAP)).user
    assert user.splitlines()[0] == "Inventory (millimetres; typed by the user, measurement confidence unknown; condition not recorded)."
    assert "measurement:" not in user


def test_the_pending_approved_demo_request_is_unchanged():
    req = AI.build_request_v2(mats(*DEMO_L))
    assert AI.request_hash_v2(req) == "d25ba83d0420742737679566ad523f4858755d56953d9df6465ab2bc30b527d9"


def test_the_preview_route_reports_the_remnant_as_derived(client):
    j = client.post("/api/v2/ai/discover/preview", json={"materials": [SCRAP, REMNANT], "concepts": 3}).json()
    p = {x["id"]: x for x in j["inventory_report"]["pieces"]}
    assert p[REMNANT["id"]]["measurement"]["source"] == "derived_from_cut_layout" and p[REMNANT["id"]]["measurement"]["measured"] is False
    assert DERIVED_WORDS in piece_line(j["user_prompt"], REMNANT["id"])


def test_the_allocation_engine_keeps_the_derived_source_of_a_remnant_used_as_stock():
    pieces = {p.id: p for p in root_pieces(mats(SCRAP, REMNANT))}
    assert pieces[REMNANT["id"]].measurement_source == "derived_from_cut_layout"
    assert pieces[SCRAP["id"]].measurement_source == "user_entered"


def test_the_allocation_route_reports_each_root_piece_with_its_own_source(client):
    divider = json.loads((_ROOT / "prototype" / "pen-brush-divider" / "proposal.json").read_text(encoding="utf-8"))
    from offcut.stock_groups import stock_class_id
    divider["stock_group"] = stock_class_id("cardboard", 4.0)
    r = client.post("/api/v2/allocation/plan", json={"materials": [SCRAP, REMNANT], "proposals": [divider], "search": "given_order"})
    assert r.status_code == 200, r.text
    roots = {p["id"]: p for p in r.json()["pieces"] if p["parent_id"] is None}
    assert roots[REMNANT["id"]]["measurement_source"] == "derived_from_cut_layout"
    assert roots[SCRAP["id"]]["measurement_source"] == "user_entered"
    assert r.json()["check"]["passed"] is True                                    # the independent allocation check is unaffected
