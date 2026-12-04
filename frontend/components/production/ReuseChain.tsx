"use client";

import { useId, useLayoutEffect, useRef, useState } from "react";
import { Badge } from "@/components/ui/Badge";
import Icon from "@/components/ui/Icon";
import type { AllocPiece, AllocationResponse } from "@/lib/allocationApi";
import { dims } from "@/lib/format";
import { chainSteps, type ChainStep } from "@/lib/production/chain";
import type { PlanningPiece } from "@/lib/production/inventory";
import { productColour } from "./colours";

const cm2 = (mm2: number) => `${(mm2 / 100).toFixed(1)} cm²`;

/** The engine's length x width of a piece. For a polygon those are its bounding box (allocation.py), so it is labelled as one. */
export function pieceSize(p: Pick<AllocPiece, "length_mm" | "width_mm" | "outline_mm">): string {
  return `${dims(p.length_mm, p.width_mm)}${p.outline_mm ? " bounding box" : ""}`;
}

/** A horizontal strip of steps. The scroll hint is shown only while the strip is wider than its container. */
function Filmstrip({ label, children }: { label: string; children: React.ReactNode }) {
  const ref = useRef<HTMLOListElement>(null);
  const [overflows, setOverflows] = useState(false);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => setOverflows(el.scrollWidth > el.clientWidth + 1);
    measure();
    window.addEventListener("resize", measure);
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    ro?.observe(el);
    return () => { window.removeEventListener("resize", measure); ro?.disconnect(); };
  }, []);
  return (
    <div className="chain-filmstrip">
      <ol ref={ref} className="chain-filmstrip__list" aria-label={label}>{children}</ol>
      {overflows && (
        <p className="chain-filmstrip__scroll-hint" data-testid="chain-scroll-hint">
          Scroll sideways for more steps <Icon name="arrowRight" size={14} />
        </p>
      )}
    </div>
  );
}

function StepOriginBadge({ step }: { step: ChainStep }) {
  if (step.origin === "original") return <Badge tone="neutral">Original stock</Badge>;
  if (step.origin === "saved_remnant") return <Badge tone="warn">Saved remnant · derived, not measured</Badge>;
  return <Badge tone="warn">Predicted remnant · derived, not measured</Badge>;
}

function StepDrawing({ step, uid }: { step: ChainStep; uid: string }) {
  const c = step.colour_index >= 0 ? productColour(step.colour_index) : null;
  const available = step.outputs.filter((o) => o.state === "available").length;
  return (
    <svg viewBox={step.viewBox} preserveAspectRatio="xMidYMid meet" className="chain-step__svg" role="img"
      aria-label={`Step ${step.position}, ${step.piece.id}: ${step.parts.length} part(s) cut${step.product_label ? ` for ${step.product_label}` : ""}, ${available} remnant region(s) left`}>
      <defs>
        <pattern id={`${uid}-dmg`} width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">
          <rect width="5" height="5" fill="#fdecea" /><line x1="0" y1="0" x2="0" y2="5" stroke="#b42318" strokeWidth="1.2" />
        </pattern>
      </defs>
      <path d={step.ghost.path} fill="#faf8f3" stroke="#c7c2b7" strokeWidth={1} strokeDasharray="4 3" vectorEffect="non-scaling-stroke" fillRule="evenodd" />
      <path d={step.stock.path} fill="#f3e6d0" stroke="#a07a40" strokeWidth={1.2} vectorEffect="non-scaling-stroke" fillRule="evenodd"><title>{step.stock.title}</title></path>
      {step.outputs.map((o) => (
        <path key={o.piece.id} d={o.path} fillRule="evenodd" vectorEffect="non-scaling-stroke"
          fill={o.state === "ineligible" ? "#d8d5cd" : "#cfe9d7"} stroke={o.state === "ineligible" ? "#8b867b" : "#1c7a43"}
          strokeWidth={1.4} strokeDasharray={o.state === "next_cut" ? "6 3" : undefined} data-testid="chain-output" data-state={o.state}>
          <title>{o.title}</title>
        </path>
      ))}
      {step.excluded.map((s, i) => (
        <path key={i} d={s.path} fill={`url(#${uid}-dmg)`} stroke="#b42318" strokeWidth={1} vectorEffect="non-scaling-stroke"><title>{s.title}</title></path>
      ))}
      {c && step.parts.map((p) => (
        <path key={p.instance_id} d={p.path} fill={c.fill} stroke={c.stroke} strokeWidth={1.6} vectorEffect="non-scaling-stroke" fillRule="evenodd" data-testid="chain-part">
          <title>{p.title}</title>
        </path>
      ))}
    </svg>
  );
}

