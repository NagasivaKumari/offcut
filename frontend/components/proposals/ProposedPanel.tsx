import ScrapShape from "@/components/scraps/ScrapShape";
import { VerdictBadge } from "@/components/ui/Badge";
import type { MaterialPayload, ProposalResult } from "@/lib/api";
import { dims } from "@/lib/format";
import { compiledForText, categoryText } from "@/lib/proposals/describe";
import { consideredMaterials, ringBox, type ProposedPart } from "@/lib/proposals/evidence";

const n = (x: number) => `${Number.isInteger(x) ? x : Number(x.toFixed(2))}`;

function MaterialItem({ m }: { m: MaterialPayload }) {
  return (
    <li className="shape-item">
      <span className="shape-item__art">
        <ScrapShape label={m.name} scrap={{ length_mm: m.length_mm, width_mm: m.width_mm, outline_mm: m.outline_mm ?? null, holes_mm: [], damage_mm: m.damaged_mm ?? [], flute_dir: m.flute_dir ?? null }} />
      </span>
      <span><strong>{m.name}</strong><br />
        <span className="mono small">{dims(m.length_mm, m.width_mm, m.thickness_mm)}{m.quantity > 1 ? ` × ${m.quantity}` : ""}</span><br />
        <span className="muted small">{categoryText(m.category)}{m.outline_mm ? ", irregular outline" : ""}{(m.damaged_mm?.length ?? 0) > 0 ? `, ${m.damaged_mm!.length} excluded region(s)` : ""}</span>
      </span>
    </li>
  );
}

/**
 * What was proposed (name, format, parts, thickness, stock class) and the material it was checked against, with each material's real
 * shape. Parts come from the proposal as submitted; when they are not available (an old saved check) the panel says so.
 */
export default function ProposedPanel({ r, parts, materials }: { r: ProposalResult; parts: readonly ProposedPart[]; materials: readonly MaterialPayload[] }) {
  const c = r.compatibility;
  const { usable, excluded } = c ? consideredMaterials(c.usable_material_ids, c.excluded_material_ids, materials) : { usable: [], excluded: [] };
  const thickness = r.design?.thickness_mm ?? r.compile_options?.thickness_mm ?? null;
  return (
    <section className="proposed" aria-label={`What ${r.name} proposes and what it was checked against`} data-testid="proposed-panel">
      <h4>What was proposed</h4>
      <dl className="spec spec--inline">
        {thickness !== null && <div><dt>Thickness</dt><dd className="mono">{n(thickness)} mm</dd></div>}
        {r.compile_options && <div><dt>Stock class</dt><dd>{compiledForText(r.compile_options)}</dd></div>}
        <div><dt>Parts</dt><dd className="mono">{parts.length > 0 ? `${parts.length} (${parts.reduce((s, p) => s + p.quantity, 0)} pieces)` : r.design ? String(r.design.part_count) : "not available"}</dd></div>
      </dl>
      {parts.length > 0 ? (
        <table className="table table--compact" data-testid="proposed-parts">
          <caption className="sr-only">Proposed parts</caption>
          <thead><tr><th scope="col">Part</th><th scope="col">Size (W × H)</th><th scope="col">Qty</th><th scope="col">Slots</th></tr></thead>
          <tbody>
            {parts.map((p) => {
              const b = ringBox(p.ring);
              return <tr key={p.id}><th scope="row"><span className="mono">{p.id}</span> <span className="muted">{p.label !== p.id ? p.label : ""}</span></th><td className="mono">{n(b.w)} × {n(b.h)} mm</td><td className="mono">{p.quantity}</td><td className="mono">{p.slots}</td></tr>;
            })}
          </tbody>
        </table>
      ) : (
        <p className="muted small">The parts of this proposal are not available here: the saved check keeps only the engine's answer for a proposal it rejected.</p>
      )}

      <h4>Material it was checked against</h4>
      {!c ? (
        <p className="muted small" data-testid="no-material-check">It did not reach the material check: it stopped at {r.failed_at === "schema" ? "the format check" : "the design compiler"}.</p>
      ) : (
        <>
          <p className="row"><VerdictBadge verdict={c.verdict} /> <span className="muted small">{c.summary}</span></p>
          {usable.length > 0 && <><p className="small"><strong>Could be used</strong> (right thickness and category for this proposal)</p><ul className="shape-list">{usable.map((m) => <MaterialItem key={m.id} m={m} />)}</ul></>}
          {excluded.length > 0 && <><p className="small"><strong>Not used</strong> (the engine excluded these; see the reasons above)</p><ul className="shape-list shape-list--excluded">{excluded.map((m) => <MaterialItem key={m.id} m={m} />)}</ul></>}
          {usable.length === 0 && excluded.length === 0 && <p className="muted small">The engine named no material.</p>}
        </>
      )}
    </section>
  );
}
