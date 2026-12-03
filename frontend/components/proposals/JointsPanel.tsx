import { Badge } from "@/components/ui/Badge";
import type { InsertionCheck, JointRecord, JointsResult } from "@/lib/api";
import { JOINT_TYPE_TEXT, insertionText, jointMembers, jointsSummary } from "@/lib/proposals/describe";
import FindingList from "./FindingList";

const n = (x: number) => `${Number.isInteger(x) ? x : Number(x.toFixed(3))}`;

function Insertion({ scope, checks }: { scope: "pairwise" | "scene"; checks: Record<string, InsertionCheck> }) {
  return (
    <ul className="bullets small">
      {Object.entries(checks).map(([name, c]) => (
        <li key={`${scope}-${name}`} data-testid={`insertion-${scope}-${name}`} data-passed={c.passed}>{insertionText(scope, name, c)}</li>
      ))}
    </ul>
  );
}

function Joint({ j }: { j: JointRecord }) {
  return (
    <li className="joint" data-testid="joint" data-joint={j.id} data-passed={j.passed}>
      <p className="row">
        <strong>{j.id}</strong> <span>{JOINT_TYPE_TEXT[j.type]}: {jointMembers(j)}, inserted along {j.insert}</span>
        {j.passed ? <Badge tone="ok" icon="check">Passed, on its own</Badge> : <Badge tone="danger" icon="x">Did not pass</Badge>}
      </p>
      {j.rules.length > 0 && (
        <ul className="bullets small">
          {j.rules.map((r, i) => (
            <li key={`${r.rule}-${i}`}>{r.rule}: {r.passed ? "passed" : "did not pass"}
              {r.measured !== null && <> ({n(r.measured)}{r.unit ? ` ${r.unit}` : ""}{r.limit !== null ? `, limit ${n(r.limit)}` : ""})</>}
            </li>
          ))}
        </ul>
      )}
      {j.seat && (
        <p className="small" data-testid="joint-seat">
          Seat ({j.seat.kind.replace(/_/g, " ")}): {j.seat.status === "not_computed" ? `not computed, ${j.seat.reason ?? "no reason given"}` : j.seat.status === "passed" ? "passed" : "did not pass"}
          {typeof j.seat.g_min_mm === "number" && <>, gap {n(j.seat.g_min_mm)} mm</>}
          {typeof j.seat.contact_area_mm2 === "number" && j.seat.status !== "not_computed" && <>, contact {n(j.seat.contact_area_mm2)} mm²</>}
          {typeof j.seat.seat_tolerance_mm === "number" && <> (a gap up to {n(j.seat.seat_tolerance_mm)} mm counts, provisional)</>}.
        </p>
      )}
      {j.insertion && (
        <>
          <p className="small">Insertion with its partner only:</p>
          <Insertion scope="pairwise" checks={j.insertion.pairwise} />
          <p className="small">Insertion last, with every other piece in place:</p>
          <Insertion scope="scene" checks={j.insertion.scene} />
        </>
      )}
      <FindingList findings={j.findings} label={`Reasons joint ${j.id} did not pass`} />
    </li>
  );
}

/** Joint engagement (C6), as the server reported it. Each joint is checked on its own; no assembly order is searched. */
export default function JointsPanel({ joints, evidence }: { joints: JointsResult; evidence?: "complete" | "incomplete" }) {
  return (
    <section className="panel" aria-labelledby="joints-title" data-testid="joints-panel" data-joints={joints.status}>
      <h2 id="joints-title" className="panel__title">Joints</h2>
      <p data-testid="joints-status">{jointsSummary(joints, evidence)}.</p>
      {joints.message && <p className="muted small">{joints.message}</p>}
      {joints.joints.length > 0 && <ul className="joint-list">{joints.joints.map((j) => <Joint key={j.id} j={j} />)}</ul>}
      <p className="muted small" data-testid="assembly-sequence">Assembly order: not checked. {joints.assembly_sequence.reason}</p>
      <p className="muted small">{joints.structural}</p>
    </section>
  );
}
