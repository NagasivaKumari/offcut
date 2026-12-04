"use client";

import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import Icon from "@/components/ui/Icon";
import type { AllocationResponse } from "@/lib/allocationApi";
import type { PlanningPiece } from "@/lib/production/inventory";
import { resultFacts } from "@/lib/production/story";
import { productColour } from "./colours";

const cm2 = (mm2: number) => `${(mm2 / 100).toFixed(1)} cm²`;

interface Props {
  plan: AllocationResponse;
  sent: readonly PlanningPiece[];
  planId: string;
  /** Ids of the remnants this plan would save, or has saved. */
  remnantIds: readonly string[];
  saved: boolean;
  stale: boolean;
  settingsOpen: boolean;
  onToggleSettings: () => void;
  onNext: () => void;
}

/**
 * The first thing shown after a plan: the plan id, a one-line status, and the next action. The five facts (material used, products
 * allocated, material remaining, whether the remnants are saved, how to reuse them) are behind a disclosure.
 * Warnings (failed check, time limit, stock changed) and the reuse action are never behind the disclosure.
 * The status chips repeat what PlanSummary reports in full below; they never soften it.
 */
export default function ResultHeader({ plan, sent, planId, remnantIds, saved, stale, settingsOpen, onToggleSettings, onNext }: Props) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const f = resultFacts(plan, sent);
  const s = plan.search;
  // the usable area (outline minus holes and damage) of the stock pieces this plan cuts; not the area the cut consumes
  const stockUsable = f.used.reduce((sum, u) => sum + u.usable_mm2, 0);
  let n = -1;

  return (
    <header className="result-head">
      <div className="result-head__top">
        <h2 id="sum-h" className="result-title" tabIndex={-1}>Plan <span className="mono">{planId}</span></h2>
      </div>

      <ul className="chips" aria-label="Plan status">
        <li>{plan.check.passed ? <Badge tone="ok" icon="check">Independent check passed</Badge> : <Badge tone="danger" icon="alert">Independent check FAILED</Badge>}</li>
        {stale && <li><Badge tone="danger" icon="alert">Stock changed since planning</Badge></li>}
        {s.stopped_by_time_limit && <li><Badge tone="warn" icon="alert">Time limit reached before every order was tried</Badge></li>}
        <li><Badge tone={f.allocated === f.products.length ? "ok" : "warn"}>{f.allocated} of {f.products.length} product(s) allocated</Badge></li>
        <li><Badge tone="warn">Heuristic · best of {s.orders_evaluated} order(s) tried{s.mode === "all_orders" ? ` of ${s.orders_possible}` : ""}, not proven optimal</Badge></li>
        <li>{saved ? <Badge tone="ok" icon="check">Remnants saved</Badge> : <Badge tone="neutral">Not saved yet</Badge>}</li>
      </ul>

      <p className="result-head__summary" data-testid="result-summary">
        {f.used.length > 0
          ? <>Stock cut: {f.used.length} piece(s), <span className="mono">{cm2(stockUsable)}</span> usable area</>
          : "Nothing was cut."}
        {" · "}
        {f.kept_count > 0
          ? <>Remnants kept: {f.kept_count}, <span className="mono">{cm2(f.kept_mm2)}</span> usable area, {saved ? "saved, derived not measured" : "predicted, not measured"}</>
          : "No remnant is kept as stock."}
      </p>

      <div className="row">
        {saved && !stale && (
          <button type="button" className="btn btn--primary btn--sm" onClick={onNext}>
            <Icon name="box" size={14} /> Plan the next product from the remnants
          </button>
        )}
        <button type="button" className="btn btn--secondary btn--sm" aria-expanded={settingsOpen} aria-controls="plan-settings" onClick={onToggleSettings}>
          <Icon name="settings" size={14} /> {settingsOpen ? "Hide plan settings" : "Change plan settings"}
        </button>
        <button type="button" className="btn btn--ghost btn--sm result-head__toggle" aria-expanded={detailsOpen} aria-controls="result-details"
          onClick={() => setDetailsOpen((o) => !o)}>
          <span className="result-head__chevron" aria-hidden><Icon name="arrowRight" size={14} /></span>
          {detailsOpen ? "Hide plan details" : "Show plan details"}
        </button>
      </div>

      <div id="result-details" hidden={!detailsOpen}>
        <dl className="facts">
          <div>
            <dt>Material used</dt>
            <dd>
              {f.used.length === 0 ? "Nothing was cut." : (
                <ul>{f.used.map((u) => (
                  <li key={u.piece_id}><span className="mono">{u.piece_id}</span> {u.label}<br />
                    <span className="muted">{u.kind === "remnant" ? "saved remnant, derived not measured" : "original scrap"} · {cm2(u.usable_mm2)} usable</span></li>
                ))}</ul>
              )}
              {f.uncut > 0 && <span className="muted small">{f.uncut} other stock piece(s) were not cut.</span>}
            </dd>
          </div>
          <div>
            <dt>Products allocated</dt>
            <dd>
              <ul>{f.products.map((p) => {
                const i = p.allocated ? (n += 1) : -1;
                return (
                  <li key={p.index}>
                    {p.allocated && <span className="swatch" aria-hidden style={{ background: productColour(i).fill, borderColor: productColour(i).stroke }} />} <strong>{p.label}</strong><br />
                    {p.allocated ? <span className="muted">{p.parts_placed} parts · {p.verification.label}</span> : <span className="warn-text">Not allocated: {p.reason}</span>}
                  </li>
                );
              })}</ul>
            </dd>
          </div>
          <div>
            <dt>Material remaining</dt>
            <dd>
              {f.kept_count > 0 ? <><strong className="mono">{cm2(f.kept_mm2)}</strong> in {f.kept_count} remnant region(s)</> : "No remnant is kept as stock."}<br />
              <span className="muted">{saved ? "Saved; shapes derived from the cut layout, not measured." : "Predicted from the cut layout, not measured."}</span>
              {f.dropped_mm2 > 0 && <><br /><span className="muted small">Plus {cm2(f.dropped_mm2)} too small or too complex to keep.</span></>}
            </dd>
          </div>
          <div>
            <dt>Remnant saved?</dt>
            <dd>
              {saved ? <Badge tone="ok" icon="check">Remnants saved</Badge> : <Badge tone="neutral">Not saved yet</Badge>}<br />
              {saved
                ? <span className="muted">{remnantIds.map((id) => <span key={id} className="mono">{id} </span>)}now in your inventory, and the cut piece is marked as cut.</span>
                : <span className="muted">Nothing is changed until you save below. Saving records this plan; it does not claim the material was cut.</span>}
            </dd>
          </div>
          <div>
            <dt>Reuse</dt>
            <dd>
              {saved && !stale
                ? <span className="muted">The saved remnant is stock now. Use &ldquo;Plan the next product from the remnants&rdquo; above.</span>
                : <span className="muted">Save the remnants and they become stock for the next plan, with this plan recorded as their parent.</span>}
            </dd>
          </div>
        </dl>
      </div>
    </header>
  );
}
