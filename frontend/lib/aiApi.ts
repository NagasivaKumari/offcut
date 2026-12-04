/**
 * Client for AI design discovery (backend/offcut/ai_api.py). Every response is validated here.
 *
 * Only `runAiDiscovery` can make the engine call a provider, and the engine refuses it unless the operator enabled live
 * discovery and approved this exact request. Nothing in this module runs on its own: each function is called only from
 * a button the user presses.
 */
import { AI_RUN_ID, isEvaluateResponse, requestJson, type EvaluateResponse, type MaterialPayload, type PlanSettings } from "./api";
import { ENGINE_TIMEOUT_MS } from "./engineTimeouts";
import { isArrOf, isBool, isNullableNum, isNullableStr, isNum, isRec, isStr, isStrArr } from "./guards";

export interface AiRouteEntry {
  provider: string;
  model: string;
  reasoning: string;
  output_cap: number;
  attested: boolean;
  code: string;
  reason: string;
  evidence_expires_utc: string | null;
}

/** One thing Offcut does not know about a piece. `blocks` = no design can be made from the piece until it is known. */
export interface InventoryUnknown { code: string; message: string; blocks: boolean }
export interface InventoryPiece {
  id: string;
  category: string;
  thickness_mm: number | null;
  quantity: number;
  shape: "rectangle" | "outline";
  bbox_mm: [number, number];
  outline_vertices: number;
  excluded_regions: number;
  flute_dir: "length" | "width" | null;
  stock_class_id: string | null;
  usable: boolean;
  usable_area_mm2: number;
  placeable_area_mm2: number;
  /** Typed by the user (measured: null, not recorded) or derived from a saved cut layout (measured: false). Never "measured: true". */
  measurement: { source: "user_entered" | "derived_from_cut_layout"; measured: false | null; note: string };
  unknowns: InventoryUnknown[];
}
/** What the checker can and cannot judge for every piece. Assumed values are not measurements. */
export interface ProcessReport { kind: string; assumed: string[]; not_modelled: string[] }
/** Computed by the engine from the same records it verifies against. Shown before anything is sent. */
export interface InventoryReport {
  edge_margin_mm: number;
  pieces: InventoryPiece[];
  usable_pieces: number;
  standing_note: string;
  can_discover: boolean;
  blocked_reason: string | null;
  stock_class_ids: string[];
  process: ProcessReport;
}
export interface AiPreview {
  prompt_version: string;
  request_sha256: string;
  inventory_ids: string[];
  stock_class_ids: string[];
  estimated_tokens_in: number;
  /** Exactly what the provider would be sent about the material (measurements only, no names). */
  user_prompt: string;
  route: AiRouteEntry[];
  max_attempts: number | null;
  approval_sha256: string | null;
  live: { allowed: boolean; blocked: string[] };
  concepts_asked: number;
  inventory_report: InventoryReport;
}

export interface AiAttempt {
  provider: string;
  model: string;
  status: "replied" | "failed" | "not_called";
  error_kind?: string;
  latency_ms?: number;
  finish_reason?: string;
  usage?: { tokens_in: number; tokens_visible: number; tokens_thinking: number };
}

export interface AiConcept {
  title: string;
  intended_use: string;
  why_useful: string;
  utilization_note: string;
  remnants_note: string;
  assumptions: string[];
  risks: string[];
}
/** A discover-v3 concept: the model's own words about what it proposes. None of it is a verdict. */
export interface AiConceptV3 extends AiConcept {
  problem_solved: string;
  why_this_scrap: string;
  inventory_pieces_used: string[];
}
/** Concept `index` of a run, next to `evaluation.results[index]`, which is the engine's verdict on its proposal. */
export interface AiCandidate {
  index: number;
  concept: AiConceptV3;
  /** Set when the concept repeats an earlier one: it is the same design, not a different one. */
  duplicate_of: { of: number; reason: string } | null;
  design_id: string | null;
  status: "verified" | "rejected";
  /** The pieces the model named, next to the pieces the engine's layout actually used (null when nothing was verified).
   *  Absent in responses from engines before this field existed. */
  pieces?: AiPieceUse;
}

export interface AiPieceUse {
  declared: string[];
  used: string[] | null;
  declared_not_used: string[];
  used_not_declared: string[];
}

export interface AiRejection {
  code: string;
  message?: string;
  stage?: string | null;
}

export interface AiRunRecord {
  outcome: string;
  started_utc: string;
  attempts: AiAttempt[];
  generated_by: { provider: string; model: string } | null;
  rejection: AiRejection | null;
  concept: AiConcept | null;
}

export interface AiRunResponse {
  run_id: string;
  record: AiRunRecord;
  /** The existing proposal check of the AI's proposal(s). Null when the run produced no proposal. */
  evaluation: EvaluateResponse | null;
  /** Present only for a run that asked for several concepts. */
  candidates?: AiCandidate[];
}

