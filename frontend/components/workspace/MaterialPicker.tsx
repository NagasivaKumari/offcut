"use client";

import { useState } from "react";
import ScrapFormDialog from "@/components/scraps/ScrapFormDialog";
import ScrapImage from "@/components/scraps/ScrapImage";
import Icon from "@/components/ui/Icon";
import { EmptyState } from "@/components/ui/States";
import { dims } from "@/lib/format";
import { availableQuantity, CATEGORY_LABELS, type ScrapRecord } from "@/lib/storage/scrapTypes";

interface Props {
  scraps: ScrapRecord[];
  selected: string[];
  onChange: (ids: string[]) => void;
}

export const MAX_SELECTED = 12;

export default function MaterialPicker({ scraps, selected, onChange }: Props) {
  const [adding, setAdding] = useState(false);
  const usable = scraps.filter((s) => availableQuantity(s) > 0);
  const full = selected.length >= MAX_SELECTED;
  const toggle = (id: string) =>
    onChange(selected.includes(id) ? selected.filter((x) => x !== id) : full ? selected : [...selected, id]);

  return (
    <div className="stack">
      <div className="row row--between">
        <p className="muted">Select the pieces to cut from. Parts are placed on them in the order you select them.</p>
        <div className="row">
          {usable.length > 1 && (
            <button type="button" className="btn btn--ghost btn--sm"
              onClick={() => onChange(selected.length ? [] : usable.slice(0, MAX_SELECTED).map((s) => s.id))}>
              {selected.length ? "Clear selection" : "Select all"}
            </button>
          )}
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => setAdding(true)}><Icon name="plus" size={15} /> Add scrap</button>
        </div>
      </div>
      {full && <p className="muted small" role="status">Up to {MAX_SELECTED} scraps can be checked at once.</p>}

      {scraps.length === 0 ? (
        <EmptyState icon="layers" title="No scraps in your inventory" message="Add a piece of leftover material to get started."
          action={{ label: "Add a scrap", onClick: () => setAdding(true) }} />
      ) : (
        <fieldset className="pick-list">
          <legend className="sr-only">Scraps</legend>
          {scraps.map((s) => {
            const left = availableQuantity(s);
            const order = selected.indexOf(s.id);
            return (
              <label key={s.id} className={`pick ${order >= 0 ? "is-selected" : ""} ${left === 0 ? "is-disabled" : ""}`}>
                <input type="checkbox" checked={order >= 0} disabled={left === 0 || (full && order < 0)} onChange={() => toggle(s.id)}
                  aria-label={`${s.name}, ${s.id}`} />
                <ScrapImage scrap={s} size="sm" />
                <span className="pick__main">
                  <span><span className="code">{s.id}</span> {s.name}</span>
                  <span className="mono small">{dims(s.length_mm, s.width_mm, s.thickness_mm)}</span>
                  <span className="muted small">
                    {CATEGORY_LABELS[s.category]} · {left === 0 ? "used up" : `${left} available`}
                    {s.thickness_mm === null && <span className="warn-text"> · thickness not measured</span>}
                  </span>
                </span>
                {order >= 0 && <span className="pick__order" aria-hidden="true">{order + 1}</span>}
              </label>
            );
          })}
        </fieldset>
      )}
      <ScrapFormDialog open={adding} onClose={() => setAdding(false)} onSaved={(s) => !selected.includes(s.id) && !full && onChange([...selected, s.id])} />
    </div>
  );
}
