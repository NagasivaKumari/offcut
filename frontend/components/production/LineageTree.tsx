"use client";

import { Badge } from "@/components/ui/Badge";
import type { AllocationResponse } from "@/lib/allocationApi";
import type { PlanningPiece } from "@/lib/production/inventory";
import { lineageForest, type LineageNode } from "@/lib/production/view";

function Node({ n, plan, sent }: { n: LineageNode; plan: AllocationResponse; sent: readonly PlanningPiece[] }) {
  const p = n.piece;
  const op = plan.operations.find((o) => o.piece_id === p.id);
  const product = op ? plan.products.find((x) => x.design_id === op.design_id)?.label : null;
  return (
    <li>
      <span className="mono">{p.id}</span>{" "}
      {p.parent_id === null ? (sent.find((s) => s.piece_id === p.id)?.kind === "remnant" ? <Badge tone="warn">Saved remnant (stock), derived not measured</Badge> : <Badge tone="neutral">Original piece</Badge>) : <Badge tone="warn">Derived, not measured</Badge>}{" "}
      {p.status === "consumed" && <Badge tone="accent">Cut by {p.consumed_by}{product ? `: ${product}` : ""}</Badge>}
      {p.status === "available" && p.parent_id !== null && <Badge tone="ok">Available remnant</Badge>}
      {p.status === "available" && p.parent_id === null && <Badge tone="ok">Unused</Badge>}
      {p.status === "ineligible" && <Badge tone="neutral">Not kept: {p.ineligible_reason}</Badge>}
      {p.parent_id !== null && <span className="mono muted"> from {p.parent_id} by {p.produced_by}, {(p.usable_area_mm2 / 100).toFixed(1)} cm² usable</span>}
      {n.children.length > 0 && <ul>{n.children.map((c) => <Node key={c.piece.id} n={c} plan={plan} sent={sent} />)}</ul>}
    </li>
  );
}

/** Parent-child relationships of every piece in the plan, from the pieces' own parent links. */
export default function LineageTree({ plan, sent = [] }: { plan: AllocationResponse; sent?: readonly PlanningPiece[] }) {
  const forest = lineageForest(plan);
  return <ul className="lineage" aria-label="Material lineage">{forest.map((n) => <Node key={n.piece.id} n={n} plan={plan} sent={sent} />)}</ul>;
}
