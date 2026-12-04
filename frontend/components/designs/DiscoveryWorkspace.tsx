"use client";

import { useRouter } from "next/navigation";
import { useId, useMemo, useState } from "react";
import { proposalHref } from "@/components/proposals/ProposalReport";
import { Badge } from "@/components/ui/Badge";
import Icon from "@/components/ui/Icon";
import { EmptyState, ErrorState, Loading, Notice } from "@/components/ui/States";
import {
  listAiRuns, previewAiDiscovery, recheckAiRun, runAiDiscovery,
  type AiAttempt, type AiCandidate, type AiConcept, type AiPreview, type AiRejection, type AiRunSummary, type InventoryReport,
} from "@/lib/aiApi";
import { ApiError, type AiProvenance, type EvaluateResponse, type MaterialPayload, type ProposalResult } from "@/lib/api";
import { usePreferences, useRemnants, useScraps, useStore } from "@/lib/hooks";
import { MAX_SHEETS_TOTAL } from "@/lib/materials";
import { buildPlanningInventory } from "@/lib/production/inventory";
import { BATCH_VERSION, StorageError, type SavedBatch } from "@/lib/storage";
import AiRunOutcome from "./AiRunOutcome";
import CandidateCard from "./CandidateCard";
import InventoryPicker, { unavailableScraps } from "./InventoryPicker";
import InventoryReportPanel from "./InventoryReportPanel";
import RecordedRuns from "./RecordedRuns";

/** Concepts asked for in one run: the most the engine allows. The model may return fewer, or none. */
export const CONCEPTS_ASKED = 3;

interface Shown {
  outcome: string | null;
  attempts: AiAttempt[] | null;
  concept: AiConcept | null;
  rejection: AiRejection | null;
  evaluation: EvaluateResponse | null;
  candidates: AiCandidate[] | null;
  materials: MaterialPayload[];
  /** The engine's report on these pieces when the run was started, for the limits shown on each candidate. */
  report: InventoryReport | null;
}
type Busy = "idle" | "preview" | "run" | "runs" | "recheck" | "open";

const message = (e: unknown, fallback: string) =>
  e instanceof ApiError ? [e.message, ...e.details.slice(0, 3)].join(" ") : fallback;

/**
 * Discover Designs from the user's own scraps. The user chooses one or more scraps; the engine reports what it knows about them;
 * after an explicit approval the AI is asked for up to three different designs, or for none; and the deterministic engine decides
 * every one. Nothing is sent to a provider on load, on choosing a scrap, or by any button except "Start discovery", which the
 * engine itself refuses unless live discovery is enabled there and this exact request is approved.
 */
