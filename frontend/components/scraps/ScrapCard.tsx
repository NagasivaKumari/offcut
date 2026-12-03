import Link from "next/link";
import { Badge } from "@/components/ui/Badge";
import { dims } from "@/lib/format";
import type { ScrapLock } from "@/lib/storage/scrapLock";
import {
  availability, availableQuantity, CATEGORY_LABELS, CONDITION_LABELS, FLUTE_LABELS, isIrregular, scrapUsableArea, type ScrapRecord,
} from "@/lib/storage/scrapTypes";
import ScrapImage from "./ScrapImage";
import ScrapShape from "./ScrapShape";

export function AvailabilityBadge({ scrap }: { scrap: ScrapRecord }) {
  const a = availability(scrap);
  return <Badge tone={a === "Available" ? "ok" : a === "Used up" ? "neutral" : "warn"}>{a}</Badge>;
}

/** `lock` comes from the saved plans (see lib/storage/scrapLock.ts). Absent = not known yet, so nothing is claimed about lineage. */
export default function ScrapCard({ scrap, lock }: { scrap: ScrapRecord; lock?: ScrapLock }) {
  return (
    <Link href={`/scraps/${scrap.id}`} className="scrap-card" data-testid="scrap-card">
      <div className="scrap-card__art">
        <ScrapShape scrap={scrap} label={scrap.name} />
        {scrap.image && <span className="scrap-card__photo"><ScrapImage scrap={scrap} size="sm" /></span>}
      </div>
      <div className="scrap-card__body">
        <div className="scrap-card__top">
          <span className="code">{scrap.id}</span>
          <AvailabilityBadge scrap={scrap} />
        </div>
        <h3>{scrap.name}</h3>
        <p className="muted">{CATEGORY_LABELS[scrap.category]} · {scrap.material_type}</p>
        {lock?.locked && (
          <p className="scrap-card__lineage" data-testid="scrap-lineage">
            <Badge tone="accent">Lineage-locked</Badge>{" "}
            <span className="muted small">{lock.cut_pieces} piece(s) cut, {lock.remnants} remnant(s) saved</span>
          </p>
        )}
        <dl className="mini-dl">
          <div><dt>Size</dt><dd className="mono">{dims(scrap.length_mm, scrap.width_mm, scrap.thickness_mm)}</dd></div>
          {isIrregular(scrap) && (
            <div><dt>Shape</dt><dd className="mono" data-testid="scrap-shape">{scrap.outline_mm ? `${scrap.outline_mm.length}-point outline` : "rectangle"}{(scrap.holes_mm?.length ?? 0) > 0 ? `, ${scrap.holes_mm?.length} hole(s)` : ""}{(scrap.damage_mm?.length ?? 0) > 0 ? `, ${scrap.damage_mm?.length} damaged` : ""}, {(scrapUsableArea(scrap) / 100).toFixed(1)} cm² usable</dd></div>
          )}
          {scrap.flute_dir && <div><dt>Flutes</dt><dd>{FLUTE_LABELS[scrap.flute_dir]}</dd></div>}
          <div><dt>Qty</dt><dd className="mono">{availableQuantity(scrap)} of {scrap.quantity}</dd></div>
          <div><dt>Condition</dt><dd>{CONDITION_LABELS[scrap.condition]}</dd></div>
        </dl>
        {scrap.thickness_mm === null && <p className="warn-text small">Thickness not measured</p>}
      </div>
    </Link>
  );
}
