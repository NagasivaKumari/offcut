"""
W1c: flat-sheet/2 proposals through the real application API, following each proposal's actual lifecycle.

  stock groups -> compile (no stock checks) -> evaluate (full ladder) -> verify (full ladder, recomputed) ->
  compatibility -> cutting sheet.   /placement refuses v2 because it does not check thickness.

Every request goes through the Starlette app. Geometry in responses is checked against the source of truth.
"""
from __future__ import annotations

import copy
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from shapely.geometry import Polygon
from starlette.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication")]

import main                                    # noqa: E402
import parts as fab                            # noqa: E402

from .test_proposals import cross_raw          # noqa: E402
from offcut.models import MaterialIn            # noqa: E402
from offcut.stock_groups import stock_class_id, stock_groups   # noqa: E402

client = TestClient(main.app)
PHONE = json.loads((Path(__file__).parent / "data" / "phone_stand.flat-sheet-2.json").read_text(encoding="utf-8"))
DEMO = json.loads((_ROOT / "frontend" / "lib" / "proposals" / "demo-scenario.json").read_text(encoding="utf-8"))
INVENTORY = DEMO["materials"]                  # 4 mm corrugated 420 x 297, 4 mm card lids 200 x 150 (x2), 6 mm plywood 300 x 200
# W1d: one stock class per category, thickness and process. Tests about a proposal bind it by stock_class_id; tests about
# labels send the inventory revision the label was read from.
BOX = stock_class_id("corrugated_cardboard", 4.0)
LIDS = stock_class_id("cardboard", 4.0)
PLY = stock_class_id("plywood", 6.0)
REV = stock_groups([MaterialIn.model_validate(m) for m in INVENTORY]).inventory_revision
SVG = "{http://www.w3.org/2000/svg}"


def post(path, body):
    return client.post(path, json=body)


def phone():
    p = copy.deepcopy(PHONE)
    p["stock_group"] = BOX                     # the 4 mm corrugated board the stand is drawn for
    return p


def rect_part(pid, w, h, slots=()):
    return {"id": pid, "label": pid, "outline_mm": [[0, 0], [w, 0], [w, h], [0, h]], "slots": list(slots)}


def v2(parts, assembly, **kw):
    return {"schema": "flat-sheet/2", "name": kw.pop("name", "Test"), "purpose": "A test.", "stock_group": BOX,
            "parts": parts, "assembly": assembly, **kw}


def flat(pid, n=0.0):
    return {"instance": pid, "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": n}


# --- stock groups ----------------------------------------------------------------------------------

def test_stock_groups_are_derived_by_the_server():
    r = post("/api/v2/proposals/stock-groups", {"materials": INVENTORY})
    assert r.status_code == 200
    groups = r.json()["groups"]
    # W1d (K2, K6): 4 mm card and 4 mm corrugated board are two classes; labels by thickness, then category
    assert [(g["group"], g["category"], g["thickness_mm"], g["material_ids"], g["pieces"], g["stock_class_id"]) for g in groups] == [
        ("G1", "cardboard", 4.0, ["demo-lids"], 2, LIDS), ("G2", "corrugated_cardboard", 4.0, ["demo-box"], 1, BOX),
        ("G3", "plywood", 6.0, ["demo-ply"], 1, PLY)]
    assert r.json()["inventory_revision"] == REV
    assert all(g["thickness_provenance"] == "measured" for g in groups)


def test_unmeasured_material_belongs_to_no_group():
    mats = INVENTORY + [{"id": "x", "name": "Unknown", "category": "cardboard", "length_mm": 100, "width_mm": 100,
                         "thickness_mm": None, "quantity": 1}]
    out = post("/api/v2/proposals/stock-groups", {"materials": mats}).json()
    assert out["unmeasured_material_ids"] == ["x"] and len(out["groups"]) == 3
    assert out["inventory_revision"] == REV           # an unmeasured scrap belongs to no class and does not change the revision


