/**
 * API client for the Offcut engine (`/api/v2/*`, see backend/offcut/api.py).
 * Requests go through the Next.js rewrite of /api/* to the Python backend.
 * Every response is checked at runtime before it reaches the UI.
 * All lengths are millimetres.
 */

import { ENGINE_TIMEOUT_MS } from "./engineTimeouts";
import {
  isArrOf, isBool, isNullableNum, isNullableStr, isNum, isPoint, isRec, isRing, isStr, isStrArr,
} from "./guards";

export type Point = [number, number];

export interface Cutout { x_lo: number; x_hi: number; y_lo: number; y_hi: number; width: number; height: number }

export interface PartGeometry {
  instance_id: string;
  part_id: string;
  label: string;
  perimeter: Point[];
  cutouts: Cutout[];
  bbox_width_mm: number;
  bbox_height_mm: number;
  solid_area_mm2: number;
}

export type Axis = "x" | "y" | "z";

/** One flat part placed in the finished object. x = depth (rear to front), y = height, z = width. */
export interface AssemblyPart {
  instance_id: string;
  outline: Point[];
  u_axis: Axis;
  v_axis: Axis;
  n_axis: Axis;
  n_range: [number, number];
  /** Translation of the part's own (u, v) coordinates before mapping. */
  offset: [number, number];
}

export interface AssembledSize { width: number; depth: number; height: number }

/** Something the user can make from their scraps: a fixed design or one generated from them. */
export interface Idea {
  kind: string;
  generated: boolean;
  design: DesignSummary;
  verdict: Verdict;
  summary: string;
  uses: string[];
  sheets_used: number;
  material_ids: string[];
}

export interface IdeasResult {
  ideas: Idea[];
  unavailable: { kind: string; name: string; reason: string }[];
}

/** Where a design came from. Set by the server; a provider kind will be added only with a recorded provider call. */
export type DesignSource = "builtin" | "imported";
const DESIGN_SOURCES: readonly DesignSource[] = ["builtin", "imported"];

export interface DesignSummary {
  id: string;
  source: DesignSource;
  name: string;
  summary: string;
  status: string;
  complexity: string;
  category: string;
  /** True when the design was generated from the user's scraps rather than registered. */
  generated: boolean;
  thickness_mm: number;
  min_thickness_mm: number;
  max_thickness_mm: number;
  recommended_categories: string[];
  part_count: number;
  geometry: PartGeometry[];
  total_part_area_mm2: number;
  assembled_size_mm: AssembledSize | null;
  assembly: AssemblyPart[];
  disclaimer: string;
}

export interface DesignDetail extends DesignSummary {
  description: string;
  slot_clearance_mm: number;
  total_bbox_area_mm2: number;
  largest_part_mm: Point;
  assembly_steps: { title: string; body: string }[];
  constraints: string[];
}

export interface MaterialPayload {
  id: string;
  name: string;
  category: string;
  length_mm: number;
  width_mm: number;
  thickness_mm: number | null;
  quantity: number;
  /** Real shape, in the piece's own frame (origin at the lower-left of its bounding box). Absent = a rectangle. */
  outline_mm?: Point[];
  /** Regions inside the piece that must not be used: damage, existing holes, or earlier cuts. */
  damaged_mm?: Point[][];
  /** Direction the corrugation runs, relative to the length (x) or width (y). */
  flute_dir?: "length" | "width";
  /** Where the size, outline and excluded regions come from. Absent = "user_entered". A saved remnant is "derived_from_cut_layout". */
  measurement_source?: "user_entered" | "derived_from_cut_layout";
}

export interface PlanSettings {
  clearance_mm: number;
  edge_margin_mm: number;
  rotations: number[];
}

export interface PlanRequest {
  design_id: string;
  materials: MaterialPayload[];
  settings: PlanSettings;
  /** An imported proposal. The server compiles it itself and requires design_id to match its compiled ID. */
  proposal?: Record<string, unknown>;
  /** Only with a flat-sheet/2 proposal, and the same options it was verified with. */
  compile_options?: CompileOptions | null;
}

export interface Region { exterior: Point[]; holes: Point[][] }

export interface SheetInfo {
  index: number;
  material_id: string;
  material_name: string;
  copy_number: number;
  width_mm: number;
  height_mm: number;
  thickness_mm: number | null;
  parts_placed: number;
  part_area_mm2: number;
  utilization: number;
  unused_regions: Region[];
  /** The real outline of an irregular sheet, in the sheet's frame. Absent or null = the full width × height rectangle. */
  outline?: Point[] | null;
  /** Holes and damage inside the sheet that no part may touch. Absent in results saved before 2026-12-04. */
  damaged?: Point[][];
}

export interface PlacedPart {
  instance_id: string;
  part_id: string;
  label: string;
  sheet_index: number;
  rotation_deg: number;
  x_mm: number;
  y_mm: number;
  width_mm: number;
  height_mm: number;
  outline: Point[];
  cutouts: Point[][];
}

export interface ValidationCheck { id: string; label: string; passed: boolean; detail: string }

/** complete: ready to cut. incomplete: placed parts are valid but some did not fit. invalid: must not be cut. */
export type PlacementStatus = "complete" | "incomplete" | "invalid";
const PLACEMENT_STATUSES: readonly PlacementStatus[] = ["complete", "incomplete", "invalid"];
export interface Placement {
  success: boolean;
  /** Sent by the engine since 2026-11-30; absent in projects saved earlier. Read it via placementStatus(). */
  status?: PlacementStatus;
  design_id: string;
  method: string;
  disclaimer: string;
  clearance_mm: number;
  edge_margin_mm: number;
  sheets: SheetInfo[];
  placed: PlacedPart[];
  unplaced: string[];
  validation: { passed: boolean; checks: ValidationCheck[]; violations: string[]; all_parts_placed?: boolean };
  message: string;
}

/**
 * Whether a layout may be cut. validation.passed alone is not enough: it covers only the
 * parts that were placed. Older saved layouts have no status, so it is derived the same way
 * the engine does.
 */
