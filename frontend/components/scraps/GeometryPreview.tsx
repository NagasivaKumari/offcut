"use client";

import { useId } from "react";
import type { Pt } from "@/lib/geometry/scrapGeometry";

export interface PreviewRegion { key: string; kind: "hole" | "damage"; label: string; ring: Pt[]; bad: boolean }
interface Props {
  /** A plain rectangle, length x width, or null. */
  rect: [number, number] | null;
  outline: Pt[] | null;
  outlineBad?: boolean;
  regions: PreviewRegion[];
  /** Shown in the figure's accessible name. */
  caption?: string;
}

/** A nice length for the scale bar: 1, 2 or 5 times a power of ten, at most about a fifth of the width. */
export function scaleBarMm(widthMm: number): number {
  const target = widthMm / 5;
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(target, 1e-6))));
  for (const m of [5, 2, 1]) if (m * p <= target) return m * p;
  return p;
}

/**
 * An accurately scaled drawing, in millimetres, y up, of exactly what the geometry says. x and y share one scale, so a 100 x 50 mm
 * rectangle is drawn twice as wide as tall. Nothing is smoothed or simplified: every vertex is a vertex of the data.
 * Invalid input is drawn as typed, in red and dashed, so a rejection can be seen.
 */
export default function GeometryPreview({ rect, outline, outlineBad = false, regions, caption }: Props) {
  const uid = useId().replace(/:/g, "");
  const pts: Pt[] = [...(outline ?? (rect ? ([[0, 0], [rect[0], rect[1]]] as Pt[]) : [])), ...regions.flatMap((r) => r.ring)];
  if (pts.length === 0) {
    return <div className="geometry-preview geometry-preview--empty" data-testid="geometry-preview" role="img" aria-label="No shape to draw yet">Enter a size or an outline to see the shape.</div>;
  }
  const minX = Math.min(...pts.map((p) => p[0])), maxX = Math.max(...pts.map((p) => p[0]));
  const minY = Math.min(...pts.map((p) => p[1])), maxY = Math.max(...pts.map((p) => p[1]));
  const w = Math.max(maxX - minX, 1), h = Math.max(maxY - minY, 1);
  const pad = Math.max(w, h) * 0.08;
  const X = (x: number) => x - minX + pad;
  const Y = (y: number) => maxY - y + pad;                        // y up on the page
  const vbW = w + 2 * pad, vbH = h + 2 * pad + Math.max(w, h) * 0.07;   // room under the drawing for the scale bar
  const d = (ring: readonly Pt[]) => ring.map(([x, y], i) => `${i ? "L" : "M"}${X(x).toFixed(4)} ${Y(y).toFixed(4)}`).join("") + "Z";
  const bar = scaleBarMm(w);
  const fs = Math.max(w, h) * 0.035;                              // text size in mm units
  const showNumbers = (outline?.length ?? 0) > 0 && (outline?.length ?? 0) <= 24;
  const base = outline ?? (rect ? ([[0, 0], [rect[0], 0], [rect[0], rect[1]], [0, rect[1]]] as Pt[]) : null);
  return (
    <figure className="geometry-preview" data-testid="geometry-preview">
      <svg viewBox={`0 0 ${vbW.toFixed(4)} ${vbH.toFixed(4)}`} role="img" preserveAspectRatio="xMidYMid meet" className="geometry-preview__svg"
        aria-label={caption ?? `Scaled drawing, ${w.toFixed(1)} by ${h.toFixed(1)} millimetres, ${regions.length} hole or damage region(s)`}>
        <defs>
          <pattern id={`${uid}-dmg`} width={fs * 0.7} height={fs * 0.7} patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">
            <rect width={fs * 0.7} height={fs * 0.7} fill="#fdecea" /><line x1="0" y1="0" x2="0" y2={fs * 0.7} stroke="#b42318" strokeWidth={fs * 0.12} />
          </pattern>
        </defs>
        {base && (
          <path d={d(base)} fill={outlineBad ? "#fdecea" : "#f3e6d0"} stroke={outlineBad ? "#b42318" : "#a07a40"} strokeWidth={1.6}
            strokeDasharray={outlineBad ? "5 3" : undefined} vectorEffect="non-scaling-stroke" data-testid="preview-outline" />
        )}
        {regions.map((r) => (
          <path key={r.key} d={d(r.ring)} fill={r.bad ? "none" : r.kind === "hole" ? "#ffffff" : `url(#${uid}-dmg)`} stroke={r.bad ? "#b42318" : r.kind === "hole" ? "#6b665c" : "#b42318"}
            strokeWidth={1.6} strokeDasharray={r.bad ? "5 3" : undefined} vectorEffect="non-scaling-stroke" data-testid={`preview-${r.kind}`} data-bad={r.bad || undefined}>
            <title>{r.label}</title>
          </path>
        ))}
        {showNumbers && outline!.map(([x, y], i) => (
          <g key={i}>
            <circle cx={X(x)} cy={Y(y)} r={fs * 0.22} fill="#1d1c1a" />
            <text x={X(x) + fs * 0.4} y={Y(y) - fs * 0.4} fontSize={fs} fill="#1d1c1a" fontFamily="ui-monospace, monospace">{i + 1}</text>
          </g>
        ))}
        <line x1={pad} y1={vbH - fs * 1.4} x2={pad + bar} y2={vbH - fs * 1.4} stroke="#1d1c1a" strokeWidth={1.6} vectorEffect="non-scaling-stroke" />
        <text x={pad} y={vbH - fs * 0.35} fontSize={fs} fill="#1d1c1a" fontFamily="ui-monospace, monospace" data-testid="preview-scale">{bar} mm</text>
        <text x={vbW - pad} y={vbH - fs * 0.35} fontSize={fs} fill="#1d1c1a" fontFamily="ui-monospace, monospace" textAnchor="end">{w.toFixed(1)} × {h.toFixed(1)} mm</text>
      </svg>
      <figcaption className="muted small">Drawn to scale from the numbers entered (x and y use the same scale). {outlineBad || regions.some((r) => r.bad) ? "Red dashed shapes are the parts that were rejected." : ""}</figcaption>
    </figure>
  );
}
