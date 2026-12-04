"""
Proposal evaluation and prompt export
=====================================
Runs externally supplied proposals through three stages and reports, for each
one, the stage it reached and exactly why it stopped.

  schema    the JSON parses as ``flat-sheet/1`` or ``flat-sheet/2``, chosen by its own
            ``schema`` field. v2 is never routed through v1 or converted
  compile   ``compile_proposal`` (v1) or ``compile_v2`` (v2, thickness from the
            stock groups the server derives from the materials)
  material  ``check_compatibility`` (placer + independent validator) on the
            supplied inventory

Entry points: ``evaluate_batch`` (/proposals/evaluate), ``verify_single``
(/proposals/verify, the same ladder for one proposal, recomputed from scratch),
``compile_one`` (/proposals/compile, no stock checks, so never verified).

Provenance: every response says ``kind = "imported"``. The server sets it and
no request field can change it. Offcut did not write these proposals and does
not know who or what did; ``claimed_origin`` is the importer's own, unverified
note. No AI provider is called anywhere in this module.

Limitations (stated explicitly):
  - Accepted means: compiles, fits the supplied inventory, and the independent
    validator confirmed containment, overlap and clearance of the layout.
    It does not mean strong, stable, useful or buildable by a particular person.
  - Placement is a heuristic, so a rejection for lack of space means "no layout
    was found", not "no layout exists".
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Literal, Mapping, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .compatibility import check_compatibility
from .models import MAX_SHEETS_TOTAL, CompileOptions, MaterialIn, PlanSettings
from .proposal_schema import SCHEMA_ID as SCHEMA_ID_V1
from .proposal_schema import Proposal
from .proposal_schema_v2 import ERROR_CODES as SCHEMA_ERROR_CODES
from .proposal_schema_v2 import SCHEMA_ID_V2, ProposalV2
from .proposals import (
    CLEARANCE_MM, MAX_DIMENSION_MM, MAX_PIECES, MIN_DIMENSION_MM, ProposalFinding, compile_proposal,
)
from .proposals_v2 import compile_v2, min_feature_option
from .stages import IMPLEMENTED_CHECKS, LADDER, NOT_CHECKED, REJECTED, joint_evidence_complete, resolve_stage
from .stock_groups import SLOT_CLEARANCE_BASIS, SLOT_CLEARANCE_TOTAL_MM, StockClass, StockGroups, stock_groups

MAX_PROPOSALS = 10
MAX_BODY_BYTES = 256 * 1024
MAX_SCHEMA_FINDINGS = 12

PROVENANCE_STATEMENT = (
    "Imported proposal. Offcut did not generate it and cannot verify who or what did. "
    "Offcut only compiles and checks it."
)


class Provenance(BaseModel):
    # The only value this endpoint can produce. Adding another kind needs a code change and a steering update.
    kind: Literal["imported"] = "imported"
    claimed_origin: str = ""
    statement: str = PROVENANCE_STATEMENT


class EvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    materials: List[MaterialIn] = Field(..., min_length=1, max_length=50)
    settings: PlanSettings = Field(default_factory=PlanSettings)
    # What the importer says about where the proposals came from. Shown as a claim, never verified.
    origin_note: str = Field("", max_length=200)
    proposals: List[Any] = Field(..., min_length=1, max_length=MAX_PROPOSALS)
    # Applies to flat-sheet/2 proposals only; v1 proposals ignore it. Reported back per result.
    compile_options: Optional[CompileOptions] = None

    @model_validator(mode="after")
    def check_inventory(self) -> "EvaluateRequest":
        _check_materials(self.materials)
        return self


def _check_materials(materials: List[MaterialIn]) -> None:
    ids = [m.id for m in materials]
    if len(set(ids)) != len(ids):
        raise ValueError("Material ids must be unique within a request")
    total = sum(m.quantity for m in materials)
    if total > MAX_SHEETS_TOTAL:
        raise ValueError(f"At most {MAX_SHEETS_TOTAL} sheets in total, got {total}")


class PromptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    materials: List[MaterialIn] = Field(..., min_length=1, max_length=50)


class StockGroupsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    materials: List[MaterialIn] = Field(..., min_length=1, max_length=50)

    @model_validator(mode="after")
    def check(self) -> "StockGroupsRequest":
        _check_materials(self.materials)
        return self


class CompileRequest(BaseModel):
    """Compile one proposal. ``materials`` are needed because a flat-sheet/2 thickness comes from their stock groups."""
    model_config = ConfigDict(extra="forbid")
    proposal: Any
    materials: List[MaterialIn] = Field(..., min_length=1, max_length=50)
    compile_options: Optional[CompileOptions] = None

    @model_validator(mode="after")
    def check(self) -> "CompileRequest":
        _check_materials(self.materials)
        return self


class VerifyRequest(BaseModel):
    """Re-verify one proposal the client holds, from scratch. ``design_id``, when given, must still match."""
    model_config = ConfigDict(extra="forbid")
    proposal: Any
    materials: List[MaterialIn] = Field(..., min_length=1, max_length=50)
    settings: PlanSettings = Field(default_factory=PlanSettings)
    compile_options: Optional[CompileOptions] = None
    design_id: Optional[str] = Field(None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def check(self) -> "VerifyRequest":
        _check_materials(self.materials)
        return self


def _pointer(loc: tuple) -> str:
    """JSON pointer for a Pydantic error location. The empty location is the document root."""
    return "/" + "/".join(str(p).replace("~", "~0").replace("/", "~1") for p in loc) if loc else "/"


def _schema_findings(err: ValidationError) -> List[dict]:
    out = []
    for e in err.errors()[:MAX_SCHEMA_FINDINGS]:
        dotted = ".".join(str(p) for p in e["loc"]) or "(root)"
        code = SCHEMA_ERROR_CODES.get(e["type"], "SCHEMA_INVALID")
        out.append(ProposalFinding(code, "error", f"{dotted}: {e['msg']}", check="C1",
                                   data={"path": dotted, "type": e["type"]}, path=_pointer(e["loc"])).to_json())
    if len(err.errors()) > MAX_SCHEMA_FINDINGS:
        out.append(ProposalFinding("SCHEMA_INVALID", "error",
                                   f"{len(err.errors()) - MAX_SCHEMA_FINDINGS} more schema errors not shown.",
                                   path="/").to_json())
    return out


# Findings from the compatibility engine that make a part or the stock unusable (check C4).
_C4_ERROR_CODES = {"PART_TOO_LARGE", "NO_USABLE_MATERIAL", "THICKNESS_TOO_THICK", "THICKNESS_TOO_THIN",
                   "THICKNESS_UNKNOWN"}
_SKIP_SCHEMA = "Not run because the proposal did not match the schema."
_SKIP_COMPILE = "Not run because the proposal did not compile."
_SKIP_COMPILE_ONLY = "Not run: this was a compile-only request. Use /api/v2/proposals/verify for the stock and layout checks."


def _skip_all(reason: str) -> Dict[str, str]:
    return {c: reason for c in IMPLEMENTED_CHECKS}


def _failed_at(failed: set, schema_failed: bool) -> Optional[str]:
    """Which group of checks rejected the proposal first: schema, compile or material."""
    if schema_failed:
        return "schema"
    if failed & {"C1", "C2", "C3", "C5", "C7"}:
        return "compile"
    if failed & {"C4", "C9"}:
        return "material"
    return None


def _finish(result: Dict[str, Any], passed: set, failed: set, skipped: Dict[str, str], schema_failed: bool,
            independent: Optional["_Independent"] = None) -> Dict[str, Any]:
    """The only place status is decided. It follows the stage (``StageResult.status_verified``), so the two can never
    disagree. C6 and C8 are merged in from ``independent``; they never make a result rejected."""
    ind = independent or _Independent.none()
    passed, failed = set(passed) | ind.passed, set(failed) | ind.failed
    skipped = {**skipped, **ind.skipped}
    stage = resolve_stage(passed, failed, skipped, joints=ind.joints, declared_joints=ind.declared)
    result["verification"] = stage.to_json()
    verified = stage.status_verified
    result["status"] = "verified" if verified else "rejected"
    result["failed_at"] = None if verified else _failed_at(failed, schema_failed)
    _not_checked(result)
    return result


def _not_checked(result: Dict[str, Any]) -> None:
    """Every result lists what is never checked (design section 6, G5): assembly order, structure, and support for any
    object-fit check that declared ``support: none``."""
    items = [dict(x) for x in NOT_CHECKED]
    for c in (result.get("object_fit") or {}).get("checks", []):
        if c.get("support") == "none":
            items.append({"item": f"support of {c['id']} ({c['object']})", "status": "not_checked",
                          "reason": "declared support: none"})
    result["not_checked"] = items
    result["structural"] = "not_assessed"
    result["assembly_sequence"] = "not_checked"


_V1_NO_JOINTS = "flat-sheet/1 proposals cannot declare joints, so joint engagement was not checked."
_V1_NO_CHECKS = "flat-sheet/1 proposals cannot declare functional checks, so object fit was not checked."


class _Independent:
    """What C6 and C8 contribute to the stage, derived from the compiled records only.

    C6 passes only when ``joint_evidence_complete`` holds for every declared joint; a joints record that says
    ``verified`` without complete evidence counts as failed (``joints_evidence = incomplete``). Not declared, not
    applicable and flat-sheet/1 are skipped with their reason. C8 passes or fails with the object-fit status."""

    def __init__(self, passed: set, failed: set, skipped: Dict[str, str], joints: Optional[dict], declared: int,
                 evidence: Optional[str]) -> None:
        self.passed, self.failed, self.skipped = passed, failed, skipped
        self.joints, self.declared, self.evidence = joints, declared, evidence

    @classmethod
    def none(cls) -> "_Independent":
        return cls(set(), set(), {}, None, 0, None)

    @classmethod
    def of(cls, records: Dict[str, Any], declared: int, schema: Optional[str]) -> "_Independent":
        passed, failed, skipped = set(), set(), {}
        joints, fit = records.get("joints"), records.get("object_fit")
        evidence = None
        if schema != SCHEMA_ID_V2 or joints is None:
            skipped["C6"] = _V1_NO_JOINTS
        elif joints.get("status") in ("not_declared", "not_applicable"):
            skipped["C6"] = joints.get("message") or "No joints declared; joint engagement was not checked."
        elif joint_evidence_complete(joints, declared):
            passed.add("C6")
            evidence = "complete"
        else:
            failed.add("C6")
            evidence = "complete" if joints.get("status") == "failed" else "incomplete"
        if schema != SCHEMA_ID_V2 or fit is None:
            skipped["C8"] = _V1_NO_CHECKS
        elif fit.get("status") == "not_declared":
            skipped["C8"] = fit.get("message") or "No functional checks declared; object fit was not checked."
        elif fit.get("status") == "verified":
            passed.add("C8")
        else:
            failed.add("C8")
        return cls(passed, failed, skipped, joints, declared, evidence)


def _independent(result: Dict[str, Any], outcome, raw: Any) -> "_Independent":
    declared = len(raw.get("joints") or []) if isinstance(raw, dict) and result.get("schema") == SCHEMA_ID_V2 else 0
    ind = _Independent.of(outcome.records, declared, result.get("schema"))
    if ind.evidence is not None and result.get("joints") is not None:
        result["joints_evidence"] = ind.evidence
    return ind


def _display_name(raw: Any, index: int) -> str:
    if isinstance(raw, dict) and isinstance(raw.get("name"), str) and 0 < len(raw["name"]) <= 80:
        return "".join(ch for ch in raw["name"] if ch.isprintable())[:80] or f"Proposal {index + 1}"
    return f"Proposal {index + 1}"


class ProposalContext:
    """What the server needs to compile and check any proposal for one inventory. Built only on the server."""

    def __init__(self, materials: List[MaterialIn], settings: PlanSettings, options: Optional[CompileOptions]) -> None:
        self.materials = materials
        self.settings = settings
        self.options = options or CompileOptions()
        self.groups = stock_groups(materials)

    @property
    def stale(self) -> bool:
        """True when the request names an inventory revision that is not this inventory's."""
        rev = self.options.inventory_revision
        return rev is not None and rev != self.groups.inventory_revision