export function placementStatus(p: Placement): PlacementStatus {
  if (!p.validation.passed) return "invalid";
  if (!p.success || p.unplaced.length > 0 || p.validation.all_parts_placed === false) return "incomplete";
  return "complete";
}

export type Verdict =
  | "compatible" | "compatible_with_warnings" | "partially_compatible" | "incompatible" | "needs_information";
export type Severity = "error" | "warning" | "info";

export interface Finding {
  code: string;
  severity: Severity;
  message: string;
  material_id: string | null;
  part_id: string | null;
}

export interface CompatibilityResult {
  design_id: string;
  verdict: Verdict;
  summary: string;
  findings: Finding[];
  usable_material_ids: string[];
  excluded_material_ids: string[];
  placement: Placement | null;
}

export interface DiscoverResult {
  design_id: string;
  name: string;
  verdict: Verdict;
  summary: string;
  findings: Finding[];
}

// ── Guards ──────────────────────────────────────────────────

const VERDICTS: Verdict[] = ["compatible", "compatible_with_warnings", "partially_compatible", "incompatible", "needs_information"];
const SEVERITIES: Severity[] = ["error", "warning", "info"];

const isCutout = (v: unknown): v is Cutout =>
  isRec(v) && isNum(v.x_lo) && isNum(v.x_hi) && isNum(v.y_lo) && isNum(v.y_hi) && isNum(v.width) && isNum(v.height);

const isPartGeometry = (v: unknown): v is PartGeometry =>
  isRec(v) && isStr(v.instance_id) && isStr(v.part_id) && isStr(v.label) && isRing(v.perimeter) &&
  isArrOf(v.cutouts, isCutout) && isNum(v.bbox_width_mm) && isNum(v.bbox_height_mm) && isNum(v.solid_area_mm2);

const AXES: Axis[] = ["x", "y", "z"];
const isAxis = (v: unknown): v is Axis => AXES.includes(v as Axis);

const isAssemblyPart = (v: unknown): v is AssemblyPart =>
  isRec(v) && isStr(v.instance_id) && isRing(v.outline) && v.outline.length >= 3 &&
  isAxis(v.u_axis) && isAxis(v.v_axis) && isAxis(v.n_axis) &&
  new Set([v.u_axis, v.v_axis, v.n_axis]).size === 3 && isPoint(v.n_range) && isPoint(v.offset);

const isSize = (v: unknown): v is AssembledSize => isRec(v) && isNum(v.width) && isNum(v.depth) && isNum(v.height);

export function isDesignSummary(v: unknown): v is DesignSummary {
  return isRec(v) && isStr(v.id) && DESIGN_SOURCES.includes(v.source as DesignSource) && isStr(v.name) && isStr(v.summary) &&
    isStr(v.status) && isStr(v.complexity) &&
    isStr(v.category) && isBool(v.generated) && isNum(v.thickness_mm) && isNum(v.min_thickness_mm) && isNum(v.max_thickness_mm) &&
    isStrArr(v.recommended_categories) && isNum(v.part_count) && isArrOf(v.geometry, isPartGeometry) &&
    isNum(v.total_part_area_mm2) && (v.assembled_size_mm === null || isSize(v.assembled_size_mm)) &&
    isArrOf(v.assembly, isAssemblyPart) && isStr(v.disclaimer);
}

const isStep = (v: unknown): v is { title: string; body: string } => isRec(v) && isStr(v.title) && isStr(v.body);

export function isDesignDetail(v: unknown): v is DesignDetail {
  return isDesignSummary(v) && isRec(v) && isStr(v.description) && isNum(v.slot_clearance_mm) &&
    isNum(v.total_bbox_area_mm2) && isPoint(v.largest_part_mm) && isArrOf(v.assembly_steps, isStep) &&
    isStrArr(v.constraints);
}

const isRegion = (v: unknown): v is Region => isRec(v) && isRing(v.exterior) && isArrOf(v.holes, isRing);

const isSheet = (v: unknown): v is SheetInfo =>
  isRec(v) && isNum(v.index) && isStr(v.material_id) && isStr(v.material_name) && isNum(v.copy_number) &&
  isNum(v.width_mm) && isNum(v.height_mm) && isNullableNum(v.thickness_mm) && isNum(v.parts_placed) &&
  isNum(v.part_area_mm2) && isNum(v.utilization) && isArrOf(v.unused_regions, isRegion) &&
  (v.outline === undefined || v.outline === null || isRing(v.outline)) && (v.damaged === undefined || isArrOf(v.damaged, isRing));

const isPlaced = (v: unknown): v is PlacedPart =>
  isRec(v) && isStr(v.instance_id) && isStr(v.part_id) && isStr(v.label) && isNum(v.sheet_index) &&
  isNum(v.rotation_deg) && isNum(v.x_mm) && isNum(v.y_mm) && isNum(v.width_mm) && isNum(v.height_mm) &&
  isRing(v.outline) && isArrOf(v.cutouts, isRing);

const isCheck = (v: unknown): v is ValidationCheck =>
  isRec(v) && isStr(v.id) && isStr(v.label) && isBool(v.passed) && isStr(v.detail);

export function isPlacement(v: unknown): v is Placement {
  if (!isRec(v) || !isRec(v.validation)) return false;
  const val = v.validation;
  return isBool(v.success) && isStr(v.design_id) && isStr(v.method) && isStr(v.disclaimer) &&
    isNum(v.clearance_mm) && isNum(v.edge_margin_mm) && isArrOf(v.sheets, isSheet) &&
    isArrOf(v.placed, isPlaced) && isStrArr(v.unplaced) && isStr(v.message) &&
    (v.status === undefined || PLACEMENT_STATUSES.includes(v.status as PlacementStatus)) &&
    isBool(val.passed) && isArrOf(val.checks, isCheck) && isStrArr(val.violations) &&
    (val.all_parts_placed === undefined || isBool(val.all_parts_placed));
}

