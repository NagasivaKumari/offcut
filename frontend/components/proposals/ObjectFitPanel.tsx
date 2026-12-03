import { Badge } from "@/components/ui/Badge";
import type { ObjectFitCheck, ObjectFitResult } from "@/lib/api";
import { freeSpaceText, objectFitSummary, objectSupportText } from "@/lib/proposals/describe";
import FindingList from "./FindingList";

const n = (x: number) => `${Number.isInteger(x) ? x : Number(x.toFixed(3))}`;

function Check({ c }: { c: ObjectFitCheck }) {
  return (
    <li data-testid="object-check" data-check={c.id} data-status={c.status} data-support={c.support}>
      <p className="row">
        <strong>{c.id}</strong> <span>{c.object}: a box {c.box_mm.map(n).join(" × ")} mm at ({c.at_mm.map(n).join(", ")}) mm, up {c.up_axis}</span>
        {c.status === "verified" ? <Badge tone="ok" icon="check">Passed</Badge> : <Badge tone="danger" icon="x">Did not pass</Badge>}
      </p>
      <p className="small">{freeSpaceText(c)}</p>
      <p className="small" data-testid="object-support">{objectSupportText(c)}</p>
      <p className="muted small">{c.summary}</p>
      <FindingList findings={c.findings} label={`Reasons object check ${c.id} did not pass`} />
    </li>
  );
}

/** Object fit (C8), as the server reported it. It never changes the verification stage. */
export default function ObjectFitPanel({ fit }: { fit: ObjectFitResult }) {
  return (
    <section className="panel" aria-labelledby="fit-title" data-testid="object-fit-panel" data-object-fit={fit.status}>
      <h2 id="fit-title" className="panel__title">Object fit</h2>
      <p data-testid="object-fit-status">{objectFitSummary(fit)}.</p>
      {fit.message && <p className="muted small">{fit.message}</p>}
      {fit.checks.length > 0 && <ul className="joint-list">{fit.checks.map((c) => <Check key={c.id} c={c} />)}</ul>}
      <p className="muted small">{fit.stage_effect} Objects are checked as boxes: no real shape, weight or load.</p>
    </section>
  );
}
