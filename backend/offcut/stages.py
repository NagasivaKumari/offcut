"""
Verification stages
===================
A proposal is verified in a fixed ladder. Each rung needs specific checks to
have PASSED, and a rung can only be reached from the rung below it. Nothing
skips a rung and nothing is inferred: a check that did not run does not count.

  rejected         nothing passed C1 to C3
  compiled         C1, C2, C3   parts are valid geometry with valid slots and placements
  parts_fit_stock  C4, C9       every part fits the stock and the independent validator
                                confirmed a complete cut layout
  layout_verified  C5, C7       the assembled pieces share no volume and form one connected object
  joints_verified  C6           at least one joint is declared, and every declared joint passed every
                                engagement, seat and insertion check, each joint on its own (W1d)

Checks: C1 schema and cross-field consistency, C2 part geometry, C3 slots,
C4 envelope fit, C5 assembly collision, C6 joint engagement, C7 connectivity,
C8 functional (object-fit), C9 material placement and independent validation.

Results that are not rungs (W1d design, section 6):
  object_fit           verified | failed | not_declared (C8). It never raises or lowers the stage.
  structural           always not_assessed: no strength, stability or load analysis exists.
  assembly_sequence    always not_checked: no assembly order is searched.
``joints_verified`` does not mean "makeable", "assembly checked", strong or safe.

Status. ``status`` is ``verified`` when the stage is ``layout_verified`` or higher and none of the checks the ladder
needs to reach ``layout_verified`` failed (CORE_CHECKS). A failed C6 keeps the stage at ``layout_verified`` (the joints
are reported as failed); a failed C8 changes nothing about the stage. Both stay listed in ``failed_checks``.

Limitations (stated explicitly):
  - C5 and C6 are exact only for axis-aligned flat parts (2.5D).
  - ``resolve_stage`` refuses C6 as passed unless the joints record shows every declared joint ran completely and
    passed (``joint_evidence_complete``), so a bug elsewhere cannot promote a result.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, Iterable, List, Mapping, Optional, Tuple

REJECTED = "rejected"
COMPILED = "compiled"
PARTS_FIT_STOCK = "parts_fit_stock"
LAYOUT_VERIFIED = "layout_verified"
JOINTS_VERIFIED = "joints_verified"

LADDER: Tuple[str, ...] = (COMPILED, PARTS_FIT_STOCK, LAYOUT_VERIFIED, JOINTS_VERIFIED)

REQUIRES: Dict[str, Tuple[str, ...]] = {
    COMPILED: ("C1", "C2", "C3"),
    PARTS_FIT_STOCK: ("C4", "C9"),
    LAYOUT_VERIFIED: ("C5", "C7"),
    JOINTS_VERIFIED: ("C6",),
}

ALL_CHECKS: Tuple[str, ...] = tuple(f"C{i}" for i in range(1, 10))

# Checks that exist in code and can pass or fail.
IMPLEMENTED_CHECKS: FrozenSet[str] = frozenset(ALL_CHECKS)

# The checks needed to reach layout_verified. Only their failure makes a result "rejected".
CORE_CHECKS: FrozenSet[str] = frozenset(c for s in (COMPILED, PARTS_FIT_STOCK, LAYOUT_VERIFIED) for c in REQUIRES[s])
# Checks reported on their own, outside the status: C6 (a rung above the verified one) and C8 (not a rung).
INDEPENDENT_CHECKS: FrozenSet[str] = frozenset({"C6", "C8"})

CHECK_NAMES: Dict[str, str] = {
    "C1": "Schema and consistency", "C2": "Part geometry", "C3": "Slots", "C4": "Fit to stock sizes",
    "C5": "Assembly collision", "C6": "Joint engagement", "C7": "Connectivity", "C8": "Functional fit",
    "C9": "Cut layout and independent validation",
}

LABELS: Dict[str, str] = {
    REJECTED: "Rejected",
    COMPILED: "Compiled",
    PARTS_FIT_STOCK: "Parts fit stock",
    LAYOUT_VERIFIED: "Layout verified",
    JOINTS_VERIFIED: "Joints verified (each joint on its own)",
}

MEANING: Dict[str, str] = {
    REJECTED: "A check failed before the parts could be compiled.",
    COMPILED: "The parts are valid geometry with valid slots and placements. Nothing beyond that is established.",
    PARTS_FIT_STOCK: "Every part fits the stock and the independent validator confirmed a complete cut layout.",
    LAYOUT_VERIFIED: ("The cut layout is validated, no two assembled pieces share volume, and they form one connected object. "
                      "Joint engagement was not checked or did not pass (none declared, or a declared joint failed; see the joints "
                      "result). "
                      "Strength is never assessed."),
    JOINTS_VERIFIED: ("In addition to every earlier check, each declared joint was checked on its own and passed: the pieces "
                      "engage, seat and can be inserted along the declared direction, pairwise and with every other piece in "
                      "place. No assembly order was searched, and strength and stability are not assessed."),
}

NOT_CHECKED: Tuple[Dict[str, str], ...] = (
    {"item": "assembly_sequence", "status": "not_checked",
     "reason": "No assembly order was searched. Each joint was checked for insertion last along its declared direction."},
    {"item": "structural", "status": "not_assessed",
     "reason": "Strength, stability and whether the object or its joints hold are not assessed."},
)

# Stages at or above this one count as "verified" in reports.
VERIFIED_FROM = LAYOUT_VERIFIED

_RULES = {"notch": ("N0 orientation", "N1 play", "N2 interference", "N3 occupancy", "N4 engagement"),
          "cross_lap": ("N0 orientation", "N1 play", "N2 interference", "N3 occupancy", "N4 engagement")}
_RULE_COUNT = {"notch": 5, "cross_lap": 9}            # cross-lap: N0, N1, N3, N4 for each slot, N2 once
_INSERTIONS = {"notch": ("insert",), "cross_lap": ("insert_a", "insert_b")}


def rank(stage: str) -> int:
    """0 for rejected, then 1.. along the ladder."""
    return 0 if stage == REJECTED else LADDER.index(stage) + 1


def is_verified(stage: str) -> bool:
    return rank(stage) >= rank(VERIFIED_FROM)


def joint_evidence_complete(joints: Optional[Mapping[str, Any]], declared: int) -> bool:
    """True only if the joints record shows every declared joint ran every required check and passed it.

    Required per joint: the rules N0 to N4 (5 for a notch, 9 for a cross-lap), a passed seat, and every insertion check
    (pairwise and scene-wide; one direction for a notch, both for a cross-lap) present and passed, with no finding.
    Anything missing, skipped, unsupported or failed is not complete.
    """
    if not joints or joints.get("status") != "verified" or declared < 1:
        return False
    records = joints.get("joints")
    if not isinstance(records, list) or len(records) != declared:
        return False
    for j in records:
        kind = j.get("type")
        if kind not in _RULES or j.get("passed") is not True or j.get("findings"):
            return False
        rules = j.get("rules") or []
        if len(rules) != _RULE_COUNT[kind] or {r.get("rule") for r in rules} != set(_RULES[kind]):
            return False
        if not all(r.get("passed") is True for r in rules):
            return False
        if (j.get("seat") or {}).get("status") != "passed":
            return False
        ins = j.get("insertion") or {}
        for scope in ("pairwise", "scene"):
            for name in _INSERTIONS[kind]:
                c = (ins.get(scope) or {}).get(name)
                if not isinstance(c, Mapping) or c.get("passed") is not True or c.get("blocked_by"):
                    return False
    return True


@dataclass(frozen=True)
class Transition:
    from_stage: str
    to_stage: str
    requires: Tuple[str, ...]
    passed: bool
    missing: Tuple[str, ...] = ()

    def to_json(self) -> dict:
        return {"from": self.from_stage, "to": self.to_stage, "requires": list(self.requires),
                "passed": self.passed, "missing": list(self.missing)}


@dataclass
class StageResult:
    stage: str
    transitions: List[Transition] = field(default_factory=list)
    checks_run: List[str] = field(default_factory=list)
    checks_not_run: List[Dict[str, str]] = field(default_factory=list)
    failed_checks: List[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        return LABELS[self.stage]

    @property
    def status_verified(self) -> bool:
        """The one rule for ``status``: verified rung reached and no CORE check failed."""
        return is_verified(self.stage) and not (set(self.failed_checks) & CORE_CHECKS)

    @property
    def rejected(self) -> bool:
        return not self.status_verified

    def to_json(self) -> dict:
        return {
            "stage": self.stage, "label": self.label, "meaning": MEANING[self.stage],
            "verified": is_verified(self.stage), "failed_checks": list(self.failed_checks),
            "transitions": [t.to_json() for t in self.transitions],
            "checks_run": list(self.checks_run), "checks_not_run": list(self.checks_not_run),
        }


def resolve_stage(passed: Iterable[str], failed: Iterable[str] = (),
                  skipped_reason: Optional[Dict[str, str]] = None,
                  joints: Optional[Mapping[str, Any]] = None, declared_joints: int = 0) -> StageResult:
    """The highest rung reachable, with every attempted transition recorded.

    ``passed`` and ``failed`` are the checks that ran. A check may not be in both. Unknown checks raise ValueError, and
    so does C6 claimed as passed without complete evidence for every declared joint (``joints``, ``declared_joints``).
    C8 never affects the rung.
    """
    passed_set, failed_set = set(passed), set(failed)
    unknown = (passed_set | failed_set) - set(ALL_CHECKS)
    if unknown:
        raise ValueError(f"Unknown checks: {sorted(unknown)}")
    claimed = passed_set - IMPLEMENTED_CHECKS
    if claimed:
        raise ValueError(f"Checks {sorted(claimed)} are not implemented and cannot be reported as passed")
    both = passed_set & failed_set
    if both:
        raise ValueError(f"Checks {sorted(both)} cannot both pass and fail")
    if "C6" in passed_set and not joint_evidence_complete(joints, declared_joints):
        raise ValueError("C6 cannot be reported as passed: the joints record does not show every declared joint "
                         "checked completely and passed")

    stage = REJECTED
    transitions: List[Transition] = []
    for nxt in LADDER:
        req = REQUIRES[nxt]
        missing = tuple(c for c in req if c not in passed_set)
        ok = not missing
        transitions.append(Transition(stage, nxt, req, ok, missing))
        if not ok:
            break
        stage = nxt

    reasons = skipped_reason or {}
    run = sorted(passed_set | failed_set, key=ALL_CHECKS.index)
    not_run = []
    for c in ALL_CHECKS:
        if c in run:
            continue
        why = reasons.get(c, "Not run because an earlier check failed.")
        not_run.append({"check": c, "name": CHECK_NAMES[c], "reason": why})
    return StageResult(stage, transitions, run, not_run, sorted(failed_set, key=ALL_CHECKS.index))