const isFinding = (v: unknown): v is Finding =>
  isRec(v) && isStr(v.code) && SEVERITIES.includes(v.severity as Severity) && isStr(v.message) &&
  isNullableStr(v.material_id ?? null) && isNullableStr(v.part_id ?? null);

export function isCompatibilityResult(v: unknown): v is CompatibilityResult {
  return isRec(v) && isStr(v.design_id) && VERDICTS.includes(v.verdict as Verdict) && isStr(v.summary) &&
    isArrOf(v.findings, isFinding) && isStrArr(v.usable_material_ids) && isStrArr(v.excluded_material_ids) &&
    (v.placement === null || isPlacement(v.placement));
}

const isDiscoverResult = (v: unknown): v is DiscoverResult =>
  isRec(v) && isStr(v.design_id) && isStr(v.name) && VERDICTS.includes(v.verdict as Verdict) &&
  isStr(v.summary) && isArrOf(v.findings, isFinding);

/** Normalises optional finding fields so stored results always have both keys. */
function normaliseResult(r: CompatibilityResult): CompatibilityResult {
  return { ...r, findings: r.findings.map((f) => ({ ...f, material_id: f.material_id ?? null, part_id: f.part_id ?? null })) };
}

// ── Transport ───────────────────────────────────────────────

export class ApiError extends Error {
  /** `code` is the server's error code when it sends one (for example INVENTORY_STALE). */
  constructor(message: string, readonly status: number, readonly details: string[] = [], readonly code: string | null = null) {
    super(message);
    this.name = "ApiError";
  }
}

type RequestOptions = RequestInit & { timeoutMs?: number };

async function request(path: string, opts?: RequestOptions): Promise<Response> {
  const { timeoutMs = ENGINE_TIMEOUT_MS.default, ...init } = opts ?? {};
  const ctrl = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    ctrl.abort();
  }, timeoutMs);
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
      signal: ctrl.signal,
    });
  } catch {
    if (timedOut) {
      throw new ApiError(`The Offcut engine did not answer within ${Math.round(timeoutMs / 1000)} s. Try again.`, 0);
    }
    throw new ApiError("The Offcut engine is not reachable. Check that the backend is running on port 8000.", 0);
  } finally {
    clearTimeout(timer);
  }
  if (!res.ok) throw await toApiError(res);
  return res;
}

async function toApiError(res: Response): Promise<ApiError> {
  let message = `Request failed (${res.status})`;
  let details: string[] = [];
  let code: string | null = null;
  try {
    const body: unknown = await res.json();
    if (isRec(body)) {
      if (isStr(body.error)) message = body.error;
      if (isStr(body.code) && /^[A-Z][A-Z0-9_]{1,40}$/.test(body.code)) code = body.code;
      if (isStrArr(body.violations)) details = body.violations;
      if (Array.isArray(body.detail)) {
        message = "Some values were rejected by the engine.";
        details = body.detail.filter(isRec).map((d) => (isStr(d.msg) ? d.msg : "Invalid value"));
      }
    }
  } catch {
    // body was not JSON; keep the generic message
  }
  if (res.status >= 500) message = "The Offcut engine had a problem. Try again.";
  return new ApiError(message, res.status, details, code);
}

async function json<T>(path: string, guard: (v: unknown) => v is T, init?: RequestOptions): Promise<T> {
  const res = await request(path, init);
  const body: unknown = await res.json();
  if (!guard(body)) throw new ApiError("The engine returned data in an unexpected format.", res.status);
  return body;
}

const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });
/** For sibling client modules (lib/allocationApi.ts): the same transport, timeouts and error mapping as every call here. */
export const requestJson = json;
export async function requestText(path: string, init?: RequestOptions): Promise<string> {
  return (await request(path, init)).text();
}

// ── Endpoints ───────────────────────────────────────────────

export async function checkHealth(): Promise<boolean> {
  try {
    await request("/health");
    return true;
  } catch {
    return false;
  }
}

export async function getDesigns(): Promise<DesignSummary[]> {
  const isList = (v: unknown): v is { designs: DesignSummary[] } => isRec(v) && isArrOf(v.designs, isDesignSummary);
  return (await json("/v2/designs", isList)).designs;
}

export function getDesign(id: string): Promise<DesignDetail> {
  return json(`/v2/designs/${encodeURIComponent(id)}`, isDesignDetail);
}

export async function checkCompatibility(req: PlanRequest): Promise<CompatibilityResult> {
  return normaliseResult(await json("/v2/compatibility", isCompatibilityResult, post(req)));
}

const isIdea = (v: unknown): v is Idea =>
  isRec(v) && isStr(v.kind) && isBool(v.generated) && isDesignSummary(v.design) &&
  VERDICTS.includes(v.verdict as Verdict) && isStr(v.summary) && isStrArr(v.uses) &&
  isNum(v.sheets_used) && isStrArr(v.material_ids);

const isUnavailable = (v: unknown): v is IdeasResult["unavailable"][number] =>
  isRec(v) && isStr(v.kind) && isStr(v.name) && isStr(v.reason);

export function isIdeasResult(v: unknown): v is IdeasResult {
  return isRec(v) && isArrOf(v.ideas, isIdea) && isArrOf(v.unavailable, isUnavailable);
}

/** Everything that can be made from these materials, sized from them and checked by the engine. */
export function getIdeas(materials: MaterialPayload[], settings: PlanSettings): Promise<IdeasResult> {
  return json("/v2/ideas", isIdeasResult, { ...post({ materials, settings }), timeoutMs: ENGINE_TIMEOUT_MS.ideas });
}

export async function discover(materials: MaterialPayload[], settings: PlanSettings): Promise<DiscoverResult[]> {
  const isList = (v: unknown): v is { results: DiscoverResult[] } => isRec(v) && isArrOf(v.results, isDiscoverResult);
  return (await json("/v2/discover", isList, post({ materials, settings }))).results;
}

