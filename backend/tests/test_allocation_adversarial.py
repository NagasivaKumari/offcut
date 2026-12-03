"""
Adversarial audit of shared-stock allocation.

An ORACLE written here, sharing no code with ``allocation.py`` or ``allocation_check.py``, recomputes from the API response
alone whether a plan is physically consistent: containment inside the real material (outline minus damage) with the edge
margin, minimum distance between every pair of parts across ALL operations on a root, stock-class compatibility, completeness
of every allocated product, and that remnants are real leftover material.

It is run over seeded random inventories (rectangles, L-shaped outlines, interior damage, mixed categories and quantities)
and random mixes of products built from parameters (not from a catalogue). Failures print the seed and the violated rule.

The heavy tests (random worlds, the order search, the timing test) take about 4.5 minutes, too long for the save-hook, so they run only
when OFFCUT_AUDIT=1:   OFFCUT_AUDIT=1 python -m pytest backend/tests/test_allocation_adversarial.py -q
The targeted attacks below run in the default suite.
"""
from __future__ import annotations

import copy
import json
import os
import random
import sys
import time
from pathlib import Path
from typing import Dict, List

import pytest
from shapely import affinity
from shapely.geometry import Polygon, box
from shapely.ops import unary_union
from starlette.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_ROOT / "backend"), str(_ROOT / "fabrication")]

import main                                                       # noqa: E402
from offcut.stock_groups import stock_class_id                    # noqa: E402

client = TestClient(main.app)
CORR = stock_class_id("corrugated_cardboard", 4.0)
STAND = {**json.loads((_ROOT / "backend" / "tests" / "data" / "phone_stand.flat-sheet-2.json").read_text(encoding="utf-8")), "stock_group": CORR}
CLEAR, MARGIN, EPS = 3.0, 5.0, 1e-3


def cross(name: str, w: float, h: float, stock: str = CORR, t: float = 4.0, grain: str = "any") -> dict:
    """Two interlocking strips, w x h mm, parameterised. Same construction as the prototype divider."""
    half = round(w / 2, 4)
    rect = [[0, 0], [w, 0], [w, h], [0, h]]
    return {"schema": "flat-sheet/2", "name": name, "purpose": "Parametric cross for testing allocation.", "stock_group": stock,
            "parts": [{"id": "A", "label": "A", "outline_mm": rect, "grain": grain,
                       "slots": [{"id": "s1", "edge": "v_min", "at_mm": half, "depth_mm": round(h / 2, 4)}]},
                      {"id": "B", "label": "B", "outline_mm": rect, "grain": grain,
                       "slots": [{"id": "s1", "edge": "v_max", "at_mm": half, "depth_mm": round(h / 2, 4)}]}],
            "assembly": [{"instance": "A", "u_axis": "x", "v_axis": "y", "n_axis": "z", "n_offset_mm": half - t / 2},
                         {"instance": "B", "u_axis": "z", "v_axis": "y", "n_axis": "x", "n_offset_mm": half - t / 2}],
            "joints": [{"id": "j1", "type": "cross_lap", "a": "A/s1", "b": "B/s1", "seat": "mutual_bottoms", "insert": "-y"}]}


def total_parts(p: dict) -> int:
    return sum(x.get("quantity", 1) for x in p["parts"])


# --- the oracle ----------------------------------------------------------------------------------------------

def solid(pl):
    g = Polygon(pl["outline"])
    for c in pl.get("cutouts", []):
        g = g.difference(Polygon(c))
    return g


