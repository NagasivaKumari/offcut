"use client";

import { useState } from "react";
import { Notice } from "@/components/ui/States";
import Icon from "@/components/ui/Icon";
import { ApiError } from "@/lib/api";
import { getAllocationSheet, type AllocationResponse, type AllocProduct } from "@/lib/allocationApi";
import { slug } from "@/lib/production/view";

type State = { status: "idle" } | { status: "busy" } | { status: "done"; file: string } | { status: "error"; message: string };

export function sheetFileName(planId: string, product: string, pieceId: string, sheet: number): string {
  return `offcut_${planId}_${slug(product)}_on-${slug(pieceId, 60)}_sheet${sheet}.svg`;
}

function download(name: string, svg: string): void {
  const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/**
 * Cutting sheets for allocated products, one per piece of stock. Each is requested from the engine, which answers only for a
 * complete, validated layout. Nothing is offered when the independent plan check failed, when a product was not allocated,
 * or when the plan is out of date. The file name states the plan, the product and the piece it is cut from.
 */
export default function FabricationPanel({ plan, planId, blockedReason }: { plan: AllocationResponse; planId: string; blockedReason: string | null }) {
  const [state, setState] = useState<Record<string, State>>({});
  const blocked = blockedReason ?? (plan.check.passed ? null : "The independent plan check failed.");

  async function get(p: AllocProduct, i: number) {
    if (!p.sheet_request) return;
    const key = `${p.index}:${i}`;
    setState((s) => ({ ...s, [key]: { status: "busy" } }));
    try {
      const svg = await getAllocationSheet(p.sheet_request, i);
      if (!svg.includes("<svg") || !svg.includes("data-units=\"mm\"")) throw new ApiError("The engine returned something that is not a cutting sheet.", 200);
      const file = sheetFileName(planId, p.label, p.piece_ids[i], i + 1);
      download(file, svg);
      setState((s) => ({ ...s, [key]: { status: "done", file } }));
    } catch (e) {
      const message = e instanceof ApiError ? (e.status === 409 ? "The engine refused: this layout is not complete and validated, so no cutting sheet was made." : e.message) : "The cutting sheet could not be made.";
      setState((s) => ({ ...s, [key]: { status: "error", message } }));
    }
  }

  return (
    <div className="stack">
      {blocked && <Notice tone="danger" title="No cutting sheets can be downloaded.">{blocked}</Notice>}
      {plan.products.map((p) => (
        <section key={p.index} aria-label={`Cutting sheets for ${p.label}`} className="panel panel--flat">
          <h4 className="panel__title">{p.label}</h4>
          {!p.allocated && <p className="muted">Not allocated, so there is no cutting sheet. {p.reason}</p>}
          {p.allocated && p.piece_ids.map((id, i) => {
            const key = `${p.index}:${i}`;
            const st = state[key] ?? { status: "idle" as const };
            const op = plan.operations.find((o) => o.piece_id === id && o.design_id === p.design_id);
            return (
              <div key={id} className="row">
                <button type="button" className="btn btn--secondary" disabled={!!blocked || st.status === "busy"} onClick={() => get(p, i)}>
                  <Icon name="download" /> {st.status === "busy" ? "Making the sheet…" : `Cutting sheet (SVG): ${p.label} on ${id}`}
                </button>
                <span className="muted">
                  Cuts {op?.part_instances.length ?? 0} part(s) from piece <span className="mono">{id}</span> in operation {op?.id}, plan <span className="mono">{planId}</span>.
                  Full scale in millimetres. Print at 100% and check the 50 mm line.
                </span>
                {st.status === "done" && <span role="status" className="mono">Downloaded {st.file}</span>}
                {st.status === "error" && <span role="alert" className="field__error">{st.message}</span>}
              </div>
            );
          })}
        </section>
      ))}
      <p className="hint">Experimental prototype: physical performance has not been tested. Remnant sizes are derived from the layout, not measured.</p>
    </div>
  );
}