/** Combined cutting sheet for one sheet of a validated layout. 409 if the layout is not valid and complete. */
export async function getSheetSvg(req: PlanRequest, sheetIndex: number): Promise<string> {
  const res = await request(`/v2/sheet.svg?sheet=${sheetIndex}`, post(req));
  return res.text();
}

export function partSvgUrl(designId: string, partId: string, download = false): string {
  const base = `/api/v2/designs/${encodeURIComponent(designId)}/parts/${encodeURIComponent(partId)}/svg`;
  return download ? `${base}?download=1` : base;
}

export async function getPartSvg(designId: string, partId: string): Promise<string> {
  const res = await request(`/v2/designs/${encodeURIComponent(designId)}/parts/${encodeURIComponent(partId)}/svg`);
  return res.text();
}

// ── Imported proposals ──────────────────────────────────────

/**
 * Verification ladder, set by the server (backend/offcut/stages.py). `joints_verified` needs every declared joint
 * checked on its own and passed (C6). Object fit (C8) is not a rung. `assembly_checked` was removed from the ladder
 * (W1d) and is refused wherever it appears in a live response; only stored version 3 batches may still carry its
 * zero count, and lib/storage reads those.
 */
export type VerificationStage = "rejected" | "compiled" | "parts_fit_stock" | "layout_verified" | "joints_verified";
export const VERIFICATION_STAGES: readonly VerificationStage[] = [
  "rejected", "compiled", "parts_fit_stock", "layout_verified", "joints_verified",
];
/** The stage name removed in W1d. Never valid in a live response. */
export const REMOVED_STAGE = "assembly_checked";
/** Stages that count as verified. */
const VERIFIED_STAGES: readonly VerificationStage[] = ["layout_verified", "joints_verified"];
/** Checks reported on their own: their failure never rejects a result (C6 keeps it at layout_verified; C8 is no rung). */
const INDEPENDENT_CHECKS: readonly string[] = ["C6", "C8"];

/** Which group of checks rejected a proposal: format, the design compiler, or the user's stock. */
export type FailedAt = "schema" | "compile" | "material";
const FAILED_AT: readonly FailedAt[] = ["schema", "compile", "material"];

/** One engine finding about a proposal. `measured` and `limit` carry the numbers; `data` the earlier detail. */
export interface ProposalFinding {
  code: string;
  /** C1 to C9, or null for a code that belongs to no check. */
  check: string | null;
  severity: Severity;
  /** JSON pointer into the proposal, or null when the finding is about the stock. */
  path: string | null;
  message: string;
  measured: number | null;
  limit: number | null;
  unit: string | null;
  part_id: string | null;
  data: Record<string, unknown>;
}

export interface StageTransition { from: VerificationStage; to: VerificationStage; requires: string[]; passed: boolean; missing: string[] }
export interface CheckNotRun { check: string; name: string; reason: string }

export interface Verification {
  stage: VerificationStage;
  label: string;
  meaning: string;
  verified: boolean;
  failed_checks: string[];
  transitions: StageTransition[];
  checks_run: string[];
  checks_not_run: CheckNotRun[];
}

export type ProposalSchema = "flat-sheet/1" | "flat-sheet/2";
const PROPOSAL_SCHEMAS: readonly ProposalSchema[] = ["flat-sheet/1", "flat-sheet/2"];

/**
 * How a flat-sheet/2 proposal was compiled, as reported by the server. Null for flat-sheet/1. The stock-class fields
 * exist since W1d; results stored before that (version 3 batches) do not have them.
 */
export interface CompileOptionsUsed {
  stock_group: string;
  thickness_mm: number;
  min_feature_mm: number;
  min_feature_source: string;
  slot_clearance_mm: number;
  stock_class_id?: string;
  stock_label?: string;
  category?: string;
  inventory_revision?: string;
  slot_clearance_basis?: string;
  /** The cutting process the proposal was compiled for (W1d). Absent in results stored before W1d. */
  process?: StockProcess;
}

/**
 * Options the client may send. `min_feature_mm: null` uses the provisional default (the thickness).
 * `inventory_revision` is the revision the stock-class labels shown to the user were read from. Without it the server
 * refuses a proposal that names its stock class by label (G1, G2, ...).
 */
export interface CompileOptions { min_feature_mm: number | null; inventory_revision?: string | null }

/** The cutting process of a stock class, as the server records it. */
export interface StockProcess { kind: string; slot_clearance_total_mm: number; slot_clearance_basis: string }

/**
 * One stock class: category, measured thickness and cutting process. `group` is the display label (G1, G2, ...).
 * Groups stored before W1d (version 3 batches written by W1c) have no identity, category or process.
 */
export interface StockGroup {
  group: string;
  thickness_mm: number;
  material_ids: string[];
  pieces: number;
  thickness_provenance: string;
  stock_class_id?: string;
  category?: string;
  process?: StockProcess;
}
export interface StockGroups { groups: StockGroup[]; unmeasured_material_ids: string[]; rule: string; inventory_revision?: string }
/** Stock classes as returned by /proposals/stock-groups: identity, category, process and revision are required here. */
export interface StockClasses extends StockGroups {
  groups: (StockGroup & { stock_class_id: string; category: string; process: StockProcess })[];
  inventory_revision: string;
}

// ── Joint engagement (C6) and object fit (C8), as reported by the server ──
// The types mirror the server's records (backend/offcut/joints.py, objectfit.py) field for field, so the same guard
// accepts a live response and a batch saved from one.

export type JointsStatus = "verified" | "failed" | "not_declared" | "not_applicable";
const JOINTS_STATUSES: readonly JointsStatus[] = ["verified", "failed", "not_declared", "not_applicable"];
export type ObjectFitStatus = "verified" | "failed" | "not_declared";
const OBJECT_FIT_STATUSES: readonly ObjectFitStatus[] = ["verified", "failed", "not_declared"];