export interface AiRunSummary {
  run_id: string;
  started_utc: string | null;
  outcome: string | null;
  generated_by: { provider: string; model: string } | null;
  has_proposal: boolean;
  stage: string | null;
  label: string | null;
  /** How many concepts a multi-concept run produced. Absent for a one-concept run. */
  concepts?: number;
}

export interface AiRecheckResponse {
  run_id: string;
  /** The one concept of a single-concept run. Null for a multi-concept run, whose concepts are in `candidates`. */
  concept: AiConcept | null;
  evaluation: EvaluateResponse;
  candidates?: AiCandidate[];
}

const isUnknown = (v: unknown): v is InventoryUnknown => isRec(v) && isStr(v.code) && isStr(v.message) && isBool(v.blocks);
const isMeasurement = (v: unknown): v is InventoryPiece["measurement"] =>
  isRec(v) && isStr(v.note) && ((v.source === "user_entered" && v.measured === null) || (v.source === "derived_from_cut_layout" && v.measured === false));
const isDims = (v: unknown): v is [number, number] => Array.isArray(v) && v.length === 2 && isNum(v[0]) && isNum(v[1]);
const isPiece = (v: unknown): v is InventoryPiece =>
  isRec(v) && isStr(v.id) && isStr(v.category) && isNullableNum(v.thickness_mm) && isNum(v.quantity) &&
  (v.shape === "rectangle" || v.shape === "outline") && isDims(v.bbox_mm) && isNum(v.outline_vertices) && isNum(v.excluded_regions) &&
  (v.flute_dir === null || v.flute_dir === "length" || v.flute_dir === "width") && isNullableStr(v.stock_class_id) && isBool(v.usable) &&
  isNum(v.usable_area_mm2) && isNum(v.placeable_area_mm2) && isArrOf(v.unknowns, isUnknown) && isMeasurement(v.measurement);
const isProcess = (v: unknown): v is ProcessReport => isRec(v) && isStr(v.kind) && isStrArr(v.assumed) && isStrArr(v.not_modelled);
export const isInventoryReport = (v: unknown): v is InventoryReport =>
  isRec(v) && isProcess(v.process) && isNum(v.edge_margin_mm) && isArrOf(v.pieces, isPiece) && isNum(v.usable_pieces) && isStr(v.standing_note) &&
  isBool(v.can_discover) && isNullableStr(v.blocked_reason) && isStrArr(v.stock_class_ids) && (v.can_discover || v.blocked_reason !== null);
const isRouteEntry = (v: unknown): v is AiRouteEntry =>
  isRec(v) && isStr(v.provider) && isStr(v.model) && isStr(v.reasoning) && isNum(v.output_cap) && isBool(v.attested) &&
  isStr(v.code) && isStr(v.reason) && isNullableStr(v.evidence_expires_utc);

export const isAiPreview = (v: unknown): v is AiPreview =>
  isRec(v) && isStr(v.prompt_version) && isStr(v.request_sha256) && isStrArr(v.inventory_ids) && isStrArr(v.stock_class_ids) &&
  isNum(v.estimated_tokens_in) && isStr(v.user_prompt) && isArrOf(v.route, isRouteEntry) &&
  (v.max_attempts === null || isNum(v.max_attempts)) && (v.approval_sha256 === null || (isStr(v.approval_sha256) && /^[0-9a-f]{64}$/.test(v.approval_sha256))) &&
  isRec(v.live) && isBool(v.live.allowed) && isStrArr(v.live.blocked) && (v.live.allowed ? v.live.blocked.length === 0 : v.live.blocked.length > 0) &&
  isNum(v.concepts_asked) && isInventoryReport(v.inventory_report);

const isUsage = (v: unknown) => isRec(v) && isNum(v.tokens_in) && isNum(v.tokens_visible) && isNum(v.tokens_thinking);
const isAttempt = (v: unknown): v is AiAttempt =>
  isRec(v) && isStr(v.provider) && isStr(v.model) && (v.status === "replied" || v.status === "failed" || v.status === "not_called") &&
  (v.error_kind === undefined || v.error_kind === null || isStr(v.error_kind)) && (v.latency_ms === undefined || isNum(v.latency_ms)) &&
  (v.finish_reason === undefined || isStr(v.finish_reason)) && (v.usage === undefined || isUsage(v.usage));

export const isAiConcept = (v: unknown): v is AiConcept =>
  isRec(v) && isStr(v.title) && isStr(v.intended_use) && isStr(v.why_useful) && isStr(v.utilization_note) &&
  isStr(v.remnants_note) && isStrArr(v.assumptions) && isStrArr(v.risks);

export const isAiConceptV3 = (v: unknown): v is AiConceptV3 =>
  isAiConcept(v) && isRec(v) && isStr(v.problem_solved) && isStr(v.why_this_scrap) && isStrArr(v.inventory_pieces_used);
const isDuplicate = (v: unknown) => v === null || (isRec(v) && isNum(v.of) && isStr(v.reason));
const isPieceUse = (v: unknown): v is AiPieceUse =>
  isRec(v) && isStrArr(v.declared) && (v.used === null || isStrArr(v.used)) && isStrArr(v.declared_not_used) && isStrArr(v.used_not_declared);