function Step({ step, last }: { step: ChainStep; last: boolean }) {
  const uid = useId().replace(/:/g, "");
  const kept = step.outputs.filter((o) => o.state !== "ineligible");
  const dropped = step.outputs.filter((o) => o.state === "ineligible");
  return (
    <li className="chain-step" data-testid="chain-step">
      <div className="chain-step__head">
        <span className="chain-step__num" aria-hidden>{step.position}</span>
        <div>
          <strong className="mono">{step.piece.id}</strong>
          <div><StepOriginBadge step={step} /></div>
          <div className="chain-step__size mono" data-testid="chain-step-size">{pieceSize(step.piece)}</div>
        </div>
      </div>
      <StepDrawing step={step} uid={uid} />
      <p className="chain-step__what">
        {step.operation && step.product_label ? (
          <>
            <span className="swatch" style={{ background: productColour(step.colour_index).fill, borderColor: productColour(step.colour_index).stroke }} aria-hidden />{" "}
            <strong>{step.product_label}</strong> <span className="muted">· {step.parts.length} part(s) · {step.operation.id}</span>
          </>
        ) : (
          <span className="muted">Not cut in this plan. All of it stays available.</span>
        )}
      </p>
      {kept.length > 0 && (
        <ul className="chain-step__out">
          {kept.map((o) => (
            <li key={o.piece.id}>
              <span className="mono">{o.piece.id}</span>{" "}
              {o.state === "next_cut" ? <Badge tone="accent">Cut in step {step.position + 1}</Badge> : <Badge tone="ok">Remnant, available</Badge>}{" "}
              <span className="muted">{cm2(o.piece.usable_area_mm2)} usable · <span className="mono" data-testid="chain-output-size">{pieceSize(o.piece)}</span></span>
            </li>
          ))}
        </ul>
      )}
      {dropped.length > 0 && <p className="chain-step__note muted">{dropped.length} leftover region(s) are too small or too complex to keep as stock.</p>}
      {step.excluded.length > 0 && <p className="chain-step__note muted">{step.excluded.length} excluded region(s): damage, a hole, or material already cut.</p>}
      {!last && kept.some((o) => o.state === "next_cut") && (
        <>
          {/* CSS shows one of these: the across arrow when steps sit side by side, the down arrow when they stack */}
          <span className="chain-step__arrow chain-step__arrow--across" data-testid="chain-next-across" aria-hidden>→</span>
          <span className="chain-step__arrow chain-step__arrow--down" data-testid="chain-next-down" aria-hidden>↓</span>
        </>
      )}
    </li>
  );
}

/**
 * The reuse chain of this plan: each piece that is cut, in order, drawn at true scale in the original piece's frame, with the
 * remnant it leaves and the next cut on that remnant. Heuristic result; remnant shapes are derived from the cut layout, not measured.
 */
export default function ReuseChain({ plan, sent = [] }: { plan: AllocationResponse; sent?: readonly PlanningPiece[] }) {
  const saved = new Set(sent.filter((s) => s.kind === "remnant").map((s) => s.piece_id));
  const steps = chainSteps(plan, saved);
  const roots = [...new Set(steps.map((s) => s.root_id))];
  const cutSteps = steps.filter((s) => s.operation).length;
  const reuseInPlan = steps.some((s) => s.origin !== "original");
  return (
    <div className="stack" data-testid="reuse-chain">
      <ul className="chain-legend" aria-label="Reuse chain legend">
        <li><span className="swatch swatch--stock" aria-hidden /> Stock being cut (cutting clearance shows as the visible brown)</li>
        <li><span className="swatch swatch--remnant" aria-hidden /> Remnant, usable (derived, not measured)</li>
        <li><span className="swatch swatch--next" aria-hidden /> Remnant cut again in the next step</li>
        <li><span className="swatch swatch--excluded" aria-hidden /> Damage, hole or earlier cut</li>
      </ul>
      {roots.map((rootId) => {
        const own = steps.filter((s) => s.root_id === rootId);
        const uncut = own.filter((s) => !s.operation);
        const cut = own.filter((s) => s.operation);
        return (
          <section key={rootId} aria-label={`Chain from ${rootId}`}>
            {roots.length > 1 && <h3 className="chain-root">From <span className="mono">{rootId}</span></h3>}
            {cut.length > 0 && (
              <Filmstrip label={`Reuse chain from ${rootId}`}>
                {cut.map((s, i) => <Step key={s.key} step={s} last={i === cut.length - 1} />)}
              </Filmstrip>
            )}
            {/* stock sent to the engine and not cut: listed, not drawn as a step, so the chain shows only what is cut */}
            {uncut.length > 0 && (
              <div className="uncut-stock">
                <h4 className="uncut-stock__title">Not cut in this plan</h4>
                <ul className="uncut-stock__list" aria-label={`Stock from ${rootId} not cut in this plan`}>
                  {uncut.map((s) => (
                    <li key={s.key} className="uncut-stock__item" data-testid="uncut-stock">
                      <span className="mono">{s.piece.id}</span>
                      <span className="mono muted">{pieceSize(s.piece)}</span>
                      <span className="muted">all of it stays available</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </section>
        );
      })}
      {!reuseInPlan && cutSteps > 0 && !steps.some((s) => s.outputs.some((o) => o.state === "next_cut")) && (
        <p className="muted small">
          This plan cuts each piece once. Saving the plan keeps the available remnants as stock, so the next plan can cut another product from them.
        </p>
      )}
    </div>
  );
}