export interface JointRule { rule: string; passed: boolean; measured: number | null; limit: number | null; unit: string | null }
export interface Blocker { instance: string; swept_mm3: number }
export interface InsertionCheck {
  moving: string;
  direction: string;
  start_distance_mm: number;
  blocked_by: Blocker[];
  volume_ok: boolean;
  /** Pairwise checks only: whether the slot opens toward the direction the member comes from. */
  mouth_ok?: boolean;
  passed: boolean;
}
export interface JointSeat {
  status: "passed" | "failed" | "not_computed";
  kind: string;
  g_min_mm?: number | null;
  contact_area_mm2?: number;
  seat_tolerance_mm?: number;
  code?: string | null;
  reason?: string;
}
export interface JointRecord {
  id: string;
  type: "notch" | "cross_lap";
  insert: string;
  /** notch: host "<instance>/<slot>" and guest "<instance>"; cross-lap: a and b, both "<instance>/<slot>". */
  host?: string;
  guest?: string;
  a?: string;
  b?: string;
  passed: boolean;
  rules: JointRule[];
  /** Null only when an internal inconsistency stopped the joint (it is then failed). */
  seat: JointSeat | null;
  insertion: { pairwise: Record<string, InsertionCheck>; scene: Record<string, InsertionCheck> } | null;
  findings: ProposalFinding[];
}
export interface JointsResult {
  status: JointsStatus;
  message?: string;
  joints: JointRecord[];
  stage_effect: string;
  assembly_sequence: { check: string; status: "not_checked"; reason: string };
  structural: string;
}
export type ObjectSupport =
  | { status: "verified" | "failed"; g_min_mm: number | null; support_area_mm2: number; seat_tolerance_mm: number; note: string }
  | { support: "not_checked"; reason: string };
export interface ObjectFitCheck {
  id: string;
  object: string;
  box_mm: number[];
  at_mm: number[];
  up_axis: string;
  support: "below" | "none";
  clearance_mm: number;
  clearance_basis: string;
  status: "verified" | "failed";
  summary: string;
  free_space: { status: "verified" | "failed"; pieces: { instance: string; box_mm3: number; envelope_mm3: number }[] };
  support_result: ObjectSupport;
  findings: ProposalFinding[];
}
export interface ObjectFitResult { status: ObjectFitStatus; message?: string; checks: ObjectFitCheck[]; stage_effect: string }
export interface NotCheckedItem { item: string; status: string; reason: string }

export interface ProposalResult {
  index: number;
  name: string;
  /** The format it was compiled as, from its own "schema" field. Null when the format could not be recognised. */
  schema: ProposalSchema | null;
  /** Always "imported": the server sets it and no input can change it. */
  source: "imported";
  compile_options: CompileOptionsUsed | null;
  status: "verified" | "rejected";
  failed_at: FailedAt | null;
  verification: Verification;
  design_id: string | null;
  findings: ProposalFinding[];
  compatibility: CompatibilityResult | null;
  design: DesignDetail | null;
  /** The validated proposal as the server parsed it. Resent with design_id for layout and SVG calls. */
  proposal: Record<string, unknown> | null;
  /** Since W1d, for compiled flat-sheet/2 proposals. Absent for flat-sheet/1 and in results stored before W1d. */
  joints?: JointsResult;
  object_fit?: ObjectFitResult;
  /** "complete" or "incomplete": whether the joints record showed every required check (milestone 4). */
  joints_evidence?: "complete" | "incomplete";
  /** What is never checked: assembly order, structure, and support for every `support: none` object check. */
  not_checked?: NotCheckedItem[];
  structural?: "not_assessed";
  assembly_sequence?: "not_checked";
}

export interface ProposalCounts {
  proposed: number;
  schema_valid: number;
  /** Reached the "compiled" stage or higher. */
  compiled: number;
  /** Reached "layout_verified" or higher with no failed core check (a failed C6 or C8 does not count against it). */
  verified: number;
  by_stage: Record<VerificationStage, number>;
  rejected: { schema: number; compile: number; material: number };
}

/** Set by the server. "imported": the importer's proposals; who wrote them is unknown and only claimed. */
export interface ImportedProvenance {
  kind: "imported";
  claimed_origin: string;
  statement: string;
}

/**
 * Set by the server, and only from a recorded real provider call (backend/offcut/ai_api.py): the model, the UTC time and
 * the hashes of that call. "recorded" means the proposal was re-checked later from the recording, not generated now.
 */
export interface AiProvenance {
  kind: "ai";
  claimed_origin: string;
  statement: string;
  mode: "live" | "recorded";
  run_id: string;
  provider: string;
  model: string;
  prompt_version: string;
  requested_utc: string;
  request_sha256: string;
  response_sha256: string;
  usage: { tokens_in: number; tokens_visible: number; tokens_thinking: number };
}

export type ProposalProvenance = ImportedProvenance | AiProvenance;

const SHA256 = /^[0-9a-f]{64}$/;
export const AI_RUN_ID = /^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}Z-[0-9a-f]{12}$/;

const isImportedProvenance = (v: unknown): v is ImportedProvenance =>
  isRec(v) && v.kind === "imported" && isStr(v.claimed_origin) && isStr(v.statement);

const isAiProvenance = (v: unknown): v is AiProvenance =>
  isRec(v) && v.kind === "ai" && isStr(v.claimed_origin) && isStr(v.statement) && (v.mode === "live" || v.mode === "recorded") &&
  isStr(v.run_id) && AI_RUN_ID.test(v.run_id) && isStr(v.provider) && isStr(v.model) && isStr(v.prompt_version) &&
  isStr(v.requested_utc) && isStr(v.request_sha256) && SHA256.test(v.request_sha256) &&
  isStr(v.response_sha256) && SHA256.test(v.response_sha256) && isRec(v.usage) &&
  isNum(v.usage.tokens_in) && isNum(v.usage.tokens_visible) && isNum(v.usage.tokens_thinking);

export const isProposalProvenance = (v: unknown): v is ProposalProvenance => isImportedProvenance(v) || isAiProvenance(v);

export interface EvaluateResponse {
  provenance: ProposalProvenance;
  /** The stock groups the server derived from the materials. A flat-sheet/2 proposal names one of these. */
  stock_groups: StockGroups;
  counts: ProposalCounts;
  results: ProposalResult[];
}

