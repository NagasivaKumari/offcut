"use client";

import { useMemo, useRef, useState } from "react";
import Icon from "@/components/ui/Icon";
import type { AssembledSize, AssemblyPart, Point } from "@/lib/api";
import { dimensionLines, project, type Vec3 } from "@/lib/assemblyView";

/** Which scrap each part instance is cut from, when a layout exists. */
export type PartSources = Record<string, { name: string; sheet: number }>;

const TINTS = [
  [214, 178, 122], // kraft
  [176, 196, 222], // blue-grey
  [196, 214, 170], // sage
  [226, 186, 180], // clay
];

const DEFAULT_YAW = 40;

function fill(shade: number, sheet: number | undefined) {
  const [r, g, b] = TINTS[(sheet ?? 0) % TINTS.length];
  const k = 0.62 + 0.38 * shade;
  return `rgb(${Math.round(r * k)}, ${Math.round(g * k)}, ${Math.round(b * k)})`;
}

interface Props {
  assembly: AssemblyPart[];
  size: AssembledSize | null;
  sources?: PartSources;
  /** Small, static picture for cards: no controls, dimensions or caption. */
  compact?: boolean;
}

/**
 * The finished object, built from the engine's real part outlines and assembly
 * positions. It is a projection of the design geometry, not a photograph of a
 * built stand, and does not show physical behaviour.
 */