def stale_inventory_error(ctx: ProposalContext) -> Optional[Dict[str, Any]]:
    """The 409 body for a stale ``inventory_revision``, or None. Routes return it before evaluating anything."""
    if not ctx.stale:
        return None
    return {"error": "The stock-class labels were read from an earlier inventory revision. Read the stock classes again.",
            "code": "INVENTORY_STALE", "inventory_revision": ctx.groups.inventory_revision,
            "requested_inventory_revision": ctx.options.inventory_revision}


def bind_stock_class(stock_group: str, groups: StockGroups, options: CompileOptions
                     ) -> Tuple[Optional[StockClass], Optional[ProposalFinding]]:
    """Resolve the proposal's ``stock_group`` to a stock class of this inventory (W1d design, 3.2).

    A ``stock_class_id`` is looked up directly. If this inventory has no scrap of that class the result is
    NO_STOCK_IN_CLASS (C4, measured 0): the server cannot recover a thickness from the ID and does not fall back to any
    other class. A label is valid only with the ``inventory_revision`` it was read from; the caller has already refused
    a stale revision with 409.
    """
    if stock_group.startswith("sc-"):
        cls = groups.by_id(stock_group)
        if cls is None:
            return None, ProposalFinding(
                "NO_STOCK_IN_CLASS", "error",
                f"This inventory has no material of stock class {stock_group}. Placement uses only the bound class "
                "and never substitutes another one, even of the same thickness.",
                path="/stock_group", check="C4", measured=0, limit=1, unit="pieces",
                data={"stock_class_id": stock_group})
        return cls, None
    if options.inventory_revision is None:
        return None, ProposalFinding(
            "INVENTORY_REVISION_REQUIRED", "error",
            f"The proposal names stock class label {stock_group}. A label means something only for the inventory it was "
            "read from: send compile_options.inventory_revision with it, or name the stock_class_id instead.",
            path="/stock_group", check="C1", data={"stock_group": stock_group,
                                                   "inventory_revision": groups.inventory_revision})
    cls = groups.by_label(stock_group)
    if cls is None:
        known = [f"{c.label} = {c.category.replace('_', ' ')} {c.thickness_mm:g} mm" for c in groups.classes]
        return None, ProposalFinding(
            "STOCK_GROUP_UNKNOWN", "error",
            f"The proposal names stock class {stock_group}, which is not in this inventory. "
            f"Classes here: {', '.join(known) or 'none (no material has a measured thickness)'}.",
            path="/stock_group", check="C1", data={"stock_group": stock_group,
                                                   "known": [c.label for c in groups.classes]})
    return cls, None