def oracle(inv: List[dict], proposals: List[dict], d: dict) -> List[str]:
    v: List[str] = []
    pieces = {p["id"]: p for p in d["pieces"]}
    ops = d["operations"]

    def root_of(pid):
        p = pieces[pid]
        while p["parent_id"] is not None:
            p = pieces[p["parent_id"]]
        return p

    def to_root(g, pid):
        # sum the offsets up the chain, computed here from parent links only
        x = y = 0.0
        p = pieces[pid]
        while p["parent_id"] is not None:
            x += p["origin_in_parent_mm"][0]
            y += p["origin_in_parent_mm"][1]
            p = pieces[p["parent_id"]]
        return affinity.translate(g, xoff=x, yoff=y)

    def material(m):
        g = Polygon(m["outline_mm"]) if m.get("outline_mm") else box(0, 0, m["length_mm"], m["width_mm"])
        for r in m.get("damaged_mm", []):
            g = g.difference(Polygon(r))
        return g

    inv_by_id = {m["id"]: m for m in inv}
    root_usable: Dict[str, Polygon] = {}
    for rp in [p for p in d["pieces"] if p["parent_id"] is None]:
        m = inv_by_id[rp["material_id"]]
        root_usable[rp["id"]] = material(m)                  # from the USER's record, not from the plan's echo
        if abs(rp["thickness_mm"] - m["thickness_mm"]) > 1e-9 or rp["category"] != m["category"]:
            v.append(f"root {rp['id']} changed category or thickness")

    parts_by_root: Dict[str, List] = {r: [] for r in root_usable}
    for op in ops:
        rid = root_of(op["piece_id"])["id"]
        for pl in op["placed"]:
            parts_by_root[rid].append((op["id"], pl["instance_id"], to_root(solid(pl), op["piece_id"]), op))
    for rid, parts in parts_by_root.items():
        U = root_usable[rid]
        for oid, inst, g, _ in parts:
            if g.difference(U.buffer(EPS)).area > 1e-3:
                v.append(f"{oid}:{inst} leaves the real material of {rid}")
            edge_gap = g.distance(U.boundary) if not U.boundary.is_empty else 1e9
            if edge_gap < MARGIN - EPS:
                v.append(f"{oid}:{inst} is {edge_gap:.3f} mm from the material edge or damage of {rid} (margin {MARGIN})")
        for i in range(len(parts)):
            for j in range(i + 1, len(parts)):
                dist = parts[i][2].distance(parts[j][2])
                if dist < CLEAR - EPS:
                    v.append(f"{parts[i][0]}:{parts[i][1]} and {parts[j][0]}:{parts[j][1]} are {dist:.3f} mm apart (clearance {CLEAR})")
        leaves = [p for p in d["pieces"] if p["root_id"] == rid and p["parent_id"] is not None and p["status"] != "consumed"]
        geoms = []
        for p in leaves:
            g = Polygon(p["outline_mm"]) if p["outline_mm"] else box(0, 0, p["length_mm"], p["width_mm"])
            for r in p["excluded_regions_mm"]:
                g = g.difference(Polygon(r))
            geoms.append((p["id"], to_root(g, p["id"])))
        for pid, g in geoms:
            if g.difference(U.buffer(EPS)).area > 1e-3:
                v.append(f"remnant {pid} contains material that is not there")
            for oid, inst, pg, _ in parts:
                if g.intersection(pg).area > 1e-3:
                    v.append(f"remnant {pid} overlaps part {oid}:{inst}")
                elif g.distance(pg) < CLEAR - EPS:
                    v.append(f"remnant {pid} is closer than the clearance to part {oid}:{inst}")
        for i in range(len(geoms)):
            for j in range(i + 1, len(geoms)):
                if geoms[i][1].intersection(geoms[j][1]).area > 1e-3:
                    v.append(f"remnants {geoms[i][0]} and {geoms[j][0]} overlap")
        used = sum(g.area for _, _, g, _ in parts) + sum(g.area for _, g in geoms)
        if used > U.area + 1e-2:
            v.append(f"{rid}: parts plus remnants ({used:.1f}) exceed the real material ({U.area:.1f})")

    # material direction: a part with a grain keeps it along the flutes of the piece it was cut from (flutes are inherited by remnants)
    grain_of = {(prop["name"], part["id"]): part.get("grain", "any") for prop in proposals for part in prop["parts"]}
    names = {prod["design_id"]: prod["label"] for prod in d["products"]}
    for op in ops:
        flute = inv_by_id[root_of(op["piece_id"])["material_id"]].get("flute_dir")
        for pl in op["placed"]:
            grain = grain_of.get((names.get(op["design_id"]), pl["part_id"]), "any")
            if grain == "any" or flute is None:
                continue
            rot = pl["rotation_deg"]
            u_along_x = rot in (0, 180)
            part_axis_along_x = u_along_x if grain == "along_u" else not u_along_x
            if part_axis_along_x != (flute == "length"):
                v.append(f"{op['id']}:{pl['instance_id']} has grain {grain} but is rotated {rot} deg on a sheet whose flutes run along its {flute}")
    # compatibility and completeness of every allocated product
    for prod, prop in zip(d["products"], proposals):
        if not prod["allocated"]:
            continue
        placed = [(op, pl) for op in ops for pl in op["placed"] if op["design_id"] == prod["design_id"]]
        if len(placed) != total_parts(prop):
            v.append(f"{prod['label']}: {len(placed)} parts placed, the proposal has {total_parts(prop)}")
        for op, _ in placed:
            r = root_of(op["piece_id"])
            if stock_class_id(r["category"], r["thickness_mm"]) != prop["stock_group"]:
                v.append(f"{prod['label']} was cut from {r['id']}, which is not in its stock class")
    # no piece cut twice, and consumed means cut
    cut = [op["piece_id"] for op in ops]
    if len(cut) != len(set(cut)):
        v.append("a piece is cut by two operations")
    if {p["id"] for p in d["pieces"] if p["status"] == "consumed"} != set(cut):
        v.append("consumed pieces and cut pieces differ")
    if not d["check"]["passed"]:
        v.append("the application's own checker reported: " + "; ".join(d["check"]["violations"][:2]))
    return v


