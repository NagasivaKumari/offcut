import type { PlacedPart, Placement, Point, SheetInfo } from "@/lib/api";
import { area, dims, percent } from "@/lib/format";

/**
 * Renders one sheet of a backend placement result. Every coordinate comes
 * from the engine; nothing is drawn without a result. The engine uses y-up
 * and SVG uses y-down, so y is flipped.
 *
 * The clearance zone is a stroke of width 2 × clearance behind each outline.
 * Half of it lies outside the outline, so the visible band is exactly the
 * clearance distance (round joins make it a Minkowski sum with a disc).
 */
export default function LayoutCanvas({ placement, sheet, violated }: { placement: Placement; sheet: SheetInfo; violated: Set<string> }) {
  const W = sheet.width_mm;
  const H = sheet.height_mm;
  const m = placement.edge_margin_mm;
  const c = placement.clearance_mm;
  const parts = placement.placed.filter((p) => p.sheet_index === sheet.index);
  const fs = Math.max(4, Math.min(12, Math.max(W, H) / 32));
  const pad = fs * 1.5;
  const pt = ([x, y]: Point) => `${x},${H - y}`;
  const ring = (r: Point[]) => r.map((p, i) => `${i ? "L" : "M"}${pt(p)}`).join(" ") + " Z";
  const sheetArea = W * H;

  return (
    <figure className="layout-figure">
      <svg
        className="layout-svg"
        viewBox={`${-pad} ${-pad} ${W + pad * 2} ${H + pad * 2.6}`}
        role="img"
        data-testid={`layout-sheet-${sheet.index}`}
        aria-label={`Sheet ${sheet.index + 1}, ${dims(W, H)}, with ${parts.length} parts: ${parts
          .map((p) => `${p.instance_id} at ${p.x_mm.toFixed(1)}, ${p.y_mm.toFixed(1)} mm rotated ${p.rotation_deg} degrees`)
          .join("; ")}`}
      >
        <rect x={0} y={0} width={W} height={H} className="lc-sheet" />
        {sheet.unused_regions.map((r, i) => (
          <path key={`free-${i}`} d={[ring(r.exterior), ...r.holes.map(ring)].join(" ")} className="lc-free" fillRule="evenodd" />
        ))}
        {m > 0 && W > 2 * m && H > 2 * m && <rect x={m} y={m} width={W - 2 * m} height={H - 2 * m} className="lc-margin" />}
        {c > 0 && parts.map((p) => (
          <polygon key={`halo-${p.instance_id}`} points={p.outline.map(pt).join(" ")} className="lc-clearance" strokeWidth={c * 2} />
        ))}
        {parts.map((p) => <Part key={p.instance_id} p={p} pt={pt} fs={fs} H={H} bad={violated.has(p.instance_id)} />)}
        <text x={0} y={H + fs * 1.5} fontSize={fs * 0.62} className="lc-caption">
          {dims(W, H)} · parts {area(sheet.part_area_mm2)} ({percent(sheet.utilization)}) · left over {area(sheetArea - sheet.part_area_mm2)}
        </text>
      </svg>
    </figure>
  );
}

/** Area centroid of a simple polygon (shoelace). Nested parts share bounding boxes, so labels go here instead. */
export function centroid(ring: Point[]): Point {
  let a = 0, cx = 0, cy = 0;
  for (let i = 0; i < ring.length; i++) {
    const [x0, y0] = ring[i];
    const [x1, y1] = ring[(i + 1) % ring.length];
    const cross = x0 * y1 - x1 * y0;
    a += cross;
    cx += (x0 + x1) * cross;
    cy += (y0 + y1) * cross;
  }
  if (Math.abs(a) < 1e-9) return ring[0] ?? [0, 0];
  return [cx / (3 * a), cy / (3 * a)];
}

export function Part({ p, pt, fs, H, bad }: { p: PlacedPart; pt: (v: Point) => string; fs: number; H: number; bad: boolean }) {
  const [gx, gy] = centroid(p.outline);
  const cx = gx;
  const cy = H - gy;
  const small = Math.min(p.width_mm, p.height_mm) < fs * 3;
  return (
    <g className={bad ? "lc-part is-bad" : "lc-part"} data-part={p.instance_id}>
      <polygon points={p.outline.map(pt).join(" ")} className="lc-outline">
        <title>{`${p.instance_id}: ${p.label}, ${p.width_mm} × ${p.height_mm} mm, rotated ${p.rotation_deg}°, at x ${p.x_mm.toFixed(2)} y ${p.y_mm.toFixed(2)} mm`}</title>
      </polygon>
      {p.cutouts.map((cut, i) => <polygon key={i} points={cut.map(pt).join(" ")} className="lc-slot" />)}
      <text x={cx} y={cy} textAnchor="middle" dominantBaseline="middle" fontSize={fs} className="lc-label">{p.instance_id}</text>
      {!small && (
        <text x={cx} y={cy + fs * 1.05} textAnchor="middle" fontSize={fs * 0.55} className="lc-dim">
          <tspan x={cx} dy="0">{p.width_mm}×{p.height_mm}</tspan>
          <tspan x={cx} dy={fs * 0.65}>{p.rotation_deg}°</tspan>
        </text>
      )}
    </g>
  );
}