def _base_result(index: int, raw: Any) -> Dict[str, Any]:
    schema = raw.get("schema") if isinstance(raw, dict) and raw.get("schema") in (SCHEMA_ID_V1, SCHEMA_ID_V2) else None
    return {
        "index": index, "name": _display_name(raw, index), "schema": schema, "source": "imported", "status": "rejected",
        "failed_at": None, "design_id": None, "verification": None, "compile_options": None, "findings": [],
        "compatibility": None, "design": None, "proposal": None,
    }


def _compile_any(result: Dict[str, Any], raw: Any, ctx: ProposalContext):
    """Parse and compile by the proposal's own ``schema`` field. Never guesses and never converts.

    Returns (outcome, echo) on success, or None after writing a rejection into ``result``.
    """
    schema = result["schema"]
    if schema == SCHEMA_ID_V2:
        try:
            proposal = ProposalV2.model_validate(raw)
        except ValidationError as e:
            result["findings"] = _schema_findings(e)
            _finish(result, set(), {"C1"}, _skip_all(_SKIP_SCHEMA), schema_failed=True)
            return None
        result["name"] = proposal.name
        if ctx.stale:                  # routes refuse this with 409 first; never compile against a stale label
            raise RuntimeError("stale inventory_revision reached the evaluator")
        cls, problem = bind_stock_class(proposal.stock_group, ctx.groups, ctx.options)
        if cls is None:
            result["findings"] = [problem.to_json()]
            _finish(result, set(), {problem.check}, _skip_all(_SKIP_COMPILE), schema_failed=False)
            return None
        min_feature, source = min_feature_option(cls.thickness_mm, ctx.options.min_feature_mm)
        result["compile_options"] = {
            "stock_group": proposal.stock_group, "stock_class_id": cls.stock_class_id, "stock_label": cls.label,
            "category": cls.category, "thickness_mm": cls.thickness_mm, "process": cls.process,
            "inventory_revision": ctx.groups.inventory_revision,
            "min_feature_mm": min_feature, "min_feature_source": source,
            "slot_clearance_mm": SLOT_CLEARANCE_TOTAL_MM, "slot_clearance_total_mm": SLOT_CLEARANCE_TOTAL_MM,
            "slot_clearance_basis": SLOT_CLEARANCE_BASIS}
        outcome = compile_v2(proposal, cls.thickness_mm, SLOT_CLEARANCE_TOTAL_MM, ctx.options.min_feature_mm,
                             cls.stock_class_id, SLOT_CLEARANCE_BASIS)
        for mid in cls.fit_clearance_ignored:
            outcome.findings.append(ProposalFinding(
                "FIT_CLEARANCE_IGNORED", "info",
                f"Material {mid} has fit_clearance_mm set. It is ignored: it records no cutting process, mate thickness or "
                f"date, so it cannot stand in for a slot clearance. Slots use the {SLOT_CLEARANCE_TOTAL_MM:g} mm process "
                "default.", data={"material_id": mid}, check="C3"))
        return outcome, proposal.model_dump(by_alias=True, mode="json", exclude_none=True), cls
    if schema is None and isinstance(raw, dict) and "schema" in raw:
        result["findings"] = [ProposalFinding(
            "SCHEMA_INVALID", "error",
            f"schema: {raw.get('schema')!r} is not a supported format. Supported: {SCHEMA_ID_V1}, {SCHEMA_ID_V2}.",
            path="/schema", data={"path": "schema", "type": "unsupported_schema"}).to_json()]
        _finish(result, set(), {"C1"}, _skip_all(_SKIP_SCHEMA), schema_failed=True)
        return None
    try:
        proposal = Proposal.model_validate(raw)
    except ValidationError as e:
        result["findings"] = _schema_findings(e)
        _finish(result, set(), {"C1"}, _skip_all(_SKIP_SCHEMA), schema_failed=True)
        return None
    result["schema"] = SCHEMA_ID_V1
    result["name"] = proposal.name
    return compile_proposal(proposal), proposal.model_dump(by_alias=True, mode="json"), None


