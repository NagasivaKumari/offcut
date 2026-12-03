"use client";

import { Badge } from "@/components/ui/Badge";
import { EmptyState } from "@/components/ui/States";
import ScrapShape from "@/components/scraps/ScrapShape";
import type { RemnantList } from "@/lib/storage";

/** Saved remnants and the pieces that saved plans consumed, with their lineage. Read-only: records are never edited here. */
export default function RemnantLedger({ data }: { data: RemnantList }) {
  const cutBy = new Map(data.cuts.map((c) => [c.piece_id, c]));
  if (data.remnants.length === 0 && data.cuts.length === 0) {
    return <EmptyState icon="layers" title="No saved remnants yet" message="Plan production and save the plan to add remnants here. They then count as stock for the next plan." />;
  }
  return (
    <div className="stack">
      <ul className="remnant-gallery" aria-label="Saved remnants, drawn at true scale" data-testid="remnant-gallery">
        {[...data.remnants].sort((a, b) => a.saved_at.localeCompare(b.saved_at)).map((r) => {
          const cut = cutBy.get(r.id);
          return (
            <li key={r.id} className={`remnant-card ${cut ? "remnant-card--cut" : ""}`}>
              <ScrapShape label={`${r.id}: saved remnant`} scrap={{ length_mm: r.length_mm, width_mm: r.width_mm, outline_mm: r.outline_mm, holes_mm: [], damage_mm: r.excluded_regions_mm, flute_dir: r.flute_dir }} />
              <p><span className="mono">{r.id}</span></p>
              <p className="muted">from <span className="mono">{r.lineage.chain[r.lineage.chain.length - 1]}</span> by {r.lineage.produced_by}, cutting {r.plan.products.map((p) => p.label).join(", ")}</p>
              <p className="mono">{(r.usable_area_mm2 / 100).toFixed(1)} cm² usable</p>
              <p>{cut ? <Badge tone="accent">Cut in plan {cut.plan_id}</Badge> : <Badge tone="ok">Available as stock</Badge>} <Badge tone="warn">Derived, not measured</Badge></p>
            </li>
          );
        })}
      </ul>      <div className="table-wrap">
        <table className="table" data-testid="remnant-ledger">
          <caption className="sr-only">Saved remnants</caption>
          <thead><tr><th scope="col">Remnant</th><th scope="col">Lineage</th><th scope="col">Size</th><th scope="col">Status</th></tr></thead>
          <tbody>
            {data.remnants.map((r) => {
              const cut = cutBy.get(r.id);
              return (
                <tr key={r.id}>
                  <th scope="row"><span className="mono">{r.id}</span><br /><span className="muted">{r.category}, {r.thickness_mm} mm</span></th>
                  <td className="mono">
                    {r.lineage.root_scrap_id} → {[...r.lineage.chain, r.id].join(" → ")}<br />
                    <span className="muted">operations {r.lineage.operations.join(", ")}; plan {r.plan.plan_id}; saved {r.saved_at.slice(0, 16).replace("T", " ")} UTC</span>
                  </td>
                  <td className="mono">{r.length_mm} × {r.width_mm} mm, {(r.usable_area_mm2 / 100).toFixed(1)} cm²{r.flute_dir ? `, flutes along ${r.flute_dir}` : ""}<br /><Badge tone="warn">Derived, not measured</Badge></td>
                  <td>{cut ? <Badge tone="accent">Cut in plan {cut.plan_id}</Badge> : <Badge tone="ok">Available</Badge>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <details className="method">
        <summary>Cut ledger ({data.cuts.length} piece(s) consumed by saved plans)</summary>
        <ul>
          {data.cuts.map((c) => (
            <li key={c.piece_id}><span className="mono">{c.piece_id}</span> ({c.kind === "remnant" ? "saved remnant" : "scrap piece"} of {c.root_scrap_id}) was cut in plan <span className="mono">{c.plan_id}</span> for {c.products.join(", ")}.</li>
          ))}
        </ul>
      </details>
    </div>
  );
}
