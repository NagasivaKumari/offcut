"""
OFFCUT design generators
========================
Designs whose dimensions come from the user's own scraps. Each generator
builds real ``Part`` geometry (perimeter plus rectangular slot cutouts) and
assembly positions from a few parameters, and ``suggest_ideas`` searches
those parameters against the user's materials with the shape-aware placer
and independent validator. Only layouts that the validator accepts are
reported as fitting.

Kinds
  tray        open tray: four slotted walls on a base
  organizer   tray with internal walls forming compartments
  divider     egg-crate divider grid without a base (drawer or box insert)
  coasters    a set of flat coasters for small leftovers

Joinery: half-lap slots. Slot width = material thickness + 0.2 mm clearance,
slot depth = half the wall height. Wall A strips are slotted from the top,
wall B strips from the bottom, so crossing strips interlock flush.

Design IDs encode every parameter, for example
``grid:t=4;a=200;b=150;h=40;na=2;nb=2;base=1``. IDs arriving from the
network are parsed with a strict pattern and range-checked.

Limitations (stated explicitly):
  - Generated designs are experimental. Nothing is physically tested; wall
    stiffness, joint fit and load capacity are unknown.
  - The 0.2 mm slot clearance and the minimum-thickness allowance are
    assumptions, not measurements.
  - The parameter search is a short list of candidates, not an optimiser.
"""

from __future__ import annotations

import os
import re
import threading
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from . import _FAB_DIR  # noqa: F401
from parts import Cutout, Part

from .templates import AssemblyPlacement, DesignTemplate, PartSpec

CLEARANCE_MM = 0.2
END_MM = 10.0          # how far wall strips run past the outer crossings
MIN_CELL_MM = 25.0     # smallest compartment pitch offered
MIN_THICK_ALLOWANCE = 0.3

_GRID_RE = re.compile(r"^grid:t=(\d+(?:\.\d)?);a=(\d+);b=(\d+);h=(\d+);na=(\d);nb=(\d);base=([01])$")
_COASTER_RE = re.compile(r"^coasters:t=(\d+(?:\.\d)?);s=(\d+);n=(\d+)$")


def _fmt_t(t: float) -> str:
    return f"{t:g}"


# ---------------------------------------------------------------------------
# Grid family (tray, organizer, divider)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GridParams:
    t: float        # material thickness
    a: int          # length of A strips (x)
    b: int          # length of B strips (z)
    h: int          # wall height
    na: int         # number of A strips (running along x, placed along z)
    nb: int         # number of B strips (running along z, placed along x)
    base: bool

    @property
    def id(self) -> str:
        return (f"grid:t={_fmt_t(self.t)};a={self.a};b={self.b};h={self.h};"
                f"na={self.na};nb={self.nb};base={int(self.base)}")

    @property
    def kind(self) -> str:
        if not self.base:
            return "divider"
        return "tray" if self.na == 2 and self.nb == 2 else "organizer"

    @property
    def sw(self) -> float:
        return round(self.t + CLEARANCE_MM, 4)

    def positions(self, length: float, n: int) -> List[float]:
        """Crossing positions along a strip of the given length."""
        span = length - 2 * END_MM
        return [round(END_MM + i * span / (n - 1), 4) for i in range(n)]

    @property
    def x_cross(self) -> List[float]:   # where B strips cross the A strips
        return self.positions(self.a, self.nb)

    @property
    def z_cross(self) -> List[float]:   # where A strips cross the B strips
        return self.positions(self.b, self.na)

    def problems(self) -> List[str]:
        out = []
        if not (0.5 <= self.t <= 12):
            out.append("thickness out of range")
        if not (40 <= self.a <= 600 and 40 <= self.b <= 600):
            out.append("length out of range")
        if not (20 <= self.h <= 150):
            out.append("height out of range")
        if not (2 <= self.na <= 6 and 2 <= self.nb <= 6):
            out.append("strip count out of range")
        if self.h < 4 * self.t:
            out.append("walls too low for the material thickness")
        for length, n in ((self.a, self.nb), (self.b, self.na)):
            pitch = (length - 2 * END_MM) / (n - 1) if n > 1 else 0
            if pitch < max(MIN_CELL_MM, self.sw + 10):
                out.append("compartments too narrow")
        if END_MM < self.sw / 2 + 3:
            out.append("material too thick for the strip ends")
        return out