# --- the successful lifecycle ----------------------------------------------------------------------

@pytest.fixture(scope="module")
def lifecycle():
    compiled = post("/api/v2/proposals/compile", {"proposal": phone(), "materials": INVENTORY})
    evaluated = post("/api/v2/proposals/evaluate", {"materials": INVENTORY, "proposals": [phone()]})
    assert compiled.status_code == 200 and evaluated.status_code == 200
    ev = evaluated.json()["results"][0]
    verified = post("/api/v2/proposals/verify", {"proposal": ev["proposal"], "materials": INVENTORY, "design_id": ev["design_id"]})
    assert verified.status_code == 200, verified.text
    return {"compiled": compiled.json(), "evaluated": evaluated.json(), "ev": ev, "verified": verified.json()}


def test_compile_only_reaches_compiled_and_never_claims_the_stock_checks(lifecycle):
    c = lifecycle["compiled"]
    assert c["schema"] == "flat-sheet/2" and c["source"] == "imported"
    assert c["status"] == "compiled" and c["failed_at"] is None
    v = c["verification"]
    assert v["stage"] == "compiled" and v["verified"] is False
    not_run = {x["check"]: x["reason"] for x in v["checks_not_run"]}
    assert set(not_run) == {"C4", "C6", "C8", "C9"}
    assert "compile-only" in not_run["C4"] and "compile-only" in not_run["C9"]
    assert c["design"]["source"] == "imported" and c["design_id"].startswith("imported:")
    assert c["compatibility"] is None and "placement" not in json.dumps(c["design"])


def test_the_compiled_geometry_is_the_phone_stand(lifecycle):
    geometry = {g["part_id"]: g for g in lifecycle["compiled"]["design"]["geometry"]}
    for ref in fab.all_parts():
        g = geometry[ref.part_id]
        assert [c for p in g["perimeter"] for c in p] == pytest.approx([c for p in ref.perimeter for c in p], abs=1e-9)
        assert [(c["x_lo"], c["x_hi"], c["y_lo"], c["y_hi"]) for c in g["cutouts"]] == pytest.approx(
            [(c.x_lo, c.x_hi, c.y_lo, c.y_hi) for c in ref.cutouts], abs=1e-9)
        assert g["solid_area_mm2"] == pytest.approx(ref.solid_area, abs=1e-3)


def test_evaluate_runs_the_whole_ladder_and_reports_the_options_used(lifecycle):
    ev = lifecycle["ev"]
    assert ev["schema"] == "flat-sheet/2" and ev["status"] == "verified"
    assert ev["verification"]["stage"] == "layout_verified"
    assert ev["verification"]["checks_run"] == ["C1", "C2", "C3", "C4", "C5", "C7", "C9"]
    assert [x["check"] for x in ev["verification"]["checks_not_run"]] == ["C6", "C8"]
    assert ev["compile_options"] == {
        "stock_group": BOX, "stock_class_id": BOX, "stock_label": "G2", "category": "corrugated_cardboard", "thickness_mm": 4.0,
        "process": {"kind": "knife", "slot_clearance_total_mm": 0.2, "slot_clearance_basis": "process_default"},
        "inventory_revision": REV, "min_feature_mm": 4.0,
        "min_feature_source": "provisional default: equal to the material thickness (an untested rule of thumb)",
        "slot_clearance_mm": 0.2, "slot_clearance_total_mm": 0.2, "slot_clearance_basis": "process_default"}
    # W1d (K3): placed only on the bound class; every other scrap is listed once
    assert ev["excluded_stock"] == [{"material_id": "demo-lids", "stock_class_id": LIDS, "reason": "STOCK_CLASS_MISMATCH"},
                                    {"material_id": "demo-ply", "stock_class_id": PLY, "reason": "STOCK_CLASS_MISMATCH"}]
    placement = ev["compatibility"]["placement"]
    assert placement["status"] == "complete" and placement["validation"]["passed"] and len(placement["placed"]) == 4
    assert {s["material_id"] for s in placement["sheets"] if s["parts_placed"]} == {"demo-box"}   # never another class
    assert lifecycle["evaluated"]["stock_groups"]["groups"][0]["group"] == "G1"


