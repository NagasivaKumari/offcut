"use client";

import { useId } from "react";
import type { AllocationResponse } from "@/lib/allocationApi";
import type { PlanningPiece } from "@/lib/production/inventory";
import { rootViews } from "@/lib/production/view";
import { productColour } from "./colours";

/**
 * The manufacturing plan, drawn from the engine's polygons only: each original piece with its real outline and damage, the parts
 * cut from it (coloured by product), the leftover regions that stay usable, and what is not available (consumed by cuts and
 * their clearance). Remnants are drawn with their real outlines and holes. Millimetres, y up.
 */
export default function PlanGeometry({ plan, sent = [] }: { plan: AllocationResponse; sent?: readonly PlanningPiece[] }) {
  const uid = useId().replace(/:/g, "");
  const views = rootViews(plan);
  const labelOf = (designId: string) => plan.products.find((p) => p.design_id === designId)?.label ?? designId;
  const indexOf = (designId: string) => Math.max(0, plan.products.filter((p) => p.allocated).findIndex((p) => p.design_id === designId));
  return (
    <div className="stack">
      <ul className="plan-legend" aria-label="Legend">
        <li><span className="swatch swatch--unavailable" aria-hidden /> Consumed by cuts and their clearance, or outside the piece</li>
        <li><span className="swatch swatch--remnant" aria-hidden /> Remnant: usable material left (shape derived, not measured)</li>
        <li><span className="swatch swatch--ineligible" aria-hidden /> Left over but not kept as stock (too small or too complex)</li>
        <li><span className="swatch swatch--excluded" aria-hidden /> Excluded: damage, a hole, or material already cut in an earlier plan</li>
        <li><span className="swatch swatch--unused" aria-hidden /> Stock piece not cut in this plan</li>
        {plan.products.filter((p) => p.allocated).map((p, i) => (
          <li key={p.design_id ?? i}>
            <span className="swatch" style={{ background: productColour(i).fill, borderColor: productColour(i).stroke }} aria-hidden /> Product {i + 1}: {p.label}
          </li>
        ))}
      </ul>
      {views.map((v) => (
        <figure key={v.root.id} className="plan-figure">
          <figcaption>
            <strong>{v.root.name}</strong> <span className="mono muted">{v.root.id}</span>{" "}
            <span className="mono muted">{v.width_mm} × {v.height_mm} mm, {v.root.thickness_mm} mm thick, {sent.find((s) => s.piece_id === v.root.id)?.kind === "remnant" ? "saved remnant used as stock (derived, not measured)" : "original piece"}</span>
            {!v.touched && <> <em>(not cut in this plan: all of it is still available)</em></>}
          </figcaption>
          <svg viewBox={v.viewBox} role="img" aria-label={`${v.root.name}: ${v.parts.length} parts cut, ${v.remnants.length} remnant region(s)`} className="plan-svg"
            preserveAspectRatio="xMidYMid meet">
            <defs>
              <pattern id={`${uid}-hatch`} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <rect width="6" height="6" fill="#ece9e2" /><line x1="0" y1="0" x2="0" y2="6" stroke="#b9b3a6" strokeWidth="1.2" />
              </pattern>
              <pattern id={`${uid}-damage`} width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">
                <rect width="5" height="5" fill="#fdecea" /><line x1="0" y1="0" x2="0" y2="5" stroke="#b42318" strokeWidth="1.2" />
              </pattern>
            </defs>
            <path d={v.base.path} fill={v.touched ? `url(#${uid}-hatch)` : "#f3e6d0"} stroke="#a07a40" strokeWidth={1.2} vectorEffect="non-scaling-stroke" fillRule="evenodd">
              <title>{v.base.title}</title>
            </path>
            {v.ineligible.map((s) => (
              <path key={s.piece.id} d={s.path} fill="#d8d5cd" stroke="#8b867b" strokeWidth={1} vectorEffect="non-scaling-stroke" fillRule="evenodd"><title>{s.title}</title></path>
            ))}
            {v.remnants.map((s) => (
              <path key={s.piece.id} d={s.path} fill="#cfe9d7" stroke="#1c7a43" strokeWidth={1.4} vectorEffect="non-scaling-stroke" fillRule="evenodd" data-testid="remnant-shape"><title>{s.title}</title></path>
            ))}
            {v.excluded.map((s, i) => (
              <path key={i} d={s.path} fill={`url(#${uid}-damage)`} stroke="#b42318" strokeWidth={1} vectorEffect="non-scaling-stroke"><title>{s.title}</title></path>
            ))}
            {v.parts.map((s) => {
              const c = productColour(indexOf(s.design_id));
              return (
                <path key={`${s.op}-${s.instance_id}`} d={s.path} fill={c.fill} stroke={c.stroke} strokeWidth={1.4} vectorEffect="non-scaling-stroke" fillRule="evenodd" data-testid="part-shape"
                  data-product={labelOf(s.design_id)}>
                  <title>{`${labelOf(s.design_id)}: ${s.title}`}</title>
                </path>
              );
            })}
          </svg>
        </figure>
      ))}
    </div>
  );
}