def evaluate_one(index: int, raw: Any, ctx: ProposalContext, summarize: Callable) -> Dict[str, Any]:
    """The whole ladder for one proposal: schema, compile, stock fit, cut layout with independent validation.

    The same function serves /proposals/evaluate (each item of a batch) and /proposals/verify (one item), so a stage
    can only ever come from a placement the placer produced and the validator confirmed in this request.
    ``source`` is always ``imported``: the server sets it, no input can.
    """
    result = _base_result(index, raw)
    compiled = _compile_any(result, raw, ctx)
    if compiled is None:
        return result
    outcome, echo, cls = compiled
    result["findings"] = [f.to_json() for f in outcome.findings]
    _add_records(result, outcome)
    passed, failed = set(outcome.checks_passed), set(outcome.checks_failed)
    if not outcome.ok:
        return _finish(result, passed, failed, _skip_all(_SKIP_COMPILE), schema_failed=False)
    return _material_stage(result, outcome.template, passed, failed, ctx, summarize, echo, cls,
                           _independent(result, outcome, raw))


def _add_records(result: Dict[str, Any], outcome) -> None:
    """Derived values of a compiled flat-sheet/2 proposal (slot widths, ...). v1 results have none."""
    for key, value in outcome.records.items():
        result[key] = value


def compile_one(raw: Any, ctx: ProposalContext, summarize: Callable) -> Dict[str, Any]:
    """Compile only. The stock checks do not run, so the highest stage is ``compiled`` and nothing is verified."""
    result = _base_result(0, raw)
    compiled = _compile_any(result, raw, ctx)
    if compiled is None:
        return result
    outcome, echo, _cls = compiled
    result["findings"] = [f.to_json() for f in outcome.findings]
    _add_records(result, outcome)
    passed, failed = set(outcome.checks_passed), set(outcome.checks_failed)
    skipped = _skip_all(_SKIP_COMPILE) if not outcome.ok else {c: _SKIP_COMPILE_ONLY for c in ("C4", "C9")}
    ind = _independent(result, outcome, raw) if outcome.ok else _Independent.none()
    stage = resolve_stage(passed | ind.passed, failed | ind.failed, {**skipped, **ind.skipped},
                          joints=ind.joints, declared_joints=ind.declared)
    result["verification"] = stage.to_json()
    result["status"] = "compiled" if outcome.ok else "rejected"
    result["failed_at"] = None if outcome.ok else _failed_at(failed, schema_failed=False)
    _not_checked(result)
    if outcome.ok:
        result.update(design_id=outcome.template.id, design=summarize(outcome.template), proposal=echo)
    return result