export interface EvaluateRequest {
  materials: MaterialPayload[];
  settings: PlanSettings;
  origin_note: string;
  proposals: unknown[];
  compile_options: CompileOptions | null;
}

const isNullableNumber = (v: unknown): v is number | null => v === null || isNum(v);

const isProposalFinding = (v: unknown): v is ProposalFinding =>
  isRec(v) && isStr(v.code) && isNullableStr(v.check) && SEVERITIES.includes(v.severity as Severity) &&
  isNullableStr(v.path) && isStr(v.message) && isNullableNumber(v.measured) && isNullableNumber(v.limit) &&
  isNullableStr(v.unit) && isNullableStr(v.part_id ?? null) && isRec(v.data);

const isTransition = (v: unknown): v is StageTransition =>
  isRec(v) && VERIFICATION_STAGES.includes(v.from as VerificationStage) && VERIFICATION_STAGES.includes(v.to as VerificationStage) &&
  isStrArr(v.requires) && isBool(v.passed) && isStrArr(v.missing);

const isNotRun = (v: unknown): v is CheckNotRun => isRec(v) && isStr(v.check) && isStr(v.name) && isStr(v.reason);

/**
 * `assembly_checked` is not in the ladder, so a response naming it as a stage is treated as malformed rather than shown.
 */
function isVerification(v: unknown): v is Verification {
  return isRec(v) && VERIFICATION_STAGES.includes(v.stage as VerificationStage) && v.stage !== REMOVED_STAGE &&
    isStr(v.label) && isStr(v.meaning) && isBool(v.verified) && isStrArr(v.failed_checks) &&
    isArrOf(v.transitions, isTransition) && isStrArr(v.checks_run) && isArrOf(v.checks_not_run, isNotRun) &&
    v.verified === VERIFIED_STAGES.includes(v.stage as VerificationStage);
}

const isOptStr = (v: unknown): boolean => v === undefined || isStr(v);
const isCompileOptionsUsed = (v: unknown): v is CompileOptionsUsed =>
  isRec(v) && isStr(v.stock_group) && isNum(v.thickness_mm) && isNum(v.min_feature_mm) && isStr(v.min_feature_source) &&
  isNum(v.slot_clearance_mm) && isOptStr(v.stock_class_id) && isOptStr(v.stock_label) && isOptStr(v.category) &&
  isOptStr(v.inventory_revision) && isOptStr(v.slot_clearance_basis) && (v.process === undefined || isStockProcess(v.process));

const isRule = (v: unknown): v is JointRule =>
  isRec(v) && isStr(v.rule) && isBool(v.passed) && isNullableNumber(v.measured) && isNullableNumber(v.limit) &&
  isNullableStr(v.unit);
const isBlocker = (v: unknown): v is Blocker => isRec(v) && isStr(v.instance) && isNum(v.swept_mm3) && v.swept_mm3 >= 0;
const isInsertion = (v: unknown): v is InsertionCheck =>
  isRec(v) && isStr(v.moving) && isStr(v.direction) && /^[+-][xyz]$/.test(v.direction) && isNum(v.start_distance_mm) &&
  isArrOf(v.blocked_by, isBlocker) && isBool(v.volume_ok) && (v.mouth_ok === undefined || isBool(v.mouth_ok)) &&
  isBool(v.passed) && v.volume_ok === (v.blocked_by.length === 0) &&
  v.passed === (v.volume_ok && v.mouth_ok !== false);
const INSERTION_NAMES = ["insert", "insert_a", "insert_b"];
const isInsertionScope = (v: unknown): v is Record<string, InsertionCheck> =>
  isRec(v) && Object.keys(v).length > 0 && Object.keys(v).every((k) => INSERTION_NAMES.includes(k)) &&
  Object.values(v).every(isInsertion);
const optNum = (x: unknown): boolean => x === undefined || x === null || isNum(x);
const isSeat = (v: unknown): v is JointSeat =>
  isRec(v) && ["passed", "failed", "not_computed"].includes(v.status as string) && isStr(v.kind) &&
  optNum(v.g_min_mm) && optNum(v.contact_area_mm2) && optNum(v.seat_tolerance_mm) &&
  (v.reason === undefined || isStr(v.reason)) && (v.code === undefined || isNullableStr(v.code)) &&
  (v.status !== "passed" || (isNum(v.g_min_mm) && isNum(v.contact_area_mm2) && v.contact_area_mm2 > 0));

function isJoint(v: unknown): v is JointRecord {
  if (!isRec(v) || !isStr(v.id) || (v.type !== "notch" && v.type !== "cross_lap") || !isStr(v.insert) || !isBool(v.passed)) return false;
  if (!isArrOf(v.rules, isRule) || !isArrOf(v.findings, isProposalFinding)) return false;
  if (!(v.seat === null || isSeat(v.seat))) return false;
  const ins = v.insertion;
  if (!(ins === null || (isRec(ins) && isInsertionScope(ins.pairwise) && isInsertionScope(ins.scene)))) return false;
  const refsOk = v.type === "notch" ? isStr(v.host) && isStr(v.guest) : isStr(v.a) && isStr(v.b);
  // an internal inconsistency leaves a failed joint with no seat and no insertion, and its references are not recorded
  if (!refsOk && !(v.passed === false && v.seat === null && ins === null)) return false;
  if (!v.passed) return v.findings.length > 0;                      // a failed joint says why
  // a passing joint: every rule passed, a passed seat, every insertion check present and passed, no finding
  const scopes = ins as JointRecord["insertion"];
  const names = v.type === "notch" ? ["insert"] : ["insert_a", "insert_b"];
  return v.findings.length === 0 && v.rules.length > 0 && v.rules.every((r) => r.passed) && v.seat?.status === "passed" &&
    scopes !== null && names.every((n) => scopes.pairwise[n]?.passed === true && scopes.scene[n]?.passed === true);
}

