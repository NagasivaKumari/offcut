"use client";

import { useId } from "react";
import { Part } from "@/components/geometry/LayoutCanvas";
import { Notice } from "@/components/ui/States";
import type { MaterialPayload, Placement, Point, ProposalResult } from "@/lib/api";
import { arrangeSideBySide, consideredMaterials, evidenceSheets, type EvidenceSheet, type ProposedPart } from "@/lib/proposals/evidence";
import { dims, plural } from "@/lib/format";

const ringPath = (ring: readonly Point[], H: number) => ring.map(([x, y], i) => `${i ? "L" : "M"}${x} ${H - y}`).join(" ") + " Z";

/** One sheet the engine used: the material's real outline, its excluded regions, and the parts the engine placed, in the engine's frame. */
function SheetFigure({ s, placement }: { s: EvidenceSheet; placement: Placement }) {
  const uid = useId().replace(/:/g, "");
  const W = s.width_mm, H = s.height_mm;
  const c = placement.clearance_mm, m = placement.edge_margin_mm;
  const fs = Math.max(4, Math.min(12, Math.max(W, H) / 32));
  const pad = fs * 1.5;
  const base: Point[] = s.outline ?? [[0, 0], [W, 0], [W, H], [0, H]];
  const pt = ([x, y]: Point) => `${x},${H - y}`;
  return (
    <figure className="evidence-sheet" data-testid="evidence-sheet" data-shape-known={s.shape_known} data-rectangular={s.rectangular}>
      <svg className="layout-svg" viewBox={`${-pad} ${-pad} ${W + 2 * pad} ${H + 2 * pad}`} role="img"
        aria-label={`${s.name}: ${s.outline ? `${s.outline.length}-point outline` : "rectangle"}, ${dims(W, H)}, ${s.excluded.length} excluded region(s), ${s.parts.length} part(s) placed: ${s.parts.map((p) => `${p.instance_id} at ${p.x_mm.toFixed(1)}, ${p.y_mm.toFixed(1)} mm rotated ${p.rotation_deg} degrees`).join("; ")}`}>
        <defs>
          <pattern id={`${uid}-ex`} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">
            <rect width="6" height="6" fill="#fdecea" /><line x1="0" y1="0" x2="0" y2="6" stroke="#b42318" strokeWidth="1.2" />
          </pattern>
        </defs>
        <path d={ringPath(base, H)} fill="#f3e6d0" stroke="#a07a40" strokeWidth={1.6} strokeDasharray={s.shape_known ? undefined : "6 4"} vectorEffect="non-scaling-stroke" data-testid="evidence-outline">
          <title>{s.shape_known ? `${s.name}: real outline` : `${s.name}: only the bounding size is known`}</title>
        </path>
        {s.rectangular && m > 0 && W > 2 * m && H > 2 * m && (
          <rect x={m} y={m} width={W - 2 * m} height={H - 2 * m} fill="none" stroke="#6b665c" strokeDasharray="5 4" strokeWidth={1} vectorEffect="non-scaling-stroke" />
        )}
        {s.excluded.map((r, i) => (
          <path key={i} d={ringPath(r, H)} fill={`url(#${uid}-ex)`} stroke="#b42318" strokeWidth={1.2} vectorEffect="non-scaling-stroke" data-testid="evidence-excluded"><title>{`Excluded region ${i + 1}: damage, a hole or an earlier cut`}</title></path>
        ))}
        {c > 0 && s.parts.map((p) => (
          <polygon key={`halo-${p.instance_id}`} points={p.outline.map(pt).join(" ")} className="lc-clearance" strokeWidth={c * 2} />
        ))}
        {s.parts.map((p) => <Part key={p.instance_id} p={p} pt={pt} fs={fs} H={H} bad={false} />)}
      </svg>
      <figcaption className="small">
        <strong>{s.name}</strong>{s.copy_number > 1 ? ` (piece ${s.copy_number})` : ""} · {dims(W, H)} bounding size · {plural(s.parts.length, "part")} placed · clearance {c} mm.{" "}
        {s.rectangular
          ? `Edge margin ${m} mm is drawn dashed.`
          : s.shape_known ? `Edge margin ${m} mm applies inside the outline; it is not drawn because the engine returns no inset shape.` : ""}
        {!s.shape_known && " The material record for this sheet is not in the saved check, so only its size is known and the outline is not drawn."}
      </figcaption>
    </figure>
  );
}

/** A caption that fits under its item: cut with an ellipsis rather than run into its neighbour. The full text is the item's title and the list below the drawing. */
function fitCaption(text: string, widthMm: number, fs: number): string {
  const max = Math.max(5, Math.floor(widthMm / (fs * 0.62)));
  return text.length > max ? `${text.slice(0, Math.max(1, max - 1))}…` : text;
}