def class_materials(ctx_materials: List[MaterialIn], groups: StockGroups, cls: Optional[StockClass]
                    ) -> Tuple[List[MaterialIn], List[Dict[str, Any]]]:
    """The scraps the placer may use for a design bound to ``cls``, and every scrap left out, each listed once.

    ``cls`` is None for flat-sheet/1, which has no stock class: all materials are candidates, as before W1d.
    """
    if cls is None:
        return list(ctx_materials), []
    keep = [m for m in ctx_materials if m.id in cls.material_ids]
    excluded = []
    for m in ctx_materials:
        if m.id in cls.material_ids:
            continue
        other = groups.class_of(m)
        excluded.append({"material_id": m.id, "stock_class_id": other.stock_class_id if other else None,
                         "reason": "STOCK_CLASS_MISMATCH"})
    return keep, excluded


def source_findings(template, ctx_materials: List[MaterialIn], groups: StockGroups, cls: Optional[StockClass]
                    ) -> List[ProposalFinding]:
    """Errors for every declared source piece that the request does not contain, or that is not of the bound stock class.

    One product uses one stock class: every part is compiled for that class's thickness, and Offcut has no validated way
    to join different materials or thicknesses. A source of another class is therefore refused, never substituted.
    """
    out: List[ProposalFinding] = []
    by_id = {m.id: m for m in ctx_materials}
    allowed = set(cls.material_ids) if cls is not None else set(by_id)
    for part_id, srcs in sorted(template.part_sources.items()):
        for s in srcs:
            m = by_id.get(s)
            if m is None:
                out.append(ProposalFinding(
                    "SOURCE_UNKNOWN", "error",
                    f"Part {part_id} names source piece {s}, which is not in the stock sent with this check. Only pieces "
                    "that are available now can be used; a piece already cut in a saved plan is not available.",
                    part_id=part_id, path="/parts", check="C4", data={"source": s}))
            elif s not in allowed:
                other = groups.class_of(m)
                where = f"{other.category.replace('_', ' ')} {other.thickness_mm:g} mm" if other else "a piece with no thickness"
                out.append(ProposalFinding(
                    "SOURCE_CLASS_MISMATCH", "error",
                    f"Part {part_id} names source piece {s} ({where}), but the product is bound to stock class "
                    f"{cls.label if cls else '?'} ({cls.category.replace('_', ' ') if cls else '?'} "
                    f"{cls.thickness_mm:g} mm). Mixing materials or thicknesses in one product is not supported: no joining "
                    "method between different materials or thicknesses has been validated.",
                    part_id=part_id, path="/parts", check="C4",
                    data={"source": s, "stock_class_id": other.stock_class_id if other else None}))
    return out


