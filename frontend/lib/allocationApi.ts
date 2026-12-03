/**
 * Shared-stock allocation: types, a strict guard and the two calls (see backend/offcut/allocation_api.py).
 * Kept next to lib/api.ts, which it uses for transport. Every response is checked before it reaches the UI.
 *
 * What the engine says about itself, repeated in the UI:
 *  - the search is a heuristic: the best among the orders it evaluated, never a proven optimum;
 *  - remnant geometry is derived from the cut layout, not measured;
 *  - the independent checker (A1 to A9) must pass before anything is offered for fabrication.
 */
import { ENGINE_TIMEOUT_MS } from "./engineTimeouts";
import type { MaterialPayload, PlanSettings, Point } from "./api";
import { requestJson, requestText } from "./api";
import { isArrOf, isBool, isNum, isPoint, isRec, isRing, isStr, isStrArr } from "./guards";

export type PieceStatus = "available" | "consumed" | "ineligible";
export type FluteDir = "length" | "width";

/** One physical piece of stock or one remnant derived from a cut layout, in its own frame (lower-left of its bounding box). */
export interface AllocPiece {
  id: string;
  root_id: string;
  parent_id: string | null;
  material_id: string;
  name: string;
  category: string;
  thickness_mm: number;
  flute_dir: FluteDir | null;
  length_mm: number;
  width_mm: number;
  /** null = the full length x width rectangle. */
  outline_mm: Point[] | null;
  excluded_regions_mm: Point[][];
  origin_in_parent_mm: Point;
  origin_in_root_mm: Point;
  produced_by: string | null;
  measurement_source: string;
  status: PieceStatus;
  ineligible_reason: string | null;
  consumed_by: string | null;
  usable_area_mm2: number;
}

export interface AllocPlacedPart {
  instance_id: string;
  part_id: string;
  label: string;
  rotation_deg: number;
  outline: Point[];
  cutouts: Point[][];
}

export interface AllocOperation {
  id: string;
  product_index: number;
  design_id: string;
  piece_id: string;
  part_instances: string[];
  placed: AllocPlacedPart[];
  usable_area_mm2: number;
  parts_area_mm2: number;
  kerf_area_mm2: number;
  remnant_ids: string[];
  discarded: { area_mm2: number; reason: string }[];
}

/** The exact request for /api/v2/sheet.svg. The engine refuses it unless the layout is complete and validated. */
export interface SheetRequest {
  design_id: string;
  materials: MaterialPayload[];
  proposal: Record<string, unknown>;
  settings: PlanSettings;
}

export interface AllocProduct {
  index: number;
  label: string;
  design_id: string | null;
  verification: { stage: string; label: string; status: string };
  allocated: boolean;
  reason: string | null;
  piece_ids: string[];
  parts_placed: number;
  sheet_request?: SheetRequest;
}

export interface AllocSearch {
  mode: "all_orders" | "given_order";
  orders_possible: number;
  orders_evaluated: number;
  stopped_by_time_limit: boolean;
  max_seconds: number;
  seconds: number;
  objective: string;
}

export interface AllocOrder { order: string[]; products_allocated: number; eligible_remnant_area_mm2: number; chosen: boolean }

export interface AllocRootSummary {
  root_id: string;
  name: string;
  usable_area_mm2: number;
  parts_area_mm2: number;
  kerf_area_mm2: number;
  available_area_mm2: number;
  ineligible_area_mm2: number;
  operations: string[];
}

export interface AllocationResponse {
  method: string;
  not_claimed: string[];
  settings: PlanSettings;
  products: AllocProduct[];
  pieces: AllocPiece[];
  operations: AllocOperation[];
  orders_evaluated: AllocOrder[];
  search: AllocSearch;
  chosen_order: string[];
  summary: AllocRootSummary[];
  check: { passed: boolean; violations: string[]; checks: string };
}

export interface AllocationRequest {
  materials: MaterialPayload[];
  proposals: Record<string, unknown>[];
  settings: PlanSettings;
  search: "all_orders" | "given_order";
  /** The browser waits ENGINE_TIMEOUT_MS.proposals (120 s) for the answer, so this must stay well below it. */
  max_seconds: number;
}

/** Longest search the page asks for. One order can still finish after the limit, so it stays well under the 120 s wait. */
export const MAX_SEARCH_SECONDS = 45;

const isPointList = (v: unknown): v is Point[] => isRing(v);
const isRings = (v: unknown): v is Point[][] => isArrOf(v, isPointList);
const isNullableStr = (v: unknown): v is string | null => v === null || isStr(v);

function isPiece(v: unknown): v is AllocPiece {
  return isRec(v) && isStr(v.id) && isStr(v.root_id) && isNullableStr(v.parent_id) && isStr(v.material_id) && isStr(v.name) &&
    isStr(v.category) && isNum(v.thickness_mm) && (v.flute_dir === null || v.flute_dir === "length" || v.flute_dir === "width") &&
    isNum(v.length_mm) && isNum(v.width_mm) && (v.outline_mm === null || isPointList(v.outline_mm)) && isRings(v.excluded_regions_mm) &&
    isPoint(v.origin_in_parent_mm) && isPoint(v.origin_in_root_mm) && isNullableStr(v.produced_by) && isStr(v.measurement_source) &&
    (v.status === "available" || v.status === "consumed" || v.status === "ineligible") && isNullableStr(v.ineligible_reason) &&
    isNullableStr(v.consumed_by) && isNum(v.usable_area_mm2);
}

