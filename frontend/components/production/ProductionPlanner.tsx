"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Badge } from "@/components/ui/Badge";
import Icon from "@/components/ui/Icon";
import { ErrorState, Loading, Notice } from "@/components/ui/States";
import { ApiError, type PlanSettings, type ProposalResult } from "@/lib/api";
import { MAX_SEARCH_SECONDS, planAllocation, type AllocationResponse } from "@/lib/allocationApi";
import { usePreferences, useProposalBatch, useRemnants, useScraps, useStore } from "@/lib/hooks";
import { buildDraft, planIdFor } from "@/lib/production/draft";
import { buildPlanningInventory, inventoryFingerprint, type PlanningPiece } from "@/lib/production/inventory";
import { buildTrails } from "@/lib/production/story";
import type { CommitResult } from "@/lib/storage";
import FabricationPanel from "./FabricationPanel";
import LineageTree from "./LineageTree";
import PlanGeometry from "./PlanGeometry";
import PlanSummary from "./PlanSummary";
import ProductPicker, { MAX_PRODUCTS } from "./ProductPicker";
import RemnantLedger from "./RemnantLedger";
import ResultHeader from "./ResultHeader";
import ReuseChain from "./ReuseChain";
import ReuseTrail from "./ReuseTrail";
import SaveRemnantsPanel from "./SaveRemnantsPanel";
import StockPicker from "./StockPicker";
import UtilizationTable from "./UtilizationTable";

const MAX_STOCK_PIECES = 50;
const STAGES_OK = ["layout_verified", "joints_verified"];

type Run =
  | { status: "idle" }
  | { status: "planning"; since: number }
  | { status: "error"; message: string }
  | { status: "done"; plan: AllocationResponse; sent: PlanningPiece[]; fingerprint: string; planId: string; createdAt: string };

/** A v2 proposal names its stock class by an id the server resolved during the check; send that id, never a display label. */
function bound(r: ProposalResult): Record<string, unknown> {
  const p = { ...(r.proposal ?? {}) } as Record<string, unknown>;
  if (r.schema === "flat-sheet/2" && r.compile_options?.stock_class_id) p.stock_group = r.compile_options.stock_class_id;
  return p;
}