def flute_not_checked(template, materials: List[MaterialIn]) -> List[ProposalFinding]:
    """Say so when a part needs a grain direction and a candidate scrap's flute direction is unknown.

    The placer and the independent validator enforce ``grain`` only on scraps with a known ``flute_dir``. On a scrap
    whose direction is unknown, any rotation is allowed and the validator has nothing to check, so the result must not
    read as if the direction had been checked.
    """
    sensitive = sorted(pid for pid, axis in template.flute_axis.items() if axis)
    unknown = [m.id for m in materials if m.flute_dir is None]
    if not sensitive or not unknown:
        return []
    return [ProposalFinding(
        "FLUTE_DIRECTION_NOT_CHECKED", "warning",
        f"Parts {', '.join(sensitive)} declare a grain direction, but the flute direction of {', '.join(unknown)} is not "
        "recorded. Parts placed on those pieces may have their flutes across the declared direction; this was not checked.",
        data={"parts": sensitive, "material_ids": unknown}, check="C9")]


def _material_stage(result: Dict[str, Any], template, passed: set, failed: set, ctx: ProposalContext,
                    summarize: Callable, echo: Dict[str, Any], cls: Optional[StockClass] = None,
                    independent: Optional["_Independent"] = None) -> Dict[str, Any]:
    """C4 and C9 against the user's stock, then the stage. Shared by every proposal version.

    A flat-sheet/2 design is placed only on scraps of its bound stock class (W1d design, 3.3). Thickness alone never
    lets another category stand in; every scrap left out is listed in ``excluded_stock``.
    """
    result["design_id"] = template.id
    materials, excluded = class_materials(ctx.materials, ctx.groups, cls)
    if cls is not None:
        result["excluded_stock"] = excluded
        result["stock_binding"] = "stock class bound"
    else:
        result["stock_binding"] = "stock class not bound (flat-sheet/1)"
    bad_sources = source_findings(template, ctx.materials, ctx.groups, cls)
    if bad_sources:
        # nothing is placed: a part bound to a piece that is absent or of another class cannot be laid out honestly
        result["findings"] += [f.to_json() for f in bad_sources]
        failed.add("C4")
        _finish(result, passed, failed, {"C9": "No layout was attempted because a declared source piece cannot be used."},
                schema_failed=False, independent=independent)
        return result
    compat = check_compatibility(template, materials, ctx.settings)
    if cls is not None:
        result["findings"] += [f.to_json() for f in flute_not_checked(template, materials)]
    for f in compat.findings:
        if f.severity != "info":
            result["findings"].append(ProposalFinding(
                f.code, f.severity, f.message, part_id=f.part_id,
                data={"material_id": f.material_id} if f.material_id else {},
                measured=f.measured, limit=f.limit, unit=f.unit).to_json())

    skipped: Dict[str, str] = {}
    c4_failed = compat.verdict == "needs_information" or any(
        f.code in _C4_ERROR_CODES and f.severity == "error" for f in compat.findings)
    (failed if c4_failed else passed).add("C4")
    placement = compat.placement
    if placement is None:
        skipped["C9"] = "No layout was attempted because no part fits the stock."
    else:
        c9_ok = placement.success and placement.status == "complete" and placement.validation.passed
        if cls is not None:
            # independent of the class filter above: every sheet that received a part must be of the bound class
            outside = sorted({placement.sheets[p.sheet_index].material_id for p in placement.placed} - set(cls.material_ids))
            if outside:
                c9_ok = False
                result["findings"].append(ProposalFinding(
                    "STOCK_CLASS_RECHECK", "error",
                    f"Parts were placed on {', '.join(outside)}, which is not of the bound stock class.",
                    check="C9", data={"material_ids": outside}).to_json())
        (passed if c9_ok else failed).add("C9")

    compat_json = compat.model_dump(mode="json")
    _finish(result, passed, failed, skipped, schema_failed=False, independent=independent)
    if result["status"] == "verified":
        result.update(design=summarize(template), compatibility=compat_json, proposal=echo)
    else:
        compat_json["placement"] = None          # keep rejected results small; nothing was verified
        result["compatibility"] = compat_json
    return result