def test_the_compiled_and_verified_ids_are_the_same_design(lifecycle):
    assert lifecycle["compiled"]["design_id"] == lifecycle["ev"]["design_id"] == lifecycle["verified"]["design_id"]


def test_verify_recomputes_the_same_verified_layout(lifecycle):
    ver, ev = lifecycle["verified"], lifecycle["ev"]
    assert ver["design_id_matches"] is True and ver["status"] == "verified"
    assert ver["verification"] == ev["verification"]
    assert ver["compatibility"]["placement"]["placed"] == ev["compatibility"]["placement"]["placed"]


def test_compatibility_and_the_cutting_sheet_accept_the_v2_proposal(lifecycle):
    body = {"design_id": lifecycle["ev"]["design_id"], "materials": INVENTORY, "proposal": lifecycle["ev"]["proposal"]}
    compat = post("/api/v2/compatibility", body)
    assert compat.status_code == 200 and compat.json()["verdict"] in ("compatible", "compatible_with_warnings")
    sheet = post("/api/v2/sheet.svg?sheet=0", body)
    assert sheet.status_code == 200 and sheet.headers["content-type"].startswith("image/svg+xml")
    root = ET.fromstring(sheet.text.encode("utf-8"))
    groups = {g.get("id"): g for g in root.iter(f"{SVG}g") if (g.get("id") or "").startswith("part-")}
    assert set(groups) == {"part-S1", "part-S2", "part-B1", "part-K1"}
    # each part's cut outline in the sheet has the true outline area
    ref = {p.part_id: p for p in fab.all_parts()}
    for pid, g in groups.items():
        cut = next(p for p in g.iter(f"{SVG}polygon") if p.get("class") == "cut")
        pts = [tuple(map(float, xy.split(","))) for xy in cut.get("points").split()]
        assert Polygon(pts).area == pytest.approx(Polygon(ref[pid[5:]].perimeter).area, abs=1e-3), pid


def test_placement_refuses_v2_and_says_why(lifecycle):
    body = {"design_id": lifecycle["ev"]["design_id"], "materials": INVENTORY, "proposal": lifecycle["ev"]["proposal"]}
    r = post("/api/v2/placement", body)
    assert r.status_code == 422 and "does not check material thickness" in r.json()["error"]


# --- the ladder stays honest -----------------------------------------------------------------------

def test_a_v2_design_that_does_not_fit_the_stock_stops_at_compiled():
    small = [{"id": "s", "name": "Small", "category": "corrugated_cardboard", "length_mm": 120, "width_mm": 90, "thickness_mm": 4.0,
              "quantity": 1}]
    r = post("/api/v2/proposals/verify", {"proposal": phone(), "materials": small}).json()
    assert r["status"] == "rejected" and r["failed_at"] == "material"
    assert r["verification"]["stage"] == "compiled" and "C9" in r["verification"]["failed_checks"]
    assert r["design"] is None and r["compatibility"]["placement"] is None
    sheet = post("/api/v2/sheet.svg?sheet=0", {"design_id": r["design_id"], "materials": small, "proposal": phone()})
    assert sheet.status_code == 409                           # no cutting sheet without a complete verified layout


def test_a_v2_design_for_the_wrong_thickness_is_rejected_on_the_stock():
    """PLY is the 6 mm plywood class: the phone stand compiled for 6 mm has 6.2 mm slots, but its 4 mm-thick connector tabs
    were drawn for 4 mm. The compiler decides what that means; the result must never be 'verified' by accident."""
    p = phone()
    p["stock_group"] = PLY
    r = post("/api/v2/proposals/verify", {"proposal": p, "materials": INVENTORY}).json()
    assert r["compile_options"]["thickness_mm"] == 6.0
    assert r["status"] == "rejected"
    assert r["verification"]["stage"] in ("rejected", "compiled")