def _strip(part_id: str, label: str, length: float, height: float,
           slots_at: Sequence[float], sw: float, from_top: bool) -> Part:
    half = height / 2
    y_lo, y_hi = (half, height) if from_top else (0.0, half)
    cutouts = [Cutout(round(x - sw / 2, 4), round(x + sw / 2, 4), y_lo, y_hi) for x in slots_at]
    perimeter = [(0.0, 0.0), (float(length), 0.0), (float(length), float(height)), (0.0, float(height))]
    return Part(part_id=part_id, label=label, perimeter=perimeter, cutouts=cutouts)


def _grid_parts(p: GridParams) -> List[Part]:
    parts = [
        _strip("A", f"Wall A ({p.a} mm)", p.a, p.h, p.x_cross, p.sw, from_top=True),
        _strip("B", f"Wall B ({p.b} mm)", p.b, p.h, p.z_cross, p.sw, from_top=False),
    ]
    if p.base:
        bw, bd = _base_size(p)
        parts.append(Part(part_id="BASE", label=f"Base ({bw:g} × {bd:g} mm)",
                          perimeter=[(0.0, 0.0), (bw, 0.0), (bw, bd), (0.0, bd)], cutouts=[]))
    return parts


def _base_size(p: GridParams) -> Tuple[float, float]:
    """The base spans the outer faces of the outermost walls."""
    return (round(p.x_cross[-1] - p.x_cross[0] + p.t, 4), round(p.z_cross[-1] - p.z_cross[0] + p.t, 4))


def _instance(part_id: str, i: int, n: int) -> str:
    return part_id if n == 1 else f"{part_id}#{i + 1}"


def _grid_assembly(p: GridParams) -> Tuple[AssemblyPlacement, ...]:
    """x = along A strips, z = along B strips, y = up. Walls stand on the base when present."""
    lift = p.t if p.base else 0.0
    out: List[AssemblyPlacement] = []
    for j, z in enumerate(p.z_cross):
        out.append(AssemblyPlacement(_instance("A", j, p.na), "x", "y", "z", z - p.t / 2, 0.0, lift))
    for i, x in enumerate(p.x_cross):
        out.append(AssemblyPlacement(_instance("B", i, p.nb), "z", "y", "x", x - p.t / 2, 0.0, lift))
    if p.base:
        out.append(AssemblyPlacement("BASE", "x", "z", "y", 0.0,
                                     p.x_cross[0] - p.t / 2, p.z_cross[0] - p.t / 2))
    return tuple(out)


_GRID_TEXT = {
    "tray": ("Open tray", "A shallow tray for desk items, with four slotted walls on a flat base.", "Simple", "Desk accessories"),
    "organizer": ("Compartment organizer", "A tray divided into compartments by interlocking walls.", "Moderate", "Storage"),
    "divider": ("Divider grid", "An egg-crate grid that drops into a drawer or box to split it into compartments.", "Simple", "Storage"),
}


