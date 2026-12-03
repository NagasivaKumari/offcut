"use client";

import { useId } from "react";
import { FLUTE_LABELS, type FluteDir } from "@/lib/storage";
import type { GeometryEvaluation, GeometryForm, RegionForm } from "@/lib/geometry/formGeometry";
import { MAX_REGIONS } from "@/lib/geometry/scrapGeometry";
import GeometryPreview from "./GeometryPreview";

interface Props {
  form: GeometryForm;
  evaluation: GeometryEvaluation;
  onChange: (next: GeometryForm) => void;
  /** While saving. */
  disabled: boolean;
  /** Explains why the stock fields cannot be edited, or null. */
  lockedReason: string | null;
}

let counter = 0;
const nextKey = () => `r${Date.now().toString(36)}${(counter++).toString(36)}`;

/**
 * Describe the real shape of a piece: its outline, holes, damage and grain. The text is the source of truth; the drawing and the
 * messages are computed from it by lib/geometry (the same rules the storage layer and the engine hand-off use).
 */
export default function GeometryFields({ form, evaluation: ev, onChange, disabled, lockedReason }: Props) {
  const id = useId();
  const locked = disabled || lockedReason !== null;
  const set = (patch: Partial<GeometryForm>) => onChange({ ...form, ...patch });
  const setRegion = (key: string, patch: Partial<RegionForm>) => set({ regions: form.regions.map((r) => (r.key === key ? { ...r, ...patch } : r)) });
  const add = (kind: "hole" | "damage") => set({ regions: [...form.regions, { key: nextKey(), kind, text: "" }] });
  const total = form.regions.length;
  const counts = { hole: 0, damage: 0 };

  return (
    <fieldset className="fieldset geometry-fields" data-testid="geometry-fields">
      <legend>Shape, holes and damage</legend>

      <div className="field">
        <span className="field__label" id={`${id}-mode`}>Outer shape</span>
        <div role="radiogroup" aria-labelledby={`${id}-mode`} className="row">
          <label className="choice"><input type="radio" name={`${id}-mode`} checked={form.mode === "rectangle"} disabled={locked} onChange={() => set({ mode: "rectangle" })} /> <span>Rectangle (length × width above)</span></label>
          <label className="choice"><input type="radio" name={`${id}-mode`} checked={form.mode === "outline"} disabled={locked} onChange={() => set({ mode: "outline" })} /> <span>Irregular outline</span></label>
        </div>
      </div>

      {form.mode === "outline" && (
        <div className="field">
          <label htmlFor={`${id}-outline`}>Outline points (mm)</label>
          <textarea id={`${id}-outline`} rows={6} className="mono" spellCheck={false} value={form.outlineText} disabled={locked}
            placeholder={"0, 0\n200, 0\n200, 100\n100, 100\n100, 200\n0, 200"}
            aria-invalid={ev.parseErrors.outline.length + ev.issuesOutline.length > 0 ? true : undefined} aria-describedby={`${id}-outline-msg`}
            onChange={(e) => set({ outlineText: e.target.value })} />
          <p className="hint">One point per line as <span className="mono">x, y</span>, going once around the edge in either direction. Millimetres, a point for decimals, at most 4 decimals, 3 to 200 points.
            Type the points wherever you measured them: the piece is moved so its lower-left corner is 0, 0.</p>
          <div id={`${id}-outline-msg`} aria-live="polite">
            {[...ev.parseErrors.outline, ...ev.issuesOutline].map((m) => <p key={m} className="field__error" data-testid="geometry-error">{m}</p>)}
            {ev.shape && ev.shape.outline && (
              <p className="hint mono" data-testid="derived-size">Bounding box {ev.shape.length_mm} × {ev.shape.width_mm} mm
                {ev.shape.shift[0] !== 0 || ev.shape.shift[1] !== 0 ? `; moved by (${-ev.shape.shift[0]}, ${-ev.shape.shift[1]}) so the lower-left is 0, 0` : ""}.</p>
            )}
          </div>
        </div>
      )}

      <div className="stack">
        {form.regions.map((r) => {
          const n = ++counts[r.kind];
          const errs = [...(ev.parseErrors.regions[r.key] ?? []), ...(ev.issuesByRegion[r.key] ?? [])];
          const title = r.kind === "hole" ? `Hole ${n}` : `Damage region ${n}`;
          return (
            <div key={r.key} className="field region" data-testid="region-editor">
              <div className="row row--between">
                <label htmlFor={`${id}-${r.key}`}>{title} points (mm)</label>
                <span className="row">
                  <label className="sr-only" htmlFor={`${id}-${r.key}-kind`}>Kind of {title}</label>
                  <select id={`${id}-${r.key}-kind`} value={r.kind} disabled={locked} onChange={(e) => setRegion(r.key, { kind: e.target.value as "hole" | "damage" })}>
                    <option value="hole">Hole (fully inside the piece)</option>
                    <option value="damage">Damage (may touch the edge)</option>
                  </select>
                  <button type="button" className="btn btn--ghost btn--sm" disabled={locked} onClick={() => set({ regions: form.regions.filter((x) => x.key !== r.key) })}
                    aria-label={`Remove ${title}`}>Remove</button>
                </span>
              </div>
              <textarea id={`${id}-${r.key}`} rows={4} className="mono" spellCheck={false} value={r.text} disabled={locked}
                placeholder={"60, 40\n80, 40\n80, 60\n60, 60"} aria-invalid={errs.length ? true : undefined} aria-describedby={`${id}-${r.key}-msg`}
                onChange={(e) => setRegion(r.key, { text: e.target.value })} />
              <div id={`${id}-${r.key}-msg`} aria-live="polite">{errs.map((m) => <p key={m} className="field__error" data-testid="geometry-error">{m}</p>)}</div>
            </div>
          );
        })}
        <div className="row">
          <button type="button" className="btn btn--secondary btn--sm" disabled={locked || total >= MAX_REGIONS} onClick={() => add("hole")}>Add a hole</button>
          <button type="button" className="btn btn--secondary btn--sm" disabled={locked || total >= MAX_REGIONS} onClick={() => add("damage")}>Add a damaged region</button>
          <span className="hint">A hole is material missing inside the piece. Damage is material you will not use, and may reach the edge. Both are kept out of every plan.</span>
        </div>
      </div>

      <div className="field">
        <label htmlFor={`${id}-flute`}>Flute (corrugation) direction</label>
        <select id={`${id}-flute`} value={form.flute} disabled={locked} onChange={(e) => set({ flute: e.target.value as "" | FluteDir })}>
          <option value="">Unknown or not applicable</option>
          {(Object.keys(FLUTE_LABELS) as FluteDir[]).map((k) => <option key={k} value={k}>{FLUTE_LABELS[k]}</option>)}
        </select>
        <p className="hint">Directions are relative to the length (x) and width (y) of the piece as drawn below. A design that needs its grain along the flutes is placed only in orientations that keep it.</p>
      </div>

      <div aria-live="polite" data-testid="geometry-status">
        {ev.notes.map((m) => <p key={m} className="hint">{m}</p>)}
        {ev.invalid && (ev.issues.length > 0) && (
          <div className="notice notice--danger" role="alert" data-testid="geometry-rejected">
            <strong>This geometry cannot be saved.</strong>
            <ul>{ev.issues.map((i) => <li key={i.message}>{i.message}</li>)}</ul>
          </div>
        )}
        {ev.shape && (
          <p className="hint mono" data-testid="geometry-valid">Valid geometry. Usable area {(ev.shape.usable_area_mm2 / 100).toFixed(2)} cm² ({ev.shape.usable_area_mm2.toFixed(1)} mm²) after {ev.shape.holes.length} hole(s) and {ev.shape.damage.length} damaged region(s).</p>
        )}
      </div>

      <GeometryPreview rect={ev.drawing.rect} outline={ev.drawing.outline} outlineBad={ev.drawing.outlineBad} regions={ev.drawing.regions} />
    </fieldset>
  );
}
