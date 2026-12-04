import { Badge } from "@/components/ui/Badge";
import type { MaterialPayload, Placement } from "@/lib/api";
import { componentMap, type SourceKind } from "@/lib/discovery/componentMap";
import { area } from "@/lib/format";
import type { RemnantRecord } from "@/lib/storage/remnantTypes";

const KIND_LABEL: Record<SourceKind, string> = {
  scrap_piece: "Original scrap",
  remnant: "Saved remnant (derived from a cut layout, not measured)",
  material: "Material",
};

function Source({ id, kind, root }: { id: string; kind: SourceKind; root: string | null }) {
  return (
    <>
      <span className="mono">{id}</span>
      <br />
      <span className="muted small">{KIND_LABEL[kind]}{kind === "remnant" ? (root ? ` · from ${root}` : " · lineage not available here") : ""}</span>
    </>
  );
}

/**
 * Which piece every component of a product is cut from, where it sits, and what the independent validator found, read only from
 * the engine's validated placement. Also the pieces that contribute nothing and the leftover the layout predicts on each piece.
 */
export default function ComponentSources({ product, stageLabel, verified, placement, materials, remnants = [] }: {
  product: string;
  /** The product's verification label, from its stage. Rows never get a status of their own. */
  stageLabel: string;
  verified: boolean;
  placement: Placement;
  materials: readonly MaterialPayload[];
  remnants?: readonly RemnantRecord[];
}) {
  const map = componentMap(placement, materials, remnants);
  const sourceCheck = map.checks.find((c) => c.id === "SOURCE_MATCH");
  return (
    <section className="stack" aria-label={`Components of ${product} and their source pieces`} data-testid="component-sources">
      <p className="small" data-testid="component-product">
        <strong>{product}</strong> <Badge tone={verified ? "ok" : "danger"} icon={verified ? "check" : "x"}>{stageLabel}</Badge>{" "}
        <span className="muted">This is the stage of the whole product; components have no stage of their own.</span>
      </p>
      <div className="table-wrap">
        <table className="table table--compact" data-testid="component-table">
          <caption className="sr-only">{product}: component, source piece and placement</caption>
          <thead>
            <tr><th scope="col">Component</th><th scope="col">Source piece</th><th scope="col">Placement on the piece</th></tr>
          </thead>
          <tbody>
            {map.rows.map((r) => (
              <tr key={r.instance_id} data-testid="component-row" data-source={r.source_id}>
                <th scope="row">{r.label}<br /><span className="mono small">{r.instance_id}</span></th>
                <td><Source id={r.source_id} kind={r.source_kind} root={r.root_scrap_id} /></td>
                <td className="mono small">x {r.x_mm.toFixed(1)}, y {r.y_mm.toFixed(1)} mm, {r.rotation_deg}°</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small" data-testid="component-checks">
        Checked independently from these coordinates: {map.checks.map((c) => `${c.label} (${c.passed ? "passed" : "failed"})`).join("; ")}.
        {sourceCheck ? "" : " No part names its source pieces, so the engine chose them."}
      </p>
      <h4 className="sub">Pieces this product uses</h4>
      <ul className="bullets small" data-testid="component-used">
        {map.used.map((u) => (
          <li key={`${u.material_id}:${u.copy_number}`}>
            <Source id={u.material_id} kind={u.kind} root={u.root_scrap_id} />: {u.parts} part(s), {area(u.part_area_mm2)} of parts.
            Predicted leftover {area(u.leftover_mm2)} in {u.leftover_regions} region(s), from the planned layout, not measured.
          </li>
        ))}
      </ul>
      {map.unused.length > 0 && (
        <>
          <h4 className="sub">Pieces in this check that it does not use</h4>
          <ul className="bullets small" data-testid="component-unused">
            {map.unused.map((u) => <li key={u.id}><Source id={u.id} kind={u.kind} root={u.root_scrap_id} /></li>)}
          </ul>
        </>
      )}
    </section>
  );
}