def grid_template(p: GridParams) -> DesignTemplate:
    name, blurb, complexity, category = _GRID_TEXT[p.kind]
    cells = (p.na - 1) * (p.nb - 1)
    # Overall footprint, matching assembled_size_mm: width = B strip length (z), depth = A strip length (x)
    outer_x, outer_z = p.b, p.a
    specs = [PartSpec("A", p.na), PartSpec("B", p.nb)] + ([PartSpec("BASE", 1)] if p.base else [])
    steps = [
        ("Check the slots against your material",
         f"Slide a scrap offcut into one {p.sw:g} mm slot. It should go in with light pressure. "
         "If it is loose or tight, re-measure the thickness and regenerate."),
        ("Lay out the walls",
         f"Wall A pieces ({p.na}) have slots opening from the top edge; wall B pieces ({p.nb}) "
         "have slots opening from the bottom edge."),
        ("Interlock the walls",
         "Hold a wall A upright and push each wall B down onto it, slot into slot, until the top "
         "edges are flush. Repeat for the remaining wall A pieces."),
    ]
    if p.base:
        steps.append(("Set the frame on the base",
                      f"Place the frame on the base so the outer walls sit on its edges. "
                      "Glue is optional; the design does not rely on it."))
    return DesignTemplate(
        id=p.id,
        name=name,
        summary=f"{blurb} Sized from your scraps: {outer_x:g} × {outer_z:g} mm, {p.h + (p.t if p.base else 0):g} mm tall"
                + (f", {cells} compartments." if cells > 1 else "."),
        description=(f"{blurb} Generated for {p.t:g} mm material: slots are {p.sw:g} mm wide and "
                     f"{p.h / 2:g} mm deep, so crossing walls interlock flush. Every dimension was "
                     "calculated from the scraps you entered."),
        status="experimental",
        complexity=complexity,
        thickness_mm=p.t,
        slot_clearance_mm=CLEARANCE_MM,
        min_thickness_mm=round(max(0.1, p.t - MIN_THICK_ALLOWANCE), 2),
        recommended_categories=("cardboard", "corrugated_cardboard"),
        parts=tuple(specs),
        build_parts=lambda: _grid_parts(p),
        assembly_steps=tuple(steps),
        constraints=(
            f"Generated for {p.t:g} mm material. Slots are {p.sw:g} mm wide ({CLEARANCE_MM:g} mm clearance), {p.h / 2:g} mm deep.",
            f"Walls are {p.h} mm tall; strips run {END_MM:g} mm past the outer crossings.",
            "Each part must be cut from a single piece.",
            "Generated design: experimental and physically untested. Stiffness and load capacity are unknown.",
        ),
        assembly=_grid_assembly(p),
        category=category,
    )


# ---------------------------------------------------------------------------
# Coasters
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CoasterParams:
    t: float
    s: int      # side length
    n: int      # how many

    @property
    def id(self) -> str:
        return f"coasters:t={_fmt_t(self.t)};s={self.s};n={self.n}"

    def problems(self) -> List[str]:
        out = []
        if not (0.5 <= self.t <= 12):
            out.append("thickness out of range")
        if not (50 <= self.s <= 150):
            out.append("size out of range")
        if not (1 <= self.n <= 12):
            out.append("count out of range")
        return out


def _coaster_part(p: CoasterParams) -> Part:
    s, c = float(p.s), round(p.s * 0.12, 2)   # chamfered square
    return Part(part_id="C", label=f"Coaster ({p.s} mm)", cutouts=[], perimeter=[
        (c, 0.0), (s - c, 0.0), (s, c), (s, s - c), (s - c, s), (c, s), (0.0, s - c), (0.0, c)])


