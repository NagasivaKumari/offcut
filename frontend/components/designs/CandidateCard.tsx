import { Badge } from "@/components/ui/Badge";
import Icon from "@/components/ui/Icon";
import type { AiCandidate, InventoryReport } from "@/lib/aiApi";
import type { AiProvenance, MaterialPayload, ProposalResult } from "@/lib/api";
import type { RemnantRecord } from "@/lib/storage/remnantTypes";
import ComponentSources from "@/components/proposals/ComponentSources";
import { candidateFacts, notChecked, whyRejected } from "@/lib/discovery/candidateFacts";
import { area, dims, percent } from "@/lib/format";
import { FAILED_AT_LABEL } from "@/components/proposals/ProposalReport";
import CandidatePreview from "./CandidatePreview";

const JOINTS_TEXT: Record<string, string> = {
  verified: "Each declared joint was checked on its own and passed.",
  failed: "A declared joint failed its check.",
  not_declared: "No joint is declared, so none was checked.",
  not_applicable: "Joints do not apply to this design.",
};

/** The material and cutting process the engine compiled this design for, in its own words. Null when the result lacks them. */
function materialLine(r: ProposalResult): string | null {
  const o = r.compile_options;
  if (!o || !o.category) return null;
  const proc = o.process ? `${o.process.kind} cut, ${o.process.slot_clearance_total_mm} mm total slot clearance (${o.process.slot_clearance_basis.replace(/_/g, " ")}, not measured)` : "cutting process not recorded";
  return `${o.category.replace(/_/g, " ")}, ${o.thickness_mm} mm; ${proc}`;
}

/**
 * One candidate of a discovery run. The model's words (problem, reasoning, assumptions, risks) are labelled as the model's and are
 * never used for a verdict. Everything under "Engine" comes from the engine's result for this proposal. A candidate is always an AI
 * proposal checked by the engine; it is never a registered template.
 */