export default function ProductionPlanner() {
  const scraps = useScraps();
  const remnants = useRemnants();
  const batch = useProposalBatch();
  const prefs = usePreferences();
  const { store, changed } = useStore();

  const [excluded, setExcluded] = useState<ReadonlySet<string>>(new Set());
  const [selected, setSelected] = useState<number[]>([]);
  const [search, setSearch] = useState<"all_orders" | "given_order">("all_orders");
  const [seconds, setSeconds] = useState(30);
  const [run, setRun] = useState<Run>({ status: "idle" });
  const [saving, setSaving] = useState(false);
  const [outcome, setOutcome] = useState<CommitResult | { ok: false; code: "storage"; message: string; details: string[] } | null>(null);
  const [savedPlanId, setSavedPlanId] = useState<string | null>(null);
  /** After a plan the setup folds away so the result is first. It is always shown before a plan and while planning. */
  const [settingsOpen, setSettingsOpen] = useState(false);
  const resultRef = useRef<HTMLDivElement>(null);

  const inv = useMemo(
    () => (scraps.status === "ready" && remnants.status === "ready"
      ? buildPlanningInventory(scraps.data.scraps, remnants.data.remnants, remnants.data.cuts) : null),
    [scraps, remnants],
  );
  const fingerprint = useMemo(() => (inv ? inventoryFingerprint(inv.pieces) : null), [inv]);
  const candidates = useMemo(
    () => (batch.status === "ready" && batch.data
      ? batch.data.response.results.filter((r) => r.status === "verified" && STAGES_OK.includes(r.verification.stage) && r.proposal !== null) : []),
    [batch],
  );
  const draft = useMemo(
    () => (run.status === "done" ? buildDraft({ plan: run.plan, sent: run.sent, fingerprint: run.fingerprint, planId: run.planId, createdAt: run.createdAt }) : null),
    [run],
  );

  const doneId = run.status === "done" ? run.planId : null;
  useEffect(() => {
    if (!doneId) return;
    resultRef.current?.scrollIntoView?.({ block: "start" });
    resultRef.current?.querySelector<HTMLElement>("h2")?.focus({ preventScroll: true });
  }, [doneId]);

  if (scraps.status === "loading" || remnants.status === "loading" || batch.status === "loading" || prefs.status === "loading" || !inv || !fingerprint) {
    if (scraps.status === "error") return <ErrorState message={scraps.error} />;
    if (remnants.status === "error") return <ErrorState title="Saved remnants could not be read" message={remnants.error} />;
    if (batch.status === "error") return <ErrorState message={batch.error} />;
    if (prefs.status === "error") return <ErrorState message={prefs.error} />;
    return <Loading label="Opening your stock…" />;
  }
  if (scraps.status === "error") return <ErrorState message={scraps.error} />;
  if (remnants.status === "error") return <ErrorState title="Saved remnants could not be read" message={remnants.error} />;
  if (batch.status === "error") return <ErrorState message={batch.error} />;
  if (prefs.status === "error") return <ErrorState message={prefs.error} />;

  const settings: PlanSettings = prefs.data;
  const included = inv.pieces.filter((p) => !excluded.has(p.piece_id));
  const chosen = selected.filter((i) => candidates.some((c) => c.index === i));
  const busy = run.status === "planning" || saving;
  const stale = run.status === "done" && run.fingerprint !== fingerprint && savedPlanId !== run.planId;
  const checkedAgainst = batch.data?.inventory === "demo" ? "the demo inventory" : "your scraps";

  const whyNotPlan =
    included.length === 0 ? "Choose at least one piece of stock." :
    included.length > MAX_STOCK_PIECES ? `The engine accepts at most ${MAX_STOCK_PIECES} pieces in one plan; untick some.` :
    chosen.length === 0 ? "Choose at least one verified proposal." : null;

  function toggleStock(id: string) {
    setExcluded((cur) => {
      const next = new Set(cur);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  }
  function toggleProduct(i: number) {
    setSelected((cur) => (cur.includes(i) ? cur.filter((x) => x !== i) : cur.length >= MAX_PRODUCTS ? cur : [...cur, i]));
  }

  async function plan() {
    if (whyNotPlan || !fingerprint) return;
    const picked = chosen.map((i) => candidates.find((c) => c.index === i)!);
    const sent = included;
    setOutcome(null);
    setSavedPlanId(null);
    setRun({ status: "planning", since: Date.now() });
    try {
      const response = await planAllocation({ materials: sent.map((p) => p.payload), proposals: picked.map(bound), settings, search, max_seconds: seconds });
      setSettingsOpen(false);
      setRun({
        status: "done", plan: response, sent, fingerprint,
        planId: planIdFor(fingerprint, sent.map((p) => p.piece_id), picked.map((r) => r.design_id ?? r.name), settings),
        createdAt: new Date().toISOString(),
      });
    } catch (e) {
      setRun({ status: "error", message: e instanceof ApiError ? (e.code === "INVENTORY_STALE" ? "The stock changed while planning. Try again." : e.message) : "The plan could not be made." });
    }
  }

  async function save() {
    if (!store || run.status !== "done" || !draft) return;
    setSaving(true);
    setOutcome(null);
    try {
      const r = await store.remnants.commitPlan(draft.draft);
      setOutcome(r);
      if (r.ok) setSavedPlanId(run.planId);
      changed();
    } catch (e) {
      setOutcome({ ok: false, code: "storage", message: e instanceof Error ? e.message : "Browser storage failed.", details: [] });
    } finally {
      setSaving(false);
    }
  }

  const blockedReason = stale ? "The inventory changed since this plan was made. Plan again from the current stock." : null;
  const saved = run.status === "done" && savedPlanId === run.planId;
  const trails = run.status === "done" && draft ? buildTrails(run.plan, run.sent, remnants.data.remnants, draft.draft.remnants) : [];

  function planNext() {
    setSelected([]);
    setSettingsOpen(true);
    setTimeout(() => document.getElementById("plan-settings")?.scrollIntoView?.({ block: "start" }), 0);
  }

  const limitations = (
    <Notice tone="neutral" title="What this does and does not claim.">
      Offcut plans several verified proposals on the stock you choose without using any material twice, and tracks what is left over. The search is a
      heuristic: it reports the best plan among the orders it tried, not a proven optimum. Remnant shapes are derived from the cut layout, not measured.
      Nothing here says an object is strong or can be assembled. Prototypes are experimental and physically untested.
    </Notice>
  );

  const setup = (
    <div id="plan-settings" className="stack">
      {saved && settingsOpen && (
        <Notice tone="ok" title="The saved remnants are stock now.">
          They are listed under 1. Stock to plan from, marked as remnants. Choose the next verified product and plan again. The result above stays until you do.
        </Notice>
      )}
      <section className="panel" aria-labelledby="stock-h">
        <h2 id="stock-h" className="panel__title">1. Stock to plan from</h2>
        <StockPicker pieces={inv.pieces} skipped={inv.skipped} unreadable={remnants.data.unreadable} excluded={excluded} onToggle={toggleStock} disabled={busy} />
      </section>

      <section className="panel" aria-labelledby="prod-h">
        <h2 id="prod-h" className="panel__title">2. Products</h2>
        <ProductPicker candidates={candidates} selected={chosen} onToggle={toggleProduct} disabled={busy} checkedAgainst={checkedAgainst} />
      </section>

      <section className="panel" aria-labelledby="plan-h">
        <h2 id="plan-h" className="panel__title">3. Plan</h2>
        <fieldset className="field">
          <legend>Search</legend>
          <label className="choice"><input type="radio" name="search" checked={search === "all_orders"} onChange={() => setSearch("all_orders")} disabled={busy} />
            <span>Try every order of the products (up to {MAX_PRODUCTS}! = 24 orders) <span className="muted">and keep the best</span></span></label>
          <label className="choice"><input type="radio" name="search" checked={search === "given_order"} onChange={() => setSearch("given_order")} disabled={busy} />
            <span>Only the order I chose <span className="muted">(fast)</span></span></label>
        </fieldset>
        <div className="field">
          <label htmlFor="max-seconds">Stop starting new orders after (seconds)</label>
          <select id="max-seconds" value={seconds} onChange={(e) => setSeconds(Number(e.target.value))} disabled={busy || search === "given_order"}>
            {[10, 20, 30, MAX_SEARCH_SECONDS].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <p className="hint">Planning runs on the Offcut engine on this machine. Many irregular pieces and four products can take most of this time. The result says how many orders were really evaluated.</p>
        </div>
        <div className="row">
          <button type="button" className="btn btn--primary btn--lg" onClick={plan} disabled={busy || !!whyNotPlan}>
            <Icon name="box" /> {run.status === "planning" ? "Planning…" : "Plan production"}
          </button>
          {whyNotPlan && <span className="muted" role="note">{whyNotPlan}</span>}
          {run.status === "planning" && <span className="muted" role="status">Placing and checking {chosen.length} product(s) on {included.length} piece(s). This is real work on the engine, not an animation.</span>}
        </div>
        <div aria-live="polite">
          {run.status === "error" && <Notice tone="danger" title="No plan was made.">{run.message}</Notice>}
        </div>
      </section>
    </div>
  );

  return (
    <div className="stack">
      {run.status !== "done" && limitations}

      {run.status === "idle" && (
        <section className="panel panel--flat guide" aria-label="How planning works">
          <ol>
            <li><strong>Choose stock.</strong> Your scraps, and any remnants saved by earlier plans.</li>
            <li><strong>Choose verified products.</strong> Only proposals that passed the checks on Check Proposals are listed.</li>
            <li><strong>Plan.</strong> The result opens at the top of this page: the material used, the products cut, and the remnant left. Save it, and that remnant becomes stock for the next plan.</li>
          </ol>
        </section>
      )}

      {run.status !== "done" && setup}

      {run.status === "done" && draft && (
        <div className="stack" data-testid="plan-result" ref={resultRef}>
          <ResultHeader plan={run.plan} sent={run.sent} planId={run.planId} remnantIds={draft.draft.remnants.map((r) => r.id)} saved={saved} stale={stale}
            settingsOpen={settingsOpen} onToggleSettings={() => setSettingsOpen((o) => !o)} onNext={planNext} />
          {settingsOpen && setup}
          {stale && <Notice tone="warn" title="This plan is out of date.">The inventory changed after it was made, so it can no longer be saved or fabricated. Plan again.</Notice>}
          <section className="panel panel--hero" aria-labelledby="chain-h">
            <h3 id="chain-h" className="panel__title">From one piece of material to a chain of products</h3>
            <ReuseTrail trails={trails} />
            <p className="muted">Each step is drawn at true scale from the engine's polygons. What a cut leaves becomes the stock for the next step.</p>
            <ReuseChain plan={run.plan} sent={run.sent} />
          </section>
          <section className="panel" aria-labelledby="save-h">
            <h3 id="save-h" className="panel__title">Remnants for reuse</h3>
            <SaveRemnantsPanel draft={draft} checkPassed={run.plan.check.passed} blockedReason={blockedReason} saving={saving} outcome={outcome} onSave={save} />
          </section>
          {limitations}
          <section className="panel" aria-labelledby="sumd-h">
            <h3 id="sumd-h" className="panel__title">Plan check and search</h3>
            <PlanSummary plan={run.plan} sent={run.sent} />
          </section>
          <section className="panel" aria-labelledby="geo-h">
            <h3 id="geo-h" className="panel__title">Manufacturing plan</h3>
            <PlanGeometry plan={run.plan} sent={run.sent} />
          </section>
          <section className="panel" aria-labelledby="util-h">
            <h3 id="util-h" className="panel__title">Material quantities and utilization</h3>
            <UtilizationTable plan={run.plan} />
          </section>
          <section className="panel" aria-labelledby="lin-h">
            <h3 id="lin-h" className="panel__title">Material lineage</h3>
            <LineageTree plan={run.plan} sent={run.sent} />
          </section>
          <section className="panel" aria-labelledby="fab-h">
            <h3 id="fab-h" className="panel__title">Fabrication files</h3>
            <FabricationPanel plan={run.plan} planId={run.planId} blockedReason={blockedReason} />
          </section>
          <details className="method"><summary>What this plan does not claim</summary><ul>{run.plan.not_claimed.map((n) => <li key={n}>{n}</li>)}</ul><p className="muted">{run.plan.method}</p></details>
        </div>
      )}

      <section className="panel" aria-labelledby="led-h">
        <h2 id="led-h" className="panel__title">Saved remnants and cut ledger</h2>
        <RemnantLedger data={remnants.data} />
      </section>
    </div>
  );
}