export default function AssembledView({ assembly, size, sources, compact = false }: Props) {
  const [yaw, setYaw] = useState(DEFAULT_YAW);
  const drag = useRef<{ x: number; yaw: number } | null>(null);
  const view = useMemo(() => (assembly.length ? project(assembly, yaw) : null), [assembly, yaw]);
  if (!view) return null;

  const p2 = view.box.project;
  const dims: { from: Vec3; to: Vec3; text: string; vertical: boolean }[] = size && !compact
    ? dimensionLines(view, 10).map((d) => ({
      ...d,
      vertical: d.axis === "height",
      text: d.axis === "width" ? `${size.width} mm wide` : d.axis === "depth" ? `${size.depth} mm deep` : `${size.height} mm tall`,
    }))
    : [];
  const dimPts = dims.flatMap((d) => {
    const a = p2(d.from), b = p2(d.to);
    // Reserve room for the text: about 3.4 units per character at font-size 5.5
    const textEdge: Point = d.vertical ? [(a[0] + b[0]) / 2 - 6 - d.text.length * 3.4, (a[1] + b[1]) / 2] : [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + 12];
    return [a, b, textEdge];
  });
  const xs = [view.bounds.minX, view.bounds.maxX, ...dimPts.map((q) => q[0])];
  const ys = [view.bounds.minY, view.bounds.maxY, ...dimPts.map((q) => q[1])];
  const pad = 26;
  const vb = [Math.min(...xs) - pad, Math.min(...ys) - pad, Math.max(...xs) - Math.min(...xs) + pad * 2, Math.max(...ys) - Math.min(...ys) + pad * 2];
  const pts = (ps: Point[]) => ps.map(([x, y]) => `${x.toFixed(2)},${y.toFixed(2)}`).join(" ");

  const bySource = sources
    ? Object.entries(
      Object.entries(sources).reduce<Record<string, { name: string; sheet: number; parts: string[] }>>((acc, [part, s]) => {
        const key = `${s.sheet}`;
        acc[key] ??= { ...s, parts: [] };
        acc[key].parts.push(part);
        return acc;
      }, {}),
    ).map(([, v]) => v).sort((a, b) => a.sheet - b.sheet)
    : [];

  const label = `Finished ${size ? `${size.width} by ${size.depth} by ${size.height} mm` : ""} object assembled from ${assembly.map((a) => a.instance_id).join(", ")}${
    sources ? `. ${bySource.map((s) => `${s.parts.join(" and ")} from ${s.name}`).join("; ")}` : ""}`;

  if (compact) {
    return (
      <svg className="assembled__svg assembled__svg--compact" viewBox={vb.map((n) => n.toFixed(1)).join(" ")} role="img" aria-label={label}>
        {view.faces.map((f, i) => (
          <polygon key={i} points={pts(f.points)} fill={fill(f.kind === "cap" ? f.shade : f.shade * 0.8, undefined)} className="assembled__face" />
        ))}
      </svg>
    );
  }

  return (
    <figure className="assembled" data-testid="assembled-view">
      <div className="assembled__tools" role="toolbar" aria-label="Rotate finished view">
        <button type="button" className="icon-btn" aria-label="Rotate left" onClick={() => setYaw((y) => y - 30)}><Icon name="arrowLeft" /></button>
        <button type="button" className="icon-btn" aria-label="Rotate right" onClick={() => setYaw((y) => y + 30)}><Icon name="arrowRight" /></button>
        <button type="button" className="btn btn--ghost btn--sm" onClick={() => setYaw(DEFAULT_YAW)}>Reset view</button>
        <span className="muted small">Drag to turn</span>
      </div>
      <svg
        className="assembled__svg"
        viewBox={vb.map((n) => n.toFixed(1)).join(" ")}
        role="img"
        aria-label={label}
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === "ArrowLeft") { e.preventDefault(); setYaw((y) => y - 15); }
          if (e.key === "ArrowRight") { e.preventDefault(); setYaw((y) => y + 15); }
        }}
        onPointerDown={(e) => {
          (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
          drag.current = { x: e.clientX, yaw };
        }}
        onPointerMove={(e) => drag.current && setYaw(drag.current.yaw + (e.clientX - drag.current.x) * 0.6)}
        onPointerUp={() => (drag.current = null)}
        onPointerCancel={() => (drag.current = null)}
      >
        <ellipse cx={(view.bounds.minX + view.bounds.maxX) / 2} cy={view.bounds.maxY + 4}
          rx={(view.bounds.maxX - view.bounds.minX) / 2} ry={8} className="assembled__shadow" />
        {view.faces.map((f, i) => (
          <polygon key={i} points={pts(f.points)} fill={fill(f.kind === "cap" ? f.shade : f.shade * 0.8, sources?.[f.partId]?.sheet)}
            className="assembled__face" data-part={f.partId} />
        ))}
        {dims.map((d) => {
          const a = p2(d.from), b = p2(d.to);
          const mid: Point = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
          return (
            <g key={d.text} className="assembled__dim">
              <line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} />
              <circle cx={a[0]} cy={a[1]} r={1.4} /><circle cx={b[0]} cy={b[1]} r={1.4} />
              {d.vertical
                ? <text x={mid[0] - 4} y={mid[1]} textAnchor="end" dominantBaseline="middle">{d.text}</text>
                : <text x={mid[0]} y={mid[1] + 9} textAnchor="middle">{d.text}</text>}
            </g>
          );
        })}
        {view.labels.map((l) => (
          <text key={l.partId} x={l.at[0]} y={l.at[1]} textAnchor="middle" dominantBaseline="middle" className="assembled__label">{l.partId}</text>
        ))}
      </svg>
      <figcaption>
        {size && <p className="assembled__size"><strong>Finished size:</strong> <span className="mono">{size.width} × {size.depth} × {size.height} mm</span> (width × depth × height)</p>}
        {bySource.length > 0 && (
          <ul className="assembled__sources" aria-label="Where each part comes from">
            {bySource.map((s) => (
              <li key={s.sheet}>
                <i style={{ background: fill(1, s.sheet) }} aria-hidden="true" />
                <span><strong>{s.parts.join(", ")}</strong> cut from {s.name} (sheet {s.sheet + 1})</span>
              </li>
            ))}
          </ul>
        )}
        <p className="hint">Drawn from the design&apos;s real part outlines and slot positions. A geometric preview, not a photo of a built stand.</p>
      </figcaption>
    </figure>
  );
}

/** Part instance → source scrap, from a placement result. */
export function sourcesFromPlacement(placement: { placed: { instance_id: string; sheet_index: number }[]; sheets: { index: number; material_name: string; copy_number: number }[] }): PartSources {
  const out: PartSources = {};
  for (const p of placement.placed) {
    const s = placement.sheets.find((x) => x.index === p.sheet_index);
    if (s) out[p.instance_id] = { name: s.copy_number > 1 ? `${s.material_name} (piece ${s.copy_number})` : s.material_name, sheet: s.index };
  }
  return out;
}
