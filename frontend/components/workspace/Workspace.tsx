"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import AssembledView, { sourcesFromPlacement } from "@/components/geometry/AssembledView";
import CompatibilityPanel from "@/components/results/CompatibilityPanel";
import LayoutResults from "@/components/results/LayoutResults";
import { FeatureStatus, ProjectStatusBadge, VerdictBadge } from "@/components/ui/Badge";
import Icon from "@/components/ui/Icon";
import PageHeader from "@/components/ui/PageHeader";
import { EmptyState, ErrorState, Loading, Notice } from "@/components/ui/States";
import { ApiError, checkCompatibility, type CompatibilityResult, type MaterialPayload, type PlanSettings } from "@/lib/api";
import { area, plural } from "@/lib/format";
import { useDesignById, useDesigns, usePreferences, useScraps, useStore } from "@/lib/hooks";
import { payloadsFor } from "@/lib/materials";
import { StorageError } from "@/lib/storage";
import { validateSettings } from "@/lib/storage/preferences";
import { deriveStatus, staleReasons, validateProjectName, type ProjectRecord } from "@/lib/storage/projectTypes";
import MaterialPicker, { MAX_SELECTED } from "./MaterialPicker";
import SettingsForm from "./SettingsForm";

const STEPS = ["Select materials", "Select a design", "Check compatibility", "Fabrication layout", "Save project"] as const;

type Check =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "error"; error: string; details: string[] }
  | { status: "ready"; result: CompatibilityResult; materials: MaterialPayload[]; at: string; key: string };

