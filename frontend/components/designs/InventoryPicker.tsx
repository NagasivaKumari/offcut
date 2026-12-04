import ScrapShape from "@/components/scraps/ScrapShape";
import { Badge } from "@/components/ui/Badge";
import { dims } from "@/lib/format";
import type { PlanningPiece, SkippedStock } from "@/lib/production/inventory";
import type { RemnantRecord } from "@/lib/storage/remnantTypes";
import { availableQuantity, CATEGORY_LABELS, isIrregular, MATERIAL_CATEGORIES, type MaterialCategory, type ScrapRecord } from "@/lib/storage/scrapTypes";

export interface UnavailableScrap { id: string; name: string; reason: string }

/**
 * Every scrap that has no piece to offer, with the reason. A piece cut by a saved production plan is never offered: its saved
 * leftovers are offered as remnants instead.
 */
export function unavailableScraps(scraps: readonly ScrapRecord[], pieces: readonly PlanningPiece[], skipped: readonly SkippedStock[]): UnavailableScrap[] {
  const offered = new Set(pieces.filter((p) => p.kind === "scrap_piece").map((p) => p.source_id));
  const skippedWhy = new Map(skipped.map((s) => [s.id, s.reason]));
  const out: UnavailableScrap[] = [];
  for (const s of scraps) {
    if (offered.has(s.id)) continue;
    const reason = s.thickness_mm === null ? "No thickness recorded. Measure it and edit the scrap first."
      : skippedWhy.has(s.id) ? `Not offered: ${skippedWhy.get(s.id)}.`
      : availableQuantity(s) === 0 ? "Every piece is used up."
      : "Every piece was cut in a saved production plan. Any leftovers saved from it are listed as remnants.";
    out.push({ id: s.id, name: s.name, reason });
  }
  return out;
}

/** The UI's label for an engine category (the engine calls plastic plastic_sheet). */
function categoryLabel(c: string): string {
  const ui = c === "plastic_sheet" ? "plastic" : c;
  return (MATERIAL_CATEGORIES as readonly string[]).includes(ui) ? CATEGORY_LABELS[ui as MaterialCategory] : c;
}

function ScrapPieceText({ piece, scrap }: { piece: PlanningPiece; scrap: ScrapRecord }) {
  return (
    <>
      <strong>{piece.label}</strong> <span className="code">{piece.piece_id}</span>
      <span className="mono small">{dims(scrap.length_mm, scrap.width_mm, scrap.thickness_mm)}</span>
      <span className="muted small">
        Original scrap · {CATEGORY_LABELS[scrap.category]}
        {isIrregular(scrap) ? ` · real outline${(scrap.holes_mm?.length ?? 0) + (scrap.damage_mm?.length ?? 0) > 0 ? ", excluded regions" : ""}` : ""}
        {scrap.flute_dir ? ` · flutes along the ${scrap.flute_dir}` : ""}
      </span>
    </>
  );
}

function RemnantText({ piece, remnant }: { piece: PlanningPiece; remnant: RemnantRecord }) {
  const l = remnant.lineage;
  return (
    <>
      <strong>{piece.label}</strong> <span className="code">{piece.piece_id}</span>
      <span className="mono small">
        {dims(remnant.length_mm, remnant.width_mm, remnant.thickness_mm)}{remnant.outline_mm ? " bounding box" : ""} · {(remnant.usable_area_mm2 / 100).toFixed(1)} cm² usable
      </span>
      <span className="muted small">
        Saved remnant · {categoryLabel(remnant.category)}
        {remnant.outline_mm ? " · real outline" : ""}{remnant.excluded_regions_mm.length > 0 ? ", excluded regions" : ""}
        {remnant.flute_dir ? ` · flutes along the ${remnant.flute_dir}` : ""}
      </span>
      <span className="mono small" data-testid="picker-lineage">
        {[l.root_scrap_id, ...l.chain, remnant.id].join(" → ")} · plan {remnant.plan.plan_id}
      </span>
      <Badge tone="warn" icon="info">Derived from the cut layout, not physically measured</Badge>
    </>
  );
}

/**
 * The stock that discovery may use, as checkboxes: every uncut piece of an original scrap and every uncut saved remnant, each
 * with its own piece id and drawn at its real shape (outline, holes, damage or excluded regions, flute direction). Original scraps
 * and remnants are labelled differently, and a remnant shows its lineage back to the original scrap. Choosing a piece sends
 * nothing anywhere. A scrap with no piece to offer is listed with the reason, not hidden.
 */
export default function InventoryPicker({ pieces, scraps, remnants, unavailable, selected, onToggle, disabled }: {
  pieces: readonly PlanningPiece[];
  scraps: readonly ScrapRecord[];
  remnants: readonly RemnantRecord[];
  unavailable: readonly UnavailableScrap[];
  selected: ReadonlySet<string>;
  onToggle: (pieceId: string) => void;
  disabled: boolean;
}) {
  const scrapById = new Map(scraps.map((s) => [s.id, s]));
  const remnantById = new Map(remnants.map((r) => [r.id, r]));
  return (
    <fieldset className="inventory-picker" disabled={disabled}>
      <legend>Pieces to design for</legend>
      <ul className="picker-list" data-testid="inventory-picker">
        {pieces.map((p) => {
          const scrap = p.kind === "scrap_piece" ? scrapById.get(p.source_id) : undefined;
          const remnant = p.kind === "remnant" ? remnantById.get(p.source_id) : undefined;
          if (!scrap && !remnant) return null;
          const id = `pick-${p.piece_id}`;
          const on = selected.has(p.piece_id);
          return (
            <li key={p.piece_id} className={`picker-item${on ? " is-selected" : ""}`} data-testid="picker-piece" data-kind={p.kind}>
              <input id={id} type="checkbox" checked={on} onChange={() => onToggle(p.piece_id)} />
              <label htmlFor={id}>
                <span className="picker-item__art">
                  {scrap && <ScrapShape scrap={scrap} label={p.label} />}
                  {remnant && <ScrapShape label={`${remnant.id}: saved remnant`} scrap={{ length_mm: remnant.length_mm, width_mm: remnant.width_mm,
                    outline_mm: remnant.outline_mm, holes_mm: [], damage_mm: remnant.excluded_regions_mm, flute_dir: remnant.flute_dir }} />}
                </span>
                <span className="picker-item__text">
                  {scrap && <ScrapPieceText piece={p} scrap={scrap} />}
                  {remnant && <RemnantText piece={p} remnant={remnant} />}
                </span>
              </label>
            </li>
          );
        })}
        {unavailable.map((u) => {
          const id = `pick-${u.id}`;
          const s = scrapById.get(u.id);
          return (
            <li key={u.id} className="picker-item is-unusable" data-testid="picker-unavailable">
              <input id={id} type="checkbox" checked={false} disabled onChange={() => undefined} />
              <label htmlFor={id}>
                {s && <span className="picker-item__art"><ScrapShape scrap={s} label={s.name} /></span>}
                <span className="picker-item__text">
                  <strong>{u.name}</strong> <span className="code">{u.id}</span>
                  <Badge tone="neutral" icon="info">{u.reason}</Badge>
                </span>
              </label>
            </li>
          );
        })}
      </ul>
    </fieldset>
  );
}
