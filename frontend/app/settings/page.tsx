"use client";

import { useEffect, useState } from "react";
import { FeatureStatus } from "@/components/ui/Badge";
import PageHeader from "@/components/ui/PageHeader";
import { ErrorState, Loading, Notice } from "@/components/ui/States";
import SettingsForm from "@/components/workspace/SettingsForm";
import type { PlanSettings } from "@/lib/api";
import { usePreferences, useStore } from "@/lib/hooks";
import { DEFAULT_SETTINGS, validateSettings } from "@/lib/storage/preferences";

const FEATURES: [string, "Implemented" | "Experimental" | "Planned"][] = [
  ["Scrap inventory with photos (IndexedDB in this browser)", "Implemented"],
  ["Shape-aware placement on real part outlines", "Implemented"],
  ["Independent layout validation", "Implemented"],
  ["Material compatibility (thickness, size, area, quantity)", "Implemented"],
  ["Combined cutting sheets and per-part SVGs", "Implemented"],
  ["Projects with history and fabrication confirmation", "Implemented"],
  ["AI design discovery from your scraps (needs operator setup and approval; no result is ever invented)", "Experimental"],
  ["Template library (one registered phone stand and four size-fitted families), separate from discovery", "Experimental"],
  ["More designs in the library", "Planned"],
  ["Import from an export file", "Planned"],
  ["Sync across devices and accounts", "Planned"],
  ["AI help to describe materials or explain results", "Planned"],
];

export default function SettingsPage() {
  const prefs = usePreferences();
  const { store } = useStore();
  const [draft, setDraft] = useState<PlanSettings | null>(null);
  const [msg, setMsg] = useState<{ tone: "ok" | "danger"; text: string } | null>(null);
  const [usage, setUsage] = useState<string | null>(null);

  useEffect(() => {
    if (prefs.status === "ready" && !draft) setDraft(prefs.data);
  }, [prefs, draft]);

  useEffect(() => {
    navigator.storage?.estimate?.().then((e) => {
      if (e.usage !== undefined) setUsage(`${(e.usage / 1024 / 1024).toFixed(1)} MB used`);
    });
  }, []);

  if (prefs.status === "error") return <div className="page"><ErrorState message={prefs.error} /></div>;
  if (!draft) return <div className="page"><Loading /></div>;
  const error = validateSettings(draft);

  async function onSave(e: React.FormEvent) {
    e.preventDefault();
    if (error || !draft || !store) return;
    try {
      await store.preferences.set(draft);
      setMsg({ tone: "ok", text: "Defaults saved. New checks use them." });
    } catch {
      setMsg({ tone: "danger", text: "The defaults could not be saved." });
    }
  }

  async function onExport() {
    if (!store) return;
    const [scraps, projects, activity] = await Promise.all([store.scraps.list(), store.projects.list(), store.activity.list()]);
    const data = {
      exported_at: new Date().toISOString(),
      note: "Offcut export. Photos are not included.",
      scraps: scraps.scraps,
      projects: projects.projects,
      activity,
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `offcut-export-${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <div className="page page--narrow">
      <PageHeader title="Settings" description="Defaults for new compatibility checks, and the data stored in this browser." />
      <div aria-live="polite">{msg && <Notice tone={msg.tone}>{msg.text}</Notice>}</div>

      <section className="panel">
        <h2 className="panel__title">Layout defaults</h2>
        <form onSubmit={(e) => void onSave(e)} noValidate className="stack">
          <SettingsForm value={draft} onChange={setDraft} idPrefix="pref" />
          <p className="muted small">All dimensions are millimetres.</p>
          <div className="row">
            <button type="submit" className="btn btn--primary" disabled={!!error || !store}>Save defaults</button>
            <button type="button" className="btn btn--ghost" onClick={() => setDraft(DEFAULT_SETTINGS)}>Reset to 3 mm / 5 mm</button>
          </div>
        </form>
      </section>

      <section className="panel">
        <h2 className="panel__title">Your data</h2>
        <p>
          Scraps, photos, projects and activity are stored in this browser&apos;s IndexedDB. Nothing is uploaded.
          Data does not sync to other devices and is lost if you clear this site&apos;s data.
        </p>
        {usage && <p className="muted small">Storage: {usage}.</p>}
        <button type="button" className="btn btn--secondary" onClick={() => void onExport()} disabled={!store}>Export data (JSON)</button>
      </section>

      <section className="panel">
        <h2 className="panel__title">Feature status</h2>
        <ul className="feature-list">
          {FEATURES.map(([label, status]) => <li key={label}><span>{label}</span><FeatureStatus status={status} /></li>)}
        </ul>
        <p className="muted small">No physical prototype of any design has been built or tested. Layout results are geometric checks only.</p>
      </section>
    </div>
  );
}
