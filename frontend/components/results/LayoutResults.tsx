import LayoutCanvas from "@/components/geometry/LayoutCanvas";
import PartsDrawing from "@/components/geometry/PartsDrawing";
import { Badge } from "@/components/ui/Badge";
import Icon from "@/components/ui/Icon";
import { Notice } from "@/components/ui/States";
import { placementStatus, type PartGeometry, type Placement } from "@/lib/api";
import { area, dims, plural } from "@/lib/format";

export default function LayoutResults({ placement, designParts }: { placement: Placement; designParts?: PartGeometry[] }) {
  const used = placement.sheets.filter((s) => s.parts_placed > 0);
  const unusedSheets = placement.sheets.length - used.length;
  const violated = new Set(
    placement.placed.filter((p) => placement.validation.violations.some((v) => v.includes(p.instance_id))).map((p) => p.instance_id),
  );
  const unplacedParts = (designParts ?? []).filter((p) => placement.unplaced.includes(p.instance_id));
  const partArea = used.reduce((n, s) => n + s.part_area_mm2, 0);
  const sheetArea = used.reduce((n, s) => n + s.width_mm * s.height_mm, 0);
  const total = placement.placed.length + placement.unplaced.length;
  const status = placementStatus(placement);

  return (
    <div className="layout-results" data-testid="layout-results">
      <div className="stat-strip">
        <div><span>Parts placed</span><strong data-testid="parts-placed">{placement.placed.length} of {total}</strong></div>
        <div><span>Pieces used</span><strong>{used.length}</strong></div>
        <div><span>Part area</span><strong>{area(partArea)}</strong></div>
        <div><span>Left over on used pieces</span><strong>{area(sheetArea - partArea)}</strong></div>
        <div>
          <span>Independent validation</span>
          <strong data-testid="layout-status" aria-live="polite">
            {status === "complete" && <Badge tone="ok" icon="check">Passed</Badge>}
            {status === "incomplete" && <Badge tone="warn" icon="alert">Incomplete</Badge>}
            {status === "invalid" && <Badge tone="danger" icon="x">Failed</Badge>}
          </strong>
        </div>
      </div>

      {status === "invalid" && (
        <Notice tone="danger" title="Independent validation found problems. This layout must not be cut.">
          <ul>{placement.validation.violations.map((v) => <li key={v}>{v}</li>)}</ul>
        </Notice>
      )}
      {status === "incomplete" && (
        <Notice tone="warn" title={`Not ready to cut: ${placement.placed.length} of ${total} parts placed.`}>
          The placed parts passed the geometry checks, but the design cannot be built until every part fits.
        </Notice>
      )}

      {used.length === 0 ? (
        <Notice tone="warn">No part fits on the selected material, so there is no layout to show.</Notice>
      ) : (
        <div className="sheets">
          {used.map((s) => (
            <section key={s.index} className="sheet-card" aria-label={`Sheet ${s.index + 1}`}>
              <header>
                <strong>Sheet {s.index + 1}</strong>
                <span className="muted">
                  {s.material_name}{s.copy_number > 1 && ` (piece ${s.copy_number})`} · {dims(s.width_mm, s.height_mm, s.thickness_mm)}
                </span>
              </header>
              <LayoutCanvas placement={placement} sheet={s} violated={violated} />
            </section>
          ))}
        </div>
      )}

      <div className="legend" aria-label="Legend">
        <span><i className="sw sw--sheet" />Material boundary</span>
        <span><i className="sw sw--free" />Unused material</span>
        <span><i className="sw sw--margin" />Edge margin ({placement.edge_margin_mm} mm)</span>
        <span><i className="sw sw--part" />Part outline (cut line)</span>
        <span><i className="sw sw--slot" />Slot</span>
        <span><i className="sw sw--clear" />Cutting clearance ({placement.clearance_mm} mm)</span>
      </div>

      {placement.unplaced.length > 0 && (
        <section className="unplaced" aria-labelledby="unplaced-title" data-testid="unplaced">
          <h4 id="unplaced-title"><Icon name="alert" size={16} /> Did not fit: {placement.unplaced.join(", ")}</h4>
          <p className="muted">
            These parts did not fit on the remaining material with the current clearance and margins.
            Add a larger piece, select another scrap, or reduce the clearance if your cutting method allows it.
          </p>
          {unplacedParts.length > 0 && <div className="unplaced__drawing"><PartsDrawing parts={unplacedParts} dashed /></div>}
        </section>
      )}

      {unusedSheets > 0 && <p className="muted small">{plural(unusedSheets, "selected piece")} not needed for this layout.</p>}

      <details className="method">
        <summary>Method and validation checks</summary>
        <p>{placement.method}</p>
        <ul className="checks">
          {placement.validation.checks.map((c) => (
            <li key={c.id} className={c.passed ? "is-pass" : "is-fail"}>
              <Icon name={c.passed ? "check" : "x"} size={14} />
              <span><strong>{c.passed ? "Passed" : "Failed"}: {c.label}.</strong> {c.detail}</span>
            </li>
          ))}
        </ul>
        <p>{placement.disclaimer}</p>
      </details>
    </div>
  );
}