export default function DiscoveryWorkspace() {
  const scraps = useScraps();
  const remnants = useRemnants();
  const prefs = usePreferences();
  const { store, changed } = useStore();
  const router = useRouter();
  const ids = useId();
  const [chosen, setChosen] = useState<string[]>([]);
  const [preview, setPreview] = useState<AiPreview | null>(null);
  const [approved, setApproved] = useState(false);
  const [busy, setBusy] = useState<Busy>("idle");
  const [error, setError] = useState<string | null>(null);
  const [shown, setShown] = useState<Shown | null>(null);
  const [runs, setRuns] = useState<AiRunSummary[] | null>(null);
  // The same stock the production planner uses: every uncut piece of every scrap and every uncut saved remnant, one piece each.
  const inv = useMemo(
    () => (scraps.status === "ready" && remnants.status === "ready"
      ? buildPlanningInventory(scraps.data.scraps, remnants.data.remnants, remnants.data.cuts) : null),
    [scraps, remnants],
  );
  const pieces = useMemo(() => inv?.pieces ?? [], [inv]);
  // Each chosen piece's payload exactly as built, in the order chosen. A piece that is no longer stock drops out.
  const materials = useMemo(
    () => chosen.flatMap((id) => pieces.find((p) => p.piece_id === id)?.payload ?? []),
    [chosen, pieces],
  );

  if (scraps.status === "loading" || remnants.status === "loading" || prefs.status === "loading") return <Loading label="Opening your scraps and remnants…" />;
  if (scraps.status === "error") return <ErrorState message={scraps.error} />;
  if (remnants.status === "error") return <ErrorState message={remnants.error} />;
  if (prefs.status === "error") return <ErrorState message={prefs.error} />;
  const settings = prefs.data;
  const list = scraps.data.scraps;
  const unavailable = unavailableScraps(list, pieces, inv?.skipped ?? []);
  const tooMany = materials.length > MAX_SHEETS_TOTAL;
  const remnantChosen = chosen.some((id) => pieces.find((p) => p.piece_id === id)?.kind === "remnant");
  const classesChosen = new Set(materials.map((m) => `${m.category}|${m.thickness_mm}`)).size;

  function toggle(id: string) {
    setChosen((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]));
    setPreview(null);
    setApproved(false);
    setShown(null);
    setError(null);
  }
  async function prepare() {
    setBusy("preview");
    setError(null);
    setShown(null);
    try {
      setPreview(await previewAiDiscovery(materials, settings, CONCEPTS_ASKED));
      setApproved(false);
    } catch (e) {
      setPreview(null);
      setError(message(e, "The request could not be prepared."));
    } finally {
      setBusy("idle");
    }
  }
  async function start() {
    if (!preview?.approval_sha256 || !approved) return;
    setBusy("run");
    setError(null);
    try {
      const r = await runAiDiscovery(materials, settings, preview.approval_sha256, CONCEPTS_ASKED);
      setShown({ outcome: r.record.outcome, attempts: r.record.attempts, concept: r.record.concept, rejection: r.record.rejection,
        evaluation: r.evaluation, candidates: r.candidates ?? null, materials, report: preview.inventory_report });
      setPreview(await previewAiDiscovery(materials, settings, CONCEPTS_ASKED));   // the approval is used now; show the new state
      setApproved(false);
    } catch (e) {
      setError(message(e, "The AI run failed.") + " If the engine started the run, it is recorded: see Recorded AI runs below.");
    } finally {
      setBusy("idle");
    }
  }
  async function showRuns() {
    setBusy("runs");
    setError(null);
    try {
      setRuns((await listAiRuns()).runs);
    } catch (e) {
      setError(message(e, "The recorded runs could not be read."));
    } finally {
      setBusy("idle");
    }
  }
  async function recheck(runId: string) {
    setBusy("recheck");
    setError(null);
    try {
      const r = await recheckAiRun(runId, materials, settings);
      setShown({ outcome: null, attempts: null, concept: r.concept, rejection: null, evaluation: r.evaluation, candidates: r.candidates ?? null, materials, report: preview?.inventory_report ?? null });
    } catch (e) {
      setError(message(e, "The recorded proposal could not be checked."));
    } finally {
      setBusy("idle");
    }
  }
  /** Keeps the whole check as the current one (the report, cutting files and production plan read it) and opens one candidate. */
  async function open(result: ProposalResult, saveOnly = false) {
    if (!store || !shown?.evaluation) return;
    setBusy("open");
    const batch: SavedBatch = {
      version: BATCH_VERSION, saved_at: new Date().toISOString(), inventory: "scraps", materials: shown.materials,
      settings, compile_options: null, response: shown.evaluation,
    };
    try {
      await store.proposals.set(batch);
      changed();
      router.push(saveOnly || !result.design_id ? "/proposals" : proposalHref(result.design_id));
    } catch (e) {
      setError(e instanceof StorageError ? e.message : "The check could not be saved in this browser.");
    } finally {
      setBusy("idle");
    }
  }

  const idle = busy === "idle";
  const results = shown?.evaluation?.results ?? [];
  return (
    <section className="panel" aria-labelledby={`${ids}-h`} data-testid="discovery">
      <h2 id={`${ids}-h`} className="panel__title">Discover what your scraps can become <Badge tone="warn">Experimental</Badge></h2>
      <p className="muted">
        Choose the scraps you have, or remnants saved from earlier production plans. Offcut tells you what it knows about them, then asks an AI model for up to three different things worth
        making from exactly those pieces, or for none. Offcut&apos;s engine then checks every proposal against the real outline, holes and
        damage of your scraps. The model proposes; it never decides.
      </p>
      {remnants.data.unreadable > 0 && (
        <Notice tone="warn" title="Some saved remnant or cut records could not be read.">
          {remnants.data.unreadable} record(s) were skipped. A piece that a saved plan already cut could be offered here by mistake. Production Plan refuses to save until this is resolved.
        </Notice>
      )}
      {pieces.length === 0 && unavailable.length === 0 ? (
        <EmptyState icon="layers" title="No scrap can be designed for yet"
          message="Add a scrap with a measured thickness. Pieces without a thickness are listed on My Scraps and are never used."
          action={{ label: "Add a scrap", href: "/scraps" }} />
      ) : (
        <InventoryPicker pieces={pieces} scraps={list} remnants={remnants.data.remnants} unavailable={unavailable}
          selected={new Set(chosen)} onToggle={toggle} disabled={!idle} />
      )}
      {classesChosen > 1 && (
        <p className="muted small" data-testid="mixed-note">
          The chosen pieces are {classesChosen} different materials or thicknesses. A product may use several pieces of one material and
          thickness, never a mix: no joining method between different materials has been validated, so such a design is refused.
        </p>
      )}
      {remnantChosen && (
        <p className="muted small" data-testid="remnant-note">
          A chosen remnant&apos;s size, outline and excluded regions were derived from a saved cut layout, not physically measured. The
          engine&apos;s report and the request below say so for each remnant, and describe the pieces you entered as typed by you.
        </p>
      )}
      <div className="row">
        <button type="button" className="btn btn--secondary btn--sm" onClick={prepare} disabled={!idle || materials.length === 0 || tooMany}>
          <Icon name="search" size={14} /> {busy === "preview" ? "Preparing…" : "Prepare discovery"}
        </button>
        <button type="button" className="btn btn--ghost btn--sm" onClick={showRuns} disabled={!idle}>
          {busy === "runs" ? "Reading…" : "Recorded AI runs"}
        </button>
        {materials.length === 0 && pieces.length > 0 && <span className="muted small">Choose at least one piece.</span>}
        {tooMany && <span className="small" role="status">At most {MAX_SHEETS_TOTAL} pieces per request; {materials.length} are chosen.</span>}
      </div>
      <div aria-live="polite">{error && <Notice tone="danger" title="Nothing new was saved.">{error}</Notice>}</div>

      {preview && (
        <div className="stack" data-testid="ai-preview">
          <InventoryReportPanel report={preview.inventory_report} />
          <details>
            <summary>Exactly what the AI would be told ({preview.estimated_tokens_in} tokens estimated)</summary>
            <pre className="mono small" data-testid="ai-user-prompt">{preview.user_prompt}</pre>
          </details>
          {preview.route.length > 0 && (
            <ul className="link-list" aria-label="Providers, in order">
              {preview.route.map((r) => (
                <li key={r.provider}>
                  <span className="mono">{r.provider} · {r.model}</span>{" "}
                  <Badge tone={r.attested ? "ok" : "neutral"}>{r.attested ? "free tier attested by the owner" : r.code}</Badge>
                  <span className="muted small"> {r.reasoning}, output cap {r.output_cap}</span>
                </li>
              ))}
            </ul>
          )}
          {preview.approval_sha256 && (
            <p className="small">Approval for this exact request: <span className="mono" data-testid="ai-approval">{preview.approval_sha256}</span></p>
          )}
          {preview.live.allowed ? (
            <div className="stack">
              <label className="choice">
                <input type="checkbox" checked={approved} onChange={(e) => setApproved(e.target.checked)} disabled={!idle} />
                <span>I approve one live request to the provider(s) above, with this approval. At most {preview.max_attempts} call(s).</span>
              </label>
              <div className="row">
                <button type="button" className="btn btn--primary" onClick={start} disabled={!idle || !approved || !preview.inventory_report.can_discover}>
                  <Icon name="box" size={14} /> Start discovery
                </button>
              </div>
            </div>
          ) : (
            <Notice tone="neutral" title="Live AI discovery is not available on this engine, so nothing will be sent and no design is shown.">
              <ul data-testid="ai-blocked">{preview.live.blocked.map((b) => <li key={b}>{b}</li>)}</ul>
              <span className="small">Offcut does not invent results when the AI is unavailable.</span>
            </Notice>
          )}
        </div>
      )}

      {busy === "run" && (
        <div data-testid="discovery-running">
          <Loading label="Asking the AI for up to three designs, then checking each one on your real scraps. This can take a few minutes." />
        </div>
      )}
      {busy === "recheck" && <Loading label="Checking the recorded proposals on your scraps…" />}

      {runs !== null && <RecordedRuns runs={runs} canCheck={idle && materials.length > 0} onCheck={recheck} />}

      {shown && (
        <div className="stack" data-testid="discovery-result" aria-live="polite">
          <AiRunOutcome outcome={shown.outcome} many={shown.candidates !== null} attempts={shown.attempts}
            concept={shown.candidates !== null ? null : shown.concept} rejection={shown.rejection}
            evaluation={shown.candidates !== null ? null : shown.evaluation} saving={busy === "open"} saved={false}
            onSave={() => shown.evaluation && open(shown.evaluation.results[0], true)} />
          {shown.candidates !== null && shown.candidates.length === 0 && (
            <EmptyState icon="search" title="No design to show"
              message={shown.outcome === "NO_CANDIDATES"
                ? `${shown.rejection?.message ? `The AI's reason: ${shown.rejection.message} ` : ""}Nothing was fabricated. Try other scraps, add a larger piece, or record a missing thickness.`
                : `No AI service produced a design, so there is nothing to check (${shown.rejection?.code ?? shown.outcome ?? "no reply"}). Nothing was fabricated. The provider attempts above say what failed; try again in a few minutes.`}
              action={{ label: "My Scraps", href: "/scraps" }} />
          )}
          {shown.candidates !== null && shown.candidates.length > 0 && shown.evaluation && (
            <>
              <p className="muted small" data-testid="provenance">{shown.evaluation.provenance.statement}</p>
              <div className="candidate-grid">
                {shown.evaluation.provenance.kind === "ai" && shown.candidates.map((c) => results[c.index] && (
                  <CandidateCard key={c.index} candidate={c} result={results[c.index]} provenance={shown.evaluation!.provenance as AiProvenance}
                    report={shown.report} materials={shown.materials} remnants={remnants.data.remnants} onOpen={open} busy={busy === "open"} />
                ))}
              </div>
              <Notice tone="warn" title="Experimental.">
                Opening a design keeps this whole check as your current check on Check Proposals and replaces the previous one. Nothing here has been built or
                tested. The engine checks geometry, fit on your real piece, clearance and declared joints; it never assesses strength or safety.
              </Notice>
            </>
          )}
        </div>
      )}
    </section>
  );
}
