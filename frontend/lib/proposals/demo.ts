/**
 * The bundled demo scenario: a fixed sample inventory and sample proposals written during
 * development with the Kiro coding assistant (see demo-scenario.json). They are not the user's scraps,
 * were not produced by Offcut's engine, and no AI service is called from the app to get them.
 * Two samples are deliberately infeasible and say so in their names.
 */

import type { MaterialPayload } from "../api";
import { isArrOf, isNullableNum, isNum, isRec, isStr } from "../guards";
import scenario from "./demo-scenario.json";

export interface DemoScenario {
  note: string;
  originNote: string;
  inventoryLabel: string;
  materials: MaterialPayload[];
  proposals: unknown[];
  deliberatelyInfeasible: string[];
}

const isMaterial = (v: unknown): v is MaterialPayload =>
  isRec(v) && isStr(v.id) && isStr(v.name) && isStr(v.category) && isNum(v.length_mm) && isNum(v.width_mm) &&
  isNullableNum(v.thickness_mm) && isNum(v.quantity);

/** Validated at load; throws if the bundled file is malformed so the problem shows up in tests, not for users. */
export function loadDemoScenario(raw: unknown = scenario): DemoScenario {
  if (!isRec(raw) || !isStr(raw.note) || !isStr(raw.origin_note) || !isStr(raw.inventory_label) ||
      !isArrOf(raw.materials, isMaterial) || !Array.isArray(raw.proposals) ||
      !Array.isArray(raw.deliberately_infeasible) || !raw.deliberately_infeasible.every(isStr)) {
    throw new Error("The bundled demo scenario is malformed.");
  }
  return {
    note: raw.note, originNote: raw.origin_note, inventoryLabel: raw.inventory_label,
    materials: raw.materials, proposals: raw.proposals, deliberatelyInfeasible: raw.deliberately_infeasible as string[],
  };
}
