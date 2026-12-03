"""W1a: finding records, namespaced deterministic IDs, server-set source, stage reporting. Real engine, no mocks."""
from __future__ import annotations

import copy
import json
import random
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_ROOT / "fabrication"))
sys.path.insert(0, str(_ROOT / "backend"))

import main  # noqa: E402
from offcut.proposal_schema import Proposal  # noqa: E402
from offcut.proposals import CODE_CHECK, ID_NAMESPACE, canonical_design_id, compile_proposal  # noqa: E402
from offcut.stages import IMPLEMENTED_CHECKS  # noqa: E402

from .test_proposal_api import CARD, PLY, cross_with  # noqa: E402
from .test_proposals import cross_raw  # noqa: E402

client = TestClient(main.app)


def findings(raw: dict) -> list:
    return compile_proposal(Proposal.model_validate(raw)).findings


def one(raw: dict, code: str):
    hits = [f for f in findings(raw) if f.code == code]
    assert hits, [f.code for f in findings(raw)]
    return hits[0]


# --- records: check, path, measured, limit, unit ------------------------------------------------

def test_slot_width_record():
    raw = cross_raw()
    raw["parts"][1]["slots"][0]["width_mm"] = 3.0
    f = one(raw, "SLOT_WIDTH")
    assert (f.check, f.path, f.measured, f.limit, f.unit) == ("C3", "/parts/1/slots/0/width_mm", 3.0, pytest.approx(4.2), "mm")
    j = f.to_json()
    assert set(j) == {"code", "check", "severity", "path", "message", "measured", "limit", "unit", "part_id", "data"}
    assert j["data"]["proposed_mm"] == 3.0                      # earlier free-form numbers are kept


def test_slot_depth_bounds_spacing_records():
    raw = cross_raw()
    raw["parts"][0]["slots"][0]["depth_mm"] = 30
    f = one(raw, "SLOT_DEPTH")
    assert (f.check, f.path, f.measured, f.limit) == ("C3", "/parts/0/slots/0/depth_mm", 30, 20.0)
    raw = cross_raw()
    raw["parts"][0]["slots"][0]["depth_mm"] = 5
    assert one(raw, "SLOT_DEPTH").limit == 8.0
    raw = cross_raw()
    raw["parts"][0]["slots"][0]["x_mm"] = 6
    f = one(raw, "SLOT_BOUNDS")
    assert (f.path, f.limit) == ("/parts/0/slots/0/x_mm", 8.0) and f.measured == pytest.approx(3.9)
    raw = cross_raw()
    raw["parts"][0]["slots"] = [{"x_mm": 40, "edge": "top", "width_mm": 4.2, "depth_mm": 20},
                                {"x_mm": 46, "edge": "bottom", "width_mm": 4.2, "depth_mm": 20}]
    f = one(raw, "SLOT_SPACING")
    assert (f.path, f.limit) == ("/parts/0/slots/1/x_mm", 8.0) and f.measured == pytest.approx(1.8)


def test_dimension_thickness_and_placement_records():
    raw = cross_raw()
    raw["parts"][1]["height_mm"] = 700
    f = one(raw, "DIMENSION_RANGE")
    assert (f.check, f.path, f.measured, f.limit, f.unit) == ("C2", "/parts/1/height_mm", 700, 600.0, "mm")
    raw = cross_raw()
    raw["thickness_mm"] = 20
    f = one(raw, "THICKNESS_RANGE")
    assert (f.check, f.path, f.measured, f.limit) == ("C2", "/thickness_mm", 20, 12.0)
    raw = cross_raw()
    raw["placements"].pop()
    f = one(raw, "PLACEMENT_COVERAGE")
    assert (f.check, f.path, f.measured, f.limit) == ("C1", "/placements", 1, 0)
    raw = cross_raw()
    raw["placements"][1]["v_axis"] = "z"
    assert one(raw, "PLACEMENT_AXES").path == "/placements/1"