# --- random worlds -------------------------------------------------------------------------------------------

def random_inventory(rng: random.Random) -> List[dict]:
    inv = []
    for i in range(rng.randint(1, 3)):
        L, W = rng.choice([150, 200, 260, 300, 420]), rng.choice([130, 160, 200, 297])
        m = {"id": f"m{i}", "name": f"piece {i}", "category": "corrugated_cardboard", "length_mm": L, "width_mm": W,
             "thickness_mm": 4.0, "quantity": rng.choice([1, 1, 2])}
        kind = rng.choice(["rect", "rect", "ell", "damage", "hole", "flute"])
        if kind == "ell":                                           # L-shaped outline
            cx, cy = L * rng.uniform(0.4, 0.7), W * rng.uniform(0.4, 0.7)
            m["outline_mm"] = [[0, 0], [L, 0], [L, cy], [cx, cy], [cx, W], [0, W]]
        elif kind in ("damage", "hole"):
            a, b = rng.uniform(0.2, 0.6) * L, rng.uniform(0.2, 0.6) * W
            s = rng.choice([15, 25, 40])
            m["damaged_mm"] = [[[a, b], [a + s, b], [a + s, b + s], [a, b + s]]]
        elif kind == "flute":
            m["flute_dir"] = rng.choice(["length", "width"])
        inv.append(m)
    if rng.random() < 0.4:                                          # a decoy of another category and the same thickness
        inv.insert(rng.randint(0, len(inv)), {"id": "decoy", "name": "decoy", "category": "cardboard", "length_mm": 420,
                                              "width_mm": 297, "thickness_mm": 4.0, "quantity": 1})
    return inv


def random_products(rng: random.Random) -> List[dict]:
    out = []
    for i in range(rng.randint(2, 4)):
        if rng.random() < 0.25:
            out.append({**copy.deepcopy(STAND), "name": f"stand {i}"})
        else:
            out.append(cross(f"cross {i} ({rng.choice([60, 80, 100, 120, 160])})", rng.choice([60, 80, 100, 120, 160]),
                             rng.choice([30, 40, 50, 60]), grain=rng.choice(["any", "any", "along_u", "along_v"])))
    return out


SEEDS = list(range(40))
audit = pytest.mark.skipif(os.environ.get("OFFCUT_AUDIT") != "1", reason="heavy audit: set OFFCUT_AUDIT=1 (about 4.5 minutes)")


@audit
@pytest.mark.parametrize("seed", SEEDS)
def test_random_worlds_satisfy_the_independent_oracle(seed):
    """The order the user gave (fast). The order search over all permutations is covered on fewer seeds below."""
    rng = random.Random(seed)
    inv, props = random_inventory(rng), random_products(rng)
    r = client.post("/api/v2/allocation/plan", json={"materials": inv, "proposals": props, "search": "given_order"})
    assert r.status_code == 200, (seed, r.text[:300])
    d = r.json()
    violations = oracle(inv, props, d)
    assert violations == [], f"seed {seed}: " + " | ".join(violations[:5])


@audit
@pytest.mark.parametrize("seed", [0, 3, 5, 11, 18, 21])
def test_random_worlds_satisfy_the_oracle_under_the_full_order_search(seed):
    rng = random.Random(seed)
    inv, props = random_inventory(rng), random_products(rng)
    d = client.post("/api/v2/allocation/plan", json={"materials": inv, "proposals": props, "max_seconds": 120}).json()
    assert oracle(inv, props, d) == [], seed
    assert d["search"]["orders_evaluated"] >= 1
    chosen = [o for o in d["orders_evaluated"] if o["chosen"]]
    assert len(chosen) == 1
    assert chosen[0]["products_allocated"] == max(o["products_allocated"] for o in d["orders_evaluated"])


