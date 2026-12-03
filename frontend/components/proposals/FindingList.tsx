import { SEVERITY_META } from "@/components/ui/Badge";
import Icon from "@/components/ui/Icon";
import type { ProposalFinding } from "@/lib/api";
import { recordFacts } from "@/lib/proposals/facts";

/** Findings with their check, location and numbers. Informational findings are left out: they are not reasons. */
export default function FindingList({ findings, label }: { findings: ProposalFinding[]; label: string }) {
  const shown = findings.filter((f) => f.severity !== "info");
  if (shown.length === 0) return null;
  return (
    <ul className="findings" aria-label={label}>
      {shown.map((f, i) => {
        const facts = recordFacts(f);
        return (
          <li key={`${f.code}-${i}`} className={`finding finding--${f.severity}`}>
            <Icon name={SEVERITY_META[f.severity].icon} size={15} />
            <div>
              <p>
                <strong>{SEVERITY_META[f.severity].label}</strong>{" "}
                {f.check && <code className="code" title="Check number">{f.check}</code>}{" "}
                <code className="code">{f.code}</code> {f.message}
              </p>
              {f.path && <p className="finding__path">In the proposal: <code className="mono">{f.path}</code></p>}
              {f.part_id && <p className="finding__path">Part: <code className="mono">{f.part_id}</code></p>}
              {facts.length > 0 && (
                <dl className="facts">
                  {facts.map((x) => (
                    <div key={x.label}><dt>{x.label}</dt><dd className="mono">{x.value}</dd></div>
                  ))}
                </dl>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
