"use client";

import Link from "next/link";
import { Badge } from "@/components/ui/Badge";
import { EmptyState } from "@/components/ui/States";
import type { ProposalResult } from "@/lib/api";
import { productColour } from "./colours";

export const MAX_PRODUCTS = 4;

interface Props {
  /** Results that passed the compile and layout stages in the last proposal check. */
  candidates: ProposalResult[];
  selected: readonly number[];
  onToggle: (resultIndex: number) => void;
  disabled: boolean;
  checkedAgainst: string;
}

/** Verified proposals from the last check. The plan re-verifies every one of them on the server; this only chooses. */
export default function ProductPicker({ candidates, selected, onToggle, disabled, checkedAgainst }: Props) {
  if (candidates.length === 0) {
    return (
      <EmptyState icon="search" title="No verified proposal to plan"
        message="Check proposals first. Only a proposal that reached at least Layout verified can be planned."
        action={{ label: "Check proposals", href: "/proposals" }} />
    );
  }
  return (
    <div>
      <p className="muted">
        From your last proposal check, made against {checkedAgainst}. Choose 1 to {MAX_PRODUCTS}. The engine verifies each one again against the stock above
        before it plans anything, so a result shown here is not trusted.
      </p>
      <ul className="inventory-list" aria-label="Verified proposals">
        {candidates.map((r) => {
          const order = selected.indexOf(r.index);
          const on = order >= 0;
          return (
            <li key={r.index}>
              <label className="choice">
                <input type="checkbox" checked={on} disabled={disabled || (!on && selected.length >= MAX_PRODUCTS)} onChange={() => onToggle(r.index)}
                  aria-label={`Plan ${r.name}`} />
                <span>
                  <strong>{r.name}</strong>{" "}
                  <Badge tone="ok">{r.verification.label}</Badge>{" "}
                  {on && <Badge tone="accent">Product {order + 1}</Badge>}
                  {on && <span aria-hidden style={{ display: "inline-block", width: 12, height: 12, marginLeft: 6, background: productColour(order).fill, border: `2px solid ${productColour(order).stroke}` }} />}
                  <br />
                  <span className="mono muted">{r.schema} · {r.design?.part_count ?? "?"} parts · {r.design_id}</span>
                </span>
              </label>
            </li>
          );
        })}
      </ul>
      <p className="hint">
        Not listed: proposals that were rejected. <Link href="/proposals">See why on Check Proposals</Link>.
      </p>
    </div>
  );
}