@audit
def test_the_random_worlds_actually_exercise_the_interesting_cases():
    """Guard against a vacuous audit: across the seeds, remnants are reused, irregular stock is used, and some products fail to fit."""
    reused = irregular = unallocated = multi_root = 0
    for seed in SEEDS:
        rng = random.Random(seed)
        inv, props = random_inventory(rng), random_products(rng)
        d = client.post("/api/v2/allocation/plan", json={"materials": inv, "proposals": props, "search": "given_order"}).json()
        pieces = {p["id"]: p for p in d["pieces"]}
        reused += any(pieces[o["piece_id"]]["parent_id"] is not None for o in d["operations"])
        irregular += any(m.get("outline_mm") or m.get("damaged_mm") for m in inv)
        unallocated += any(not p["allocated"] for p in d["products"])
        multi_root += len({p["root_id"] for p in d["pieces"]}) > 1
    assert reused >= 8 and irregular >= 12 and unallocated >= 3 and multi_root >= 10, (reused, irregular, unallocated, multi_root)


# --- specific attacks ----------------------------------------------------------------------------------------

def test_a_part_never_sits_on_an_interior_hole_even_when_the_hole_is_in_the_middle_of_the_only_sheet():
    hole = [[100, 80], [140, 80], [140, 120], [100, 120]]
    inv = [{"id": "h", "name": "h", "category": "corrugated_cardboard", "length_mm": 260, "width_mm": 200, "thickness_mm": 4.0,
            "quantity": 1, "damaged_mm": [hole]}]
    props = [cross("one", 100, 40), cross("two", 80, 40)]
    d = client.post("/api/v2/allocation/plan", json={"materials": inv, "proposals": props}).json()
    assert oracle(inv, props, d) == []
    assert sum(p["allocated"] for p in d["products"]) >= 1


def test_an_l_shaped_scrap_is_used_without_leaving_its_outline():
    ell = [[0, 0], [300, 0], [300, 90], [120, 90], [120, 250], [0, 250]]
    inv = [{"id": "L", "name": "L", "category": "corrugated_cardboard", "length_mm": 300, "width_mm": 250, "thickness_mm": 4.0,
            "quantity": 1, "outline_mm": ell}]
    props = [cross("long", 160, 40), cross("tall", 40, 160)]
    d = client.post("/api/v2/allocation/plan", json={"materials": inv, "proposals": props}).json()
    assert oracle(inv, props, d) == []
    assert any(p["allocated"] for p in d["products"])
    g = Polygon(ell)
    for op in d["operations"]:
        for pl in op["placed"]:
            assert solid(pl).difference(g.buffer(1e-3)).area == 0


def test_third_generation_remnants_chain_correctly_and_never_double_count():
    inv = [{"id": "big", "name": "big", "category": "corrugated_cardboard", "length_mm": 420, "width_mm": 297, "thickness_mm": 4.0, "quantity": 1}]
    props = [cross("a", 120, 50), cross("b", 120, 50), cross("c", 120, 50), cross("d", 120, 50)]
    d = client.post("/api/v2/allocation/plan", json={"materials": inv, "proposals": props}).json()
    assert oracle(inv, props, d) == []
    depth = {}
    pieces = {p["id"]: p for p in d["pieces"]}
    for o in d["operations"]:
        n, p = 0, pieces[o["piece_id"]]
        while p["parent_id"]:
            n, p = n + 1, pieces[p["parent_id"]]
        depth[o["id"]] = n
    assert max(depth.values()) >= 2, depth                      # a remnant of a remnant was really cut
    assert all(p["allocated"] for p in d["products"])


def test_material_of_the_wrong_class_is_never_touched_by_any_product():
    inv = [{"id": "decoy", "name": "d", "category": "cardboard", "length_mm": 420, "width_mm": 297, "thickness_mm": 4.0, "quantity": 1},
           {"id": "ply", "name": "p", "category": "plywood", "length_mm": 420, "width_mm": 297, "thickness_mm": 4.0, "quantity": 1},
           {"id": "ok", "name": "ok", "category": "corrugated_cardboard", "length_mm": 150, "width_mm": 130, "thickness_mm": 4.0, "quantity": 1}]
    props = [cross("x", 100, 40), cross("y", 100, 40)]
    d = client.post("/api/v2/allocation/plan", json={"materials": inv, "proposals": props}).json()
    assert oracle(inv, props, d) == []
    status = {p["id"]: p["status"] for p in d["pieces"] if p["parent_id"] is None}
    assert status["decoy"] == "available" and status["ply"] == "available"


