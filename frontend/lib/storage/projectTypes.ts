/**
 * Project data model (pure, no I/O).
 *
 * A project stores a design, the selected scraps, layout settings and a
 * snapshot of the last compatibility check: the exact materials sent to the
 * engine and its result, including the validated layout. Fabrication files
 * are regenerated from that snapshot, so they match what the user inspected.
 *
 * Status is derived from data. Only "in progress" and "completed" come from
 * explicit user actions. Downloads never change status.
 */

import { isCompatibilityResult, placementStatus, type CompatibilityResult, type MaterialPayload, type PlanSettings } from "../api";
import { isArrOf, isNullableNum, isNullableStr, isNum, isNumArr, isRec, isStr, isStrArr } from "../guards";
import type { ScrapRecord } from "./scrapTypes";

export interface ProjectCheck {
  at: string;
  materials: MaterialPayload[];
  result: CompatibilityResult;
}

export interface HistoryEntry { at: string; text: string }
export interface Usage { scrap_id: string; count: number }

export interface ProjectRecord {
  id: string;
  name: string;
  notes: string;
  design_id: string;
  scrap_ids: string[];
  settings: PlanSettings;
  check: ProjectCheck | null;
  fabrication_started_at: string | null;
  completed_at: string | null;
  consumed: Usage[];
  history: HistoryEntry[];
  created_at: string;
  updated_at: string;
}

export type ProjectDraft = Pick<ProjectRecord, "name" | "notes" | "design_id" | "scrap_ids" | "settings" | "check">;

export type ProjectStatus = "draft" | "material_selected" | "checked" | "ready" | "in_progress" | "completed";

export const STATUS_LABEL: Record<ProjectStatus, string> = {
  draft: "Draft",
  material_selected: "Material selected",
  checked: "Compatibility checked",
  ready: "Ready for fabrication",
  in_progress: "Fabrication in progress",
  completed: "Completed",
};

export const NAME_MAX = 80;
export const NOTES_MAX = 1000;

export function validateProjectName(name: string): string | undefined {
  const n = name.trim();
  if (!n) return "Give the project a name.";
  if (n.length > NAME_MAX) return `Use at most ${NAME_MAX} characters.`;
  return undefined;
}

/** A layout is ready to cut only when every part was placed and independent validation passed. */
export function isFabricable(check: ProjectCheck | null): boolean {
  const p = check?.result.placement;
  return !!p && placementStatus(p) === "complete";
}

export function deriveStatus(p: ProjectRecord): ProjectStatus {
  if (p.completed_at) return "completed";
  if (p.fabrication_started_at) return "in_progress";
  if (p.check) return isFabricable(p.check) ? "ready" : "checked";
  if (p.design_id && p.scrap_ids.length) return "material_selected";
  return "draft";
}

type ScrapLike = Pick<ScrapRecord, "id" | "name" | "length_mm" | "width_mm" | "thickness_mm" | "category">;

/** Reasons the stored check no longer matches the current inventory. Empty when up to date. */
export function staleReasons(p: ProjectRecord, scraps: ScrapLike[]): string[] {
  if (!p.check) return [];
  const reasons: string[] = [];
  for (const m of p.check.materials) {
    const s = scraps.find((x) => x.id === m.id);
    if (!s) reasons.push(`${m.name} (${m.id}) has been deleted.`);
    else if (s.length_mm !== m.length_mm || s.width_mm !== m.width_mm || s.thickness_mm !== m.thickness_mm || s.category !== m.category)
      reasons.push(`${s.name} (${s.id}) has been edited since the check.`);
  }
  return reasons;
}

/** Pieces of each scrap the stored layout actually uses. */
export function layoutUsage(check: ProjectCheck | null): Usage[] {
  const p = check?.result.placement;
  if (!p) return [];
  const used = new Map<string, Set<number>>();
  for (const part of p.placed) {
    const sheet = p.sheets[part.sheet_index];
    if (!sheet) continue;
    const set = used.get(sheet.material_id) ?? new Set<number>();
    set.add(sheet.copy_number);
    used.set(sheet.material_id, set);
  }
  return [...used.entries()].map(([scrap_id, copies]) => ({ scrap_id, count: copies.size }));
}

// ── Parsing (data read from IndexedDB is never trusted) ─────

const isMaterialPayload = (v: unknown): v is MaterialPayload =>
  isRec(v) && isStr(v.id) && isStr(v.name) && isStr(v.category) && isNum(v.length_mm) &&
  isNum(v.width_mm) && isNullableNum(v.thickness_mm) && isNum(v.quantity);

const isCheck = (v: unknown): v is ProjectCheck =>
  isRec(v) && isStr(v.at) && isArrOf(v.materials, isMaterialPayload) && isCompatibilityResult(v.result);

const isHistory = (v: unknown): v is HistoryEntry => isRec(v) && isStr(v.at) && isStr(v.text);
const isUsage = (v: unknown): v is Usage => isRec(v) && isStr(v.scrap_id) && isNum(v.count);

const isSettings = (v: unknown): v is PlanSettings =>
  isRec(v) && isNum(v.clearance_mm) && isNum(v.edge_margin_mm) && isNumArr(v.rotations);

export function parseStoredProject(v: unknown): ProjectRecord | null {
  if (!isRec(v)) return null;
  const ok = isStr(v.id) && v.id.length > 0 && isStr(v.name) && isStr(v.notes) && isStr(v.design_id) &&
    isStrArr(v.scrap_ids) && isSettings(v.settings) && (v.check === null || isCheck(v.check)) &&
    isNullableStr(v.fabrication_started_at) && isNullableStr(v.completed_at) &&
    isArrOf(v.consumed, isUsage) && isArrOf(v.history, isHistory) && isStr(v.created_at) && isStr(v.updated_at);
  return ok ? (v as unknown as ProjectRecord) : null;
}