export default function Workspace() {
  const params = useSearchParams();
  const router = useRouter();
  const scraps = useScraps();
  const prefs = usePreferences();
  const designs = useDesigns();
  const { store, changed } = useStore();
  const nameId = useId();

  const [step, setStep] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const [designId, setDesignId] = useState("");
  const [settings, setSettings] = useState<PlanSettings | null>(null);
  const [check, setCheck] = useState<Check>({ status: "idle" });
  const [project, setProject] = useState<ProjectRecord | null>(null);
  const [name, setName] = useState("");
  const [notes, setNotes] = useState("");
  const [saveMsg, setSaveMsg] = useState<{ tone: "ok" | "danger"; text: string } | null>(null);
  const [missingProject, setMissingProject] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const loggedKey = useRef<string | null>(null);
  const initialised = useRef(false);

  const scrapList = useMemo(() => (scraps.status === "ready" ? scraps.data.scraps : null), [scraps]);

  // Initialise once from the URL: ?project=, ?design=, ?scraps=a,b
  useEffect(() => {
    if (initialised.current || !scrapList || prefs.status !== "ready" || !store) return;
    initialised.current = true;
    const pid = params.get("project");
    const ids = (params.get("scraps") ?? "").split(",").filter((id) => scrapList.some((s) => s.id === id));
    const d = params.get("design");
    if (!pid) {
      setSettings(prefs.data);
      if (ids.length) setSelected(ids.slice(0, MAX_SELECTED));
      if (d) setDesignId(d);
      setStep(d && ids.length ? 2 : ids.length ? 1 : 0);
      return;
    }
    store.projects.get(pid).then((p) => {
      if (!p) {
        setMissingProject(true);
        setSettings(prefs.data);
        return;
      }
      setProject(p);
      setName(p.name);
      setNotes(p.notes);
      setSelected(p.scrap_ids.filter((id) => scrapList.some((s) => s.id === id)));
      setDesignId(p.design_id);
      setSettings(p.settings);
      setStep(p.check ? 3 : p.design_id ? 2 : 0);
      if (p.check) {
        const key = JSON.stringify({ designId: p.design_id, materials: p.check.materials, settings: p.settings });
        setCheck({ status: "ready", result: p.check.result, materials: p.check.materials, at: p.check.at, key });
        loggedKey.current = key;
      }
    }, () => setMissingProject(true));
  }, [scrapList, prefs, store, params]);

  // Default the design when only one exists
  useEffect(() => {
    if (!designId && designs.status === "ready" && designs.data.length === 1 && step >= 1) setDesignId(designs.data[0].id);
  }, [designs, designId, step]);

  // Generated designs are not in the registry list, so look the selected one up by ID
  const design = useDesignById(designId || null);
  const designOptions = designs.status === "ready"
    ? [...(design && !designs.data.some((d) => d.id === design.id) ? [design] : []), ...designs.data]
    : [];
  const materials = useMemo(
    () => (scrapList ? payloadsFor(selected, scrapList, design?.part_count ?? 4) : []),
    [selected, scrapList, design],
  );
  const settingsError = settings ? validateSettings(settings) : "Loading";
  const inputKey = JSON.stringify({ designId, materials, settings });

  // Re-run the engine whenever inputs change once the user has reached step 3
  useEffect(() => {
    if (step < 2 || !designId || !materials.length || !settings || settingsError) return;
    if (check.status === "ready" && check.key === inputKey) return;
    let alive = true;
    setCheck({ status: "loading" });
    const t = setTimeout(() => {
      checkCompatibility({ design_id: designId, materials, settings }).then(
        (result) => {
          if (!alive) return;
          setCheck({ status: "ready", result, materials, at: new Date().toISOString(), key: inputKey });
          if (loggedKey.current !== inputKey && store) {
            loggedKey.current = inputKey;
            void store.activity.log("compatibility_checked", `${design?.name ?? designId}: ${result.summary}`, "/workspace").then(changed);
          }
        },
        (e: unknown) => alive && setCheck({
          status: "error",
          error: e instanceof ApiError ? e.message : "The check failed.",
          details: e instanceof ApiError ? e.details : [],
        }),
      );
    }, 350);
    return () => {
      alive = false;
      clearTimeout(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- inputKey captures the inputs
  }, [inputKey, step, attempt]);

  if (!scrapList || !settings) {
    if (scraps.status === "error") return <div className="page"><ErrorState message={scraps.error} /></div>;
    return <div className="page"><Loading label="Opening workspace…" /></div>;
  }

  const current = check.status === "ready" && check.key === inputKey ? check : null;
  const result = current?.result ?? null;
  const canGo = [true, selected.length > 0, selected.length > 0 && !!designId, !!result, !!result];
  const stale = project ? staleReasons(project, scrapList) : [];

  function pickDesign(id: string) {
    setDesignId(id);
    const d = designOptions.find((x) => x.id === id);
    void store?.activity.log("design_selected", `Selected design: ${d?.name ?? id}`, `/designs/${id}`).then(changed);
  }

  async function onSave(e: React.FormEvent) {
    e.preventDefault();
    if (!store || !settings) return;
    const err = validateProjectName(name);
    if (err) {
      setSaveMsg({ tone: "danger", text: err });
      return;
    }
    try {
      const saved = await store.projects.save(project?.id ?? null, {
        name, notes, design_id: designId, scrap_ids: selected, settings,
        check: current ? { at: current.at, materials: current.materials, result: current.result } : project?.check ?? null,
      }, project ? "Project updated from Workspace" : "Project created");
      setProject(saved);
      await store.activity.log("project_saved", `Saved project “${saved.name}”`, `/projects/${saved.id}`);
      changed();
      setSaveMsg({ tone: "ok", text: `Saved “${saved.name}”.` });
      router.replace(`/workspace?project=${saved.id}`, { scroll: false });
    } catch (e2) {
      setSaveMsg({ tone: "danger", text: e2 instanceof StorageError ? e2.message : "The project could not be saved." });
    }
  }

  return (
    <div className="page page--workspace">
      <PageHeader
        title={project ? project.name : "Workspace"}
        description="Select material, choose a design, check that it fits and inspect the cutting layout."
        actions={project && <ProjectStatusBadge status={deriveStatus(project)} />}
      />
      {missingProject && <Notice tone="warn">That project could not be found. You are starting a new one.</Notice>}
      {stale.length > 0 && (
        <Notice tone="warn" title="Material changed since this project was checked.">
          {stale.join(" ")} The layout is re-checked with current measurements when you open the compatibility step.
        </Notice>
      )}

      <ol className="stepper" aria-label="Workspace steps">
        {STEPS.map((label, i) => (
          <li key={label}>
            <button type="button" className={`stepper__btn ${i === step ? "is-current" : ""} ${i < step ? "is-done" : ""}`}
              disabled={!canGo[i]} aria-current={i === step ? "step" : undefined} onClick={() => setStep(i)}>
              <span className="stepper__num" aria-hidden="true">{i < step ? <Icon name="check" size={14} /> : i + 1}</span>
              {label}
            </button>
          </li>
        ))}
      </ol>

      <div className="ws-grid">
        <section className="panel ws-main" aria-labelledby="ws-step-title">
          <h2 id="ws-step-title" className="panel__title">Step {step + 1}. {STEPS[step]}</h2>

          {step === 0 && <MaterialPicker scraps={scrapList} selected={selected} onChange={setSelected} />}

          {step === 1 && (
            designs.status === "loading" ? <Loading label="Loading designs…" />
              : designs.status === "error" ? <ErrorState message={designs.error} onRetry={designs.retry} />
                : (
                  <fieldset className="design-pick">
                    <legend className="sr-only">Designs</legend>
                    {designOptions.length > 0 && (
                      <p className="muted small">
                        <Link href="/designs">See the built-in designs that fit your scraps</Link> to pick a design sized to them.
                      </p>
                    )}
                    {designOptions.map((d) => (
                      <label key={d.id} className={`pick pick--design ${designId === d.id ? "is-selected" : ""}`}>
                        <input type="radio" name="design" checked={designId === d.id} onChange={() => pickDesign(d.id)} aria-label={d.name} />
                        <span className="pick__art"><AssembledView assembly={d.assembly} size={d.assembled_size_mm} compact /></span>
                        <span className="pick__main">
                          <span><strong>{d.name}</strong> <FeatureStatus status={d.status} /></span>
                          <span className="muted small">{d.summary}</span>
                          <span className="small mono">{d.part_count} parts · {d.min_thickness_mm}–{d.max_thickness_mm} mm · {area(d.total_part_area_mm2)}</span>
                        </span>
                      </label>
                    ))}
                  </fieldset>
                )
          )}

          {step === 2 && (
            <div className="stack">
              <details className="settings-box" open>
                <summary>Layout settings</summary>
                <SettingsForm value={settings} onChange={setSettings} idPrefix="ws" />
              </details>
              {materials.length < selected.length && (
                <Notice tone="warn">Some selected scraps are used up and were left out of the check.</Notice>
              )}
              <CheckView check={check} result={result} onRetry={() => setAttempt((a) => a + 1)} settingsError={settingsError} />
            </div>
          )}

          {step === 3 && (
            <div aria-live="polite">
              {check.status === "loading" && <Loading label="Updating layout…" />}
              {result?.placement ? (
                <div className="stack">
                  <LayoutResults placement={result.placement} designParts={design?.geometry} />
                  {design && design.assembly.length > 0 && (
                    <section className="sheet-card" aria-labelledby="finished-title">
                      <header>
                        <strong id="finished-title">Finished {design.name.toLowerCase()}</strong>
                        <span className="muted">
                          {result.placement.unplaced.length
                            ? `${result.placement.unplaced.join(", ")} not yet covered by your material`
                            : "built from the scraps selected above"}
                        </span>
                      </header>
                      <AssembledView assembly={design.assembly} size={design.assembled_size_mm}
                        sources={sourcesFromPlacement(result.placement)} />
                    </section>
                  )}
                </div>
              ) : result ? (
                <EmptyState icon="info" title="No layout for this selection" message={result.summary}
                  action={{ label: "Back to compatibility", onClick: () => setStep(2) }} />
              ) : check.status === "error" ? <ErrorState message={check.error} onRetry={() => setAttempt((a) => a + 1)} /> : null}
            </div>
          )}

          {step === 4 && (
            <form className="stack" onSubmit={(e) => void onSave(e)} noValidate aria-label="Save project">
              <div className="field">
                <label htmlFor={nameId}>Project name</label>
                <input id={nameId} type="text" maxLength={80} value={name} placeholder="e.g. Desk phone stand"
                  onChange={(e) => setName(e.target.value)} />
              </div>
              <div className="field">
                <label htmlFor={`${nameId}-notes`}>Notes <span className="optional">optional</span></label>
                <textarea id={`${nameId}-notes`} rows={3} maxLength={1000} value={notes} onChange={(e) => setNotes(e.target.value)} />
              </div>
              <p className="muted small">
                Saves the selected scraps, the design, layout settings and the latest compatibility result with its validated layout.
              </p>
              <div className="row">
                <button type="submit" className="btn btn--primary" disabled={!store}>{project ? "Save changes" : "Save project"}</button>
                {project && (
                  <>
                    <Link href={`/fabrication?project=${project.id}`} className="btn btn--secondary"><Icon name="scissors" /> Open in Fabrication Studio</Link>
                    <Link href={`/projects/${project.id}`} className="btn btn--ghost">View project</Link>
                  </>
                )}
              </div>
              <div aria-live="polite">{saveMsg && <Notice tone={saveMsg.tone}>{saveMsg.text}</Notice>}</div>
            </form>
          )}

          <div className="step-nav">
            <button type="button" className="btn btn--secondary" disabled={step === 0} onClick={() => setStep(step - 1)}>
              <Icon name="arrowLeft" /> Back
            </button>
            {step < STEPS.length - 1 && (
              <button type="button" className="btn btn--primary" disabled={!canGo[step + 1]} onClick={() => setStep(step + 1)}>
                Next: {STEPS[step + 1]} <Icon name="arrowRight" />
              </button>
            )}
          </div>
        </section>

        <aside className="panel ws-side" aria-label="Selection summary">
          <h2 className="panel__title">Summary</h2>
          <dl className="spec spec--stack">
            <div><dt>Materials</dt><dd>{selected.length ? plural(selected.length, "scrap") : "None selected"}</dd></div>
            <div><dt>Design</dt><dd>{design?.name ?? "None selected"}</dd></div>
            <div><dt>Clearance / margin</dt><dd className="mono">{settings.clearance_mm} / {settings.edge_margin_mm} mm</dd></div>
            <div><dt>Result</dt><dd>{result ? <VerdictBadge verdict={result.verdict} /> : check.status === "loading" ? "Checking…" : "Not checked"}</dd></div>
            {result?.placement && (
              <div><dt>Placed</dt><dd className="mono">{result.placement.placed.length} of {result.placement.placed.length + result.placement.unplaced.length} parts</dd></div>
            )}
          </dl>
        </aside>
      </div>
    </div>
  );
}

function CheckView({ check, result, onRetry, settingsError }: { check: Check; result: CompatibilityResult | null; onRetry: () => void; settingsError?: string }) {
  if (settingsError) return <Notice tone="warn">{settingsError}</Notice>;
  if (check.status === "error") {
    return <ErrorState title="The check could not run" message={[check.error, ...check.details].join(" ")} onRetry={onRetry} />;
  }
  if (!result) return <Loading label="Checking compatibility with the geometry engine…" />;
  return <CompatibilityPanel result={result} />;
}
