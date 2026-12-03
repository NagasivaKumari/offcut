"use client";

import { Badge } from "@/components/ui/Badge";
import { Notice } from "@/components/ui/States";
import Icon from "@/components/ui/Icon";
import type { DraftResult } from "@/lib/production/draft";
import type { CommitResult } from "@/lib/storage";

interface Props {
  draft: DraftResult;
  checkPassed: boolean;
  /** Why saving is not possible right now (stale stock, saved already), or null. */
  blockedReason: string | null;
  saving: boolean;
  outcome: CommitResult | { ok: false; code: "storage"; message: string; details: string[] } | null;
  onSave: () => void;
}

/** What saving would add to the inventory, and the button. Saving records a PLAN: it does not claim the material was cut. */
export default function SaveRemnantsPanel({ draft, checkPassed, blockedReason, saving, outcome, onSave }: Props) {
  const { remnants, cuts } = draft.draft;
  const nothing = cuts.length === 0;
  const refusal = !checkPassed ? "The independent plan check failed." : draft.problems.length ? draft.problems.join(" ") : blockedReason;
  const saved = outcome?.ok === true;
  return (
    <div className="stack">
      <p className="muted">
        Saving adds the leftover regions below to your inventory as new records and marks the pieces this plan consumes as cut. Your original scrap records are not
        edited or deleted. Remnant sizes are <strong>derived from the cut layout, not measured</strong>: cut the material and measure the real leftover before you rely on them.
      </p>
      {nothing ? (
        <Notice tone="neutral" title="Nothing to save.">No operation cut any stock in this plan.</Notice>
      ) : (
        <>
          <div className="table-wrap">
            <table className="table" data-testid="draft-remnants">
              <caption>{remnants.length} remnant(s) would be added; {cuts.length} piece(s) would be marked as cut</caption>
              <thead><tr><th scope="col">Remnant</th><th scope="col">Parent chain</th><th scope="col">Size</th><th scope="col">Usable area</th><th scope="col">Inherits</th></tr></thead>
              <tbody>
                {remnants.map((r) => (
                  <tr key={r.id}>
                    <th scope="row"><span className="mono">{r.id}</span><br /><Badge tone="warn">Derived, not measured</Badge></th>
                    <td className="mono">{[...r.lineage.chain, r.id].join(" → ")}<br /><span className="muted">via {r.lineage.operations.join(", ")}</span></td>
                    <td className="mono">{r.length_mm} × {r.width_mm} mm{r.outline_mm ? ", irregular" : ""}{r.excluded_regions_mm.length ? `, ${r.excluded_regions_mm.length} hole(s)` : ""}</td>
                    <td className="mono">{(r.usable_area_mm2 / 100).toFixed(1)} cm²</td>
                    <td className="mono">{r.category}, {r.thickness_mm} mm{r.flute_dir ? `, flutes along ${r.flute_dir}` : ""}</td>
                  </tr>
                ))}
                {remnants.length === 0 && <tr><td colSpan={5}>No usable remnant is left from this plan.</td></tr>}
              </tbody>
            </table>
          </div>
          <ul>
            {cuts.map((c) => <li key={c.piece_id}><span className="mono">{c.piece_id}</span> would be marked as cut by {c.products.join(", ")} ({c.operation_ids.join(", ")}).</li>)}
            {draft.notSaved.map((n) => <li key={n.id}><span className="mono">{n.id}</span> is left over ({(n.usable_area_mm2 / 100).toFixed(1)} cm²) but is not saved as stock: {n.reason}.</li>)}
          </ul>
        </>
      )}
      <div className="row">
        <button type="button" className="btn btn--primary" onClick={onSave} disabled={nothing || !!refusal || saving || saved}>
          <Icon name="plus" /> {saving ? "Saving…" : saved ? "Saved" : `Save ${remnants.length} remnant(s) and mark ${cuts.length} piece(s) as cut`}
        </button>
        {refusal && !nothing && <span className="muted" role="note">Not available: {refusal}</span>}
      </div>
      <div aria-live="polite">
        {outcome?.ok === true && (
          <Notice tone="ok" title="Saved.">
            {outcome.saved_remnants} remnant(s) added and {outcome.saved_cuts} piece(s) marked as cut. They now count as stock for the next plan, and the original scrap is not offered again.
          </Notice>
        )}
        {outcome && outcome.ok === false && (
          <Notice tone={outcome.code === "duplicate" ? "warn" : "danger"} title={outcome.code === "stale" ? "Nothing was saved: the inventory changed." : "Nothing was saved."}>
            {outcome.message}
            {outcome.details.length > 0 && <ul>{outcome.details.slice(0, 6).map((d) => <li key={d} className="mono">{d}</li>)}</ul>}
          </Notice>
        )}
      </div>
    </div>
  );
}
