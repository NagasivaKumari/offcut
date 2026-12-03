import Icon from "@/components/ui/Icon";
import type { ProposalResult } from "@/lib/api";
import { buildLadder, type StepState } from "@/lib/proposals/ladder";

const STATE_TEXT: Record<StepState, string> = { input: "Input, not a result", reached: "Reached", stopped: "Stopped here", not_reached: "Not reached" };

/**
 * The engine's verification ladder for one proposal: what was received, and which rungs it reached. Every rung and every reason comes
 * from the response. State is shown by an icon and a word, never by colour alone. "Proposed" is the input; it is not a stage.
 */
export default function VerificationLadder({ r }: { r: ProposalResult }) {
  const l = buildLadder(r);
  return (
    <section className="ladder-wrap" aria-label="Verification ladder" data-testid="verification-ladder">
      <p className="ladder__headline" data-testid="ladder-headline">{l.headline}</p>
      <ol className="ladder">
        {l.steps.map((s, i) => (
          <li key={s.id} className={`ladder__step ladder__step--${s.state}`} data-step={s.id} data-state={s.state}>
            <span className="ladder__mark" aria-hidden>
              {s.state === "reached" ? <Icon name="check" size={14} /> : s.state === "stopped" ? <Icon name="x" size={14} /> : s.state === "input" ? <Icon name="arrowRight" size={14} /> : "–"}
            </span>
            <strong>{s.id === "proposed" ? s.label : `${i}. ${s.label}`}</strong>
            <span className="ladder__state">{STATE_TEXT[s.state]}</span>
          </li>
        ))}
      </ol>
      {l.steps.filter((s) => s.id === l.stopped_at).map((s) => (
        <p key={s.id} className={`ladder__why${s.state === "stopped" ? "" : " ladder__why--neutral"}`} data-testid="ladder-why">
          <strong>{s.state === "stopped" ? "Why it stopped:" : "Why it was not reached:"}</strong> {s.detail}
        </p>
      ))}
    </section>
  );
}
