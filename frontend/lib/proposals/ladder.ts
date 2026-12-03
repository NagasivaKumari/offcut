/**
 * The verification ladder of one proposal result, built only from what the engine returned: the stage, the stage transitions
 * (each with the checks it requires and the ones missing), the failed checks and the checks that did not run.
 *
 * Nothing is inferred and no status is invented. "Proposed" is the input, not a stage: it only says a proposal was received.
 * Stage names and labels mirror backend/offcut/stages.py (a test reads that file and fails if they drift). The label of the stage a
 * result reached always comes from the response itself.
 */
import type { ProposalResult, StageTransition, VerificationStage } from "../api";

export type Rung = Exclude<VerificationStage, "rejected">;
export const RUNGS: readonly Rung[] = ["compiled", "parts_fit_stock", "layout_verified", "joints_verified"];

/** Mirrors LABELS in backend/offcut/stages.py. */
export const RUNG_LABELS: Record<VerificationStage, string> = {
  rejected: "Rejected",
  compiled: "Compiled",
  parts_fit_stock: "Parts fit stock",
  layout_verified: "Layout verified",
  joints_verified: "Joints verified (each joint on its own)",
};

/** Mirrors CHECK_NAMES in backend/offcut/stages.py. */
export const CHECK_NAMES: Record<string, string> = {
  C1: "Schema and consistency", C2: "Part geometry", C3: "Slots", C4: "Fit to stock sizes", C5: "Assembly collision",
  C6: "Joint engagement", C7: "Connectivity", C8: "Functional fit", C9: "Cut layout and independent validation",
};

export const checkName = (code: string): string => (CHECK_NAMES[code] ? `${code} ${CHECK_NAMES[code]}` : code);

export type StepState = "input" | "reached" | "stopped" | "not_reached";

/**
 * A rung the proposal did not reach is not shown under its "verified" name: a card must never carry the words "Joints verified"
 * unless the engine says that stage was reached. It is described by what it needs instead.
 */
export function rungLabel(rung: Rung, state: StepState): string {
  return rung === "joints_verified" && state !== "reached" ? "Joint check (each joint on its own)" : RUNG_LABELS[rung];
}

export interface LadderStep {
  id: "proposed" | Rung;
  label: string;
  state: StepState;
  /** One sentence from the engine's own transition, or a fixed statement for the input step. */
  detail: string;
}

export interface Ladder {
  steps: LadderStep[];
  /** The first rung the proposal did not reach, or null when it reached the top rung. */
  stopped_at: Rung | null;
  headline: string;
}

/** Why a transition did not pass: each missing check and whether it failed or did not run. The engine's reason for a check that did not run stays in the card's "Not checked" list. */
export function missingText(t: StageTransition, r: Pick<ProposalResult, "verification">): string {
  const v = r.verification;
  return t.missing.map((c) => {
    const failed = v.failed_checks.includes(c);
    const notRun = v.checks_not_run.some((x) => x.check === c);
    return `${checkName(c)}: ${failed ? "did not pass" : notRun ? "not run (the reason is listed under Not checked)" : "did not pass or was not run"}`;
  }).join("; ");
}

export function buildLadder(r: ProposalResult): Ladder {
  const v = r.verification;
  const reachedIdx = v.stage === "rejected" ? -1 : RUNGS.indexOf(v.stage);
  let stoppedAt: Rung | null = null;
  const steps: LadderStep[] = [{
    id: "proposed", label: "Proposed", state: "input",
    detail: `${r.schema ?? "format not recognised"}: received as input. This is not a result.`,
  }];
  RUNGS.forEach((rung, i) => {
    if (i <= reachedIdx) {
      steps.push({ id: rung, label: rungLabel(rung, "reached"), state: "reached", detail: "Reached." });
      return;
    }
    if (stoppedAt === null) {
      stoppedAt = rung;
      const t = v.transitions.find((x) => x.to === rung && !x.passed);
      // "Stopped" means the proposal was held here: it is rejected, or a check this rung needs did not pass. A verified proposal that
      // simply has no joints declared did not stop; the rung is not reached.
      const held = r.status === "rejected" || (t?.missing.some((c) => v.failed_checks.includes(c)) ?? false);
      steps.push({
        id: rung, label: rungLabel(rung, held ? "stopped" : "not_reached"), state: held ? "stopped" : "not_reached",
        detail: t ? `Needs ${t.requires.map(checkName).join(", ")}. ${missingText(t, r)}.` : "The engine did not report why this rung was not reached.",
      });
      return;
    }
    steps.push({ id: rung, label: rungLabel(rung, "not_reached"), state: "not_reached", detail: "Not reached: the rung before it was not." });
  });
  const headline = stoppedAt === null
    ? `Reached the top rung: ${v.label}.`
    : reachedIdx < 0
      ? `Not verified. It stopped before "${rungLabel(stoppedAt, "stopped")}".`
      : `Reached "${v.label}". It did not reach "${rungLabel(stoppedAt, "stopped")}".`;
  return { steps, stopped_at: stoppedAt, headline };
}
