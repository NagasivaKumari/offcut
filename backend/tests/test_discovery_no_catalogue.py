"""
Discovery is not a catalogue (the product correction of 2026-12-04).

Offcut must not pick a product from a fixed list and check it against a scrap. These tests prove the AI discovery path cannot do that,
on seven kinds of inventory, with no network and no provider:
  * the discovery modules contain no reference to the template registry, the design generators or any product name;
  * a run returns exactly the concepts the (fixture) model returned, compiled from its own geometry. No registered template is added,
    ranked, substituted or offered when the model fails, replies badly or finds nothing;
  * the registered phone stand still exists, in a separate library that discovery never touches, and is labelled builtin while every
    discovery result is labelled imported with AI provenance;
  * each inventory gets its own request and its own verdict; the same reply on another inventory is judged again, not replayed;
  * invalid generated geometry is rejected by the real compiler and validator, and only a verified layout yields a cutting sheet;
  * the report says what is unknown or not modelled, refuses an inventory with nothing to place on, and the prompt, schema and parser
    agree on their limits.
The replies are hand-written fixtures standing in for a model. They are not output of any AI service, and nothing here is a live result.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from shapely.geometry import Polygon

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication"), str(Path(__file__).parent)]

import offcut.ai_discovery as AI                                     # noqa: E402
import offcut.ai_providers as R                                      # noqa: E402
from offcut.discovery_report import inventory_report                 # noqa: E402
from offcut.models import MaterialIn                                 # noqa: E402
from test_ai_api import Env, client, env                             # noqa: E402,F401  (fixtures)
from test_ai_router import Calls, ok                                 # noqa: E402
from test_discovery_inventories import (DAMAGE, HOLE, INV, L_OUTLINE, assert_inside_real_scrap, body_for, concept, cross_lap,  # noqa: E402
                                        discover, mat, plate, rect, reply, stock_of)

L_DEMO = mat("demo-L", "cardboard", 420, 297, 4, outline=[[0, 0], [420, 0], [420, 150], [200, 150], [200, 297], [0, 297]],
             damaged=[[[30, 30], [60, 30], [60, 60], [30, 60]], [[380, 0], [420, 0], [420, 30], [380, 30]]], flute="length")
PLYWOOD = [mat("P1", "plywood", 220, 120, 6, flute="length"), mat("P2", "plywood", 150, 90, 6, flute="width"), mat("P3", "plywood", 80, 60, 6)]
TINY = mat("T1", "plywood", 9, 9, 3)
OTHER = mat("O1", "other", 150, 100, 3)
BANNED = re.compile(r"\bphone\b|phone-stand|\bstand\b|\btray\b|organi[sz]er|\bcoasters?\b|\bdivider\b|list_templates|get_template|suggest_ideas|"
                    r"from \.generators|from \.templates|PHONE_STAND", re.I)


def body_of(*materials, concepts=3):
    return {"materials": list(materials), "concepts": concepts}


def results_and_candidates(r):
    j = r.json()
    return j["evaluation"]["results"], j["candidates"]


# --- no catalogue anywhere on the discovery path -------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["ai_api.py", "ai_discovery.py", "ai_providers.py", "discovery_report.py"])
def test_the_discovery_modules_have_no_reference_to_the_template_registry_or_any_product(name):
    src = (_ROOT / "backend" / "offcut" / name).read_text(encoding="utf-8")
    assert BANNED.findall(src) == []


def test_the_prompts_and_schema_name_no_product_for_any_inventory():
    for materials in ([INV[k] for k in sorted(INV)], [L_DEMO], PLYWOOD, [OTHER]):
        ms = [MaterialIn.model_validate(m) for m in materials]
        for n in (1, 2, 3):
            req = AI.build_request_v3(ms, n)
            text = req.system + "\n" + req.user + "\n" + json.dumps(req.response_schema)
            assert BANNED.findall(text) == [], (n, BANNED.findall(text))


def test_the_registered_template_still_exists_but_only_in_a_separate_library(client):
    lib = client.get("/api/v2/designs").json()["designs"]
    assert [d["id"] for d in lib] == ["phone-stand"] and lib[0]["source"] == "builtin"


# --- a run returns what the model returned, from its own geometry, and nothing else ---------------------------------------------
def scenarios():
    sc = stock_of(L_DEMO)
    scp = stock_of(PLYWOOD[0])
    sco = stock_of(OTHER)
    return {
        "L cardboard with a hole and a damaged corner": (body_of(L_DEMO), [
            concept("Arm plate", plate(sc, "Arm plate", rect(180, 100)), ["demo-L"]),
            concept("Upper strip", plate(sc, "Upper strip", rect(150, 80)), ["demo-L"])]),
        "rectangular cardboard": (body_for("A"), [concept("Plate", plate(stock_of(INV["A"]), "Plate", rect(250, 150), "along_u"), ["A"])]),
        "several small plywood scraps, different grain": (body_of(*PLYWOOD), [
            concept("Two strips", cross_lap(scp, "Two strips", 130, 70, 6), ["P1", "P2"]),
            concept("Grain strip", plate(scp, "Grain strip", rect(200, 30), "along_u"), ["P1"])]),
        "acrylic with a hole": (body_for("D"), [concept("Side plate", plate(stock_of(INV["D"]), "Side plate", rect(45, 85)), ["D"])]),
        "damaged MDF": (body_for("E"), [concept("Right plate", plate(stock_of(INV["E"]), "Right plate", rect(120, 85)), ["E"])]),
        "material recorded only as other": (body_of(OTHER), [concept("Small plate", plate(sco, "Small plate", rect(100, 60)), ["O1"])]),
    }


@pytest.mark.parametrize("label", sorted(scenarios()))
def test_a_run_returns_exactly_the_models_concepts_compiled_from_its_own_geometry(label, env, client):
    body, concepts = scenarios()[label]
    r, calls = discover(env, client, body, [ok(reply(*concepts))])
    assert r.status_code == 200, r.text
    results, cands = results_and_candidates(r)
    assert len(results) == len(cands) == len(concepts) and calls.count == {"gemini": 1, "groq": 0}      # nothing was added to the model's list
    for c, res, cand in zip(concepts, results, cands):
        assert cand["concept"]["title"] == c["title"]
        assert res["source"] == "imported" and str(res["design_id"]).startswith("imported:")             # compiled from the reply, never a template
        assert res["design"]["id"] == res["design_id"]
        assert res["status"] == "verified"
    j = r.json()
    assert j["evaluation"]["provenance"]["kind"] == "ai" and j["evaluation"]["provenance"]["mode"] == "live"
    assert BANNED.findall(json.dumps(j)) == []


def test_discovery_results_are_distinguishable_from_the_library(env, client):
    body, concepts = scenarios()["rectangular cardboard"]
    r, _ = discover(env, client, body, [ok(reply(*concepts))])
    lib_ids = {d["id"] for d in client.get("/api/v2/designs").json()["designs"]}
    res = r.json()["evaluation"]["results"][0]
    assert res["design_id"] not in lib_ids and res["source"] == "imported" and r.json()["evaluation"]["provenance"]["kind"] == "ai"


@pytest.mark.parametrize("answer", [
    pytest.param("provider failure", id="provider-failure"), pytest.param("prose", id="prose"),
    pytest.param("no result", id="no-result"), pytest.param("truncated", id="truncated"),
    pytest.param("too long", id="over-limit"), pytest.param("unknown piece", id="unknown-piece"),
])
def test_when_the_ai_fails_nothing_is_substituted(answer, env, client):
    body, concepts = scenarios()["L cardboard with a hole and a damaged corner"]
    one = concepts[0]
    groq = None
    if answer == "provider failure":
        script, groq = [R.ProviderFailure(R.QUOTA, "quota", 429)], [R.ProviderFailure(R.QUOTA, "quota", 429)]
    elif answer == "prose":
        script = [ok("Here are some ideas for your scrap.")]
    elif answer == "no result":
        script = [ok(reply(reason="Too little usable material around the damage."))]
    elif answer == "truncated":
        script = [ok(reply(one), finish="MAX_TOKENS")]
    elif answer == "too long":
        script = [ok(reply({**one, "title": "x" * (AI.TEXT_LIMITS_V3["title"] + 1)}))]
    else:
        script = [ok(reply({**one, "inventory_pieces_used": ["not-in-inventory"]}))]
    r, _ = discover(env, client, body, script, groq=groq)
    j = r.json()
    assert r.status_code == 200 and j["evaluation"] is None and j["candidates"] == []        # no design of any kind
    assert BANNED.findall(json.dumps(j)) == []
    assert j["record"]["outcome"] != "VERIFIED"


# --- different inventories are judged on their own geometry --------------------------------------------------------------------
def test_the_same_reply_on_another_inventory_is_judged_again_not_replayed(env, client):
    sa = stock_of(INV["A"])
    big = concept("Large plate", plate(sa, "Large plate", rect(250, 150), "along_u"), ["A"])
    r, _ = discover(env, client, body_for("A"), [ok(reply(big))])
    assert r.json()["evaluation"]["results"][0]["status"] == "verified"
    # the same proposal text offered on the acrylic scrap: another class, another outline, a hole. The engine decides afresh.
    on_d = concept("Large plate", plate(sa, "Large plate", rect(250, 150), "along_u"), ["D"])
    r2, _ = discover(env, client, body_for("D"), [ok(reply(on_d))])
    res = r2.json()["evaluation"]["results"][0]
    assert res["status"] == "rejected" and res["failed_at"] == "material"


def test_several_plywood_scraps_with_different_grain_each_supply_what_they_can(env, client):
    scp = stock_of(PLYWOOD[0])
    cs = [concept("Two strips", cross_lap(scp, "Two strips", 130, 70, 6), ["P1", "P2"]),
          concept("Grain strip on the long piece", plate(scp, "Grain strip on the long piece", rect(200, 30), "along_u"), ["P1"]),
          concept("Grain strip across the other grain", plate(scp, "Grain strip across the other grain", rect(200, 30), "along_v"), ["P1"])]
    r, _ = discover(env, client, body_of(*PLYWOOD), [ok(reply(*cs))])
    results, cands = results_and_candidates(r)
    used = [{s["material_id"] for s in x["compatibility"]["placement"]["sheets"] if s["parts_placed"]} if x["status"] == "verified" else set() for x in results]
    assert [x["status"] for x in results] == ["verified", "verified", "rejected"]
    assert used[0] == {"P1", "P2"}                   # two strips that cannot share a piece are cut from two different scraps
    assert used[1] == {"P1"}                         # a 200 mm strip whose grain must run along it fits only the piece with grain along x
    assert results[2]["failed_at"] == "material"     # needs grain along its short side over 200 mm: no piece has that
    assert_inside_real_scrap(results[0])
    assert_inside_real_scrap(results[1])


def test_the_demo_l_scrap_with_a_hole_and_a_damaged_corner_keeps_every_part_clear_of_both(env, client):
    body, concepts = scenarios()["L cardboard with a hole and a damaged corner"]
    r, _ = discover(env, client, body, [ok(reply(*concepts))])
    for res in r.json()["evaluation"]["results"]:
        assert res["status"] == "verified"
        sheet = res["compatibility"]["placement"]["sheets"][0]
        assert len(sheet["damaged"]) == 2 and sheet["outline"] is not None
        assert_inside_real_scrap(res)


def test_material_recorded_as_other_is_checked_for_geometry_only_and_says_so(env, client):
    j = client.post("/api/v2/ai/discover/preview", json=body_of(OTHER)).json()
    piece = j["inventory_report"]["pieces"][0]
    assert [u["code"] for u in piece["unknowns"]] == ["MATERIAL_UNKNOWN"] and not piece["unknowns"][0]["blocks"] and piece["usable"]
    proc = j["inventory_report"]["process"]
    assert "has not been measured" in " ".join(proc["assumed"]) and "strength, stiffness, load or stability" in proc["not_modelled"]
    assert "cutting method and slot fit are not modelled" in j["user_prompt"] and "Not modelled" in j["user_prompt"]
    r, _ = discover(env, client, body_of(OTHER), [ok(reply(*[c for c in scenarios()["material recorded only as other"][1]]))])
    res = r.json()["evaluation"]["results"][0]
    assert res["status"] == "verified" and res["verification"]["stage"] == "layout_verified"        # geometry only: never "joints", never "strong"
    assert any(f["code"] == "CATEGORY_UNTESTED" for f in res["findings"])                          # the engine's own warning travels with the result
    assert {n["item"] for n in res["not_checked"]} >= {"structural", "assembly_sequence"}


# --- not enough material ----------------------------------------------------------------------------------------------------
def test_an_inventory_with_nothing_to_place_on_is_refused_before_anything_is_built(env, client):
    r = client.post("/api/v2/ai/discover/preview", json=body_of(TINY))
    assert r.status_code == 422 and r.json()["code"] == "NO_INVENTORY"
    rep = r.json()["inventory_report"]
    assert rep["can_discover"] is False and rep["pieces"][0]["usable"] is False
    assert [u["code"] for u in rep["pieces"][0]["unknowns"] if u["blocks"]] == ["NO_PLACEABLE_AREA"]
    assert "T1" in rep["blocked_reason"] and "no material is left" in rep["blocked_reason"]
    env.configure()
    r2 = client.post("/api/v2/ai/discover/run", json={**body_of(TINY), "approval": "0" * 64})
    assert r2.status_code == 422 and r2.json()["code"] == "NO_INVENTORY"                            # not even a gate message: there is nothing to ask about


def test_a_piece_with_nothing_to_place_on_does_not_stop_the_others(client):
    j = client.post("/api/v2/ai/discover/preview", json=body_of(TINY, INV["A"])).json()
    pieces = {p["id"]: p for p in j["inventory_report"]["pieces"]}
    assert pieces["T1"]["usable"] is False and pieces["A"]["usable"] is True and j["inventory_report"]["can_discover"] is True
    assert "no material is left to place a part on" in j["user_prompt"]


# --- invalid generated geometry is rejected by the real engine ------------------------------------------------------------------
def _collision():
    p = plate(stock_of(INV["A"]), "Collision", rect(100, 50))
    p["parts"].append({**p["parts"][0], "id": "P2"})
    p["assembly"].append({**p["assembly"][0], "instance": "P2"})
    return p


def _slot_too_deep():
    p = cross_lap(stock_of(INV["A"]), "Deep", 120, 50, 4)
    p["parts"][0]["slots"][0]["depth_mm"] = 40
    return p


@pytest.mark.parametrize("name,proposal,code", [
    ("bow-tie outline", plate(stock_of(INV["A"]), "Bow tie", [[0, 0], [100, 100], [100, 0], [0, 100]]), "OUTLINE_SELF_INTERSECTS"),
    ("slot deeper than half the part", _slot_too_deep(), "SLOT_DEPTH"),
    ("two pieces occupying the same volume", _collision(), "ASSEMBLY_COLLISION"),
    ("a stock class the inventory does not have", plate("sc-deadbeef0000", "Wrong class", rect(50, 50)), "NO_STOCK_IN_CLASS"),
    ("thinner than the sheet", plate(stock_of(INV["A"]), "Sliver", rect(100, 2)), "DIMENSION_RANGE"),
    ("larger than the sheet", plate(stock_of(INV["A"]), "Oversize", rect(295, 195)), "PART_TOO_LARGE"),
])
def test_invalid_generated_geometry_is_rejected_with_the_engines_own_reason(name, proposal, code, env, client):
    r, _ = discover(env, client, body_for("A"), [ok(reply(concept(name, proposal, ["A"])))])
    res = r.json()["evaluation"]["results"][0]
    assert res["status"] == "rejected" and res["verification"]["stage"] != "joints_verified" and res["failed_at"] in ("compile", "material")
    assert code in {f["code"] for f in res["findings"] if f["severity"] == "error"}
    assert not ((res["compatibility"] or {}).get("placement") or {}).get("placed")                # no layout for a rejected design
    assert r.json()["candidates"][0]["status"] == "rejected"


# --- the cutting layout is the verified generated geometry ----------------------------------------------------------------------
def test_the_cutting_sheet_is_made_only_from_a_verified_layout_of_the_generated_parts(env, client):
    sc = stock_of(L_DEMO)
    good = concept("Arm plate", plate(sc, "Arm plate", rect(180, 100)), ["demo-L"])
    bad = concept("Oversize", plate(sc, "Oversize", rect(400, 280)), ["demo-L"])
    r, _ = discover(env, client, body_of(L_DEMO, concepts=2), [ok(reply(good, bad))])
    ok_res, bad_res = r.json()["evaluation"]["results"]
    assert ok_res["status"] == "verified" and bad_res["status"] == "rejected"
    placement = ok_res["compatibility"]["placement"]
    placed = placement["placed"][0]
    assert placement["validation"]["passed"] and placement["status"] == "complete"
    assert Polygon(placed["outline"]).area == pytest.approx(180 * 100)                          # the layout holds the generated part, at its size
    assert ok_res["design"]["geometry"][0]["solid_area_mm2"] == pytest.approx(180 * 100)
    body = {"design_id": ok_res["design_id"], "materials": [L_DEMO], "proposal": ok_res["proposal"]}
    svg = client.post("/api/v2/sheet.svg?sheet=0", json=body)
    assert svg.status_code == 200 and svg.headers["content-type"].startswith("image/svg+xml"), svg.text[:300]
    polys = re.findall(r'<polygon class="cut" points="([^"]+)"', svg.text)
    assert len(polys) == 1
    pts = [tuple(map(float, p.split(","))) for p in polys[0].split()]
    assert Polygon(pts).area == pytest.approx(180 * 100)                                        # the sheet draws exactly the verified part
    refused = client.post("/api/v2/sheet.svg?sheet=0", json={"design_id": bad_res["design_id"] or "imported:0000000000000000",
                                                              "materials": [L_DEMO], "proposal": bad_res["proposal"]})
    assert refused.status_code in (404, 409, 422) and not refused.headers["content-type"].startswith("image/svg+xml")      # a rejected design gets no cutting sheet


# --- the prompt, the schema and the parser agree --------------------------------------------------------------------------------
def test_the_prompt_states_every_limit_the_parser_enforces():
    s = AI.system_prompt_v3(3)
    for key, limit in AI.TEXT_LIMITS_V3.items():
        assert f"{key} {limit}" in s
    assert f"no_result_reason {AI.NO_RESULT_LIMIT}" in s and f"at most {AI.LIST_LIMIT} items" in s and f"{AI.ITEM_LIMIT} characters each" in s


@pytest.mark.parametrize("n", [1, 2, 3])
def test_the_schema_the_prompt_and_the_parser_agree_on_shape_and_count(n):
    ms = [MaterialIn.model_validate(INV["A"])]
    req = AI.build_request_v3(ms, n)
    sch = req.response_schema
    item = sch["properties"]["concepts"]["items"]
    assert sorted(item["required"]) == sorted(AI.CONCEPT_KEYS_V3) and set(item["properties"]) == AI.CONCEPT_KEYS_V3
    assert sch["properties"]["concepts"]["maxItems"] == n and sch["required"] == ["concepts", "no_result_reason"]
    part = item["properties"]["proposal"]["properties"]["parts"]["items"]
    assert "grain" in part["required"] and set(part["required"]) == set(part["properties"])
    assert req.max_concepts == n and ("exactly 1 concept" in req.system) == (n == 1)
    assert "1 to 1" not in req.system + req.user and "up to 1 " not in req.user                 # the wording defect is gone
    assert (f"up to {n} useful objects" in req.user) == (n > 1)
    stock = item["properties"]["proposal"]["properties"]["stock_group"]["enum"]
    assert stock == list(req.stock_class_ids)


@pytest.mark.parametrize("key", sorted(AI.TEXT_LIMITS_V3))
def test_the_parser_rejects_each_text_just_over_its_stated_limit_and_accepts_it_at_the_limit(key):
    c = concept("Plate", plate(stock_of(INV["A"]), "Plate", rect(100, 50)), ["A"])
    limit = AI.TEXT_LIMITS_V3[key]
    assert AI.parse_reply_v3(reply({**c, key: "x" * limit}), ["A"], 3)["concepts"]
    with pytest.raises(AI.AiDiscoveryError):
        AI.parse_reply_v3(reply({**c, key: "x" * (limit + 1)}), ["A"], 3)
