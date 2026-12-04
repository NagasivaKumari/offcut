import type { PlacedPart, Point, SheetInfo } from "@/lib/api";

const ring = (r: Point[], H: number) => r.map(([x, y], i) => `${i ? "L" : "M"}${x} ${H - y}`).join("") + "Z";

/**
 * One piece of the user's scrap with the parts the engine placed on it, at true scale (x and y share one scale). Every
 * coordinate is the engine's: the real outline of the piece (never its bounding box), its holes and damage, and each part's
 * outline in the piece's frame. Nothing is drawn without a placement result.
 */
export default function CandidatePreview({ sheet, parts, label }: { sheet: SheetInfo; parts: PlacedPart[]; label: string }) {
  const W = sheet.width_mm, H = sheet.height_mm;
  const outer: Point[] = sheet.outline ?? [[0, 0], [W, 0], [W, H], [0, H]];
  const pad = Math.max(W, H) * 0.04;
  const mine = parts.filter((p) => p.sheet_index === sheet.index);
  return (
    <svg className="candidate-preview" viewBox={`${-pad} ${-pad} ${W + 2 * pad} ${H + 2 * pad}`} preserveAspectRatio="xMidYMid meet" role="img"
      data-testid="candidate-preview"
      aria-label={`${label}: ${mine.length} part(s) placed on ${sheet.material_id}, ${W} by ${H} mm${sheet.outline ? ", real outline" : ""}, ${sheet.damaged?.length ?? 0} excluded region(s)`}>
      <path d={ring(outer, H)} className="cp-scrap" vectorEffect="non-scaling-stroke" />
      {(sheet.damaged ?? []).map((g, i) => <path key={`x${i}`} d={ring(g, H)} className="cp-excluded" vectorEffect="non-scaling-stroke" />)}
      {mine.map((p) => (
        <g key={p.instance_id}>
          <path d={[ring(p.outline, H), ...p.cutouts.map((c) => ring(c, H))].join(" ")} className="cp-part" fillRule="evenodd" vectorEffect="non-scaling-stroke">
            <title>{`${p.instance_id}: ${p.label}, ${p.width_mm} × ${p.height_mm} mm`}</title>
          </path>
        </g>
      ))}
    </svg>
  );
}
