"use client";

import { Badge } from "@/components/ui/Badge";
import { EmptyState, Notice } from "@/components/ui/States";
import { dims } from "@/lib/format";
import type { PlanningPiece, SkippedStock } from "@/lib/production/inventory";

interface Props {
  pieces: PlanningPiece[];
  skipped: SkippedStock[];
  unreadable: number;
  excluded: ReadonlySet<string>;
  onToggle: (pieceId: string) => void;
  disabled: boolean;
}

/** The physical stock a plan may use: whole scrap pieces and saved remnants. Nothing here edits a scrap. */
export default function StockPicker({ pieces, skipped, unreadable, excluded, onToggle, disabled }: Props) {
  if (pieces.length === 0 && skipped.length === 0) {
    return (
      <EmptyState icon="layers" title="No stock to plan from" message="Record a leftover piece with its thickness. Saved remnants appear here too."
        action={{ label: "Add a scrap", href: "/scraps" }} />
    );
  }
  return (
    <div>
      {unreadable > 0 && (
        <Notice tone="danger" title="Some saved records could not be read.">
          {unreadable} saved remnant or cut record(s) did not pass validation. Offcut will not save a plan until this is resolved, because an unreadable
          record could hide a piece that was already cut.
        </Notice>
      )}
      <ul className="inventory-list" aria-label="Stock available to this plan">
        {pieces.map((p) => {
          const on = !excluded.has(p.piece_id);
          const m = p.payload;
          return (
            <li key={p.piece_id}>
              <label className="choice">
                <input type="checkbox" checked={on} disabled={disabled} onChange={() => onToggle(p.piece_id)} aria-label={`Use ${p.label} (${p.piece_id})`} />
                <span>
                  <strong>{p.label}</strong>{" "}
                  <span className="mono muted">{p.piece_id}</span>{" "}
                  {p.kind === "remnant" ? <Badge tone="warn">Remnant: derived, not measured</Badge> : <Badge tone="neutral">Scrap piece</Badge>}
                  <br />
                  <span className="mono muted">
                    {dims(m.length_mm, m.width_mm, m.thickness_mm)}{m.outline_mm ? ", irregular outline" : ""}
                    {m.damaged_mm?.length ? `, ${m.damaged_mm.length} excluded region(s)` : ""}{m.flute_dir ? `, flutes along ${m.flute_dir}` : ""}
                  </span>
                </span>
              </label>
            </li>
          );
        })}
      </ul>
      {skipped.length > 0 && (
        <p className="hint" role="note">
          Not offered: {skipped.map((s) => `${s.id} (${s.reason})`).join("; ")}.
        </p>
      )}
    </div>
  );
}