export default function CandidateCard({ candidate, result, provenance, report, materials = [], remnants = [], onOpen, busy }: {
  candidate: AiCandidate;
  result: ProposalResult;
  provenance: AiProvenance;
  /** The engine's report on the chosen pieces, for the limits of the pieces this candidate uses. Null when not at hand. */
  report: InventoryReport | null;
  /** The pieces this run was checked on, for which pieces the product leaves unused. */
  materials?: readonly MaterialPayload[];
  /** Saved remnants, for the original scrap of a remnant the product is cut from. */
  remnants?: readonly RemnantRecord[];
  onOpen: (r: ProposalResult) => void;
  busy: boolean;
}) {
  const c = candidate.concept;
  const verified = result.status === "verified";
  const facts = candidateFacts(result);
  const placement = result.compatibility?.placement ?? null;
  const firstSheet = facts && placement ? placement.sheets.find((s) => s.parts_placed > 0) : undefined;
  const reasons = verified ? [] : whyRejected(result);
  const open = notChecked(result);
  const repeated = new Set(facts ? facts.sheets.filter((s, i) => facts.sheets.some((o, j) => j !== i && o.material_id === s.material_id)).map((s) => s.material_id) : []);
  const usedIds = new Set(facts?.sheets.map((s) => s.material_id) ?? []);
  const limits = (report?.pieces ?? []).filter((p) => usedIds.has(p.id)).flatMap((p) => p.unknowns.filter((u) => !u.blocks).map((u) => `${p.id}: ${u.message}`));
  const warnings = [...new Map(result.findings.filter((f) => f.severity === "warning").map((f) => [`${f.code}|${f.message}`, f])).values()].slice(0, 4);
  const material = materialLine(result);
  return (
    <article className="candidate" data-testid="candidate" data-status={result.status} aria-labelledby={`cand-${candidate.index}`}>
      <header className="candidate__head">
        <h3 id={`cand-${candidate.index}`}>{c.title}</h3>
        <span className="row">
          <Badge tone="accent" icon="search">{provenance.mode === "recorded" ? "AI proposal (recorded, not live)" : "AI proposal"}</Badge>
          <Badge tone={verified ? "ok" : "danger"} icon={verified ? "check" : "x"}>{result.verification.label}</Badge>
          <Badge tone="warn">Experimental</Badge>
          {candidate.duplicate_of && <Badge tone="neutral">Same design as concept {candidate.duplicate_of.of + 1}</Badge>}
        </span>
      </header>
      <section aria-label="The model's reasoning" className="stack">
        <p><strong>Problem it solves:</strong> {c.problem_solved}</p>
        <p><strong>Why this scrap:</strong> {c.why_this_scrap}</p>
        <p className="muted small">The model&apos;s own words ({provenance.model}). Offcut has not checked them; only the engine results below are checked.</p>
        {candidate.duplicate_of && <p className="warn-text small">It repeats an earlier concept: {candidate.duplicate_of.reason}.</p>}
      </section>
      {verified && facts && firstSheet && placement ? (
        <section aria-label="Engine" className="stack" data-testid="candidate-engine">
          {material && <p className="small" data-testid="candidate-material"><strong>Material and process:</strong> {material}</p>}
          <div className="candidate__art"><CandidatePreview sheet={firstSheet} parts={placement.placed} label={`${c.title} layout`} /></div>
          {facts.sheets.length > 1 && <p className="muted small">Showing piece 1 of {facts.sheets.length}; the others are in the full report.</p>}
          <table className="table table--compact" aria-label="Parts">
            <thead><tr><th scope="col">Part</th><th scope="col">Qty</th><th scope="col">Size</th></tr></thead>
            <tbody>
              {facts.parts.map((p) => (
                <tr key={p.part_id}><th scope="row">{p.label}</th><td className="mono">{p.quantity}</td><td className="mono">{dims(p.width_mm, p.height_mm)}</td></tr>
              ))}
            </tbody>
          </table>
          <ComponentSources product={c.title} stageLabel={result.verification.label} verified={verified} placement={placement}
            materials={materials} remnants={remnants} />
          {candidate.pieces && (
            <p className="small" data-testid="candidate-pieces">
              <strong>Pieces the model named:</strong> {candidate.pieces.declared.join(", ") || "none"}.
              {candidate.pieces.declared_not_used.length > 0 && <> Named but not used by the layout: {candidate.pieces.declared_not_used.join(", ")}.</>}
              {candidate.pieces.used_not_declared.length > 0 && <> Used by the layout but not named: {candidate.pieces.used_not_declared.join(", ")}.</>}
              {" "}Only the engine&apos;s layout decides which piece each part is cut from.
            </p>
          )}
          <p className="small" data-testid="candidate-supply">
            <strong>Cut from:</strong>{" "}
            {facts.sheets.map((s) => (repeated.has(s.material_id) ? `${s.material_id} (piece ${s.copy_number})` : s.material_id)).join(", ")}
          </p>
          <ul className="bullets small" data-testid="candidate-usage">
            {facts.sheets.map((s) => (
              <li key={s.sheet_index}>
                {s.material_id}: parts use {percent(s.utilization)} of its usable area ({area(s.part_area_mm2)}). Predicted leftover: about {area(s.leftover_mm2)} of usable material outside the parts, their clearance and the edge margin.
              </li>
            ))}
          </ul>
          <p className="small"><strong>Joints:</strong> {JOINTS_TEXT[result.joints?.status ?? "not_declared"] ?? "Not reported."}</p>
          {warnings.length > 0 && (
            <ul className="bullets small" data-testid="candidate-warnings" aria-label="Engine warnings">
              {warnings.map((f) => <li key={`${f.code}${f.message}`}><code className="code">{f.code}</code> {f.message}</li>)}
            </ul>
          )}
          {limits.length > 0 && (
            <details data-testid="candidate-limits">
              <summary>Limits of the pieces it uses ({limits.length})</summary>
              <ul className="bullets small">{limits.map((t) => <li key={t}>{t}</li>)}</ul>
            </details>
          )}
          <details className="not-checked">
            <summary>Not checked ({open.length})</summary>
            <ul>{open.map((t) => <li key={t}>{t}</li>)}</ul>
            <p className="muted small">Leftover is predicted from the planned layout and stays predicted until you measure the real remnant. Nothing has been built or tested; strength is never assessed.</p>
          </details>
          <div className="row">
            <button type="button" className="btn btn--primary btn--sm" onClick={() => onOpen(result)} disabled={busy}>
              <Icon name="grid" size={14} /> {busy ? "Opening…" : "Open parts, layout and cutting files"}
            </button>
          </div>
        </section>
      ) : (
        <section aria-label="Engine" className="stack" data-testid="candidate-engine">
          <p>
            <strong>Not accepted.</strong>{" "}
            {result.failed_at ? <>It stopped at the <em>{FAILED_AT_LABEL[result.failed_at]}</em> stage. </> : null}
            Nothing can be cut from it.
          </p>
          <ul className="bullets small" data-testid="candidate-reasons">
            {reasons.length === 0 && <li>The engine gave no specific reason.</li>}
            {reasons.map((f) => (
              <li key={`${f.code}${f.path}`}>
                <code className="code">{f.code}</code> {f.message}
                {f.measured !== null && f.limit !== null && <span className="mono"> (measured {f.measured}{f.unit ?? ""}, limit {f.limit}{f.unit ?? ""})</span>}
              </li>
            ))}
          </ul>
        </section>
      )}
      {(c.assumptions.length > 0 || c.risks.length > 0) && (
        <details>
          <summary>Assumptions and risks the model names ({c.assumptions.length + c.risks.length})</summary>
          {c.assumptions.length > 0 && <><h4 className="sub">Assumptions</h4><ul className="bullets small">{c.assumptions.map((a) => <li key={a}>{a}</li>)}</ul></>}
          {c.risks.length > 0 && <><h4 className="sub">Risks</h4><ul className="bullets small">{c.risks.map((a) => <li key={a}>{a}</li>)}</ul></>}
        </details>
      )}
    </article>
  );
}