def evaluate_batch(req: EvaluateRequest, summarize: Callable) -> Dict[str, Any]:
    ctx = ProposalContext(req.materials, req.settings, req.compile_options)
    results = [evaluate_one(i, raw, ctx, summarize) for i, raw in enumerate(req.proposals)]
    n = len(results)
    if n != len(req.proposals):                  # every proposal must be accounted for
        raise RuntimeError("Evaluation dropped a proposal")
    rejected = {"schema": 0, "compile": 0, "material": 0}
    by_stage = {s: 0 for s in (REJECTED, *LADDER)}
    for r in results:
        by_stage[r["verification"]["stage"]] += 1
        if r["status"] == "rejected":
            rejected[r["failed_at"]] += 1
    counts = {
        "proposed": n,
        "schema_valid": n - rejected["schema"],
        "compiled": sum(c for s, c in by_stage.items() if s != REJECTED),   # reached the "compiled" stage or higher
        "verified": sum(1 for r in results if r["status"] == "verified"),
        "by_stage": by_stage,
        "rejected": rejected,
    }
    if counts["verified"] + sum(rejected.values()) != n:
        raise RuntimeError("Evaluation counts do not add up")
    return {
        "provenance": Provenance(claimed_origin=req.origin_note.strip()).model_dump(),
        "stock_groups": ctx.groups.to_json(),
        "counts": counts,
        "results": results,
    }