/** The joints record. Its status must agree with the joints: a verified record has only passing joints. */
export function isJointsResult(v: unknown): v is JointsResult {
  if (!isRec(v) || !JOINTS_STATUSES.includes(v.status as JointsStatus) || !isArrOf(v.joints, isJoint) || !isStr(v.stage_effect)) return false;
  const a = v.assembly_sequence;
  if (!isRec(a) || a.status !== "not_checked" || !isStr(a.reason) || !isStr(a.check) || !isStr(v.structural)) return false;
  if (!(v.message === undefined || isStr(v.message))) return false;
  const none = v.status === "not_declared" || v.status === "not_applicable";
  if (none !== (v.joints.length === 0)) return false;
  if (v.status === "verified") return v.joints.every((j) => j.passed);
  if (v.status === "failed") return v.joints.some((j) => !j.passed);
  return true;
}

const isFitPiece = (p: unknown): p is { instance: string; box_mm3: number; envelope_mm3: number } =>
  isRec(p) && isStr(p.instance) && isNum(p.box_mm3) && isNum(p.envelope_mm3);

function isObjectCheck(v: unknown): v is ObjectFitCheck {
  if (!isRec(v) || !isStr(v.id) || !isStr(v.object) || !isArrOf(v.box_mm, isNum) || !isArrOf(v.at_mm, isNum)) return false;
  if (v.box_mm.length !== 3 || v.at_mm.length !== 3 || !isStr(v.up_axis) || !/^[+-][xyz]$/.test(v.up_axis)) return false;
  if ((v.support !== "below" && v.support !== "none") || !isNum(v.clearance_mm) || !isStr(v.clearance_basis)) return false;
  if ((v.status !== "verified" && v.status !== "failed") || !isStr(v.summary) || !isArrOf(v.findings, isProposalFinding)) return false;
  const fs = v.free_space;
  if (!isRec(fs) || (fs.status !== "verified" && fs.status !== "failed") || !isArrOf(fs.pieces, isFitPiece)) return false;
  const s = v.support_result;
  if (!isRec(s)) return false;
  let supportOk: boolean;
  if (v.support === "none") {
    // fail-closed: a support "none" check says support was not checked, and carries no support result at all
    if (s.support !== "not_checked" || !isStr(s.reason) || "status" in s || "support_area_mm2" in s) return false;
    supportOk = true;
  } else {
    if ((s.status !== "verified" && s.status !== "failed") || !isNullableNumber(s.g_min_mm) || !isNum(s.support_area_mm2) ||
        !isNum(s.seat_tolerance_mm) || !isStr(s.note) || "support" in s) return false;
    supportOk = s.status === "verified";
  }
  const passed = fs.status === "verified" && supportOk && v.findings.length === 0;
  return (v.status === "verified") === passed;
}

/** The object-fit record. Its status must agree with its checks. */
export function isObjectFitResult(v: unknown): v is ObjectFitResult {
  if (!isRec(v) || !OBJECT_FIT_STATUSES.includes(v.status as ObjectFitStatus) || !isArrOf(v.checks, isObjectCheck) || !isStr(v.stage_effect)) return false;
  if (!(v.message === undefined || isStr(v.message))) return false;
  if ((v.status === "not_declared") !== (v.checks.length === 0)) return false;
  if (v.status === "verified") return v.checks.every((c) => c.status === "verified");
  if (v.status === "failed") return v.checks.some((c) => c.status === "failed");
  return true;
}

const isNotChecked = (v: unknown): v is NotCheckedItem => isRec(v) && isStr(v.item) && isStr(v.status) && isStr(v.reason);

const isProposalResult = (v: unknown): v is ProposalResult => {
  if (!isRec(v) || !isNum(v.index) || !isStr(v.name) || v.source !== "imported") return false;
  if (!(v.schema === null || PROPOSAL_SCHEMAS.includes(v.schema as ProposalSchema))) return false;
  if (!(v.compile_options === null || isCompileOptionsUsed(v.compile_options))) return false;
  if (v.schema !== "flat-sheet/2" && v.compile_options !== null) return false;     // options exist only for v2
  if (v.status !== "verified" && v.status !== "rejected") return false;
  if (v.status === "verified" && v.schema === null) return false;
  if (!(v.failed_at === null || FAILED_AT.includes(v.failed_at as FailedAt)) || !isNullableStr(v.design_id)) return false;
  if (!isVerification(v.verification) || !isArrOf(v.findings, isProposalFinding)) return false;
  if (!(v.compatibility === null || isCompatibilityResult(v.compatibility))) return false;
  if (!(v.design === null || isDesignDetail(v.design)) || !(v.proposal === null || isRec(v.proposal))) return false;
  // W1d records: optional (absent for flat-sheet/1 and in batches stored before W1d), but valid when present
  if (v.joints !== undefined && !isJointsResult(v.joints)) return false;
  if (v.object_fit !== undefined && !isObjectFitResult(v.object_fit)) return false;
  if (v.not_checked !== undefined && !isArrOf(v.not_checked, isNotChecked)) return false;
  if (v.structural !== undefined && v.structural !== "not_assessed") return false;
  if (v.assembly_sequence !== undefined && v.assembly_sequence !== "not_checked") return false;
  if (!(v.joints_evidence === undefined || v.joints_evidence === "complete" || v.joints_evidence === "incomplete")) return false;
  // joints_verified needs a verified joints record with complete evidence, as on the server
  if (v.verification.stage === "joints_verified" &&
      (!isRec(v.joints) || v.joints.status !== "verified" || v.joints_evidence !== "complete")) return false;
  if (v.status === "rejected") return v.failed_at !== null && v.design === null;
  // verified: the stage, the failed checks and the attached layout must all agree
  // C6 and C8 may have failed on a verified result (they never reject it), but C6 never on a joints_verified one
  const failed = v.verification.failed_checks;
  const onlyIndependent = failed.every((c) => INDEPENDENT_CHECKS.includes(c));
  const jointsConsistent = v.verification.stage !== "joints_verified" || !failed.includes("C6");
  return v.failed_at === null && v.verification.verified && onlyIndependent && jointsConsistent &&
    v.design !== null && v.proposal !== null && v.design_id !== null && v.compatibility !== null &&
    v.compatibility.placement !== null;
};

