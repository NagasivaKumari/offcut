"""
Independent check of an allocation
==================================
Recomputes, from the output coordinates alone, whether a shared-stock allocation is consistent. It does not import
``allocation.py`` and does not use its area bookkeeping: it rebuilds every region in the frame of the original piece and
tests the geometry.

Checks (each violation is a short sentence with numbers):
  A1  every root piece echoes the user's inventory record (category, thickness, size, outline AND damaged regions, compared as areas)
  A2  the parent chain of every remnant ends at a root, and its recorded offset in the root equals the sum of the offsets
      along the chain; a remnant has its parent's category, thickness and flute direction
  A3  a piece is consumed by at most one operation; a consumed piece is never ``available``; every operation's piece is consumed
  A4  every placed part lies inside the usable material of its root piece (outline minus excluded regions) and, when the margin is
      given, at least that far from the material's edge and from every excluded region
  A5  no two placed parts of any two operations on the same root overlap, and parts of DIFFERENT operations keep at least the cutting
      clearance from each other (the same physical material is never cut twice, and a later cut respects an earlier one)
  A6  every remnant lies inside the usable material of its root, overlaps no placed part except parts cut from the remnant
      itself or from its own descendants (a remnant that was cut again), and keeps at least the cutting clearance from
      every part of the operation that produced it
  A7  no two remnants of the same root overlap
  A8  parts plus remnants never exceed the usable material of the root (nothing is counted twice)
  A9  ``available`` pieces of one root are pairwise disjoint in the root frame (a parent and its own remnant are never both available)

Limitations: tolerances are 1e-3 mm (distances) and 1e-3 mm2 (areas), above the 0.0001 mm snapping of the remnants.
This checks consistency of the plan, not that the cut can be carried out in the planned order.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from shapely import affinity
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

TOL_MM = 1e-3
TOL_AREA = 1e-3


def _piece_polygon(p: dict) -> Polygon:
    base = Polygon(p["outline_mm"]) if p.get("outline_mm") else box(0.0, 0.0, p["length_mm"], p["width_mm"])
    if p.get("excluded_regions_mm"):
        base = base.difference(unary_union([Polygon(r) for r in p["excluded_regions_mm"]]))
    return base


def _to_root(g, piece: dict):
    ox, oy = piece["origin_in_root_mm"]
    return affinity.translate(g, xoff=ox, yoff=oy)


def _solid(placed: dict) -> Polygon:
    g = Polygon(placed["outline"])
    for c in placed.get("cutouts", []):
        g = g.difference(Polygon(c))
    return g


def _region(outline, length, width, excluded):
    g = Polygon(outline) if outline else box(0.0, 0.0, length, width)
    if excluded:
        g = g.difference(unary_union([Polygon(r) for r in excluded]))
    return g


def check_allocation(inventory: Sequence[dict], pieces: Sequence[dict], operations: Sequence[dict], clearance_mm: float,
                     edge_margin_mm: Optional[float] = None) -> List[str]:
    """``inventory`` are the user's material records (dicts as in the API). Returns violations; empty means consistent."""
    v: List[str] = []
    by_id: Dict[str, dict] = {p["id"]: p for p in pieces}
    mats = {m["id"]: m for m in inventory}
    if len(by_id) != len(pieces):
        v.append("A2 piece ids are not unique")

    # A1, A2
    for p in pieces:
        if p["parent_id"] is None:
            m = mats.get(p["material_id"])
            if m is None:
                v.append(f"A1 root {p['id']} names material {p['material_id']}, which is not in the inventory")
                continue
            same = (p["category"] == m["category"] and abs(p["thickness_mm"] - m["thickness_mm"]) < 1e-9
                    and abs(p["length_mm"] - m["length_mm"]) < TOL_MM and abs(p["width_mm"] - m["width_mm"]) < TOL_MM)
            if not same:
                v.append(f"A1 root {p['id']} does not match inventory record {m['id']}")
            else:
                mine = _region(p.get("outline_mm"), p["length_mm"], p["width_mm"], p.get("excluded_regions_mm"))
                theirs = _region(m.get("outline_mm"), m["length_mm"], m["width_mm"], m.get("damaged_mm"))
                if mine.symmetric_difference(theirs).area > TOL_AREA:
                    v.append(f"A1 root {p['id']} has usable material that differs from inventory record {m['id']} "
                             f"by {mine.symmetric_difference(theirs).area:.3f} mm2 (outline or damaged regions)")
            if p["origin_in_root_mm"] != [0.0, 0.0] and tuple(p["origin_in_root_mm"]) != (0.0, 0.0):
                v.append(f"A2 root {p['id']} has a non-zero offset in itself")
            continue
        par = by_id.get(p["parent_id"])
        if par is None:
            v.append(f"A2 {p['id']} has unknown parent {p['parent_id']}")
            continue
        for key in ("category", "thickness_mm", "flute_dir", "material_id", "root_id"):
            if par[key] != p[key]:
                v.append(f"A2 {p['id']} differs from its parent in {key}")
        exp = (par["origin_in_root_mm"][0] + p["origin_in_parent_mm"][0], par["origin_in_root_mm"][1] + p["origin_in_parent_mm"][1])
        if abs(exp[0] - p["origin_in_root_mm"][0]) > TOL_MM or abs(exp[1] - p["origin_in_root_mm"][1]) > TOL_MM:
            v.append(f"A2 {p['id']} records offset {p['origin_in_root_mm']} in the root, but its chain gives {list(exp)}")
        if par["status"] != "consumed":
            v.append(f"A3 {p['id']} descends from {par['id']}, which is not consumed")

    # A3
    consumed_by: Dict[str, str] = {}
    for op in operations:
        pid = op["piece_id"]
        if pid in consumed_by:
            v.append(f"A3 piece {pid} is consumed by both {consumed_by[pid]} and {op['id']}")
        consumed_by[pid] = op["id"]
        pc = by_id.get(pid)
        if pc is None:
            v.append(f"A3 operation {op['id']} cuts unknown piece {pid}")
        elif pc["status"] != "consumed":
            v.append(f"A3 operation {op['id']} cuts {pid}, whose status is {pc['status']}")
    for p in pieces:
        if p["status"] == "consumed" and p["id"] not in consumed_by:
            v.append(f"A3 {p['id']} is marked consumed but no operation cuts it")

    roots = sorted({p["root_id"] for p in pieces})
    for root in roots:
        members = [p for p in pieces if p["root_id"] == root]
        rp = next((p for p in members if p["parent_id"] is None), None)
        if rp is None:
            v.append(f"A2 root {root} has no root piece")
            continue
        usable = _piece_polygon(rp)
        solids: List[tuple] = []                     # (op id, polygon in root frame)
        for op in operations:
            pc = by_id.get(op["piece_id"])
            if pc is None or pc["root_id"] != root:
                continue
            for pl in op["placed"]:
                solids.append((op["id"], _to_root(_solid(pl), pc), f"{op['id']}:{pl['instance_id']}"))

        # A4
        for _, g, name in solids:
            outside = g.difference(usable.buffer(TOL_MM)).area
            if outside > TOL_AREA:
                v.append(f"A4 part {name} has {outside:.4f} mm2 outside the usable material of {root}")
            elif edge_margin_mm is not None and not usable.boundary.is_empty:
                gap = g.distance(usable.boundary)
                if gap < edge_margin_mm - TOL_MM:
                    v.append(f"A4 part {name} is {gap:.3f} mm from the edge or a damaged region of {root}, under the {edge_margin_mm:g} mm margin")
        # A5
        for i in range(len(solids)):
            for j in range(i + 1, len(solids)):
                a = solids[i][1].intersection(solids[j][1]).area
                if a > TOL_AREA:
                    v.append(f"A5 parts {solids[i][2]} and {solids[j][2]} overlap by {a:.4f} mm2 on {root}")
                elif solids[i][0] != solids[j][0]:
                    dist = solids[i][1].distance(solids[j][1])
                    if dist < clearance_mm - TOL_MM:
                        v.append(f"A5 parts {solids[i][2]} and {solids[j][2]} of different operations are {dist:.3f} mm apart, "
                                 f"under the {clearance_mm:g} mm clearance")

        remnants = [p for p in members if p["parent_id"] is not None]

        def lineage(pid: str) -> set:
            """The piece and all pieces that descend from it."""
            out, todo = {pid}, [pid]
            while todo:
                cur = todo.pop()
                for q in members:
                    if q["parent_id"] == cur and q["id"] not in out:
                        out.add(q["id"])
                        todo.append(q["id"])
            return out
        op_piece = {op["id"]: op["piece_id"] for op in operations}
        rem_geoms = {p["id"]: _to_root(_piece_polygon(p), p) for p in remnants}
        for p in remnants:
            g = rem_geoms[p["id"]]
            out = g.difference(usable.buffer(TOL_MM)).area
            if out > TOL_AREA:
                v.append(f"A6 remnant {p['id']} has {out:.4f} mm2 outside the usable material of {root}")
            family = lineage(p["id"])
            for opid, sg, name in solids:
                if op_piece.get(opid) in family:
                    continue                  # cut from this remnant (or a remnant of it) later: allowed
                a = g.intersection(sg).area
                if a > TOL_AREA:
                    v.append(f"A6 remnant {p['id']} overlaps part {name} by {a:.4f} mm2")
            for opid, sg, name in solids:
                if opid == p["produced_by"]:
                    d = g.distance(sg)
                    if d < clearance_mm - TOL_MM:
                        v.append(f"A6 remnant {p['id']} is {d:.4f} mm from part {name}, under the {clearance_mm:g} mm clearance")
        ids = list(rem_geoms)
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a = rem_geoms[ids[i]].intersection(rem_geoms[ids[j]]).area
                if a > TOL_AREA and by_id[ids[i]]["parent_id"] == by_id[ids[j]]["parent_id"]:
                    v.append(f"A7 remnants {ids[i]} and {ids[j]} overlap by {a:.4f} mm2")
        # A8: leaf regions only (a remnant that was cut again is replaced by its own remnants)
        parts_area = sum(g.area for _, g, _ in solids)
        leaf_area = sum(rem_geoms[p["id"]].area for p in remnants if p["status"] != "consumed")
        if parts_area + leaf_area > usable.area + TOL_AREA:
            v.append(f"A8 parts ({parts_area:.3f} mm2) and remnants ({leaf_area:.3f} mm2) exceed the usable {usable.area:.3f} mm2 of {root}")
        # A9
        avail = [p for p in members if p["status"] == "available"]
        geoms = {p["id"]: _to_root(_piece_polygon(p), p) for p in avail}
        keys = list(geoms)
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                a = geoms[keys[i]].intersection(geoms[keys[j]]).area
                if a > TOL_AREA:
                    v.append(f"A9 available pieces {keys[i]} and {keys[j]} overlap by {a:.4f} mm2")
    return v