/** No layout exists: the real shape of the candidate materials and the proposed parts side by side at one scale. Not a layout. */
function SideBySide({ materials, parts }: { materials: readonly MaterialPayload[]; parts: readonly ProposedPart[] }) {
  const a = arrangeSideBySide(materials, parts);
  if (a.items.length === 0) return null;
  const fs = Math.max(3, Math.max(a.width, a.height) * 0.03);
  const pad = fs * 1.5;
  const H = a.height;
  const path = (ring: readonly Point[], x: number, y: number) => ring.map(([px, py], i) => `${i ? "L" : "M"}${x + px} ${H - (y + py)}`).join(" ") + " Z";
  return (
    <figure className="evidence-sheet" data-testid="evidence-side-by-side">
      <svg className="layout-svg" viewBox={`${-pad} ${-pad} ${a.width + 2 * pad} ${H + 2 * pad}`} role="img"
        aria-label={`Not a layout. ${a.items.map((i) => `${i.caption}: ${Number(i.w.toFixed(1))} by ${Number(i.h.toFixed(1))} mm`).join("; ")}`}>
        {a.items.map((i) => (
          <g key={i.key}>
            <path d={path(i.ring, i.x, i.y)} fill={i.kind === "material" ? "#f3e6d0" : "#e9eefb"} stroke={i.kind === "material" ? "#a07a40" : "#2f55c8"} strokeWidth={1.6}
              strokeDasharray={i.kind === "part" ? "6 3" : undefined} vectorEffect="non-scaling-stroke" data-testid={`side-${i.kind}`}><title>{i.caption}</title></path>
            {i.holes.map((h, k) => <path key={k} d={path(h, i.x, i.y)} fill="#fdecea" stroke="#b42318" strokeWidth={1.2} vectorEffect="non-scaling-stroke" />)}
            <text x={i.x} y={H - i.y + fs * 1.3} fontSize={fs} fill="#1d1c1a" fontFamily="ui-monospace, monospace">{fitCaption(i.caption, i.w, fs)}</text>
          </g>
        ))}
      </svg>
      <figcaption className="small">
        <span data-testid="side-captions">{a.items.map((i) => i.caption).join(" · ")}.</span>{" "}
        Not a layout. Nothing is placed here. The real shape of the candidate material (brown) and the size of each proposed part (blue, dashed) are drawn at one scale so the mismatch can be seen.
        {(a.omitted.materials > 0 || a.omitted.parts > 0) && ` ${a.omitted.materials + a.omitted.parts} more not drawn.`}
      </figcaption>
    </figure>
  );
}

interface Props {
  r: ProposalResult;
  materials: readonly MaterialPayload[];
  parts: readonly ProposedPart[];
}

/**
 * Geometry evidence for one result. With a layout: each sheet the engine used, at true shape, with the placed parts. Without one:
 * the candidate materials and the proposed parts side by side. Before the material check: nothing, and it says why.
 */
export default function ProposalEvidence({ r, materials, parts }: Props) {
  const placement = r.compatibility?.placement ?? null;
  const sheets = placement ? evidenceSheets(placement, materials) : [];
  const unplaced = placement?.unplaced ?? [];
  const { usable, excluded } = r.compatibility ? consideredMaterials(r.compatibility.usable_material_ids, r.compatibility.excluded_material_ids, materials) : { usable: [], excluded: [] };
  const drawn = usable.length > 0 ? usable : excluded;
  return (
    <section className="geo-evidence" aria-label={`Geometry evidence for ${r.name}`} data-testid="proposal-evidence">
      <h4>Geometry evidence</h4>
      {placement && sheets.length > 0 ? (
        <>
          {sheets.map((s) => <SheetFigure key={s.index} s={s} placement={placement} />)}
          <ul className="chain-legend" aria-label="Evidence legend">
            <li><span className="swatch swatch--stock" aria-hidden /> Material, at its real outline</li>
            <li><span className="swatch swatch--excluded" aria-hidden /> Damage, hole or earlier cut</li>
            <li><span className="swatch" style={{ background: "#c9d6f6", borderColor: "#2f55c8" }} aria-hidden /> Part placed by the engine</li>
            <li><span className="swatch" style={{ background: "#fff", borderColor: "#c7c2b7" }} aria-hidden /> Cutting clearance around each part</li>
          </ul>
          {unplaced.length > 0 && <Notice tone="warn" title={`${plural(unplaced.length, "part")} did not fit:`}>{unplaced.join(", ")}.</Notice>}
        </>
      ) : placement || !r.compatibility ? (
        <p className="muted small" data-testid="no-geometry">
          {r.compatibility ? "The engine placed no part, so there is no layout to draw." : `No geometry to show: it stopped at ${r.failed_at === "schema" ? "the format check" : "the design compiler"}, before any layout.`}
        </p>
      ) : (
        <>
          <p className="muted small" data-testid="no-layout">No layout exists for this proposal on your material.</p>
          {usable.length === 0 && excluded.length > 0 && <p className="muted small">No material qualified. The materials the engine excluded are drawn instead.</p>}
          <SideBySide materials={drawn} parts={parts} />
        </>
      )}
    </section>
  );
}
