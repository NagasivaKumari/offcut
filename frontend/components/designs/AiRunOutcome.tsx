"use client";

import { Badge } from "@/components/ui/Badge";
import { Notice } from "@/components/ui/States";
import type { AiAttempt, AiConcept, AiRejection } from "@/lib/aiApi";
import type { EvaluateResponse } from "@/lib/api";

const OUTCOME_TEXT: Record<string, string> = {
  VERIFIED: "The engine verified the AI's design for this scrap, at the stage shown below.",
  REJECTED_BY_VERIFIER: "The engine rejected the AI's design for this scrap.",
  // a run that asked for several concepts: the verdict of each is on its own card
  VERIFIED_MANY: "The engine verified at least one of the AI's designs. Each card shows its own result.",
  REJECTED_MANY: "The engine rejected every design the AI proposed. Each card shows why.",
  NO_CANDIDATES: "The AI found nothing useful to make from these pieces. Nothing was verified and no design is shown.",
  REPLY_REJECTED: "The AI's reply was not a valid proposal, so there is nothing to check.",
  REPLY_INCOMPLETE: "The AI's reply was cut off, so it was not used.",
  VERIFIER_ERROR: "The engine could not check the proposal, so it is not accepted.",
  FREE_QUOTA_EXHAUSTED: "Every free provider refused for quota or billing. Nothing paid was tried.",
  FREE_TIER_UNAVAILABLE: "No free provider produced a reply. Nothing paid was tried.",
  DAILY_LIMIT: "The daily request limit was reached before a call.",
  PROVIDER_ERROR: "The provider call failed.",
};

function Attempts({ attempts }: { attempts: AiAttempt[] }) {
  return (
    <ul className="link-list" aria-label="Provider attempts">
      {attempts.map((a, i) => (
        <li key={i}>
          <span className="mono">{a.provider} · {a.model}</span>{" "}
          <Badge tone={a.status === "replied" ? "ok" : a.status === "failed" ? "danger" : "neutral"}>
            {a.status === "replied" ? "replied" : a.status === "failed" ? `failed: ${a.error_kind ?? "error"}` : `not called: ${a.error_kind ?? ""}`}
          </Badge>
          {a.usage && <span className="muted small"> {a.usage.tokens_in} in / {a.usage.tokens_visible} out / {a.usage.tokens_thinking} thinking tokens</span>}
          {a.latency_ms !== undefined && <span className="muted small"> · {(a.latency_ms / 1000).toFixed(1)} s</span>}
        </li>
      ))}
    </ul>
  );
}

/** What one AI run (live or recorded) produced and what the engine decided. Shows only what the server returned. */
export default function AiRunOutcome({ outcome, many = false, attempts, concept, rejection, evaluation, saving, saved, onSave }: {
  outcome: string | null;
  /** The run asked for several concepts: the notice says so, and the verdicts are on the candidate cards. */
  many?: boolean;
  attempts: AiAttempt[] | null;
  concept: AiConcept | null;
  rejection: AiRejection | null;
  evaluation: EvaluateResponse | null;
  saving: boolean;
  saved: boolean;
  onSave: () => void;
}) {
  const result = evaluation?.results[0] ?? null;
  const verified = result?.status === "verified";
  const firstError = result?.findings.find((f) => f.severity === "error") ?? result?.findings[0] ?? null;
  return (
    <div className="stack" data-testid="ai-run-outcome" aria-live="polite">
      {outcome && (
        <Notice tone={outcome === "VERIFIED" ? "ok" : "warn"} title={OUTCOME_TEXT[many && (outcome === "VERIFIED" || outcome === "REJECTED_BY_VERIFIER") ? `${outcome === "VERIFIED" ? "VERIFIED" : "REJECTED"}_MANY` : outcome] ?? outcome}>
          {rejection && <span data-testid="ai-rejection">{rejection.code}{rejection.message ? `: ${rejection.message}` : ""}</span>}
        </Notice>
      )}
      {attempts && attempts.length > 0 && <Attempts attempts={attempts} />}
      {concept && (
        <section aria-label="The AI's proposal" className="stack">
          <h3 className="panel__title">{concept.title} <Badge tone="neutral">Proposed by AI</Badge></h3>
          <p><strong>Use:</strong> {concept.intended_use}</p>
          <p><strong>Why (the model's words):</strong> {concept.why_useful}</p>
          {concept.risks.length > 0 && <p className="muted small"><strong>Risks it names:</strong> {concept.risks.join(" · ")}</p>}
        </section>
      )}
      {evaluation && result && (
        <section aria-label="Engine check" className="stack" data-testid="ai-engine-check">
          <p>
            Engine stage: <Badge tone={verified ? "ok" : "danger"} icon={verified ? "check" : "x"}>{result.verification.label}</Badge>
            {!verified && result.failed_at && <span className="muted small"> · stopped at the {result.failed_at} stage</span>}
          </p>
          {!verified && firstError && (
            <p className="small" data-testid="ai-first-finding">
              <span className="mono">{firstError.code}</span> {firstError.message}
              {firstError.measured !== null && firstError.limit !== null && (
                <span className="mono"> (measured {firstError.measured}{firstError.unit ?? ""}, limit {firstError.limit}{firstError.unit ?? ""})</span>
              )}
            </p>
          )}
          <p className="muted small">{evaluation.provenance.statement}</p>
          <div className="row">
            <button type="button" className="btn btn--primary btn--sm" onClick={onSave} disabled={saving || saved}>
              {saved ? "Saved as your current check" : saving ? "Saving…" : "Save as my current check and open the full report"}
            </button>
            <span className="muted small">Replaces the check saved on Check Proposals. Layouts, cutting sheets and production planning use it from there.</span>
          </div>
        </section>
      )}
    </div>
  );
}