const STOCK_CLASS_ID = /^sc-[0-9a-f]{12}$/;
const INVENTORY_REVISION = /^inv-[0-9a-f]{12}$/;
const isStockProcess = (v: unknown): v is StockProcess =>
  isRec(v) && isStr(v.kind) && v.kind.length > 0 && isNum(v.slot_clearance_total_mm) && v.slot_clearance_total_mm >= 0 &&
  isStr(v.slot_clearance_basis) && v.slot_clearance_basis.length > 0;
const isStockGroup = (v: unknown): v is StockGroup =>
  isRec(v) && isStr(v.group) && /^G[0-9]{1,2}$/.test(v.group) && isNum(v.thickness_mm) && isStrArr(v.material_ids) &&
  isNum(v.pieces) && isStr(v.thickness_provenance) &&
  (v.stock_class_id === undefined || (isStr(v.stock_class_id) && STOCK_CLASS_ID.test(v.stock_class_id))) &&
  (v.category === undefined || isStr(v.category)) && (v.process === undefined || isStockProcess(v.process));

export const isStockGroups = (v: unknown): v is StockGroups =>
  isRec(v) && isArrOf(v.groups, isStockGroup) && isStrArr(v.unmeasured_material_ids) && isStr(v.rule) &&
  (v.inventory_revision === undefined || (isStr(v.inventory_revision) && INVENTORY_REVISION.test(v.inventory_revision)));

/** Live stock classes: every class has its identity and category, labels are unique, and the revision is present. */
export function isStockClasses(v: unknown): v is StockClasses {
  if (!isStockGroups(v) || !isStr(v.inventory_revision)) return false;
  const labels = v.groups.map((g) => g.group);
  return v.groups.every((g) => isStr(g.stock_class_id) && isStr(g.category) && isStockProcess(g.process)) &&
    new Set(labels).size === labels.length;
}

/**
 * The stock classes of an inventory and the revision they belong to. Labels such as G1 mean something only for this
 * revision: a check that uses them sends it back as compile_options.inventory_revision.
 */
export function getStockGroups(materials: MaterialPayload[]): Promise<StockClasses> {
  return json("/v2/proposals/stock-groups", isStockClasses, post({ materials }));
}

export function isEvaluateResponse(v: unknown): v is EvaluateResponse {
  if (!isRec(v) || !isRec(v.provenance) || !isRec(v.counts) || !isRec(v.counts.rejected) || !isRec(v.counts.by_stage)) return false;
  if (!isStockGroups(v.stock_groups)) return false;
  const c = v.counts;
  const r = c.rejected as Record<string, unknown>;
  const s = c.by_stage as Record<string, unknown>;
  return isProposalProvenance(v.provenance) &&
    isNum(c.proposed) && isNum(c.schema_valid) && isNum(c.compiled) && isNum(c.verified) &&
    isNum(r.schema) && isNum(r.compile) && isNum(r.material) &&
    // exactly one count per stage: no missing key, no unexpected key (assembly_checked included)
    VERIFICATION_STAGES.every((k) => isNum(s[k])) && Object.keys(s).length === VERIFICATION_STAGES.length &&
    !(REMOVED_STAGE in s) && isArrOf(v.results, isProposalResult);
}

/** Runs imported proposals through the schema, compiler and material stages on the given inventory. */
export async function evaluateProposals(req: EvaluateRequest): Promise<EvaluateResponse> {
  const body = await json("/v2/proposals/evaluate", isEvaluateResponse, { ...post(req), timeoutMs: ENGINE_TIMEOUT_MS.proposals });
  return {
    ...body,
    results: body.results.map((r) => ({
      ...r,
      compatibility: r.compatibility ? normaliseResult(r.compatibility) : null,
    })),
  };
}

/** Text to paste into any assistant: the schema, the rules and the inventory measurements only. */
export async function getProposalPrompt(materials: MaterialPayload[]): Promise<string> {
  const isPrompt = (v: unknown): v is { prompt: string } => isRec(v) && isStr(v.prompt);
  return (await json("/v2/proposals/prompt", isPrompt, post({ materials }))).prompt;
}

/** The result of POST /v2/proposals/verify: one proposal's whole ladder, recomputed by the server from scratch. */
export interface VerifyResponse extends ProposalResult {
  stock_groups: StockGroups;
  /** The live re-check endpoint holds no record of where a proposal came from, so it always answers "imported". */
  provenance: ImportedProvenance;
  /** Null when no design_id was sent. A mismatch is a 409, so a response never says false. */
  design_id_matches: boolean | null;
}

export interface VerifyRequest {
  proposal: Record<string, unknown>;
  materials: MaterialPayload[];
  settings: PlanSettings;
  compile_options: CompileOptions | null;
  /** When sent, the proposal must still compile to this ID (409 otherwise). Absent for a proposal converted from a
   *  W1c batch, whose ID changes by the format update. */
  design_id?: string;
}

export function isVerifyResponse(v: unknown): v is VerifyResponse {
  return isProposalResult(v) && isRec(v) && isStockGroups(v.stock_groups) && isRec(v.provenance) &&
    v.provenance.kind === "imported" && (v.design_id_matches === null || v.design_id_matches === true);
}

/**
 * Re-verify one proposal the client holds. The server recompiles it, places it and runs the independent validator
 * again; the stage shown on a detail page comes from this, not from a saved earlier result. A design_id that no
 * longer matches (the inventory, the options or the proposal changed) comes back as ApiError 409.
 */
export async function verifyProposal(req: VerifyRequest): Promise<VerifyResponse> {
  const body = await json("/v2/proposals/verify", isVerifyResponse, { ...post(req), timeoutMs: ENGINE_TIMEOUT_MS.proposals });
  return { ...body, compatibility: body.compatibility ? normaliseResult(body.compatibility) : null };
}
