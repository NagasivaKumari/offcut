"use client";

import { useEffect, useId, useMemo, useState } from "react";
import Dialog from "@/components/ui/Dialog";
import Icon from "@/components/ui/Icon";
import { Notice } from "@/components/ui/States";
import { useScrapImage, useStore } from "@/lib/hooks";
import { EMPTY_GEOMETRY, evaluateGeometryForm, geometryFormFromScrap, geometryInput, type GeometryForm } from "@/lib/geometry/formGeometry";
import {
  CATEGORY_LABELS, CONDITIONS, CONDITION_LABELS, IMAGE_MIMES, LIMITS, MATERIAL_CATEGORIES, MAX_IMAGE_BYTES,
  StorageError, validateImageFile, validateScrapInput,
  type MaterialCategory, type MaterialCondition, type ScrapFieldErrors, type ScrapInput, type ScrapLock, type ScrapRecord,
} from "@/lib/storage";
import GeometryFields from "./GeometryFields";

interface FormState {
  name: string; category: MaterialCategory; material_type: string; length: string; width: string;
  thickness: string; quantity: string; condition: MaterialCondition; description: string; notes: string;
  geometry: GeometryForm;
}

const EMPTY: FormState = {
  name: "", category: "cardboard", material_type: "", length: "", width: "", thickness: "",
  quantity: "1", condition: "good", description: "", notes: "", geometry: EMPTY_GEOMETRY,
};

function fromScrap(s: ScrapRecord): FormState {
  return {
    name: s.name, category: s.category, material_type: s.material_type, length: String(s.length_mm),
    width: String(s.width_mm), thickness: s.thickness_mm === null ? "" : String(s.thickness_mm),
    quantity: String(s.quantity), condition: s.condition, description: s.description, notes: s.notes,
    geometry: geometryFormFromScrap(s),
  };
}

const toNum = (v: string) => (v.trim() === "" ? NaN : Number(v));

/** The record to save. With an outline, length and width are the outline's bounding box, never typed. */
export function toInput(f: FormState): ScrapInput {
  const ev = evaluateGeometryForm(f.geometry, f.length, f.width);
  return {
    name: f.name, category: f.category, material_type: f.material_type,
    length_mm: toNum(f.length), width_mm: toNum(f.width), thickness_mm: toNum(f.thickness),
    quantity: toNum(f.quantity), condition: f.condition, description: f.description, notes: f.notes,
    ...geometryInput(f.geometry, ev),
  };
}

/** Field errors as the form shows them: with an outline, length and width are derived from it, so they are never reported as missing. */
function validateForm(f: FormState): ScrapFieldErrors {
  const e = validateScrapInput(toInput(f));
  if (f.geometry.mode === "outline") { delete e.length_mm; delete e.width_mm; }
  return e;
}

type PendingImage = { kind: "keep" } | { kind: "remove" } | { kind: "new"; file: File; url: string };

interface Props {
  open: boolean;
  scrap?: ScrapRecord;
  /** When saved plans or remnants refer to this scrap, what describes its stock cannot be edited. */
  lock?: ScrapLock | null;
  onClose: () => void;
  onSaved?: (s: ScrapRecord) => void;
}