def test_collision_and_connectivity_records():
    raw = cross_raw()
    for p in raw["parts"]:
        p["slots"] = []
    f = one(raw, "ASSEMBLY_COLLISION")
    assert f.check == "C5" and f.path == "/placements/0"
    # the exact shared volume of two 4 mm boards crossing over a 40 mm height: 4 x 4 x 40
    assert (f.measured, f.limit, f.unit) == (pytest.approx(640.0, abs=1e-6), 1.0, "mm³")
    assert f.data["volume_mm3"] == pytest.approx(640.0, abs=1e-6)
    assert f.data["overlap_mm"] == pytest.approx({"x": 4.0, "y": 40.0, "z": 4.0}, abs=1e-6)
    raw = cross_raw()
    raw["parts"].append({"id": "C", "label": "Loose", "width_mm": 50, "height_mm": 30})
    raw["placements"].append({"instance": "C", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": 300})
    f = one(raw, "ASSEMBLY_DISCONNECTED")
    assert (f.check, f.path, f.measured, f.limit, f.unit) == ("C7", "/placements/2", 2, 1, "groups")


def test_every_code_has_a_check_and_every_check_exists():
    assert set(CODE_CHECK.values()) <= {f"C{i}" for i in range(1, 10)}
    for code in ("SLOT_WIDTH", "SLOT_DEPTH", "SLOT_BOUNDS", "SLOT_SPACING", "ASSEMBLY_COLLISION", "ASSEMBLY_DISCONNECTED",
                 "PART_TOO_LARGE", "QUANTITY_INSUFFICIENT"):
        assert code in CODE_CHECK
    assert {"C6", "C8"}.isdisjoint(CODE_CHECK.values())      # no finding claims a check that does not exist


def test_compile_reports_which_checks_passed_and_failed():
    ok = compile_proposal(Proposal.model_validate(cross_raw()))
    assert ok.checks_passed == {"C1", "C2", "C3", "C5", "C7"} and ok.checks_failed == set()
    raw = cross_raw()
    raw["parts"][0]["slots"][0]["width_mm"] = 3.0
    bad = compile_proposal(Proposal.model_validate(raw))
    assert bad.checks_failed == {"C3"} and bad.checks_passed == {"C1", "C2"}      # assembly was not run
    raw = cross_raw()
    for p in raw["parts"]:
        p["slots"] = []
    coll = compile_proposal(Proposal.model_validate(raw))
    assert coll.checks_failed == {"C5"} and coll.checks_passed == {"C1", "C2", "C3", "C7"}


# --- IDs ------------------------------------------------------------------------------------------

def test_id_is_namespaced_and_deterministic():
    p = Proposal.model_validate(cross_raw())
    a = canonical_design_id(p)
    assert a == canonical_design_id(Proposal.model_validate(cross_raw()))
    assert a.startswith(f"{ID_NAMESPACE}:") and len(a.split(":", 1)[1]) == 16
    int(a.split(":", 1)[1], 16)                                # hex


def test_id_ignores_key_order_but_not_content_or_clearance():
    raw = cross_raw()
    shuffled = dict(reversed(list(raw.items())))
    shuffled["parts"] = [dict(reversed(list(part.items()))) for part in raw["parts"]]
    assert canonical_design_id(Proposal.model_validate(shuffled)) == canonical_design_id(Proposal.model_validate(raw))
    base = canonical_design_id(Proposal.model_validate(raw))
    other = cross_raw()
    other["parts"][0]["slots"][0]["x_mm"] = 51
    assert canonical_design_id(Proposal.model_validate(other)) != base
    assert canonical_design_id(Proposal.model_validate(raw), clearance_mm=0.25) != base      # clearance is part of the ID


def test_random_proposals_never_collide_and_are_stable():
    rng = random.Random(1201)
    seen = {}
    for _ in range(60):
        raw = cross_with(rng.choice([3.0, 4.0, 5.0, 6.0]), length=rng.choice([60, 80, 100, 120, 140]),
                         height=rng.choice([30, 40, 50]))
        raw["summary"] = f"variant {rng.randint(0, 5)}"
        i = canonical_design_id(Proposal.model_validate(raw))
        key = json.dumps(raw, sort_keys=True)
        assert seen.setdefault(i, key) == key, "two different proposals share an ID"


# --- server-set provenance ------------------------------------------------------------------------

def test_every_built_in_design_reports_source_builtin():
    designs = client.get("/api/v2/designs").json()["designs"]
    assert designs and all(d["source"] == "builtin" for d in designs)
    assert client.get("/api/v2/designs/phone-stand").json()["source"] == "builtin"
    generated = client.get("/api/v2/designs/" + "grid:t=4;a=200;b=150;h=40;na=2;nb=2;base=1")
    assert generated.status_code == 200 and generated.json()["source"] == "builtin"


def test_a_proposal_cannot_carry_or_set_its_source():
    for key in ("source", "provenance", "model", "kind"):
        raw = cross_raw()
        raw[key] = "gemini"
        body = {"materials": [CARD], "proposals": [raw]}
        r = client.post("/api/v2/proposals/evaluate", json=body).json()["results"][0]
        assert r["status"] == "rejected" and r["failed_at"] == "schema" and r["source"] == "imported"
        assert any(x["path"] == f"/{key}" and x["check"] == "C1" for x in r["findings"])


def test_provenance_is_imported_everywhere_and_gemini_is_absent():
    body = {"materials": [CARD, PLY], "proposals": [cross_raw(), cross_with(6.0), {"x": 1}]}
    out = client.post("/api/v2/proposals/evaluate", json=body).json()
    assert out["provenance"]["kind"] == "imported"
    assert all(r["source"] == "imported" for r in out["results"])
    assert "gemini" not in json.dumps(out).lower()


# --- stage reporting through the API --------------------------------------------------------------

@pytest.fixture(scope="module")
def evaluated():
    body = {"materials": [CARD], "proposals": [
        cross_raw(), cross_with(6.0), cross_with(4.0, length=400), {"name": "x"},
        {**cross_raw(), "parts": [{**cross_raw()["parts"][0], "slots": []}, {**cross_raw()["parts"][1], "slots": []}]}]}
    r = client.post("/api/v2/proposals/evaluate", json=body)
    assert r.status_code == 200
    return r.json()


def test_verified_result_lists_transitions_and_what_was_not_checked(evaluated):
    v = evaluated["results"][0]["verification"]
    assert v["stage"] == "layout_verified" and v["label"] == "Layout verified" and v["verified"] is True
    assert [t["to"] for t in v["transitions"]] == ["compiled", "parts_fit_stock", "layout_verified", "joints_verified"]
    assert [t["passed"] for t in v["transitions"]] == [True, True, True, False]
    assert v["checks_run"] == ["C1", "C2", "C3", "C4", "C5", "C7", "C9"]
    assert [x["check"] for x in v["checks_not_run"]] == ["C6", "C8"]
    # W1d milestone 4: C6 and C8 exist; a flat-sheet/1 proposal cannot declare either, and says so
    reasons = {x["check"]: x["reason"] for x in v["checks_not_run"]}
    assert reasons["C6"] == "flat-sheet/1 proposals cannot declare joints, so joint engagement was not checked."
    assert reasons["C8"] == "flat-sheet/1 proposals cannot declare functional checks, so object fit was not checked."
    assert [x["item"] for x in evaluated["results"][0]["not_checked"]] == ["assembly_sequence", "structural"]


def test_stage_per_proposal(evaluated):
    stages = [r["verification"]["stage"] for r in evaluated["results"]]
    assert stages == ["layout_verified", "compiled", "compiled", "rejected", "compiled"]
    failed = [r["verification"]["failed_checks"] for r in evaluated["results"]]
    # no usable stock (or no part fits) means no layout is attempted, so C9 did not run rather than failed
    assert failed == [[], ["C4"], ["C4"], ["C1"], ["C5"]]
    not_run = {x["check"]: x["reason"] for x in evaluated["results"][1]["verification"]["checks_not_run"]}
    assert not_run["C9"] == "No layout was attempted because no part fits the stock."
    assert [r["status"] for r in evaluated["results"]] == ["verified", "rejected", "rejected", "rejected", "rejected"]
    assert [r["failed_at"] for r in evaluated["results"]] == [None, "material", "material", "schema", "compile"]


def test_no_result_names_assembly_checked_or_uses_the_word_accepted(evaluated):
    """W1d milestone 4: assembly_checked is gone from the ladder and from every response, not merely unreachable."""
    text = json.dumps(evaluated)
    assert "assembly_checked" not in text and "Assembly checked" not in text
    assert evaluated["counts"]["by_stage"]["joints_verified"] == 0          # v1 proposals cannot declare joints
    assert all(r["verification"]["stage"] != "joints_verified" for r in evaluated["results"])
    assert '"accepted"' not in text and "Accepted" not in text


def test_a_rejected_result_says_which_checks_did_not_run_and_why(evaluated):
    v = evaluated["results"][3]["verification"]               # schema failure
    reasons = {x["check"]: x["reason"] for x in v["checks_not_run"]}
    assert reasons["C2"] == "Not run because the proposal did not match the schema."
    v = evaluated["results"][4]["verification"]               # collision
    reasons = {x["check"]: x["reason"] for x in v["checks_not_run"]}
    assert reasons["C9"] == "Not run because the proposal did not compile."


def test_counts_account_for_every_proposal(evaluated):
    c = evaluated["counts"]
    assert c["proposed"] == len(evaluated["results"]) == 5
    assert c["verified"] + sum(c["rejected"].values()) == c["proposed"]
    assert sum(c["by_stage"].values()) == c["proposed"]


def test_status_always_follows_the_stage(evaluated):
    for r in evaluated["results"]:
        core_failed = set(r["verification"]["failed_checks"]) - {"C6", "C8"}     # C6 and C8 never reject
        assert (r["status"] == "verified") == (r["verification"]["stage"] in ("layout_verified", "joints_verified")
                                               and not core_failed)
        assert (r["design"] is not None) == (r["status"] == "verified")


def test_material_findings_carry_a_check_and_no_proposal_path(evaluated):
    f = next(x for x in evaluated["results"][1]["findings"] if x["code"] == "THICKNESS_TOO_THIN")
    assert f["check"] == "C4" and f["path"] is None and f["severity"] == "error"
    f = next(x for x in evaluated["results"][2]["findings"] if x["code"] == "PART_TOO_LARGE")
    assert f["check"] == "C4"


def test_implemented_checks_are_exactly_the_ones_the_evaluator_can_report(evaluated):
    reported = set()
    for r in evaluated["results"]:
        reported |= set(r["verification"]["checks_run"])
    assert reported <= IMPLEMENTED_CHECKS