function isPlaced(v: unknown): v is AllocPlacedPart {
  return isRec(v) && isStr(v.instance_id) && isStr(v.part_id) && isStr(v.label) && isNum(v.rotation_deg) && isPointList(v.outline) &&
    isRings(v.cutouts);
}

function isOperation(v: unknown): v is AllocOperation {
  return isRec(v) && isStr(v.id) && isNum(v.product_index) && isStr(v.design_id) && isStr(v.piece_id) && isStrArr(v.part_instances) &&
    isArrOf(v.placed, isPlaced) && isNum(v.usable_area_mm2) && isNum(v.parts_area_mm2) && isNum(v.kerf_area_mm2) && isStrArr(v.remnant_ids) &&
    isArrOf(v.discarded, (d): d is { area_mm2: number; reason: string } => isRec(d) && isNum(d.area_mm2) && isStr(d.reason));
}

const isMaterialRec = (m: unknown): m is MaterialPayload =>
  isRec(m) && isStr(m.id) && isStr(m.name) && isStr(m.category) && isNum(m.length_mm) && isNum(m.width_mm) && isNum(m.quantity);

function isSheetRequest(v: unknown): v is SheetRequest {
  return isRec(v) && isStr(v.design_id) && isArrOf(v.materials, isMaterialRec) && isRec(v.proposal) && isSettings(v.settings);
}

function isSettings(v: unknown): v is PlanSettings {
  return isRec(v) && isNum(v.clearance_mm) && isNum(v.edge_margin_mm) && isArrOf(v.rotations, isNum);
}

function isProduct(v: unknown): v is AllocProduct {
  return isRec(v) && isNum(v.index) && isStr(v.label) && isNullableStr(v.design_id) && isRec(v.verification) && isStr(v.verification.stage) &&
    isStr(v.verification.label) && isStr(v.verification.status) && isBool(v.allocated) && isNullableStr(v.reason) && isStrArr(v.piece_ids) &&
    isNum(v.parts_placed) && (v.sheet_request === undefined || isSheetRequest(v.sheet_request)) &&
    // a product that was allocated carries its sheet request; one that was not never does
    (v.allocated ? isSheetRequest(v.sheet_request) : v.sheet_request === undefined);
}

function isSearch(v: unknown): v is AllocSearch {
  return isRec(v) && (v.mode === "all_orders" || v.mode === "given_order") && isNum(v.orders_possible) && isNum(v.orders_evaluated) &&
    isBool(v.stopped_by_time_limit) && isNum(v.max_seconds) && isNum(v.seconds) && isStr(v.objective);
}

const isOrder = (v: unknown): v is AllocOrder =>
  isRec(v) && isStrArr(v.order) && isNum(v.products_allocated) && isNum(v.eligible_remnant_area_mm2) && isBool(v.chosen);

const isRoot = (v: unknown): v is AllocRootSummary =>
  isRec(v) && isStr(v.root_id) && isStr(v.name) && isNum(v.usable_area_mm2) && isNum(v.parts_area_mm2) && isNum(v.kerf_area_mm2) &&
  isNum(v.available_area_mm2) && isNum(v.ineligible_area_mm2) && isStrArr(v.operations);

export function isAllocationResponse(v: unknown): v is AllocationResponse {
  if (!isRec(v) || !isStr(v.method) || !isStrArr(v.not_claimed) || !isSettings(v.settings) || !isArrOf(v.products, isProduct)) return false;
  if (!isArrOf(v.pieces, isPiece) || !isArrOf(v.operations, isOperation) || !isArrOf(v.orders_evaluated, isOrder) || !isSearch(v.search)) return false;
  if (!isStrArr(v.chosen_order) || !isArrOf(v.summary, isRoot)) return false;
  if (!isRec(v.check) || !isBool(v.check.passed) || !isStrArr(v.check.violations) || !isStr(v.check.checks)) return false;
  // internal consistency a client can rely on: every operation names a piece that exists, and every piece's parent exists
  const ids = new Set((v.pieces as AllocPiece[]).map((p) => p.id));
  return ids.size === (v.pieces as AllocPiece[]).length &&
    (v.operations as AllocOperation[]).every((o) => ids.has(o.piece_id)) &&
    (v.pieces as AllocPiece[]).every((p) => p.parent_id === null || ids.has(p.parent_id));
}

/** Plans the given proposals on one inventory. Throws ApiError (409 INVENTORY_STALE, 422 validation, timeout, unreachable). */
export async function planAllocation(req: AllocationRequest): Promise<AllocationResponse> {
  const body = await requestJson("/v2/allocation/plan", isAllocationResponse, {
    method: "POST", body: JSON.stringify(req), timeoutMs: ENGINE_TIMEOUT_MS.proposals,
  });
  return body;
}

/** One cutting sheet of an allocated product. The engine answers 409 unless the layout is complete and validated. */
export function getAllocationSheet(req: SheetRequest, sheetIndex: number): Promise<string> {
  return requestText(`/v2/sheet.svg?sheet=${sheetIndex}`, { method: "POST", body: JSON.stringify(req) });
}