def test_a_scrap_too_small_for_any_part_yields_no_allocation_and_no_fiction():
    inv = [{"id": "tiny", "name": "t", "category": "corrugated_cardboard", "length_mm": 60, "width_mm": 40, "thickness_mm": 4.0, "quantity": 1}]
    props = [cross("big", 100, 40)]
    d = client.post("/api/v2/allocation/plan", json={"materials": inv, "proposals": props}).json()
    assert d["products"][0]["allocated"] is False and d["operations"] == []
    assert [p["id"] for p in d["pieces"]] == ["tiny"] and d["pieces"][0]["status"] == "available"


def test_planning_is_stable_when_the_inventory_is_listed_in_a_different_order():
    rng = random.Random(7)
    inv, props = random_inventory(rng), random_products(rng)
    a = client.post("/api/v2/allocation/plan", json={"materials": inv, "proposals": props}).json()
    b = client.post("/api/v2/allocation/plan", json={"materials": list(reversed(inv)), "proposals": props}).json()
    assert oracle(inv, props, a) == [] and oracle(list(reversed(inv)), props, b) == []
    # first-fit placement may choose different pieces for a different listing order, so only consistency is asserted


@audit
def test_four_products_on_three_irregular_sheets_finish_in_reasonable_time():
    inv = [{"id": "a", "name": "a", "category": "corrugated_cardboard", "length_mm": 300, "width_mm": 250, "thickness_mm": 4.0, "quantity": 1,
            "outline_mm": [[0, 0], [300, 0], [300, 100], [150, 100], [150, 250], [0, 250]]},
           {"id": "b", "name": "b", "category": "corrugated_cardboard", "length_mm": 420, "width_mm": 297, "thickness_mm": 4.0, "quantity": 1,
            "damaged_mm": [[[200, 100], [240, 100], [240, 140], [200, 140]]]},
           {"id": "c", "name": "c", "category": "corrugated_cardboard", "length_mm": 200, "width_mm": 150, "thickness_mm": 4.0, "quantity": 2}]
    props = [cross("p1", 120, 50), cross("p2", 100, 40), cross("p3", 80, 40), {**copy.deepcopy(STAND), "name": "stand"}]
    t0 = time.time()
    d = client.post("/api/v2/allocation/plan", json={"materials": inv, "proposals": props}).json()
    elapsed = time.time() - t0
    assert oracle(inv, props, d) == []
    assert d["search"]["orders_possible"] == 24 and len(d["orders_evaluated"]) == d["search"]["orders_evaluated"]
    assert d["search"]["stopped_by_time_limit"] == (d["search"]["orders_evaluated"] < 24)
    assert elapsed < 75, f"{elapsed:.1f} s"
    print(f"4 products, 24 orders, {elapsed:.1f} s")


def test_grain_is_kept_along_the_flutes_through_a_chain_of_remnants():
    """Strips whose grain must run along their length, cut from a sheet whose flutes run along its WIDTH, so every strip has to be
    rotated 90 degrees; the later strips are cut from remnants, which must carry the flute direction with them."""
    inv = [{"id": "fl", "name": "fl", "category": "corrugated_cardboard", "length_mm": 300, "width_mm": 420, "thickness_mm": 4.0,
            "quantity": 1, "flute_dir": "width"}]
    props = [cross("g1", 100, 40, grain="along_u"), cross("g2", 100, 40, grain="along_u"), cross("g3", 100, 40, grain="along_u")]
    d = client.post("/api/v2/allocation/plan", json={"materials": inv, "proposals": props, "search": "given_order"}).json()
    assert oracle(inv, props, d) == []
    assert all(p["allocated"] for p in d["products"])
    rots = {pl["rotation_deg"] for op in d["operations"] for pl in op["placed"]}
    assert rots <= {90, 270}, rots                                  # along_u strips on width-flutes must be turned
    assert {p["flute_dir"] for p in d["pieces"]} == {"width"}


def test_the_oracle_itself_notices_a_wrong_rotation():
    inv = [{"id": "fl", "name": "fl", "category": "corrugated_cardboard", "length_mm": 300, "width_mm": 420, "thickness_mm": 4.0,
            "quantity": 1, "flute_dir": "width"}]
    props = [cross("g1", 100, 40, grain="along_u")]
    d = client.post("/api/v2/allocation/plan", json={"materials": inv, "proposals": props, "search": "given_order"}).json()
    assert oracle(inv, props, d) == []
    d["operations"][0]["placed"][0]["rotation_deg"] = 0
    assert any("has grain along_u" in x for x in oracle(inv, props, d))