def verify_single(req: "VerifyRequest", summarize: Callable) -> Dict[str, Any]:
    """Re-run the whole ladder for one proposal the client holds. The server keeps nothing, so this is retrieval.

    When ``design_id`` is given it must equal the ID the proposal compiles to now; otherwise the result is refused,
    because the inventory, the options or the proposal changed since the ID was issued.
    """
    ctx = ProposalContext(req.materials, req.settings, req.compile_options)
    result = evaluate_one(0, req.proposal, ctx, summarize)
    result["stock_groups"] = ctx.groups.to_json()
    result["provenance"] = Provenance(claimed_origin="").model_dump()
    result["design_id_matches"] = None if req.design_id is None else (result["design_id"] == req.design_id)
    return result


# ---------------------------------------------------------------------------
# Prompt export
# ---------------------------------------------------------------------------

_EXAMPLE = (
    '{"schema":"flat-sheet/1","name":"Cross divider","summary":"Two interlocking strips.","thickness_mm":4,'
    '"parts":[{"id":"A","label":"Strip A","quantity":1,"width_mm":100,"height_mm":40,'
    '"slots":[{"x_mm":50,"edge":"top","width_mm":4.2,"depth_mm":20}]},'
    '{"id":"B","label":"Strip B","quantity":1,"width_mm":100,"height_mm":40,'
    '"slots":[{"x_mm":50,"edge":"bottom","width_mm":4.2,"depth_mm":20}]}],'
    '"placements":[{"instance":"A","u_axis":"x","v_axis":"y","n_axis":"z","n_offset_mm":48},'
    '{"instance":"B","u_axis":"z","v_axis":"y","n_axis":"x","n_offset_mm":48}]}'
)


def _inventory_lines(materials: List[MaterialIn]) -> List[str]:
    lines = []
    for i, m in enumerate(materials, start=1):
        thickness = f"{m.thickness_mm:g} mm thick" if m.thickness_mm is not None else "thickness not measured"
        shape = f"{m.length_mm:g} x {m.width_mm:g} mm" + ("" if m.is_rectangle else " (bounding box of an irregular piece)")
        lines.append(f"- Piece {i}: {m.category.value.replace('_', ' ')}, {shape}, {thickness}, quantity {m.quantity}")
    return lines


def build_prompt(materials: List[MaterialIn]) -> str:
    """Text a user can paste into any assistant. Contains measurements only: no names, ids, photos or keys."""
    return "\n".join([
        "You are proposing objects that can be cut from flat sheet material and assembled without tools or fasteners.",
        "Reply with JSON only: {\"proposals\": [ ... ]} with 3 to 6 proposals, each a different useful object.",
        "",
        "Material available (all lengths in millimetres):",
        *_inventory_lines(materials),
        "",
        "Each proposal uses the schema flat-sheet/1 and ONE uniform thickness_mm that matches a piece above.",
        "Parts are rectangles (width_mm x height_mm) with optional slots. A slot is a notch opening from the "
        "'top' or 'bottom' edge, centred at x_mm along the width. Do not invent other fields.",
        "",
        "Rules that a deterministic checker will enforce. A proposal that breaks one is rejected with numbers:",
        f"- Slot width_mm = thickness_mm + {CLEARANCE_MM:g}, tolerance 0.1.",
        "- Slot depth_mm between 2 x thickness_mm and half the part height_mm. Crossing parts: one slot from the "
        "top and one from the bottom, each half the height, so they interlock flush.",
        "- At least max(2 x thickness_mm, 5) of material between a slot and each end of the part, and at least "
        "2 x thickness_mm between two slots.",
        f"- Part width_mm and height_mm between {MIN_DIMENSION_MM:g} and {MAX_DIMENSION_MM:g}. At most 12 part ids, "
        f"{MAX_PIECES} physical pieces in total. Ids are capitals, digits or _ (for example WALL_A).",
        "- Every physical piece needs one placement: 'ID' when quantity is 1, otherwise 'ID#1', 'ID#2', ... "
        "A placement maps the part's width to u_axis, its height to v_axis, and its thickness to n_axis "
        "(x, y and z in some order), starting at u_offset_mm, v_offset_mm and n_offset_mm.",
        "- Pieces must not share volume, and all pieces must touch (closer than 0.3 mm) to form one object. "
        "Parts must also fit the pieces of material above, each part cut from one piece.",
        "- No curves, bends, rotation other than the axis assignment, glue, screws or hinges.",
        "",
        "Example of one proposal (an interlocking cross):",
        _EXAMPLE,
    ])