const isCandidate = (v: unknown): v is AiCandidate =>
  isRec(v) && isNum(v.index) && isAiConceptV3(v.concept) && isDuplicate(v.duplicate_of) && isNullableStr(v.design_id) &&
  (v.pieces === undefined || isPieceUse(v.pieces)) &&
  (v.status === "verified" || v.status === "rejected");
/** Candidate i must describe result i: same position, same design id, same status. Anything else is a broken response. */
const candidatesMatch = (cands: AiCandidate[], ev: EvaluateResponse | null): boolean =>
  ev !== null && cands.length === ev.results.length &&
  cands.every((c, i) => c.index === i && c.design_id === ev.results[i].design_id && c.status === ev.results[i].status &&
    (c.duplicate_of === null || c.duplicate_of.of < i));
const isGeneratedBy = (v: unknown) => v === null || (isRec(v) && isStr(v.provider) && isStr(v.model));
const isRejection = (v: unknown): v is AiRejection =>
  isRec(v) && isStr(v.code) && (v.message === undefined || isStr(v.message)) &&
  (v.stage === undefined || v.stage === null || isStr(v.stage));

const isRecord = (v: unknown): v is AiRunRecord =>
  isRec(v) && isStr(v.outcome) && isStr(v.started_utc) && isArrOf(v.attempts, isAttempt) && isGeneratedBy(v.generated_by) &&
  (v.rejection === null || isRejection(v.rejection)) && (v.concept === null || isAiConcept(v.concept));

export const isAiRunResponse = (v: unknown): v is AiRunResponse =>
  isRec(v) && isStr(v.run_id) && AI_RUN_ID.test(v.run_id) && isRecord(v.record) &&
  (v.candidates === undefined || isArrOf(v.candidates, isCandidate)) &&
  // a proposal exists only when the record has a concept (one-concept run) or candidates (several), and its provenance is this run's
  (v.evaluation === null
    ? v.candidates === undefined || v.candidates.length === 0
    : isEvaluateResponse(v.evaluation) && (v.candidates === undefined ? v.record.concept !== null : candidatesMatch(v.candidates, v.evaluation)) &&
      v.evaluation.provenance.kind === "ai" && v.evaluation.provenance.run_id === v.run_id);

const isSummary = (v: unknown): v is AiRunSummary =>
  isRec(v) && isStr(v.run_id) && AI_RUN_ID.test(v.run_id) && isNullableStr(v.started_utc) && isNullableStr(v.outcome) &&
  isGeneratedBy(v.generated_by) && isBool(v.has_proposal) && isNullableStr(v.stage) && isNullableStr(v.label) &&
  (v.concepts === undefined || isNum(v.concepts));

const isRunList = (v: unknown): v is { runs: AiRunSummary[]; unreadable: number } =>
  isRec(v) && isArrOf(v.runs, isSummary) && isNum(v.unreadable);

export const isAiRecheck = (v: unknown): v is AiRecheckResponse =>
  isRec(v) && isStr(v.run_id) && AI_RUN_ID.test(v.run_id) && isEvaluateResponse(v.evaluation) &&
  (v.candidates === undefined ? isAiConcept(v.concept) : v.concept === null && isArrOf(v.candidates, isCandidate) && candidatesMatch(v.candidates, v.evaluation)) &&
  v.evaluation.provenance.kind === "ai" && v.evaluation.provenance.mode === "recorded" && v.evaluation.provenance.run_id === v.run_id;

const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

/** The exact request, route and approval for these materials. The engine never calls a provider for this. */
export function previewAiDiscovery(materials: MaterialPayload[], settings: PlanSettings, concepts = 1): Promise<AiPreview> {
  return requestJson("/v2/ai/discover/preview", isAiPreview, post({ materials, settings, concepts }));
}

/** One live run. The engine refuses (403) unless every gate holds; `approval` must be the hash the preview showed. */
export function runAiDiscovery(materials: MaterialPayload[], settings: PlanSettings, approval: string, concepts = 1): Promise<AiRunResponse> {
  return requestJson("/v2/ai/discover/run", isAiRunResponse, { ...post({ materials, settings, approval, concepts }), timeoutMs: ENGINE_TIMEOUT_MS.aiRun });
}

export function listAiRuns(): Promise<{ runs: AiRunSummary[]; unreadable: number }> {
  return requestJson("/v2/ai/runs", isRunList);
}

/** Re-checks a recorded run's proposal on these materials with the existing pipeline. No provider call. */
export function recheckAiRun(runId: string, materials: MaterialPayload[], settings: PlanSettings): Promise<AiRecheckResponse> {
  return requestJson("/v2/ai/runs/evaluate", isAiRecheck,
    { ...post({ run_id: runId, materials, settings }), timeoutMs: ENGINE_TIMEOUT_MS.proposals });
}