def test_compile_never_reports_verified_even_for_a_perfect_design():
    for p in (phone(), DEMO["proposals"][1]):
        r = post("/api/v2/proposals/compile", {"proposal": p, "materials": INVENTORY}).json()
        assert r["status"] in ("compiled", "rejected") and r["verification"]["verified"] is False


# --- rejected proposals, malformed inputs, unsupported features --------------------------------------

def _v2_cross(slots=True, t_off=48.0):
    a = rect_part("A", 100, 40, [{"id": "s1", "edge": "v_max", "at_mm": 50, "depth_mm": 20}] if slots else [])
    b = rect_part("B", 100, 40, [{"id": "s1", "edge": "v_min", "at_mm": 50, "depth_mm": 20}] if slots else [])
    return v2([a, b], [{"instance": "A", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": t_off},
                       {"instance": "B", "u_axis": "z", "v_axis": "y", "n_axis": "x", "n_offset_mm": t_off}], name="Cross")


CASES = [
    # label, proposal, expected status, failed_at, expected code, check
    ("valid cross", _v2_cross(), "verified", None, None, None),
    ("collision", _v2_cross(slots=False), "rejected", "compile", "ASSEMBLY_COLLISION", "C5"),
    ("thin tab", v2([{"id": "T", "label": "T", "outline_mm": [[0, 0], [60, 0], [60, 40], [31, 40], [31, 60], [29, 60], [29, 40], [0, 40]]}],
                    [flat("T")], name="Thin"), "rejected", "compile", "FEATURE_TOO_THIN", "C2"),
    ("slot into air", v2([{"id": "L", "label": "L", "outline_mm": [[0, 0], [60, 0], [60, 20], [20, 20], [20, 60], [0, 60]],
                           "slots": [{"id": "s1", "edge": "v_max", "at_mm": 40, "depth_mm": 10}]}], [flat("L")], name="Air"),
     "rejected", "compile", "SLOT_MOUTH_NOT_ON_EDGE", "C3"),
    ("self-crossing", v2([{"id": "X", "label": "X", "outline_mm": [[0, 0], [40, 40], [40, 0], [0, 40]]}], [flat("X")], name="Bow"),
     "rejected", "compile", "OUTLINE_SELF_INTERSECTS", "C2"),
    ("too big for any sheet", v2([rect_part("BIG", 500, 60)], [flat("BIG")], name="Big"), "rejected", "material", "PART_TOO_LARGE", "C4"),
    ("unknown stock group", {**_v2_cross(), "stock_group": "G9", "name": "G9"}, "rejected", "compile", "STOCK_GROUP_UNKNOWN", "C1"),
    ("holes", v2([{**rect_part("H", 60, 60), "holes": [{"x": 20, "y": 20, "w": 10, "h": 10}]}], [flat("H")], name="Holes"),
     "rejected", "schema", "SCHEMA_INVALID", "C1"),
    ("joints", {**_v2_cross(), "joints": [{"id": "j1", "type": "slot_interlock", "a": "A/s1", "b": "B/s1",
                                           "seat": "mutual_bottoms", "insert": "-y"}], "name": "Joints"},
     "rejected", "schema", "JOINT_TYPE_UNSUPPORTED", "C1"),
    ("thickness in proposal", {**_v2_cross(), "thickness_mm": 4.0, "name": "Thick"}, "rejected", "schema", "SCHEMA_INVALID", "C1"),
    ("numeric slot width", v2([rect_part("R", 100, 40, [{"id": "s1", "edge": "v_min", "at_mm": 50, "width": 4.2, "depth_mm": 10}])],
                              [flat("R")], name="Num"), "rejected", "schema", "SLOT_WIDTH_NOT_ALLOWED", "C1"),
    ("two-point outline", v2([{"id": "Z", "label": "Z", "outline_mm": [[0, 0], [10, 0]]}], [flat("Z")], name="Two"),
     "rejected", "schema", "SCHEMA_INVALID", "C1"),
    ("unsupported schema", {"schema": "flat-sheet/9", "name": "Nine"}, "rejected", "schema", "SCHEMA_INVALID", "C1"),
    ("v1 still works", cross_raw(), "verified", None, None, None),
]


@pytest.fixture(scope="module")
def batch():
    opts = {"inventory_revision": REV}               # the "unknown stock group" case names a label
    r = post("/api/v2/proposals/evaluate", {"materials": INVENTORY, "proposals": [c[1] for c in CASES[:10]], "compile_options": opts})
    r2 = post("/api/v2/proposals/evaluate", {"materials": INVENTORY, "proposals": [c[1] for c in CASES[10:]], "compile_options": opts})
    assert r.status_code == 200 and r2.status_code == 200
    return r.json()["results"] + r2.json()["results"]


@pytest.mark.parametrize("i", range(len(CASES)), ids=[c[0] for c in CASES])
def test_each_case_reaches_its_stage_with_its_reason(batch, i):
    label, _, status, failed_at, code, check = CASES[i]
    r = batch[i]
    assert (r["status"], r["failed_at"]) == (status, failed_at), (label, [f["code"] for f in r["findings"]])
    if code:
        f = next((f for f in r["findings"] if f["code"] == code), None)
        assert f is not None, (label, [x["code"] for x in r["findings"]])
        assert f["check"] == check, label
    if status == "verified":
        assert r["verification"]["stage"] == "layout_verified" and r["design"] is not None
    else:
        assert r["verification"]["stage"] != "layout_verified" and r["design"] is None


def test_unsupported_features_say_what_is_missing(batch):
    by = {c[0]: batch[i] for i, c in enumerate(CASES)}
    def msg(label):
        return " ".join(f["message"] for f in by[label]["findings"])
    assert "interior holes are not supported yet" in msg("holes")
    assert "joint type 'slot_interlock' is not supported. Supported: notch, cross_lap" in msg("joints")
    assert "measured from the user's stock" in msg("thickness in proposal")
    assert "not a supported format" in msg("unsupported schema")
    assert "G1 = cardboard 4 mm" in msg("unknown stock group") and "G2 = corrugated cardboard 4 mm" in msg("unknown stock group")
    assert "G3 = plywood 6 mm" in msg("unknown stock group")


def test_rejections_carry_their_numbers(batch):
    by = {c[0]: batch[i] for i, c in enumerate(CASES)}
    coll = next(f for f in by["collision"]["findings"] if f["code"] == "ASSEMBLY_COLLISION")
    assert (coll["measured"], coll["unit"]) == (pytest.approx(640.0, abs=1e-6), "mm³")
    thin = next(f for f in by["thin tab"]["findings"] if f["code"] == "FEATURE_TOO_THIN")
    assert thin["measured"] == pytest.approx(2.0, abs=0.05) and thin["limit"] == 4.0
    big = next(f for f in by["too big for any sheet"]["findings"] if f["code"] == "PART_TOO_LARGE")
    assert (big["measured"], big["limit"]) == (500.0, 410.0)


def test_v2_is_never_routed_through_v1(batch):
    """No v2 result contains v1-only findings, and every result names the schema it was compiled as."""
    v1_only = {"SLOT_WIDTH"}                                      # v1's numeric slot-width check; v2 has no numeric width
    for (label, raw, *_), r in zip(CASES, batch):
        if isinstance(raw, dict) and raw.get("schema") == "flat-sheet/2":
            assert r["schema"] == "flat-sheet/2", label
            assert not v1_only & {f["code"] for f in r["findings"]}, label
    assert batch[-1]["schema"] == "flat-sheet/1"


def test_counts_account_for_every_proposal():
    out = post("/api/v2/proposals/evaluate", {"materials": INVENTORY, "proposals": [c[1] for c in CASES[:10]]}).json()
    c = out["counts"]
    assert c["proposed"] == 10 and c["verified"] + sum(c["rejected"].values()) == 10 and sum(c["by_stage"].values()) == 10
    assert c["by_stage"]["joints_verified"] == 0 and "assembly_checked" not in c["by_stage"]


@pytest.mark.parametrize("path", ["/api/v2/proposals/compile", "/api/v2/proposals/verify", "/api/v2/proposals/stock-groups",
                                  "/api/v2/proposals/evaluate"])
def test_malformed_bodies(path):
    assert client.post(path, content=b"{not json", headers={"content-type": "application/json"}).status_code == 400
    assert client.post(path, json={"materials": INVENTORY, "x": 1, "proposal": phone(), "proposals": [phone()]}).status_code == 422
    assert client.post(path, json={}).status_code == 422
    huge = {"materials": INVENTORY, "proposal": {"name": "x" * 300_000}}
    assert client.post(path, json=huge).status_code == 413
    r = client.post(path, json={"materials": [], "proposal": phone(), "proposals": [phone()]})
    assert r.status_code == 422 and "detail" in r.json() and "Traceback" not in r.text


# --- identity, options and stale references ------------------------------------------------------

def test_a_mismatched_design_id_is_refused_everywhere(lifecycle):
    proposal = lifecycle["ev"]["proposal"]
    wrong = "imported:0000000000000000"
    assert post("/api/v2/proposals/verify", {"proposal": proposal, "materials": INVENTORY, "design_id": wrong}).status_code == 409
    for path in ("/api/v2/compatibility", "/api/v2/sheet.svg?sheet=0"):
        assert post(path, {"design_id": wrong, "materials": INVENTORY, "proposal": proposal}).status_code == 409, path


def test_adding_a_thinner_material_renumbers_the_groups_and_a_stale_label_is_caught(lifecycle):
    """With 3 mm board added, the labels renumber. A label read from the earlier inventory is refused (409 INVENTORY_STALE,
    K5); a design bound by stock_class_id keeps its class and its ID, because labels were never identity."""
    mats = INVENTORY + [{"id": "thin", "name": "Thin", "category": "cardboard", "length_mm": 300, "width_mm": 200,
                         "thickness_mm": 3.0, "quantity": 1}]
    out = post("/api/v2/proposals/stock-groups", {"materials": mats}).json()
    assert [(g["group"], g["thickness_mm"], g["category"]) for g in out["groups"]] == [
        ("G1", 3.0, "cardboard"), ("G2", 4.0, "cardboard"), ("G3", 4.0, "corrugated_cardboard"), ("G4", 6.0, "plywood")]
    assert out["inventory_revision"] != REV
    by_label = {**lifecycle["ev"]["proposal"], "stock_group": "G2"}       # G2 meant the corrugated board before
    for path in ("/api/v2/proposals/verify", "/api/v2/proposals/compile"):
        r = post(path, {"proposal": by_label, "materials": mats, "compile_options": {"inventory_revision": REV}})
        assert r.status_code == 409 and r.json()["code"] == "INVENTORY_STALE", path
        assert r.json()["inventory_revision"] == out["inventory_revision"]
    r = post("/api/v2/proposals/evaluate", {"proposals": [by_label], "materials": mats, "compile_options": {"inventory_revision": REV}})
    assert r.status_code == 409 and r.json()["code"] == "INVENTORY_STALE"
    same = post("/api/v2/proposals/verify", {"proposal": lifecycle["ev"]["proposal"], "materials": mats,
                                             "design_id": lifecycle["ev"]["design_id"]})
    assert same.status_code == 200 and same.json()["design_id_matches"] is True


def test_min_feature_is_configurable_changes_the_verdict_and_the_id():
    """A plate with a 4.5 mm wide, 20 mm long tab on 4 mm board: passes at the default (4 mm) and at 3 mm, fails at 5 mm."""
    tab = v2([{"id": "T", "label": "T", "outline_mm": [[0, 0], [60, 0], [60, 40], [32.25, 40], [32.25, 60], [27.75, 60],
                                                       [27.75, 40], [0, 40]]}], [flat("T")], name="Tab")
    def compile_with(options):
        body = {"proposal": tab, "materials": INVENTORY}
        if options is not None:
            body["compile_options"] = options
        return post("/api/v2/proposals/compile", body).json()
    default, strict, lenient = compile_with(None), compile_with({"min_feature_mm": 5.0}), compile_with({"min_feature_mm": 3.0})
    assert default["status"] == "compiled" and default["compile_options"]["min_feature_mm"] == 4.0
    assert "provisional" in default["compile_options"]["min_feature_source"]
    assert strict["status"] == "rejected" and strict["compile_options"]["min_feature_source"] == "set by the request"
    thin = next(f for f in strict["findings"] if f["code"] == "FEATURE_TOO_THIN")
    assert thin["limit"] == 5.0 and thin["measured"] == pytest.approx(4.5, abs=0.05)
    assert lenient["status"] == "compiled"
    assert len({default["design_id"], lenient["design_id"]}) == 2       # the options are part of the design identity
    # the phone stand itself has no feature under 12 mm, so a 5 mm minimum does not reject it
    assert post("/api/v2/proposals/compile", {"proposal": phone(), "materials": INVENTORY,
                                              "compile_options": {"min_feature_mm": 5.0}}).json()["status"] == "compiled"


def test_compile_options_must_match_across_requests(lifecycle):
    """A design verified under the default options cannot be used for a cutting sheet under other options."""
    body = {"design_id": lifecycle["ev"]["design_id"], "materials": INVENTORY, "proposal": lifecycle["ev"]["proposal"],
            "compile_options": {"min_feature_mm": 3.0}}
    assert post("/api/v2/sheet.svg?sheet=0", body).status_code == 409


def test_compile_options_are_validated_and_refused_for_v1():
    assert post("/api/v2/proposals/compile", {"proposal": phone(), "materials": INVENTORY,
                                              "compile_options": {"min_feature_mm": 0.1}}).status_code == 422
    assert post("/api/v2/proposals/compile", {"proposal": phone(), "materials": INVENTORY,
                                              "compile_options": {"min_feature_mm": 4, "x": 1}}).status_code == 422
    v1 = cross_raw()
    from offcut.proposal_schema import Proposal
    from offcut.proposals import canonical_design_id
    body = {"design_id": canonical_design_id(Proposal.model_validate(v1)), "materials": INVENTORY, "proposal": v1,
            "compile_options": {"min_feature_mm": 4.0}}
    r = post("/api/v2/compatibility", body)
    assert r.status_code == 422 and "only to flat-sheet/2" in json.dumps(r.json())


# --- v1 is unchanged --------------------------------------------------------------------------------

def test_v1_proposals_keep_their_behaviour_on_every_endpoint():
    from offcut.proposal_schema import Proposal
    from offcut.proposals import canonical_design_id
    v1 = cross_raw()
    body = {"design_id": canonical_design_id(Proposal.model_validate(v1)), "materials": INVENTORY, "proposal": v1}
    assert post("/api/v2/placement", body).json()["success"] is True             # /placement still takes v1
    assert post("/api/v2/compatibility", body).status_code == 200
    assert post("/api/v2/sheet.svg?sheet=0", body).status_code == 200
    ver = post("/api/v2/proposals/verify", {"proposal": v1, "materials": INVENTORY, "design_id": body["design_id"]}).json()
    assert ver["schema"] == "flat-sheet/1" and ver["status"] == "verified" and ver["compile_options"] is None
