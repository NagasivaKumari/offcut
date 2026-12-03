"use client";

import { Notice } from "@/components/ui/States";
import type { AllocationResponse } from "@/lib/allocationApi";
import { UTILIZATION_METHOD, utilization } from "@/lib/production/view";

const cm2 = (mm2: number) => `${(mm2 / 100).toFixed(1)} cm²`;
const pct = (x: number | null) => (x === null ? "not cut" : `${(x * 100).toFixed(1)} %`);

/** Quantities and utilization per original piece, from the plan's polygons, with the method stated. */
export default function UtilizationTable({ plan }: { plan: AllocationResponse }) {
  const u = utilization(plan);
  const off = u.roots.filter((r) => !r.agrees_with_engine);
  return (
    <div>
      {off.length > 0 && (
        <Notice tone="warn" title="Areas computed here differ from the engine's totals.">
          For {off.map((r) => r.root_id).join(", ")}. Treat these figures with caution and report it.
        </Notice>
      )}
      <div className="table-wrap">
        <table className="table">
          <caption className="sr-only">Material quantities per original piece</caption>
          <thead>
            <tr>
              <th scope="col">Original piece</th><th scope="col">Usable area</th><th scope="col">Parts</th><th scope="col">Cutting margin</th>
              <th scope="col">Remnants kept</th><th scope="col">Left over, not kept</th><th scope="col">Utilization</th>
            </tr>
          </thead>
          <tbody>
            {u.roots.map((r) => (
              <tr key={r.root_id}>
                <th scope="row"><span className="mono">{r.root_id}</span></th>
                <td className="mono">{cm2(r.usable_mm2)}</td>
                <td className="mono">{r.touched ? cm2(r.parts_mm2) : "–"}</td>
                <td className="mono">{r.touched ? cm2(r.kerf_mm2) : "–"}</td>
                <td className="mono">{r.touched ? cm2(r.remnant_mm2) : `${cm2(r.usable_mm2)} (whole piece)`}</td>
                <td className="mono">{r.touched ? cm2(r.ineligible_mm2) : "–"}</td>
                <td className="mono">{pct(r.utilization)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">Pieces cut in this plan</th>
              <td className="mono">{cm2(u.total.usable_mm2)}</td><td className="mono">{cm2(u.total.parts_mm2)}</td><td className="mono">{cm2(u.total.kerf_mm2)}</td>
              <td className="mono">{cm2(u.total.remnant_mm2)}</td><td className="mono">{cm2(u.total.ineligible_mm2)}</td><td className="mono">{pct(u.total.utilization)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <details className="method">
        <summary>How these numbers are calculated</summary>
        <ul>{UTILIZATION_METHOD.map((m) => <li key={m}>{m}</li>)}</ul>
      </details>
    </div>
  );
}
