import { Badge } from "@/components/ui/Badge";
import { Notice } from "@/components/ui/States";
import type { InventoryReport } from "@/lib/aiApi";
import { area, dims } from "@/lib/format";

/**
 * What Offcut knows and does not know about the chosen pieces, computed by the engine from the geometry it will verify against.
 * It is the same information the model is told. An unknown that blocks a piece says so; nothing is filled in.
 */
export default function InventoryReportPanel({ report }: { report: InventoryReport }) {
  return (
    <section className="stack" aria-label="Material constraints" data-testid="inventory-report">
      <h3 className="sub">Key material constraints</h3>
      <table className="table table--compact">
        <thead>
          <tr><th scope="col">Piece</th><th scope="col">Size</th><th scope="col">Usable area</th><th scope="col">Placeable area</th><th scope="col">Not known</th></tr>
        </thead>
        <tbody>
          {report.pieces.map((p) => (
            <tr key={p.id} data-testid="report-piece" data-usable={p.usable}>
              <th scope="row"><span className="code">{p.id}</span> <span className="muted small">{p.category.replace(/_/g, " ")}</span></th>
              <td className="mono">{dims(p.bbox_mm[0], p.bbox_mm[1], p.thickness_mm)}{p.quantity > 1 ? ` × ${p.quantity}` : ""}<br />
                <span className="muted small" data-testid="report-measurement" data-source={p.measurement.source}>
                  {p.measurement.source === "derived_from_cut_layout" ? "Derived from a cut layout, not measured" : "Typed by you"}
                </span></td>
              <td className="mono">{area(p.usable_area_mm2)}<br /><span className="muted small">{p.shape === "outline" ? `${p.outline_vertices}-point outline` : "rectangle"}, {p.excluded_regions} excluded</span></td>
              <td className="mono">{area(p.placeable_area_mm2)}</td>
              <td>
                {p.unknowns.length === 0 ? <span className="muted small">Nothing missing</span> : (
                  <ul className="bullets small">
                    {p.unknowns.map((u) => (
                      <li key={u.code}>{u.blocks ? <Badge tone="danger" icon="x">Blocks this piece</Badge> : <Badge tone="neutral" icon="info">Limits claims</Badge>} {u.message}</li>
                    ))}
                  </ul>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted small">
        Usable area is the real outline minus holes and damage, never the bounding box. Placeable area also removes the {report.edge_margin_mm} mm edge margin
        every part must keep. {report.standing_note}
      </p>
      <details data-testid="process-report">
        <summary>How the engine judges a design: {report.process.kind}</summary>
        <h4 className="sub">Assumed, not measured</h4>
        <ul className="bullets small">{report.process.assumed.map((a) => <li key={a}>{a}</li>)}</ul>
        <h4 className="sub">Not modelled, so never claimed</h4>
        <ul className="bullets small">{report.process.not_modelled.map((a) => <li key={a}>{a}</li>)}</ul>
      </details>
      {!report.can_discover && <Notice tone="warn" title="Nothing can be designed yet.">{report.blocked_reason}</Notice>}
    </section>
  );
}
