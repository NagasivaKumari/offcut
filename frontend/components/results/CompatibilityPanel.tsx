import { SEVERITY_META, VERDICT_META, VerdictBadge } from "@/components/ui/Badge";
import Icon from "@/components/ui/Icon";
import type { CompatibilityResult } from "@/lib/api";

const ORDER = { error: 0, warning: 1, info: 2 } as const;

export const LIMITATION_NOTE =
  "This is a geometric check against the design's stated requirements. It does not establish slot fit, strength or stability. No prototype of this design has been built or tested.";

export default function CompatibilityPanel({ result }: { result: CompatibilityResult }) {
  const findings = [...result.findings].sort((a, b) => ORDER[a.severity] - ORDER[b.severity]);
  return (
    <section className={`verdict verdict--${VERDICT_META[result.verdict].tone}`} aria-live="polite" aria-labelledby="verdict-title" data-testid="verdict">
      <div className="verdict__head">
        <VerdictBadge verdict={result.verdict} />
        <h3 id="verdict-title">{result.summary}</h3>
      </div>
      <ul className="findings">
        {findings.map((f, i) => (
          <li key={`${f.code}-${i}`} className={`finding finding--${f.severity}`} data-code={f.code}>
            <span className="finding__icon"><Icon name={SEVERITY_META[f.severity].icon} size={15} /></span>
            <span><span className="finding__label">{SEVERITY_META[f.severity].label}:</span> {f.message}</span>
          </li>
        ))}
      </ul>
      <p className="limit-note"><Icon name="info" size={14} /> {LIMITATION_NOTE}</p>
    </section>
  );
}
