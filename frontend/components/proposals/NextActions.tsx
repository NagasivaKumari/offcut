import Link from "next/link";
import Icon from "@/components/ui/Icon";
import type { ProposalResult } from "@/lib/api";

interface Props {
  r: ProposalResult;
  /** Where the live layout, assembly and cutting files are; only used for a verified result. */
  detailHref: string | null;
  /** Puts this proposal's JSON back in the editor. Absent when the app has no copy of it. */
  onRevise: (() => void) | null;
  /** A stored result that cannot be read under the current rules offers no action: it must be checked again first. */
  blocked?: boolean;
  /** Links to other pages (Production Plan, My Scraps). Passed by the page that owns navigation; absent in the shared report. */
  links?: { plan: string; scraps: string } | null;
}

/**
 * What the user can do next with one result. Only actions the application really supports: open the live layout page (verified),
 * choose it in Production Plan (verified), put its JSON back in the editor (revise), add or change material (material rejection).
 * Rechecking is the Check proposals button; the report says when the text has changed since the last check.
 */
export default function NextActions({ r, detailHref, onRevise, blocked = false, links = null }: Props) {
  const verified = r.status === "verified";
  if (blocked) {
    return (
      <section className="next" aria-label={`Next steps for ${r.name}`} data-testid="next-actions">
        <h4>What you can do next</h4>
        <p className="muted small">Check the proposals again. This stored result cannot be opened or planned until it has been checked under the current rules.</p>
      </section>
    );
  }
  return (
    <section className="next" aria-label={`Next steps for ${r.name}`} data-testid="next-actions">
      <h4>What you can do next</h4>
      {verified ? (
        <ul>
          {detailHref && (
            <li>
              <Link href={detailHref} className="btn btn--primary btn--sm"><Icon name="ruler" size={15} /> Open layout, assembly and cutting files</Link>
              <span className="muted small"> The server checks it again when the page opens.</span>
            </li>
          )}
          {links && (
            <li>
              <Link href={links.plan} className="btn btn--secondary btn--sm"><Icon name="box" size={15} /> Use in Production Plan</Link>
              <span className="muted small"> It is listed there because it reached “{r.verification.label}”. Choose it to plan it on shared stock.</span>
            </li>
          )}
        </ul>
      ) : (
        <ul>
          <li>
            {onRevise
              ? <button type="button" className="btn btn--secondary btn--sm" onClick={onRevise}><Icon name="edit" size={15} /> Edit this proposal</button>
              : <span className="muted small">Fix this proposal in the JSON editor, then check again.</span>}
            <span className="muted small"> {onRevise ? "Puts its JSON in the editor. " : ""}Then use “Check proposals”: nothing here is changed until you do.</span>
          </li>
          {links && r.failed_at === "material" && (
            <li><Link href={links.scraps} className="btn btn--secondary btn--sm"><Icon name="plus" size={15} /> Add or change a scrap</Link><span className="muted small"> if the stock, not the design, is the problem.</span></li>
          )}
          <li className="muted small">A rejected proposal cannot be planned or cut.</li>
        </ul>
      )}
    </section>
  );
}
