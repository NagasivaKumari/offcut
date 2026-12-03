"use client";

import type { PlanSettings } from "@/lib/api";
import { ROTATIONS } from "@/lib/storage/preferences";

interface Props {
  value: PlanSettings;
  onChange: (v: PlanSettings) => void;
  idPrefix: string;
}

export default function SettingsForm({ value, onChange, idPrefix }: Props) {
  const num = (v: string) => (v === "" ? NaN : Number(v));
  const toggleRot = (r: number) => {
    const next = value.rotations.includes(r) ? value.rotations.filter((x) => x !== r) : [...value.rotations, r].sort((a, b) => a - b);
    onChange({ ...value, rotations: next });
  };
  const clearanceBad = !(value.clearance_mm >= 0 && value.clearance_mm <= 50);
  const marginBad = !(value.edge_margin_mm >= 0 && value.edge_margin_mm <= 100);

  return (
    <div className="settings-form">
      <div className="field">
        <label htmlFor={`${idPrefix}-clear`}>Cutting clearance (mm)</label>
        <input id={`${idPrefix}-clear`} type="number" min={0} max={50} step={0.5} value={Number.isNaN(value.clearance_mm) ? "" : value.clearance_mm}
          aria-invalid={clearanceBad || undefined} aria-describedby={`${idPrefix}-clear-hint`}
          onChange={(e) => onChange({ ...value, clearance_mm: num(e.target.value) })} />
        <p id={`${idPrefix}-clear-hint`} className={clearanceBad ? "field__error" : "hint"}>
          {clearanceBad ? "Use 0 to 50 mm." : "Minimum gap between parts. Knife: 2–3 mm. Laser: about 1 mm."}
        </p>
      </div>
      <div className="field">
        <label htmlFor={`${idPrefix}-margin`}>Edge margin (mm)</label>
        <input id={`${idPrefix}-margin`} type="number" min={0} max={100} step={0.5} value={Number.isNaN(value.edge_margin_mm) ? "" : value.edge_margin_mm}
          aria-invalid={marginBad || undefined} aria-describedby={`${idPrefix}-margin-hint`}
          onChange={(e) => onChange({ ...value, edge_margin_mm: num(e.target.value) })} />
        <p id={`${idPrefix}-margin-hint`} className={marginBad ? "field__error" : "hint"}>
          {marginBad ? "Use 0 to 100 mm." : "Keeps parts away from worn or uneven scrap edges."}
        </p>
      </div>
      <fieldset className="field">
        <legend>Allowed rotations</legend>
        <div className="row">
          {ROTATIONS.map((r) => (
            <label key={r} className="check">
              <input type="checkbox" checked={value.rotations.includes(r)} onChange={() => toggleRot(r)} /> {r}°
            </label>
          ))}
        </div>
        {value.rotations.length === 0 && <p className="field__error" role="alert">Allow at least one rotation.</p>}
      </fieldset>
    </div>
  );
}
