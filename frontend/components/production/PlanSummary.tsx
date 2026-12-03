"use client";

import { Badge } from "@/components/ui/Badge";
import { Notice } from "@/components/ui/States";
import type { AllocationResponse } from "@/lib/allocationApi";
import type { PlanningPiece } from "@/lib/production/inventory";
import { productColour } from "./colours";

/** The honest summary: what was searched, what was chosen, what the independent check said, and which stock supplies each product. */
export default function PlanSummary({ plan, sent }: { plan: AllocationResponse; sent: readonly PlanningPiece[] }) {
  const s = plan.search;
  const label = (id: string) => sent.find((p) => p.piece_id === id)?.label ?? id;
  const allocatedCount = plan.products.filter((p) => p.allocated).length;
  const rootOf = (id: string) => {
    let cur = plan.pieces.find((p) => p.id === id);
    while (cur && cur.parent_id !== null) cur = plan.pieces.find((p) => p.id === cur!.parent_id);
    return cur?.id ?? id;
  };
  return (
    <div className="stack">
      {plan.check.passed ? (
        <Notice tone="ok" title="The independent plan check passed.">
          {plan.check.checks}. It recomputed from the plan's coordinates that no material is used twice, every part lies inside real material
          with its margin and clearance, and every remnant is real leftover. It does not say the object can be assembled or will hold anything.
        </Notice>
      ) : (
        <Notice tone="danger" title="The independent plan check FAILED. Nothing from this plan can be cut or saved.">
          <ul>{plan.check.violations.map((v) => <li key={v}>{v}</li>)}</ul>
        </Notice>
      )}

      <div data-testid="search-summary" className="panel panel--flat">
        <p>
          <Badge tone="warn">Heuristic result</Badge>{" "}
          <strong>Best among the {s.orders_evaluated} order(s) evaluated</strong>
          {s.mode === "all_orders" ? ` of ${s.orders_possible} possible` : " (you asked for only the order you chose)"}. It is not proven optimal.
        </p>
        <ul>
          <li>Search time limit: {s.max_seconds} s. {s.stopped_by_time_limit ? <strong>The limit stopped the search before every order was tried.</strong> : "The limit was not reached."} Took {s.seconds} s.</li>
          <li>Objective: {s.objective}.</li>
          <li>Each order places the products one after another with a first-fit placer. Other placements of the same parts are not tried.</li>
        </ul>
        <div className="table-wrap">
          <table className="table">
            <caption className="sr-only">Orders evaluated</caption>
            <thead><tr><th scope="col">Order</th><th scope="col">Products allocated</th><th scope="col">Eligible remnant area</th><th scope="col">Chosen</th></tr></thead>
            <tbody>
              {plan.orders_evaluated.map((o) => (
                <tr key={o.order.join(">")}>
                  <td>{o.order.join(" → ")}</td><td className="mono">{o.products_allocated} of {plan.products.length}</td>
                  <td className="mono">{(o.eligible_remnant_area_mm2 / 100).toFixed(1)} cm²</td><td>{o.chosen ? <Badge tone="accent">Chosen</Badge> : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="table-wrap">
        <table className="table" data-testid="product-sources">
          <caption className="sr-only">Which stock supplies each product</caption>
          <thead><tr><th scope="col">Product</th><th scope="col">Verification (engine)</th><th scope="col">Plan</th><th scope="col">Cut from</th></tr></thead>
          <tbody>
            {plan.products.map((p) => {
              const n = plan.products.filter((x, i) => x.allocated && i <= plan.products.indexOf(p)).length - 1;
              return (
                <tr key={p.index}>
                  <th scope="row">
                    {p.allocated && <span aria-hidden className="swatch" style={{ background: productColour(n).fill, borderColor: productColour(n).stroke }} />} {p.label}
                  </th>
                  <td><Badge tone={p.verification.status === "verified" ? "ok" : "danger"}>{p.verification.label}</Badge></td>
                  <td>{p.allocated ? <Badge tone="ok">Allocated, {p.parts_placed} parts</Badge> : <><Badge tone="danger">Not allocated</Badge> <span className="muted">{p.reason}</span></>}</td>
                  <td>
                    {p.allocated ? p.piece_ids.map((id) => {
                      const op = plan.operations.find((o) => o.piece_id === id && o.design_id === p.design_id);
                      const root = rootOf(id);
                      const src = sent.find((s) => s.piece_id === root);
                      return <div key={id}><span className="mono">{id}</span>{id !== root ? <> (remnant of <span className="mono">{root}</span>, derived in this plan)</> : src?.kind === "remnant" ? <> (saved remnant, derived from scrap <span className="mono">{src.root_scrap_id}</span>)</> : <> ({label(id)})</>} {op ? <span className="muted">by {op.id}</span> : null}</div>;
                    }) : "–"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {allocatedCount === 0 && <Notice tone="warn" title="Nothing was allocated.">No product could be placed on the stock you chose. Your stock is untouched.</Notice>}
    </div>
  );
}