export default function ScrapFormDialog({ open, scrap, lock = null, onClose, onSaved }: Props) {
  const { store, changed } = useStore();
  const [form, setForm] = useState<FormState>(EMPTY);
  const [errors, setErrors] = useState<ScrapFieldErrors>({});
  const [submitted, setSubmitted] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [imageError, setImageError] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingImage>({ kind: "keep" });
  const [savedId, setSavedId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const existingUrl = useScrapImage(scrap?.id ?? "", pending.kind === "keep" ? scrap?.image?.updated_at : null);
  const formId = useId();
  const ev = useMemo(() => evaluateGeometryForm(form.geometry, form.length, form.width), [form.geometry, form.length, form.width]);
  const lockedReason = lock?.locked ? lock.reason : null;
  const stockLocked = lockedReason !== null;
  const derived = form.geometry.mode === "outline";
  const dimValue = (k: "length" | "width") => (derived ? (ev.shape ? String(k === "length" ? ev.shape.length_mm : ev.shape.width_mm) : "") : form[k]);

  useEffect(() => {
    if (!open) return;
    setForm(scrap ? fromScrap(scrap) : EMPTY);
    setErrors({});
    setSubmitted(false);
    setSaveError(null);
    setImageError(null);
    setPending({ kind: "keep" });
    setSavedId(null);
    // Reset only when the dialog opens or a different scrap is edited. A re-read of the same scrap (after a refused save, or a change in
    // another tab) must not wipe what the user typed or the explanation of why the save was refused.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, scrap?.id]);

  useEffect(() => () => {
    if (pending.kind === "new") URL.revokeObjectURL(pending.url);
  }, [pending]);

  function set<K extends keyof FormState>(key: K, value: FormState[K]) {
    const next = { ...form, [key]: value };
    setForm(next);
    if (submitted) setErrors(validateForm(next));
  }

  async function onFile(file: File | undefined) {
    if (!file) return;
    setImageError(null);
    const check = await validateImageFile(file);
    if (!check.ok) {
      setImageError(check.message);
      return;
    }
    setPending({ kind: "new", file, url: URL.createObjectURL(file) });
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!store) return;
    setSubmitted(true);
    const input = toInput(form);
    const errs = validateForm(form);
    setErrors(errs);
    if (ev.invalid || Object.keys(errs).length) return;

    setBusy(true);
    setSaveError(null);
    try {
      // A record created on an earlier attempt (photo failed) is updated, not duplicated
      const targetId = scrap?.id ?? savedId;
      let saved = targetId ? await store.scraps.update(targetId, input) : await store.scraps.create(input);
      setSavedId(saved.id);
      if (pending.kind === "new") {
        saved = await store.scraps.setImage(saved.id, pending.file);
        await store.activity.log("image_added", `Photo added to ${saved.name} (${saved.id})`, `/scraps/${saved.id}`);
      } else if (pending.kind === "remove" && scrap?.image) {
        saved = await store.scraps.removeImage(saved.id);
        await store.activity.log("image_removed", `Photo removed from ${saved.name} (${saved.id})`, `/scraps/${saved.id}`);
      }
      await store.activity.log(
        targetId ? "scrap_updated" : "scrap_added",
        `${targetId ? "Updated" : "Added"} ${saved.name} (${saved.id}), ${saved.length_mm} × ${saved.width_mm} mm`,
        `/scraps/${saved.id}`,
      );
      changed();
      onSaved?.(saved);
      onClose();
    } catch (err) {
      const se = err instanceof StorageError ? err : null;
      if (se?.fieldErrors) setErrors(se.fieldErrors as ScrapFieldErrors);
      setSaveError(se ? se.message : "The scrap could not be saved.");
      changed();
    } finally {
      setBusy(false);
    }
  }

  const preview = pending.kind === "new" ? pending.url : pending.kind === "keep" ? existingUrl : null;
  const field = (key: keyof ScrapInput) => ({
    "aria-invalid": errors[key] ? true : undefined,
    "aria-describedby": errors[key] ? `${formId}-${key}-err` : undefined,
  });
  const err = (key: keyof ScrapInput) =>
    errors[key] && <p id={`${formId}-${key}-err`} className="field__error">{errors[key]}</p>;

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={scrap ? `Edit ${scrap.name}` : "Add a scrap"}
      wide
      footer={
        <>
          <button type="button" className="btn btn--secondary" onClick={onClose}>Cancel</button>
          <button type="submit" form={formId} className="btn btn--primary" disabled={busy || !store}>
            {busy && <span className="spinner" aria-hidden="true" />}
            {scrap ? "Save changes" : "Add scrap"}
          </button>
        </>
      }
    >
      <form id={formId} onSubmit={onSubmit} noValidate className="scrap-form" aria-label={scrap ? "Edit scrap" : "Add scrap"}>
        <div className="scrap-form__photo">
          <span className="field__label">Photo <span className="tag">Reference only</span></span>
          <div className="photo-drop">
            {preview ? (
              // eslint-disable-next-line @next/next/no-img-element -- local blob URL
              <img src={preview} alt="Selected scrap photo" />
            ) : (
              <span className="photo-drop__empty"><Icon name="image" size={28} />No photo</span>
            )}
          </div>
          <div className="row">
            <label className="btn btn--secondary btn--sm file-btn">
              {preview ? "Replace photo" : "Upload photo"}
              <input type="file" accept={IMAGE_MIMES.join(",")} aria-label="Photo file"
                onChange={(e) => { void onFile(e.target.files?.[0]); e.target.value = ""; }} />
            </label>
            {preview && (
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => setPending({ kind: "remove" })}>
                Remove photo
              </button>
            )}
          </div>
          {imageError && <p className="field__error" role="alert">{imageError}</p>}
          <p className="hint">JPG, PNG or WebP up to {MAX_IMAGE_BYTES / (1024 * 1024)} MB. Photos help you recognise a piece. Offcut never measures from them.</p>
        </div>

        <div className="scrap-form__fields">
          {lockedReason && <Notice tone="warn" title="Part of this scrap is locked."><span data-testid="stock-locked">{lockedReason}</span> You can still edit its name, material type, condition, description and notes.</Notice>}
          <fieldset className="fieldset">
            <legend>Used by the geometry engine</legend>
            <div className="grid-3">
              <div className="field">
                <label htmlFor={`${formId}-length`}>Length (mm)</label>
                <input id={`${formId}-length`} type="number" inputMode="decimal" min={LIMITS.DIM_MIN_MM} max={LIMITS.DIM_MAX_MM} step="0.1"
                  value={dimValue("length")} readOnly={derived} disabled={stockLocked} onChange={(e) => set("length", e.target.value)} {...field("length_mm")} />
                {err("length_mm")}
              </div>
              <div className="field">
                <label htmlFor={`${formId}-width`}>Width (mm)</label>
                <input id={`${formId}-width`} type="number" inputMode="decimal" min={LIMITS.DIM_MIN_MM} max={LIMITS.DIM_MAX_MM} step="0.1"
                  value={dimValue("width")} readOnly={derived} disabled={stockLocked} onChange={(e) => set("width", e.target.value)} {...field("width_mm")} />
                {err("width_mm")}
              </div>
              <div className="field">
                <label htmlFor={`${formId}-thick`}>Thickness (mm)</label>
                <input id={`${formId}-thick`} type="number" inputMode="decimal" min={LIMITS.THICKNESS_MIN_MM} max={LIMITS.THICKNESS_MAX_MM} step="0.1"
                  value={form.thickness} disabled={stockLocked} onChange={(e) => set("thickness", e.target.value)} {...field("thickness_mm")} />
                {err("thickness_mm")}
              </div>
              <div className="field">
                <label htmlFor={`${formId}-qty`}>Quantity</label>
                <input id={`${formId}-qty`} type="number" inputMode="numeric" min={LIMITS.QUANTITY_MIN} max={LIMITS.QUANTITY_MAX} step="1"
                  value={form.quantity} disabled={stockLocked} onChange={(e) => set("quantity", e.target.value)} {...field("quantity")} />
                {err("quantity")}
              </div>
              <div className="field">
                <label htmlFor={`${formId}-cat`}>Material category</label>
                <select id={`${formId}-cat`} value={form.category} disabled={stockLocked} onChange={(e) => set("category", e.target.value as MaterialCategory)} {...field("category")}>
                  {MATERIAL_CATEGORIES.map((c) => <option key={c} value={c}>{CATEGORY_LABELS[c]}</option>)}
                </select>
                {err("category")}
              </div>
            </div>
            <p className="hint">Measure with a ruler or calipers. For cardboard, measure the thickness in a few places.{derived ? " Length and width come from the outline below." : ""}</p>
          </fieldset>

          <GeometryFields form={form.geometry} evaluation={ev} lockedReason={lockedReason} disabled={busy}
            onChange={(g) => set("geometry", g)} />

          <fieldset className="fieldset">
            <legend>For your reference</legend>
            <div className="grid-3">
              <div className="field">
                <label htmlFor={`${formId}-name`}>Scrap name</label>
                <input id={`${formId}-name`} type="text" maxLength={LIMITS.NAME_MAX} placeholder="e.g. Shoebox lid"
                  value={form.name} onChange={(e) => set("name", e.target.value)} {...field("name")} />
                {err("name")}
              </div>
              <div className="field">
                <label htmlFor={`${formId}-type`}>Material type</label>
                <input id={`${formId}-type`} type="text" maxLength={LIMITS.MATERIAL_TYPE_MAX} placeholder="e.g. Single-wall E-flute"
                  value={form.material_type} onChange={(e) => set("material_type", e.target.value)} {...field("material_type")} />
                {err("material_type")}
              </div>
              <div className="field">
                <label htmlFor={`${formId}-cond`}>Condition</label>
                <select id={`${formId}-cond`} value={form.condition} onChange={(e) => set("condition", e.target.value as MaterialCondition)} {...field("condition")}>
                  {CONDITIONS.map((c) => <option key={c} value={c}>{CONDITION_LABELS[c]}</option>)}
                </select>
                {err("condition")}
              </div>
            </div>
            <div className="field">
              <label htmlFor={`${formId}-desc`}>Description <span className="optional">optional</span></label>
              <textarea id={`${formId}-desc`} rows={2} maxLength={LIMITS.NOTES_MAX} value={form.description}
                onChange={(e) => set("description", e.target.value)} {...field("description")} />
              {err("description")}
            </div>
            <div className="field">
              <label htmlFor={`${formId}-notes`}>Notes <span className="optional">optional</span></label>
              <textarea id={`${formId}-notes`} rows={2} maxLength={LIMITS.NOTES_MAX} value={form.notes}
                onChange={(e) => set("notes", e.target.value)} {...field("notes")} />
              {err("notes")}
            </div>
          </fieldset>

          <div aria-live="polite">
            {submitted && Object.keys(errors).length > 0 && (
              <p className="field__error" role="alert">Check the highlighted fields.</p>
            )}
            {saveError && <Notice tone="danger">{saveError}</Notice>}
          </div>
        </div>
      </form>
    </Dialog>
  );
}
