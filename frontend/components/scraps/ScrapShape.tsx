import { useId } from "react";
import type { Pt } from "@/lib/geometry/scrapGeometry";
import type { ScrapRecord } from "@/lib/storage/scrapTypes";

type Shape = Pick<ScrapRecord, "length_mm" | "width_mm" | "outline_mm" | "holes_mm" | "damage_mm" | "flute_dir">;

const d = (ring: readonly Pt[], H: number) => ring.map(([x, y], i) => `${i ? "L" : "M"}${x} ${H - y}`).join("") + "Z";

/**
 * The real shape of a scrap at true scale (x and y share one scale): its outline, holes, damage and the direction the flutes run.
 * A plain rectangle is drawn as a rectangle because that is what it is. An irregular piece is never replaced by its bounding box.
 * Millimetres, y up. The text alternative states the same facts the drawing shows.
 */
export default function ScrapShape({ scrap, label }: { scrap: Shape; label: string }) {
  const uid = useId().replace(/:/g, "");
  const L = scrap.length_mm, W = scrap.width_mm;
  const outer: Pt[] = scrap.outline_mm ?? [[0, 0], [L, 0], [L, W], [0, W]];
  const holes = scrap.holes_mm ?? [], damage = scrap.damage_mm ?? [];
  const pad = Math.max(L, W) * 0.05;
  const step = Math.max(L, W) / 26;
  const grain = scrap.flute_dir;
  return (
    <svg className="scrap-shape" viewBox={`${-pad} ${-pad} ${L + 2 * pad} ${W + 2 * pad}`} preserveAspectRatio="xMidYMid meet" role="img"
      data-testid="scrap-shape-svg"
      aria-label={`${label}: ${scrap.outline_mm ? `${scrap.outline_mm.length}-point outline` : "rectangle"}, ${L} by ${W} mm, ${holes.length} hole(s), ${damage.length} damaged region(s)${grain ? `, flutes along the ${grain}` : ""}`}>
      <defs>
        <pattern id={`${uid}-dmg`} width={step * 0.5} height={step * 0.5} patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">
          <rect width={step * 0.5} height={step * 0.5} fill="#fdecea" /><line x1="0" y1="0" x2="0" y2={step * 0.5} stroke="#b42318" strokeWidth={step * 0.09} />
        </pattern>
        {grain && (
          <pattern id={`${uid}-fl`} width={step} height={step} patternUnits="userSpaceOnUse" patternTransform={grain === "length" ? undefined : "rotate(90)"}>
            <line x1="0" y1={step / 2} x2={step} y2={step / 2} stroke="#a07a40" strokeOpacity={0.45} strokeWidth={step * 0.07} />
          </pattern>
        )}
      </defs>
      <path d={d(outer, W)} fill="#f3e6d0" stroke="#a07a40" strokeWidth={1.4} vectorEffect="non-scaling-stroke" />
      {grain && <path d={d(outer, W)} fill={`url(#${uid}-fl)`} />}
      {holes.map((h, i) => <path key={`h${i}`} d={d(h, W)} fill="#ffffff" stroke="#6b665c" strokeWidth={1.2} vectorEffect="non-scaling-stroke" />)}
      {damage.map((g, i) => <path key={`g${i}`} d={d(g, W)} fill={`url(#${uid}-dmg)`} stroke="#b42318" strokeWidth={1.2} vectorEffect="non-scaling-stroke" />)}
    </svg>
  );
}