def coaster_template(p: CoasterParams) -> DesignTemplate:
    gap = 6.0
    per_row = min(p.n, 4)
    placements = tuple(
        AssemblyPlacement(_instance("C", i, p.n), "x", "z", "y", 0.0,
                          (i % per_row) * (p.s + gap), (i // per_row) * (p.s + gap))
        for i in range(p.n)
    )
    return DesignTemplate(
        id=p.id,
        name="Coaster set",
        summary=f"{p.n} coaster{'s' if p.n != 1 else ''}, {p.s} × {p.s} mm, from pieces too small for anything else.",
        description=(f"Flat coasters with chamfered corners, sized and counted from your scraps. "
                     f"Made from {p.t:g} mm material; no joints."),
        status="experimental",
        complexity="Simple",
        thickness_mm=p.t,
        slot_clearance_mm=CLEARANCE_MM,
        min_thickness_mm=round(max(0.1, p.t - MIN_THICK_ALLOWANCE), 2),
        recommended_categories=("cardboard", "corrugated_cardboard"),
        parts=(PartSpec("C", p.n),),
        build_parts=lambda: [_coaster_part(p)],
        assembly_steps=(
            ("Cut the coasters", "Cut along the outline. Keep the cardboard flutes flat; do not crush the edges."),
            ("Seal them (optional)", "Cardboard absorbs water. A coat of clear sealant helps; this is untested."),
        ),
        constraints=(
            f"{p.n} pieces of {p.s} × {p.s} mm.",
            "Cardboard is not waterproof. Generated design: experimental and untested.",
        ),
        assembly=placements,
        category="Home",
    )


# ---------------------------------------------------------------------------
# Resolving IDs
# ---------------------------------------------------------------------------

def parse(design_id: str) -> Optional[GridParams | CoasterParams]:
    if len(design_id) > 64:
        return None
    m = _GRID_RE.match(design_id)
    if m:
        t, a, b, h, na, nb, base = m.groups()
        p = GridParams(float(t), int(a), int(b), int(h), int(na), int(nb), base == "1")
        return None if p.problems() else p
    m = _COASTER_RE.match(design_id)
    if m:
        t, s, n = m.groups()
        cp = CoasterParams(float(t), int(s), int(n))
        return None if cp.problems() else cp
    return None


def build(p: GridParams | CoasterParams) -> DesignTemplate:
    return grid_template(p) if isinstance(p, GridParams) else coaster_template(p)


def resolve(design_id: str) -> Optional[DesignTemplate]:
    p = parse(design_id)
    return build(p) if p else None


# ---------------------------------------------------------------------------
# Suggesting ideas from the user's materials
# ---------------------------------------------------------------------------

def _round5(v: float) -> int:
    return int(v // 5 * 5)


def grid_candidates(kind: str, t: float, longest: float, second: float) -> List[GridParams]:
    """Candidate sizes, largest first, from the usable size of the user's biggest scrap."""
    counts = {"tray": (2, 2), "organizer": (3, 3), "divider": (3, 4)}[kind]
    heights = {"tray": (40, 30, 25), "organizer": (50, 40, 30), "divider": (50, 40, 30)}[kind]
    base = kind != "divider"
    seen, out = set(), []
    for frac in (1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3):
        a = _round5(min(300, longest * frac))
        for ratio in (0.75, 1.0, 0.6):
            b = _round5(min(a * ratio, max(second, longest * 0.5)))
            for h in heights:
                for na, nb in (counts, (counts[1], counts[0])):
                    p = GridParams(t, a, b, h, na, nb, base)
                    if p.id not in seen and not p.problems():
                        seen.add(p.id)
                        out.append(p)
    return out


MAX_CHECKS_PER_KIND = 6
PACKING_LIMIT = 0.8


def _size_key(t: DesignTemplate) -> Tuple[float, float]:
    s = t.assembled_size_mm() or {"width": 0, "depth": 0, "height": 0}
    return (s["width"] * s["depth"], s["height"])
FITTING = ("compatible", "compatible_with_warnings")


@dataclass
class Idea:
    template: DesignTemplate
    kind: str
    result: object          # CompatibilityResult


@dataclass
class Unavailable:
    kind: str
    name: str
    reason: str


def _fits_somewhere(template: DesignTemplate, sheets: Sequence[Tuple[float, float]], margin: float) -> bool:
    for _, part in template.instances():
        w, h = part.bbox_width, part.bbox_height
        if not any((w <= L - 2 * margin and h <= W - 2 * margin) or (h <= L - 2 * margin and w <= W - 2 * margin)
                   for L, W in sheets):
            return False
    return True


def suggest_ideas(materials, settings) -> Tuple[List[Idea], List[Unavailable]]:
    """Search generated designs against the user's materials. Only validated fits are returned as ideas."""
    from .compatibility import check_compatibility   # local: compatibility imports templates
    from .models import MaterialIn

    margin = settings.edge_margin_mm
    groups: Dict[float, List[MaterialIn]] = {}
    for m in materials:
        if m.thickness_mm is not None:
            groups.setdefault(round(m.thickness_mm, 1), []).append(m)

    ideas: List[Idea] = []
    missing: Dict[str, Unavailable] = {}
    names = {"tray": "Open tray", "organizer": "Compartment organizer", "divider": "Divider grid", "coasters": "Coaster set"}
    for t, mats in sorted(groups.items(), key=lambda kv: -sum(m.length_mm * m.width_mm * m.quantity for m in kv[1])):
        sheets = [(max(m.length_mm, m.width_mm), min(m.length_mm, m.width_mm)) for m in mats]
        big = max(sheets, key=lambda s: s[0] * s[1])
        longest = max(s[0] for s in sheets) - 2 * margin
        second = big[1] - 2 * margin
        usable = sum(max(0, L - 2 * margin) * max(0, W - 2 * margin) * min(m.quantity, 12)
                     for (L, W), m in zip(sheets, mats))
        candidates: Dict[str, List[GridParams | CoasterParams]] = {
            k: grid_candidates(k, t, longest, second) for k in ("tray", "organizer", "divider")
        }
        candidates["coasters"] = coaster_candidates(t, usable)

        todo = [k for k in candidates if not any(i.kind == k for i in ideas)]
        jobs = [(k, [c.id for c in candidates[k]], list(mats), settings, sheets, usable, margin) for k in todo]
        for kind, best_id, result, n in _run_searches(jobs):
            if best_id:
                ideas.append(Idea(resolve(best_id), kind, result))
                missing.pop(kind, None)
            else:
                missing[kind] = Unavailable(kind, names[kind], (
                    "Your pieces are too small or too few for the sizes Offcut tries."
                    if n else "No piece is large enough for even the smallest size."))
    order = {k: i for i, k in enumerate(names)}
    ideas.sort(key=lambda i: order[i.kind])
    if not groups:
        for kind, name in names.items():
            missing[kind] = Unavailable(kind, name, "Record the thickness of your scraps to get ideas.")
    return ideas, list(missing.values())


def _search_kind(job) -> Tuple[str, Optional[str], object, int]:
    """Largest candidate of one kind that the full compatibility check accepts.

    Top-level and given only picklable data so it can run in a worker process.
    """
    from .compatibility import check_compatibility
    kind, ids, mats, settings, sheets, usable, margin = job
    # Pre-filter only: real layouts of these parts rarely use more than ~80 % of the
    # area. The placer and independent validator still decide every reported fit.
    pool = []
    for design_id in ids:
        tpl = resolve(design_id)
        if tpl and tpl.total_part_area_mm2() <= PACKING_LIMIT * usable and _fits_somewhere(tpl, sheets, margin):
            pool.append(tpl)
    pool.sort(key=_size_key, reverse=True)
    if not pool:
        return kind, None, None, 0
    # Smallest first: if it does not fit, nothing larger will, and if it does, there is
    # always an answer. Then binary search upward for the largest size that fits,
    # assuming smaller sizes fit at least as easily (not guaranteed: a search, not an optimiser).
    # layout_extras=False: an idea reports only the verdict, summary and materials used, never the offcut
    # suggestions or unused regions, so those are not computed. Placement and validation are unchanged.
    res = check_compatibility(pool[-1], mats, settings, layout_extras=False)
    if res.verdict not in FITTING:
        return kind, None, None, len(pool)
    lo, hi, best, best_res, checks = 0, len(pool) - 2, pool[-1].id, res, 1
    while lo <= hi and checks < MAX_CHECKS_PER_KIND:
        mid = (lo + hi) // 2
        res = check_compatibility(pool[mid], mats, settings, layout_extras=False)
        checks += 1
        if res.verdict in FITTING:
            best, best_res, hi = pool[mid].id, res, mid - 1
        else:
            lo = mid + 1
    return kind, best, best_res, len(pool)


_POOL = None
_POOL_LOCK = threading.Lock()


def _run_searches(jobs):
    """Runs one search per kind in parallel worker processes; falls back to in-process."""
    global _POOL
    if len(jobs) > 1:
        try:
            with _POOL_LOCK:
                if _POOL is None:
                    _POOL = ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1))
            return list(_POOL.map(_search_kind, jobs, timeout=120))
        except Exception:  # noqa: BLE001  (e.g. no process support in this environment)
            with _POOL_LOCK:
                _POOL = None
    return [_search_kind(j) for j in jobs]


def warm_up() -> None:
    """Start the worker processes in the background so the first request is not slow."""
    def run() -> None:
        from .models import MaterialIn, PlanSettings
        try:
            suggest_ideas([MaterialIn(id="w", name="w", category="cardboard", length_mm=200,
                                      width_mm=150, thickness_mm=4.0)], PlanSettings())
        except Exception:  # noqa: BLE001  (warm-up is best effort)
            pass
    threading.Thread(target=run, name="offcut-warm-up", daemon=True).start()


def coaster_candidates(t: float, usable_area: float) -> List[CoasterParams]:
    out = []
    for s in (100, 90, 80, 70, 60, 50):
        n = min(8, int(usable_area * PACKING_LIMIT // ((s + 3) ** 2)))
        for k in (n, n - 1, n - 2):
            if k >= 1:
                out.append(CoasterParams(t, s, k))
    return out
