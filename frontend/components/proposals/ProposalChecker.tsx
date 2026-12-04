"use client";

import Link from "next/link";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Badge } from "@/components/ui/Badge";
import Icon from "@/components/ui/Icon";
import { EmptyState, ErrorState, Loading, Notice } from "@/components/ui/States";
import { ApiError, evaluateProposals, getProposalPrompt, type CompileOptions, type ProposalResult } from "@/lib/api";
import { dims } from "@/lib/format";
import { usePreferences, useProposalBatch, useRemnants, useScraps, useStore } from "@/lib/hooks";
import { MAX_SHEETS_TOTAL } from "@/lib/materials";
import { buildPlanningInventory } from "@/lib/production/inventory";
import { sourceKind } from "@/lib/discovery/componentMap";
import { loadDemoScenario } from "@/lib/proposals/demo";
import { parseProposalInput } from "@/lib/proposals/parseInput";
import { revisionFor, useStockClasses } from "@/lib/proposals/useStockClasses";
import { BATCH_VERSION, StorageError, type InventorySource, type ProposalBatch, type SavedBatch } from "@/lib/storage";
import ProposalReport from "./ProposalReport";
import StockClasses from "./StockClasses";


export default function ProposalChecker() {
  const scraps = useScraps();
  const remnants = useRemnants();
  const prefs = usePreferences();
  const stored = useProposalBatch();
  const { store, changed } = useStore();
  const demo = useMemo(() => loadDemoScenario(), []);
  const formId = useId();

  const [choice, setChoice] = useState<InventorySource | null>(null);
  const [text, setText] = useState("");
  const [origin, setOrigin] = useState("");
  const [busy, setBusy] = useState<"idle" | "check" | "prompt">("idle");
  const [error, setError] = useState<string | null>(null);
  const [saveWarning, setSaveWarning] = useState<string | null>(null);
  const [prompt, setPrompt] = useState<string | null>(null);
  const [latest, setLatest] = useState<ProposalBatch | null>(null);
  /** What was submitted in this session, by result index, and the exact text it came from. Not stored: a saved check keeps only the engine's answer. */
  const [submitted, setSubmitted] = useState<readonly unknown[] | null>(null);
  const [checkedText, setCheckedText] = useState<string | null>(null);
  /** After a check made in this session the input folds away so the result is first. */
  const [inputOpen, setInputOpen] = useState(false);
  const jsonRef = useRef<HTMLTextAreaElement>(null);
  const reportRef = useRef<HTMLDivElement>(null);
  // A check made in this session puts the reader at its result, wherever the Check button was.
  const checkedAt = latest?.saved_at ?? null;
  useEffect(() => {
    if (!checkedAt) return;
    reportRef.current?.scrollIntoView?.({ block: "start" });
    reportRef.current?.querySelector<HTMLElement>("#report-title")?.focus({ preventScroll: true });
  }, [checkedAt]);

  // The material set is known once the scraps and the saved remnants and cuts are read: the same stock Production Plan and Discover
  // Designs use, one physical piece per material (SCR-…#n, RMN-…), never a piece a saved plan has cut. A proposal can then name its
  // source pieces by the ids the plan will use. The stock classes (and their revision) are read for it.
  const stock = useMemo(
    () => (scraps.status === "ready" && remnants.status === "ready"
      ? buildPlanningInventory(scraps.data.scraps, remnants.data.remnants, remnants.data.cuts).pieces.map((p) => p.payload) : null),
    [scraps, remnants],
  );
  const scrapMaterials = useMemo(() => (stock === null ? null : stock.slice(0, MAX_SHEETS_TOTAL)), [stock]);
  const leftOut = stock === null ? 0 : stock.length - (scrapMaterials?.length ?? 0);
  const inventory: InventorySource = choice ?? (scrapMaterials && scrapMaterials.length > 0 ? "scraps" : "demo");
  const materialsOrNull = scrapMaterials === null ? null : inventory === "demo" ? demo.materials : scrapMaterials;
  const stockClasses = useStockClasses(materialsOrNull);

  if (scraps.status === "error") return <ErrorState message={scraps.error} />;
  if (remnants.status === "error") return <ErrorState message={remnants.error} />;
  if (scraps.status === "loading" || remnants.status === "loading" || prefs.status === "loading" || stored.status === "loading" || materialsOrNull === null || scrapMaterials === null) {
    return <Loading label="Opening your scraps and remnants…" />;
  }
  if (prefs.status === "error") return <ErrorState message={prefs.error} />;

  const materials = materialsOrNull;
  const settings = prefs.data;
  const shown = latest ?? (stored.status === "ready" ? stored.data : null);

  function loadSample() {
    setChoice("demo");
    setText(JSON.stringify({ proposals: demo.proposals }, null, 2));
    setOrigin(demo.originNote);
    setError(null);
  }

  async function makePrompt() {
    setError(null);
    setBusy("prompt");
    try {
      const p = await getProposalPrompt(materials);
      setPrompt(p);
      try {
        await navigator.clipboard.writeText(p);
      } catch {
        // clipboard may be blocked; the text stays visible to copy by hand
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The prompt could not be built.");
    } finally {
      setBusy("idle");
    }
  }

  async function check() {
    setError(null);
    setSaveWarning(null);
    const parsed = parseProposalInput(text);
    if (!parsed.ok) return setError(parsed.error);
    if (materials.length === 0) return setError("There is no material to check against. Add a scrap or use the demo inventory.");
    setBusy("check");
    try {
      // No interface for the minimum feature width yet: the server's provisional default (the thickness) is used and reported.
      // The revision is the one of the stock classes shown above for exactly these materials, or none (labels are then
      // refused by the server, never guessed).
      const compile_options: CompileOptions = { min_feature_mm: null, inventory_revision: revisionFor(stockClasses.state, materials) };
      const response = await evaluateProposals({
        materials, settings, origin_note: origin.trim().slice(0, 200), proposals: parsed.proposals, compile_options,
      });
      const batch: SavedBatch = {
        version: BATCH_VERSION, saved_at: new Date().toISOString(), inventory, materials, settings, compile_options, response,
      };
      setLatest({ ...batch, legacy: null });
      setSubmitted(parsed.proposals);
      setCheckedText(text);
      setInputOpen(false);
      if (store) {
        try {
          await store.proposals.set(batch);
          changed();
        } catch (e) {
          setSaveWarning(e instanceof StorageError ? e.message : "The result could not be saved in this browser.");
        }
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && e.code === "INVENTORY_STALE") {
        setError("The stock classes changed since they were shown, so nothing was checked. They have been read again: check the labels below and try again.");
        stockClasses.reload();
      } else {
        setError(e instanceof ApiError ? e.message + (e.details.length ? ` ${e.details.slice(0, 3).join(" ")}` : "") : "The check failed.");
      }
    } finally {
      setBusy("idle");
    }
  }

  /** Puts one proposal's JSON back in the editor. Only for what the app still has: the engine's parsed copy, or what was submitted. */
  function revise(r: ProposalResult) {
    const src = r.proposal ?? submitted?.[r.index] ?? null;
    if (src === null) return;
    setText(JSON.stringify({ proposals: [src] }, null, 2));
    setError(null);
    setInputOpen(true);
    setTimeout(() => jsonRef.current?.focus(), 0);
  }
  const busyNow = busy !== "idle";
  const edited = latest !== null && checkedText !== null && text !== checkedText;
  const inputShown = latest === null || inputOpen;
  const inventoryLabel = shown
    ? shown.inventory === "demo" ? demo.inventoryLabel : `your stock (${shown.materials.length} piece${shown.materials.length === 1 ? "" : "s"})`
    : "";

  const inputs = (
    <>
      <section className="panel" aria-labelledby={`${formId}-inv`}>
        <h2 id={`${formId}-inv`} className="panel__title">1. Choose the material to check against</h2>
        <fieldset className="field">
          <legend className="sr-only">Inventory</legend>
          <label className="choice">
            <input type="radio" name={`${formId}-inventory`} checked={inventory === "scraps"} disabled={scrapMaterials.length === 0}
              onChange={() => setChoice("scraps")} />
            <span>
              <strong>My scraps</strong>{" "}
              <span className="muted">{scrapMaterials.length === 0 ? "none available yet" : `and saved remnants: ${scrapMaterials.length} uncut piece${scrapMaterials.length === 1 ? "" : "s"}`}</span>
            </span>
          </label>
          <label className="choice">
            <input type="radio" name={`${formId}-inventory`} checked={inventory === "demo"} onChange={() => setChoice("demo")} />
            <span><strong>Demo inventory</strong> <Badge>Sample data</Badge> <span className="muted">not saved to My Scraps</span></span>
          </label>
        </fieldset>
        {materials.length === 0 ? (
          <EmptyState icon="layers" title="No material to check against" message="Record a leftover piece with its thickness, or switch to the demo inventory."
            action={{ label: "Add a scrap", href: "/scraps" }} />
        ) : (
          <ul className="inventory-list" aria-label="Material used for the check">
            {materials.map((m) => (
              <li key={m.id}>
                <span>{m.name} <span className="code">{m.id}</span>
                  {inventory === "scraps" && <span className="muted small"> {sourceKind(m.id) === "remnant" ? "saved remnant, derived from a cut layout, not measured" : "original scrap"}</span>}
                </span>
                <span className="mono">{dims(m.length_mm, m.width_mm, m.thickness_mm)} × {m.quantity}</span>
              </li>
            ))}
          </ul>
        )}
        {inventory === "scraps" && leftOut > 0 && (
          <Notice tone="warn" title={`${leftOut} piece(s) left out.`}>The engine checks at most {MAX_SHEETS_TOTAL} pieces at once; the first {MAX_SHEETS_TOTAL} by id are used.</Notice>
        )}
        {inventory === "scraps" && materials.length > 0 && (
          <p className="hint">Pieces cut by a saved production plan are not listed. A flat-sheet/2 part may name the pieces it is cut from in <code className="code">sources</code>, using the ids above.</p>
        )}
        {inventory === "demo" && (
          <Notice tone="neutral" title="Demo data.">{demo.note}</Notice>
        )}
        <StockClasses state={stockClasses.state} onRetry={stockClasses.reload} />
      </section>

      <section className="panel" aria-labelledby={`${formId}-in`}>
        <h2 id={`${formId}-in`} className="panel__title">2. Bring proposals</h2>
        <p className="muted">
          A proposal is a design described as data (format <code className="code">flat-sheet/1</code> or{" "}
          <code className="code">flat-sheet/2</code>, which names one of the stock classes above). It can come from a person, a script or an
          assistant of your choice. This page does not call any AI service, and Offcut does not know who wrote what you paste. One product
          uses one stock class: a proposal whose parts name pieces of different materials or thicknesses is refused, because no joining
          method between them has been validated.
        </p>
        <div className="row">
          <button type="button" className="btn btn--secondary" onClick={makePrompt} disabled={busyNow || materials.length === 0}>
            <Icon name="copy" /> {busy === "prompt" ? "Building…" : "Copy a prompt with my material"}
          </button>
          <button type="button" className="btn btn--secondary" onClick={loadSample} disabled={busyNow}>
            <Icon name="download" /> Load sample proposals
          </button>
        </div>
        {prompt && (
          <details className="method" open>
            <summary>Prompt (measurements only, copied if your browser allows it)</summary>
            <textarea readOnly rows={8} value={prompt} aria-label="Prompt to paste into an assistant" className="mono" />
            <p className="hint">Paste this into an assistant of your choice, then paste its JSON reply below. Nothing is sent from here.</p>
          </details>
        )}
        <div className="field mt">
          <label htmlFor={`${formId}-json`}>Proposal JSON</label>
          <textarea id={`${formId}-json`} ref={jsonRef} rows={10} value={text} spellCheck={false} className="mono"
            onChange={(e) => setText(e.target.value)} placeholder={'{"proposals": [ { "schema": "flat-sheet/1", ... } ]}'}
            aria-describedby={error ? `${formId}-err` : undefined} aria-invalid={error ? true : undefined} />
        </div>
        <div className="field mt">
          <label htmlFor={`${formId}-origin`}>Where did these come from? (optional)</label>
          <input id={`${formId}-origin`} type="text" maxLength={200} value={origin} onChange={(e) => setOrigin(e.target.value)} />
          <p className="hint">Shown as your own claim. Offcut cannot verify it.</p>
        </div>
        {error && <p id={`${formId}-err`} className="field__error" role="alert">{error}</p>}
        <div className="row mt">
          <button type="button" className="btn btn--primary btn--lg" onClick={check} disabled={busyNow || materials.length === 0}>
            <Icon name="check" /> {busy === "check" ? "Checking…" : "Check proposals"}
          </button>
          {busy === "check" && <span className="muted" role="status">Compiling and placing each proposal. This can take a few seconds.</span>}
        </div>
      </section>

    </>
  );
  const resultFirst = shown !== null;
  return (
    <div className="proposal-checker">
      {!resultFirst && inputs}
      {saveWarning && <Notice tone="warn" title="Not saved.">{saveWarning} The report is still correct for this session.</Notice>}
      {error && !inputShown && <p className="field__error" role="alert">{error}</p>}
      {edited && (
        <Notice tone="warn" title="The JSON was edited after this check.">
          <span data-testid="edited-since-check">The report below is for the text that was checked, not for what the editor holds now.</span>{" "}
          <button type="button" className="btn btn--secondary btn--sm" onClick={check} disabled={busyNow}>Check the edited proposals</button>
        </Notice>
      )}
      {shown ? (
        <>
          {latest === null && (
            <p className="muted small">Showing your last check, saved {new Date(shown.saved_at).toLocaleString()}. Checking again replaces it.</p>
          )}
          <div ref={reportRef}>
          <ProposalReport response={shown.response} inventoryLabel={inventoryLabel} legacy={shown.legacy} materials={shown.materials}
            submitted={latest ? submitted : null} onRevise={latest ? revise : null} nextLinks />
          </div>
          {latest !== null && (
            <div className="row">
              <button type="button" className="btn btn--secondary" aria-expanded={inputOpen} aria-controls="proposal-input" onClick={() => setInputOpen((o) => !o)}>
                <Icon name="edit" size={15} /> {inputOpen ? "Hide the editor" : "Edit proposals or material, then check again"}
              </button>
              <span className="muted small">The report above stays until you check again.</span>
            </div>
          )}
          {inputShown && <div id="proposal-input" className="stack">{inputs}</div>}
        </>
      ) : (
        <EmptyState icon="search" title="No proposals checked yet"
          message="Load the sample proposals to see what the engine accepts and rejects, or paste your own." action={{ label: "Load sample proposals", onClick: loadSample }} />
      )}
      <p className="muted small">
        Feature status: <Badge tone="warn">Experimental</Badge> Nothing here has been built or tested physically. See <Link href="/designs">Discover Designs</Link> for built-in designs.
      </p>
    </div>
  );
}
