import { Badge } from "@/components/ui/Badge";
import type { AiRunSummary } from "@/lib/aiApi";

/**
 * Runs the engine recorded earlier on this machine. Checking one re-runs the engine's verification on the chosen scraps from the
 * recording. It is never generated again and no provider is called.
 */
export default function RecordedRuns({ runs, canCheck, onCheck }: { runs: AiRunSummary[]; canCheck: boolean; onCheck: (id: string) => void }) {
  return (
    <section aria-label="Recorded AI runs" className="stack" data-testid="ai-runs">
      {runs.length === 0 ? (
        <p className="muted small">No AI run has been recorded on this machine.</p>
      ) : (
        <ul className="link-list">
          {runs.map((r) => (
            <li key={r.run_id}>
              <span className="mono small">{r.run_id}</span> {r.generated_by && <span className="small">{r.generated_by.model}</span>}{" "}
              <Badge tone={r.outcome === "VERIFIED" ? "ok" : "neutral"}>{r.outcome ?? "unknown"}</Badge>
              {r.concepts !== undefined && r.concepts > 0 && <span className="muted small"> {r.concepts} concept(s)</span>}
              {r.has_proposal && (
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => onCheck(r.run_id)} disabled={!canCheck}>
                  Check it on the chosen scraps
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      <p className="muted small">A recorded run is re-checked by the engine from its recording. It is not generated again.</p>
    </section>
  );
}
