/** Turns the `data` object of an engine finding into short "label: value" facts for display. */

import { isNum, isRec, isStr } from "../guards";

export interface Fact { label: string; value: string }

const LABELS: Record<string, string> = {
  proposed_mm: "Proposed", required_mm: "Required", tolerance_mm: "Tolerance", min_mm: "Minimum", max_mm: "Maximum",
  value_mm: "Value", height_mm: "Part height", gap_mm: "Gap", start_mm: "Slot start", end_mm: "Slot end",
  part_width_mm: "Part width", required_margin_mm: "Margin needed", thickness_mm: "Thickness",
  touch_distance_mm: "Touch distance", pieces: "Pieces", max: "Limit", count: "Count",
};

const fmt = (n: number) => `${Number.isInteger(n) ? n : Number(n.toFixed(3))}`;

const withUnit = (n: number, unit: string | null) => (unit ? `${fmt(n)} ${unit}` : fmt(n));

/**
 * Facts for a finding record. When the engine gives `measured` (and usually `limit`), those are the numbers
 * shown. Otherwise the earlier free-form `data` is used, so a finding without a single comparable number
 * (an overlap box, a list of loose pieces) still shows what it measured.
 */
export function recordFacts(f: { measured: number | null; limit: number | null; unit: string | null; data: Record<string, unknown> }): Fact[] {
  if (f.measured === null) return dataFacts(f.data);
  const out: Fact[] = [{ label: "Measured", value: withUnit(f.measured, f.unit) }];
  if (f.limit !== null) out.push({ label: "Limit", value: withUnit(f.limit, f.unit) });
  // A collision's volume says how much; its overlap box says where. Show both.
  if (isRec(f.data.overlap_mm)) out.push(...dataFacts({ overlap_mm: f.data.overlap_mm }));
  return out;
}

export function dataFacts(data: Record<string, unknown>): Fact[] {
  const out: Fact[] = [];
  for (const [key, value] of Object.entries(data)) {
    if (key === "overlap_mm" && isRec(value)) {
      const parts = (["x", "y", "z"] as const).filter((a) => isNum(value[a])).map((a) => `${a} ${fmt(value[a] as number)}`);
      if (parts.length) out.push({ label: "Overlap (mm)", value: parts.join(", ") });
      continue;
    }
    if (isNum(value)) out.push({ label: LABELS[key] ?? key.replace(/_/g, " "), value: key.endsWith("_mm") ? `${fmt(value)} mm` : fmt(value) });
    else if (isStr(value) && value.length <= 40 && key !== "type") out.push({ label: LABELS[key] ?? key.replace(/_/g, " "), value });
  }
  return out;
}
