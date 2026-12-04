"""
Scrap-driven discovery (discover-v3) end to end, on five different inventories.

What is proved here, with no network and no provider:
  * every request is built from the inventory the user selected: its ids, real outline, excluded regions, thickness, quantity and
    grain are in the prompt and nothing from another inventory is, and no product (phone stand or any other) is named;
  * the replies are hand-written strings, played through the REAL router, the REAL strict parser and the REAL verification ladder
    on the REAL inventory. A reply is never trusted: the engine's verdict is what the response reports;
  * a candidate cannot leave the real scrap. Every placed outline in every response is re-tested here with Shapely against the
    real outline and every excluded region, at the engine's own margin (nothing is loosened);
  * unknown thickness is reported with its reason, a provider failure or a bad reply yields no candidate, and a model that
    finds nothing says so.
The replies are fixtures that stand in for a model. Nothing here is output of an AI service, and no test asserts a product name.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication"), str(Path(__file__).parent)]

import offcut.ai_api as A                                            # noqa: E402
import offcut.ai_providers as R                                      # noqa: E402
from offcut.ai_discovery import (MAX_CONCEPTS_V3, PROMPT_VERSION_V2, PROMPT_VERSION_V3, AiDiscoveryError, build_request_v2,  # noqa: E402
                                 build_request_v3, parse_reply_v3, system_prompt_v3)
from offcut.discovery_report import find_duplicates, inventory_report   # noqa: E402
from offcut.models import MaterialIn                                 # noqa: E402
from offcut.stock_groups import stock_class_id                       # noqa: E402
from test_ai_api import Env, client, env                             # noqa: E402,F401  (fixtures)
from test_ai_router import ENV, Calls, ok                            # noqa: E402

EDGE_MARGIN = 5.0                  # PlanSettings default; the engine's own value, never changed here
L_OUTLINE = [[0, 0], [180, 0], [180, 60], [80, 60], [80, 140], [0, 140]]
HOLE = [[60, 40], [90, 40], [90, 60], [60, 60]]
DAMAGE = [[0, 0], [60, 0], [60, 40], [0, 40]]
PRIVATE = "private scrap name"


def mat(mid, category, length, width, thickness, quantity=1, outline=None, damaged=None, flute=None):
    m = {"id": mid, "name": f"{PRIVATE} {mid}", "category": category, "length_mm": length, "width_mm": width,
         "thickness_mm": thickness, "quantity": quantity}
    if outline:
        m["outline_mm"] = outline
    if damaged:
        m["damaged_mm"] = damaged
    if flute:
        m["flute_dir"] = flute
    return m


# The five inventories of the task.
INV = {
    "A": mat("A", "cardboard", 300, 200, 4, flute="length"),
    "B": mat("B", "cardboard", 180, 140, 4, outline=L_OUTLINE),
    "C": mat("C", "plywood", 220, 120, 6, quantity=2),
    "D": mat("D", "acrylic", 150, 100, 3, damaged=[HOLE]),
    "E": mat("E", "mdf", 200, 100, 5, damaged=[DAMAGE]),
}


def stock_of(m):
    return stock_class_id(m["category"], m["thickness_mm"])


# --- proposal builders (flat-sheet/2). Sizes are chosen from each inventory by hand; the engine decides what holds. ------------
def rect(w, h):
    return [[0, 0], [w, 0], [w, h], [0, h]]


def _part(pid, outline, slots=(), grain="any"):
    return {"id": pid, "label": pid, "quantity": 1, "grain": grain, "outline_mm": outline, "slots": list(slots)}


def _proposal(stock, name, parts, assembly, joints=()):
    return {"schema": "flat-sheet/2", "name": name, "purpose": f"{name}: a test fixture, not a model's design", "stock_group": stock,
            "parts": parts, "assembly": assembly, "joints": list(joints), "assembly_steps": ["Cut the parts."], "assumptions": []}


def plate(stock, name, outline, grain="any"):
    return _proposal(stock, name, [_part("P1", outline, grain=grain)],
                     [{"instance": "P1", "u_axis": "x", "v_axis": "y", "n_axis": "z", "u_offset_mm": 0, "v_offset_mm": 0, "n_offset_mm": 0}])


def cross_lap(stock, name, length, height, t):
    c = length / 2
    slot = lambda edge: {"id": "s1", "edge": edge, "at_mm": c, "depth_mm": height / 2}  # noqa: E731
    return _proposal(
        stock, name, [_part("A", rect(length, height), [slot("v_min")]), _part("B", rect(length, height), [slot("v_max")])],
        [{"instance": "A", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": c - t / 2},
         {"instance": "B", "u_axis": "z", "v_axis": "y", "n_axis": "x", "n_offset_mm": c - t / 2}],
        [{"id": "j1", "type": "cross_lap", "a": "A/s1", "b": "B/s1", "seat": "mutual_bottoms", "insert": "-y"}])


def concept(title, proposal, pieces, problem="a problem the fixture states", why="why this fixture suits the piece"):
    return {"title": title, "problem_solved": problem, "why_this_scrap": why, "intended_use": "use stated by the fixture",
            "why_useful": "the fixture's words", "inventory_pieces_used": pieces, "proposal": proposal,
            "utilization_note": "model note", "remnants_note": "model note", "assumptions": ["sizes as typed"], "risks": ["untested fit"]}


def reply(*concepts, reason=""):
    return json.dumps({"concepts": list(concepts), "no_result_reason": reason})


def scenario(key):
    """(concepts, expected verified?) for each inventory. Each has at least one design that holds and one that cannot."""
    m = INV[key]
    sc, ids = stock_of(m), [m["id"]]
    if key == "A":
        return [(concept("Divider", cross_lap(sc, "Divider", 120, 50, 4), ids), True),
                (concept("Lid plate", plate(sc, "Lid plate", rect(250, 150), "along_u"), ids), True),
                (concept("Oversize plate", plate(sc, "Oversize plate", rect(295, 195)), ids), False)]
    if key == "B":
        return [(concept("Arm strip", plate(sc, "Arm strip", rect(160, 45)), ids), True),
                (concept("L bracket", plate(sc, "L bracket", [[0, 0], [150, 0], [150, 40], [60, 40], [60, 110], [0, 110]]), ids), True),
                (concept("Bounding-box plate", plate(sc, "Bounding-box plate", rect(170, 120)), ids), False)]
    if key == "C":
        return [(concept("Divider", cross_lap(sc, "Divider", 100, 40, 6), ids), True),
                (concept("Plate", plate(sc, "Plate", rect(200, 100)), ids), True),
                (concept("Cardboard design", plate(stock_class_id("cardboard", 4.0), "Cardboard design", rect(100, 50)), ids), False)]
    if key == "D":
        return [(concept("Side plate", plate(sc, "Side plate", rect(45, 85)), ids), True),
                (concept("Plate across the hole", plate(sc, "Plate across the hole", rect(120, 80)), ids), False)]
    return [(concept("Right plate", plate(sc, "Right plate", rect(120, 85)), ids), True),
            (concept("Plate across the damage", plate(sc, "Plate across the damage", rect(190, 90)), ids), False)]


def body_for(*keys, concepts=3, extra=None):
    return {"materials": [copy.deepcopy(INV[k]) for k in keys], "concepts": concepts, **(extra or {})}


def approve(env, client, body):
    j = client.post("/api/v2/ai/discover/preview", json=body).json()
    env.mp.setenv(A.LIVE_VAR, "1")
    env.mp.setenv(A.APPROVED_VAR, j["approval_sha256"])
    return j["approval_sha256"]


def discover(env, client, body, script, groq=None):
    """Configure, approve this exact request, answer it from ``script`` (a list of provider replies), and run it."""
    env.configure()
    approval = approve(env, client, body)
    calls = Calls(gemini=script, groq=groq)
    env.transports(calls)
    r = client.post("/api/v2/ai/discover/run", json={**body, "approval": approval})
    return r, calls


# --- independent geometry ----------------------------------------------------------------------------------------------------
def sheet_polygons(sheet):
    material = Polygon(sheet["outline"]) if sheet.get("outline") else box(0, 0, sheet["width_mm"], sheet["height_mm"])
    damaged = unary_union([Polygon(r) for r in sheet.get("damaged") or []]) if sheet.get("damaged") else None
    return material, damaged


def assert_inside_real_scrap(result):
    """Every placed part lies in the real outline, clear of every excluded region and of the edge, by at least the margin."""
    placement = result["compatibility"]["placement"]
    sheets = {s["index"]: s for s in placement["sheets"]}
    assert placement["placed"], "nothing was placed"
    for p in placement["placed"]:
        material, damaged = sheet_polygons(sheets[p["sheet_index"]])
        part = Polygon(p["outline"])
        assert part.within(material.buffer(1e-6)), f"{p['instance_id']} leaves the real scrap outline"
        assert part.distance(material.exterior) >= EDGE_MARGIN - 1e-3, f"{p['instance_id']} is inside the edge margin"
        if damaged is not None:
            assert part.intersection(damaged).area < 1e-6, f"{p['instance_id']} overlaps an excluded region"
            assert part.distance(damaged) >= EDGE_MARGIN - 1e-3, f"{p['instance_id']} is inside the margin of an excluded region"


# --- the prompt is built from the selected inventory ------------------------------------------------------------------------
@pytest.mark.parametrize("key", sorted(INV))
def test_the_request_carries_this_inventorys_own_facts_and_names_no_product(key, env, client):
    j = client.post("/api/v2/ai/discover/preview", json=body_for(key)).json()
    prompt, m = j["user_prompt"], INV[key]
    assert j["prompt_version"] == PROMPT_VERSION_V3 and j["concepts_asked"] == 3 and j["inventory_ids"] == [key]
    assert f"id {key};" in prompt and f"thickness {m['thickness_mm']:g}" in prompt and f"quantity {m['quantity']}" in prompt
    assert m["category"].replace("_", " ") in prompt
    outline = m.get("outline_mm")
    if outline:
        assert "[[0,0], [180,0], [180,60], [80,60], [80,140], [0,140]]" in prompt
        assert "NOT its 180 x 140 bounding box" in prompt
    for ring in m.get("damaged_mm", []):
        assert "[" + ", ".join(f"[{x:g},{y:g}]" for x, y in ring) + "]" in prompt
    if m.get("flute_dir"):
        assert "corrugation runs along its length" in prompt
    others = [k for k in INV if k != key]
    assert all(f"id {o};" not in prompt for o in others)
    assert "phone" not in (prompt + system_prompt_v3(3)).lower() and PRIVATE not in prompt


def test_each_inventory_gets_its_own_request_and_approval(env, client):
    env.configure()
    approvals, prompts = set(), set()
    for key in sorted(INV):
        j = client.post("/api/v2/ai/discover/preview", json=body_for(key)).json()
        approvals.add(j["approval_sha256"])
        prompts.add(j["user_prompt"])
    assert len(approvals) == len(INV) and len(prompts) == len(INV)


def test_the_report_computes_usable_area_from_the_real_geometry_not_the_bounding_box():
    rep = {k: inventory_report([MaterialIn.model_validate(INV[k])]) for k in INV}
    piece = lambda k: rep[k]["pieces"][0]  # noqa: E731
    assert piece("A")["usable_area_mm2"] == pytest.approx(300 * 200)
    assert piece("B")["usable_area_mm2"] == pytest.approx(180 * 60 + 80 * 80) and piece("B")["usable_area_mm2"] < 180 * 140
    assert piece("D")["usable_area_mm2"] == pytest.approx(150 * 100 - 30 * 20)
    assert piece("E")["usable_area_mm2"] == pytest.approx(200 * 100 - 60 * 40)
    for k in INV:
        p = piece(k)
        assert p["placeable_area_mm2"] < p["usable_area_mm2"] and p["usable"] and p["stock_class_id"] == stock_of(INV[k])
    assert piece("B")["shape"] == "outline" and piece("A")["shape"] == "rectangle" and piece("D")["excluded_regions"] == 1


# --- discovery from the page's point of view --------------------------------------------------------------------------------
@pytest.mark.parametrize("key", sorted(INV))
def test_a_run_returns_candidates_for_this_inventory_and_the_engine_decides_each(key, env, client):
    specs = scenario(key)
    r, calls = discover(env, client, body_for(key), [ok(reply(*[c for c, _ in specs]))])
    assert r.status_code == 200, r.text
    j = r.json()
    assert calls.count == {"gemini": 1, "groq": 0}
    assert j["record"]["prompt_version"] == PROMPT_VERSION_V3 and j["record"]["max_concepts"] == 3
    results, cands = j["evaluation"]["results"], j["candidates"]
    assert len(results) == len(cands) == len(specs)
    for (c, expect_ok), res, cand in zip(specs, results, cands):
        assert cand["concept"]["title"] == c["title"] and cand["design_id"] == res["design_id"]
        assert (res["status"] == "verified") is expect_ok, f"{c['title']}: {res['status']} {[f['code'] for f in res['findings']][:3]}"
        assert cand["status"] == res["status"]
        assert res["source"] == "imported" and res["design_id"] != "phone-stand"        # compiled from the reply, not a template
        if expect_ok:
            assert res["verification"]["stage"] in ("layout_verified", "joints_verified")
            assert_inside_real_scrap(res)
            assert {s["material_id"] for s in res["compatibility"]["placement"]["sheets"] if s["parts_placed"]} == {key}
        else:
            assert res["failed_at"] == "material" and res["verification"]["stage"] != "joints_verified"
            assert any(f["severity"] == "error" for f in res["findings"])
    assert j["evaluation"]["provenance"]["kind"] == "ai" and j["evaluation"]["provenance"]["mode"] == "live"
    assert j["record"]["outcome"] == "VERIFIED"


def test_the_five_inventories_produce_different_designs_and_never_the_fixed_template(env, client):
    seen = {}
    for key in sorted(INV):
        specs = scenario(key)
        r, _ = discover(env, client, body_for(key), [ok(reply(*[c for c, _ in specs]))])
        j = r.json()
        seen[key] = [(res["design_id"], res["name"]) for res in j["evaluation"]["results"] if res["status"] == "verified"]
        for res in j["evaluation"]["results"]:
            if res["status"] == "verified":
                assert not res["design"]["id"].startswith("phone") and "phone" not in res["name"].lower()
    ids = [i for k in seen for i, _ in seen[k]]
    assert len(ids) == len(set(ids)) and all(seen[k] for k in seen)


def test_an_l_shaped_scrap_is_judged_by_its_concave_outline_not_its_bounding_box(env, client):
    specs = scenario("B")
    r, _ = discover(env, client, body_for("B"), [ok(reply(*[c for c, _ in specs]))])
    by_title = {c["concept"]["title"]: res for c, res in zip(r.json()["candidates"], r.json()["evaluation"]["results"])}
    assert by_title["Arm strip"]["status"] == by_title["L bracket"]["status"] == "verified"
    box_plate = by_title["Bounding-box plate"]                      # 170 x 120 fits the 180 x 140 box but not the L
    assert box_plate["status"] == "rejected" and box_plate["failed_at"] == "material"
    sheet = by_title["L bracket"]["compatibility"]["placement"]["sheets"][0]
    assert sheet["outline"] is not None and Polygon(sheet["outline"]).area == pytest.approx(180 * 60 + 80 * 80)
    assert_inside_real_scrap(by_title["L bracket"])


@pytest.mark.parametrize("key,bad", [("D", "Plate across the hole"), ("E", "Plate across the damage")])
def test_holes_and_damage_are_excluded_and_a_part_that_needs_them_is_rejected(key, bad, env, client):
    specs = scenario(key)
    r, _ = discover(env, client, body_for(key), [ok(reply(*[c for c, _ in specs]))])
    results = {c["concept"]["title"]: res for c, res in zip(r.json()["candidates"], r.json()["evaluation"]["results"])}
    good = next(t for t in results if t != bad)
    assert results[good]["status"] == "verified" and results[bad]["status"] == "rejected"
    bad_placement = (results[bad]["compatibility"] or {}).get("placement") or {}
    assert not bad_placement.get("placed"), "a rejected candidate must not carry a cutting layout"
    sheet = results[good]["compatibility"]["placement"]["sheets"][0]
    assert sheet["damaged"], "the excluded region reached the placement"
    assert_inside_real_scrap(results[good])


def test_material_constraints_differ_by_material_and_by_thickness(env, client):
    slots, evaluated = {}, {}
    for key in ("A", "C"):
        specs = scenario(key)
        r, _ = discover(env, client, body_for(key), [ok(reply(*[c for c, _ in specs]))])
        evaluated[key] = r.json()["evaluation"]["results"]
        div = next(res for res in evaluated[key] if res["name"] == "Divider")
        assert div["status"] == "verified" and div["verification"]["stage"] == "joints_verified"
        slots[key] = (div["compile_options"]["thickness_mm"], {s["nominal_width_mm"] for s in div["slots"]}, div["compile_options"]["category"])
    assert slots["A"] == (4.0, {4.2}, "cardboard") and slots["C"] == (6.0, {6.2}, "plywood")
    # a design for the cardboard class cannot be cut from plywood: classes never substitute for each other
    wrong = next(res for res in evaluated["C"] if res["name"] == "Cardboard design")
    assert wrong["status"] == "rejected" and any(f["code"] == "NO_STOCK_IN_CLASS" for f in wrong["findings"])


def test_grain_is_respected_on_a_piece_whose_direction_is_recorded(env, client):
    sc = stock_of(INV["A"])
    along_u, along_v = plate(sc, "Strip u", rect(250, 30), "along_u"), plate(sc, "Strip v", rect(250, 30), "along_v")
    r, _ = discover(env, client, body_for("A"), [ok(reply(concept("Strip u", along_u, ["A"]), concept("Strip v", along_v, ["A"])))])
    u, v = r.json()["evaluation"]["results"]
    assert u["status"] == "verified"
    assert v["status"] == "rejected" and v["failed_at"] == "material"       # flutes run along x; this strip needs them along y, 250 mm long


def test_several_scraps_can_be_selected_and_each_candidate_names_the_piece_that_supplies_it(env, client):
    body = body_for("A", "C", "E")
    sa, sc_, se = scenario("A"), scenario("C"), scenario("E")
    picks = [concept("Plate A", sa[1][0]["proposal"], ["A"]), concept("Plate C", sc_[1][0]["proposal"], ["C"]),
             concept("Plate E", se[0][0]["proposal"], ["E"])]
    r, _ = discover(env, client, body, [ok(reply(*picks))])
    res = r.json()["evaluation"]["results"]
    assert [x["status"] for x in res] == ["verified"] * 3
    used = [{s["material_id"] for s in x["compatibility"]["placement"]["sheets"] if s["parts_placed"]} for x in res]
    assert used == [{"A"}, {"C"}, {"E"}]


def test_a_repeated_concept_is_flagged_not_counted_as_a_different_design(env, client):
    sc = stock_of(INV["A"])
    one = concept("Tray lid", plate(sc, "Tray lid", rect(200, 100)), ["A"])
    two = concept("Another lid", plate(sc, "Another lid", rect(200, 100)), ["A"])
    three = concept("Strip", plate(sc, "Strip", rect(250, 30)), ["A"])
    assert find_duplicates([one, two, three])[1]["of"] == 0 and find_duplicates([one, two, three])[2] is None
    r, _ = discover(env, client, body_for("A"), [ok(reply(one, two, three))])
    dups = [c["duplicate_of"] for c in r.json()["candidates"]]
    assert dups[0] is None and dups[1]["of"] == 0 and dups[2] is None


# --- honesty: unknowns, failures, no result ---------------------------------------------------------------------------------
def test_unknown_thickness_is_reported_with_its_reason_and_blocks_only_that_piece(env, client):
    body = {"materials": [mat("T", "plywood", 200, 100, None), copy.deepcopy(INV["A"])], "concepts": 3}
    j = client.post("/api/v2/ai/discover/preview", json=body).json()
    pieces = {p["id"]: p for p in j["inventory_report"]["pieces"]}
    assert pieces["T"]["usable"] is False and pieces["T"]["unknowns"][0]["code"] == "THICKNESS_UNKNOWN" and pieces["T"]["unknowns"][0]["blocks"]
    assert pieces["A"]["usable"] is True and pieces["T"]["stock_class_id"] is None
    assert "thickness NOT measured (cannot be used)" in j["user_prompt"] and "not recorded, so no design can be made" in j["user_prompt"]
    assert j["stock_class_ids"] == [stock_of(INV["A"])] and j["inventory_report"]["can_discover"] is True


def test_nothing_usable_is_refused_with_the_report_and_nothing_is_sent(env, client):
    r = client.post("/api/v2/ai/discover/preview", json={"materials": [mat("T", "plywood", 200, 100, None)], "concepts": 3})
    assert r.status_code == 422 and r.json()["code"] == "NO_INVENTORY"
    rep = r.json()["inventory_report"]
    assert rep["can_discover"] is False and rep["pieces"][0]["unknowns"][0]["code"] == "THICKNESS_UNKNOWN" and rep["blocked_reason"]


def test_an_unrecorded_corrugation_direction_is_listed_as_unknown_not_assumed(env, client):
    cardboard = mat("K", "corrugated_cardboard", 300, 200, 4)
    j = client.post("/api/v2/ai/discover/preview", json={"materials": [cardboard], "concepts": 3}).json()
    u = j["inventory_report"]["pieces"][0]["unknowns"]
    by = {x["code"]: x for x in u}
    assert sorted(by) == ["FLUTE_UNKNOWN", "PROCESS_UNTESTED"] and not any(x["blocks"] for x in u)      # both limit claims; neither blocks the piece
    assert "cannot be checked" in by["FLUTE_UNKNOWN"]["message"]
    assert "Not known or not confirmed" in j["user_prompt"] and "corrugation direction is not recorded" in j["user_prompt"]


def test_a_model_that_finds_nothing_gives_an_honest_no_result_with_its_reason(env, client):
    r, calls = discover(env, client, body_for("D"), [ok(reply(reason="The piece is too small around the hole for any useful object."))])
    j = r.json()
    assert r.status_code == 200 and j["record"]["outcome"] == "NO_CANDIDATES" and calls.count["gemini"] == 1
    assert j["candidates"] == [] and j["evaluation"] is None and "too small" in j["record"]["rejection"]["message"]


@pytest.mark.parametrize("text,outcome", [
    ("Here are my ideas: " + reply(), "REPLY_REJECTED"),
    ("```json\n" + reply() + "\n```", "REPLY_REJECTED"),
    ("not json at all", "REPLY_REJECTED"),
    (reply(), "REPLY_REJECTED"),                                        # no concepts and no reason
    (json.dumps({"concepts": []}), "REPLY_REJECTED"),                    # missing no_result_reason
])
def test_a_malformed_reply_produces_no_candidate(text, outcome, env, client):
    r, _ = discover(env, client, body_for("A"), [ok(text)])
    j = r.json()
    assert r.status_code == 200 and j["record"]["outcome"] == outcome and j["candidates"] == [] and j["evaluation"] is None


def test_a_concept_naming_a_piece_that_is_not_in_the_inventory_rejects_the_whole_reply(env, client):
    sc = stock_of(INV["A"])
    r, _ = discover(env, client, body_for("A"), [ok(reply(concept("Ghost", plate(sc, "Ghost", rect(100, 50)), ["Z9"])))])
    j = r.json()
    assert j["record"]["outcome"] == "REPLY_REJECTED" and "not in the inventory" in j["record"]["rejection"]["message"] and j["candidates"] == []


def test_more_concepts_than_asked_are_rejected(env, client):
    sc = stock_of(INV["A"])
    four = [concept(f"c{i}", plate(sc, f"c{i}", rect(50 + i, 50)), ["A"]) for i in range(4)]
    r, _ = discover(env, client, body_for("A"), [ok(reply(*four))])
    assert r.json()["record"]["outcome"] == "REPLY_REJECTED" and r.json()["candidates"] == []


def test_a_provider_failure_creates_no_candidate_and_no_fabricated_success(env, client):
    quota = lambda: R.ProviderFailure(R.QUOTA, "quota", 429)  # noqa: E731
    r, calls = discover(env, client, body_for("A"), [quota()], groq=[quota()])
    j = r.json()
    assert j["record"]["outcome"] in ("FREE_QUOTA_EXHAUSTED", "PROVIDER_ERROR", "FREE_TIER_UNAVAILABLE")
    assert j["candidates"] == [] and j["evaluation"] is None and j["record"].get("concepts") is None
    assert all(a["status"] != "replied" for a in j["record"]["attempts"])


def test_an_incomplete_reply_is_not_used(env, client):
    sc = stock_of(INV["A"])
    good = reply(concept("Plate", plate(sc, "Plate", rect(100, 50)), ["A"]))
    r, _ = discover(env, client, body_for("A"), [ok(good, finish="MAX_TOKENS")])
    j = r.json()
    assert j["record"]["outcome"] == "REPLY_INCOMPLETE" and j["candidates"] == [] and j["evaluation"] is None


def test_a_recorded_run_is_rechecked_without_a_provider_call(env, client):
    specs = scenario("A")
    r, calls = discover(env, client, body_for("A"), [ok(reply(*[c for c, _ in specs]))])
    run_id = r.json()["run_id"]
    before = dict(calls.count)
    rr = client.post("/api/v2/ai/runs/evaluate", json={"run_id": run_id, "materials": [INV["A"]]})
    assert rr.status_code == 200, rr.text
    j = rr.json()
    assert calls.count == before and j["concept"] is None
    assert [c["status"] for c in j["candidates"]] == [("verified" if ok_ else "rejected") for _, ok_ in specs]
    prov = j["evaluation"]["provenance"]
    assert prov["mode"] == "recorded" and "Recorded, not live" in prov["statement"]
    listed = client.get("/api/v2/ai/runs").json()["runs"]
    assert listed[0]["concepts"] == 3 and listed[0]["has_proposal"] is True


# --- compatibility with discover-v2 and the gates -------------------------------------------------------------------------
def test_asking_for_one_concept_is_still_discover_v2_unchanged(env):
    m = [MaterialIn.model_validate(INV["A"])]
    p1, pdefault = A.plan(m, {**ENV}, 1), A.plan(m, {**ENV})
    assert p1["req"].prompt_version == PROMPT_VERSION_V2 and p1["req"] == pdefault["req"] and p1["req"] == build_request_v2(m)
    assert A.plan(m, {**ENV}, 3)["req"].prompt_version == PROMPT_VERSION_V3


def test_v3_needs_the_same_gates_and_a_different_approval_from_v2(env, client):
    env.configure()
    v2 = client.post("/api/v2/ai/discover/preview", json={"materials": [INV["A"]]}).json()
    v3 = client.post("/api/v2/ai/discover/preview", json=body_for("A")).json()
    assert v2["approval_sha256"] != v3["approval_sha256"] and v2["prompt_version"] == PROMPT_VERSION_V2
    assert v3["live"]["allowed"] is False and any("No approval is set" in b for b in v3["live"]["blocked"])
    r = client.post("/api/v2/ai/discover/run", json={**body_for("A"), "approval": v2["approval_sha256"]})
    assert r.status_code == 403 and r.json()["code"] == "AI_BLOCKED"          # the v2 approval does not approve the v3 request


def test_the_request_asks_for_at_most_the_allowed_number_of_concepts(client):
    assert client.post("/api/v2/ai/discover/preview", json={**body_for("A"), "concepts": 4}).status_code == 422
    assert client.post("/api/v2/ai/discover/preview", json={**body_for("A"), "concepts": 0}).status_code == 422
    with pytest.raises(AiDiscoveryError):
        build_request_v3([MaterialIn.model_validate(INV["A"])], MAX_CONCEPTS_V3 + 1)


def test_v3_parser_is_strict(env):
    ids = ["A"]
    sc = stock_of(INV["A"])
    c = concept("Plate", plate(sc, "Plate", rect(100, 50)), ["A"])
    assert parse_reply_v3(reply(c), ids, 3)["concepts"][0]["problem_solved"]
    for bad in (json.dumps({"concepts": [c]}), json.dumps({"concepts": [{**c, "extra": "x"}], "no_result_reason": ""}),
                json.dumps({"concepts": [{k: v for k, v in c.items() if k != "why_this_scrap"}], "no_result_reason": ""}),
                reply(c, c, c, c)):
        with pytest.raises(AiDiscoveryError):
            parse_reply_v3(bad, ids, 3)


def test_the_v3_prompt_differs_from_v2_exactly_where_intended():
    s = system_prompt_v3(3)
    assert "no_result_reason" in s and "problem_solved" in s and "why_this_scrap" in s and "grain" in s and "Give exactly 1" not in s
    assert "phone" not in s.lower()
