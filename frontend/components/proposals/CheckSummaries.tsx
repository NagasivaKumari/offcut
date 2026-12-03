import type { ProposalResult } from "@/lib/api";
import { jointsSummary, objectFitSummary } from "@/lib/proposals/describe";

/** One line each for joint engagement (C6) and object fit (C8), when the server reported them (flat-sheet/2 only). */
export default function CheckSummaries({ r }: { r: ProposalResult }) {
  if (!r.joints && !r.object_fit) return null;
  return (
    <dl className="spec spec--inline" data-testid="check-summaries">
      {r.joints && (
        <div data-testid="joints-summary" data-joints={r.joints.status}>
          <dt>Joints</dt><dd>{jointsSummary(r.joints, r.joints_evidence)}</dd>
        </div>
      )}
      {r.object_fit && (
        <div data-testid="object-fit-summary" data-object-fit={r.object_fit.status}>
          <dt>Object fit</dt><dd>{objectFitSummary(r.object_fit)}</dd>
        </div>
      )}
    </dl>
  );
}
