import type { PartGeometry } from "@/lib/api";

/**
 * Draws a design's flat parts side by side, to scale, from the perimeters and
 * cutouts returned by the backend. It is a parts drawing, not a layout result.
 */
export default function PartsDrawing({ parts, compact = false, dashed = false }: { parts: PartGeometry[]; compact?: boolean; dashed?: boolean }) {
  if (!parts.length) return null;
  const gap = 12;
  const pad = compact ? 6 : 10;
  const labelH = compact ? 0 : 16;
  // Wrap into rows of about four parts so many-part designs stay readable
  const widest = Math.max(...parts.map((p) => p.bbox_width_mm));
  const total = parts.reduce((s, p) => s + p.bbox_width_mm + gap, 0);
  const rowLimit = Math.max(widest, total / Math.ceil(parts.length / 4));
  const rows: PartGeometry[][] = [[]];
  let used = 0;
  for (const p of parts) {
    if (used > 0 && used + p.bbox_width_mm > rowLimit + 1e-6) {
      rows.push([]);
      used = 0;
    }
    rows[rows.length - 1].push(p);
    used += p.bbox_width_mm + gap;
  }
  let y = pad;
  let width = 0;
  const placed: { p: PartGeometry; ox: number; base: number }[] = [];
  for (const row of rows) {
    const rowH = Math.max(...row.map((p) => p.bbox_height_mm));
    let x = pad;
    for (const p of row) {
      placed.push({ p, ox: x, base: y + rowH });
      x += p.bbox_width_mm + gap;
    }
    width = Math.max(width, x - gap + pad);
    y += rowH + labelH + gap;
  }
  const height = y - gap + pad;

  return (
    <svg
      className={`parts-drawing ${dashed ? "parts-drawing--dashed" : ""}`}
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label={`Flat parts to scale: ${parts.map((p) => `${p.instance_id} ${p.bbox_width_mm} by ${p.bbox_height_mm} mm`).join(", ")}`}
    >
      {placed.map(({ p, ox, base }) => {
        const pt = ([px, py]: [number, number]) => `${ox + px},${base - py}`;
        return (
          <g key={p.instance_id}>
            <polygon points={p.perimeter.map(pt).join(" ")} className="pd-part" />
            {p.cutouts.map((c, i) => (
              <rect key={i} x={ox + c.x_lo} y={base - c.y_hi} width={c.width} height={c.height} className="pd-cut" />
            ))}
            {!compact && (
              <>
                <text x={ox + p.bbox_width_mm / 2} y={base + 9} textAnchor="middle" fontSize={6} className="pd-label">{p.instance_id}</text>
                <text x={ox + p.bbox_width_mm / 2} y={base + 15} textAnchor="middle" fontSize={4.5} className="pd-dim">
                  {p.bbox_width_mm} × {p.bbox_height_mm}
                </text>
              </>
            )}
          </g>
        );
      })}
    </svg>
  );
}
