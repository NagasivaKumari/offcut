import Link from "next/link";
import { Badge, VerdictBadge } from "@/components/ui/Badge";
import Icon from "@/components/ui/Icon";
import { Notice } from "@/components/ui/States";
import type { EvaluateResponse, FailedAt, MaterialPayload, ProposalResult, Verification } from "@/lib/api";
import type { LegacyConversion } from "@/lib/storage/legacyBatch";
import { plural } from "@/lib/format";
import { compiledForText, stockClassText } from "@/lib/proposals/describe";
import { proposedParts } from "@/lib/proposals/evidence";
import CheckSummaries from "./CheckSummaries";
import FindingList from "./FindingList";
import MaterialsChecked from "./MaterialsChecked";
import NeverChecked from "./NeverChecked";
import NextActions from "./NextActions";
import ProposalEvidence from "./ProposalEvidence";
import ProposedPanel from "./ProposedPanel";
import VerificationLadder from "./VerificationLadder";

/** Where a rejected proposal failed, in plain words. Stage names and labels come from the server. */
export const FAILED_AT_LABEL: Record<FailedAt, string> = {
  schema: "Format check",
  compile: "Design compiler",
  material: "Your material",
};

const FAILED_AT_HELP: Record<FailedAt, string> = {
  schema: "The JSON does not match the flat-sheet/1 or flat-sheet/2 format.",
  compile: "The design is not buildable as written: a slot, placement or assembly rule failed.",
  material: "The design compiles, but it cannot be made from this inventory.",
};

export function proposalHref(designId: string): string {
  return `/proposals/${encodeURIComponent(designId)}`;
}

/** Checks that did not run, with the reason. Shown on every card so nothing looks more verified than it is. */
export function NotChecked({ v }: { v: Verification }) {
  if (v.checks_not_run.length === 0) return null;
  return (
    <details className="not-checked">
      <summary>Not checked ({v.checks_not_run.length})</summary>
      <ul>
        {v.checks_not_run.map((c) => (
          <li key={c.check}><code className="code">{c.check}</code> {c.name}: {c.reason}</li>
        ))}
      </ul>
    </details>
  );
}

function Counts({ counts }: { counts: EvaluateResponse["counts"] }) {
  const r = counts.rejected;
  return (
    <div className="stat-strip" data-testid="proposal-counts" aria-label="Evaluation counts">
      <div><span>Proposed</span><strong data-testid="count-proposed">{counts.proposed}</strong></div>
      <div><span>Valid format</span><strong data-testid="count-schema">{counts.schema_valid}</strong></div>
      <div><span>Compiled</span><strong data-testid="count-compiled">{counts.compiled}</strong></div>
      <div><span>Layout verified</span><strong data-testid="count-verified">{counts.verified}</strong></div>
      <div>
        <span>Rejected</span>
        <strong data-testid="count-rejected">{r.schema + r.compile + r.material}</strong>
        <small className="muted">{r.schema} format, {r.compile} compiler, {r.material} material</small>
      </div>
    </div>
  );
}

export const STORED_LABEL = "Stored result (before the format update)";

/** A flat-sheet/2 proposal of a W1c batch that cannot be read under W1d: every reason, with its JSON path. */
function CannotConvert({ c }: { c: Extract<LegacyConversion, { status: "cannot_convert" }> }) {
  return (
    <Notice tone="danger" title="Cannot be converted. Nothing was compiled.">
      <ul className="small" data-testid="cannot-convert">
        {c.rejections.map((x, i) => (
          <li key={`${x.code}${x.path}${i}`}><code className="code">{x.code}</code> at <code className="code">{x.path}</code>: {x.message}</li>
        ))}
      </ul>
    </Notice>
  );
}

interface CardProps {
  r: ProposalResult;
  legacy: LegacyConversion | null | undefined;
  materials: readonly MaterialPayload[];
  /** The proposal as the user submitted it in this session, when the app still has it. */
  submitted: unknown;
  onRevise: ((r: ProposalResult) => void) | null;
  nextLinks: boolean;
}

function Card({ r, legacy, materials, submitted, onRevise, nextLinks }: CardProps) {
  const verified = r.status === "verified";
  const stored = legacy !== undefined;                               // a result read from a W1c batch
  const placement = r.compatibility?.placement ?? null;
  const size = r.design?.assembled_size_mm;
  const v = r.verification;
  const source = r.proposal ?? submitted ?? null;                    // the engine returns the proposal only when it compiled
  const parts = proposedParts(source);
  // Reasons come first for a rejected proposal; for a verified one the geometry comes first and the notes follow.
  const findingList = (
    <FindingList findings={r.findings}
      label={`${stored ? `${STORED_LABEL}: ` : ""}${verified ? `Notes for ${r.name}` : `Reasons ${r.name} was rejected`}`} />
  );
  return (
    <article className={`proposal-card proposal-card--${verified ? "verified" : "rejected"}`} data-testid="proposal-card"
      data-status={r.status} data-stage={v.stage} aria-label={r.name}>
      <header className="row row--between">
        <h3>{r.name}</h3>
        <span className="row">
        {r.schema && <Badge>{r.schema}</Badge>}
        {verified
          ? <Badge tone="ok" icon="check">{v.label}</Badge>
          : <Badge tone="danger" icon="x">Rejected: {r.failed_at ? FAILED_AT_LABEL[r.failed_at] : "unknown"}</Badge>}
        </span>
      </header>
      <VerificationLadder r={r} />
      {r.compile_options && (
        <p className="muted small" data-testid="compile-options">
          Compiled for {compiledForText(r.compile_options)}. Minimum feature width{" "}
          {r.compile_options.min_feature_mm} mm: {r.compile_options.min_feature_source}.
        </p>
      )}
      {!verified && r.failed_at && <p className="muted">{FAILED_AT_HELP[r.failed_at]}</p>}
      {!verified && v.stage !== "rejected" && <p className="muted small" data-testid="reached">Reached: {v.label}</p>}
      {verified && <p className="muted small">{v.meaning}</p>}
      {verified && r.compatibility && (
        <p className="row">
          <VerdictBadge verdict={r.compatibility.verdict} />
          <span className="muted">{r.compatibility.summary}</span>
        </p>
      )}
      {verified && r.design && (
        <dl className="spec spec--inline">
          <div><dt>Parts</dt><dd className="mono">{r.design.part_count}</dd></div>
          <div><dt>Thickness</dt><dd className="mono">{r.design.thickness_mm} mm</dd></div>
          {size && <div><dt>Finished size (W × D × H)</dt><dd className="mono">{size.width} × {size.depth} × {size.height} mm</dd></div>}
          {placement && <div><dt>Cut from</dt><dd>{plural(new Set(placement.placed.map((p) => p.sheet_index)).size, "piece")} of your material</dd></div>}
        </dl>
      )}
      <CheckSummaries r={r} />
      {legacy?.status === "cannot_convert" && <CannotConvert c={legacy} />}
      {!verified && findingList}
      <div className="proposal-body">
        <ProposedPanel r={r} parts={parts} materials={materials} />
        <ProposalEvidence r={r} materials={materials} parts={parts} />
      </div>
      {verified && findingList}
      <NotChecked v={v} />
      <NeverChecked items={r.not_checked} />
      <NextActions r={r} blocked={legacy?.status === "cannot_convert"} links={nextLinks ? { plan: "/production", scraps: "/scraps" } : null} detailHref={verified && r.design_id && legacy?.status !== "cannot_convert" ? proposalHref(r.design_id) : null}
        onRevise={!verified && source !== null && onRevise ? () => onRevise(r) : null} />
    </article>
  );
}

/**
 * `legacy` is set only for a batch written by W1c (version 3): it says how each flat-sheet/2 proposal reads now. The
 * report then shows the stored result as stored, never re-keyed or merged with a new one.
 */
export default function ProposalReport({ response, inventoryLabel, legacy = null, materials = [], submitted = null, onRevise = null, nextLinks = false }: {
  response: EvaluateResponse; inventoryLabel: string; legacy?: Record<number, LegacyConversion> | null;
  /** The materials of this check, for the real shapes in the evidence. Without them the shapes are not drawn. */
  materials?: readonly MaterialPayload[];
  /** The proposals as submitted in this session, by result index. Absent for a check read back from storage. */
  submitted?: readonly unknown[] | null;
  onRevise?: ((r: ProposalResult) => void) | null;
  /** Show links to Production Plan and My Scraps. Off by default so the report itself holds only its own links. */
  nextLinks?: boolean;
}) {
  const { provenance, counts, results, stock_groups } = response;
  return (
    <section aria-labelledby="report-title" data-testid="proposal-report">
      <h2 id="report-title" className="panel__title" tabIndex={-1}>Engineering report</h2>
      <Notice tone="neutral" title={provenance.kind === "ai" ? "AI proposal, checked by Offcut's engine." : "Imported proposals."}>
        {provenance.statement}
        {provenance.kind === "ai" && (
          <span className="mono small" data-testid="ai-provenance">
            {" "}Request {provenance.request_sha256.slice(0, 12)}…, response {provenance.response_sha256.slice(0, 12)}…, {provenance.usage.tokens_in} tokens in,{" "}
            {provenance.usage.tokens_visible + provenance.usage.tokens_thinking} out.
          </span>
        )}
        {provenance.claimed_origin && <> The importer says: “{provenance.claimed_origin}” (claimed, not verified).</>}
        {" "}Checked against: {inventoryLabel}.
      </Notice>
      {legacy && (
        <Notice tone="warn" title={`${STORED_LABEL}.`}>
          <span data-testid="stored-before-update">
            This check was saved before the format update (W1d). It is shown as it was stored. Opening a proposal checks it
            again under the current rules; a proposal whose stored data cannot be read unambiguously is not opened.
          </span>
        </Notice>
      )}
      <Counts counts={counts} />
      <MaterialsChecked materials={materials} inventoryLabel={inventoryLabel} />
      {nextLinks && counts.verified > 0 && (
        <p className="small" data-testid="plan-cta">
          <Link href="/production" className="link">Use the {counts.verified} layout-verified proposal(s) in Production Plan <Icon name="arrowRight" size={14} /></Link>
          <span className="muted"> They are listed there from this check.</span>
        </p>
      )}
      <p className="muted small" data-testid="stock-groups">
        Stock classes for flat-sheet/2 proposals (category, measured thickness, cutting process):{" "}
        {stock_groups.groups.length === 0
          ? "none, because no material has a measured thickness."
          : stock_groups.groups.map(stockClassText).join(", ")}
        {stock_groups.inventory_revision && <> (inventory revision <code className="code">{stock_groups.inventory_revision}</code>)</>}
      </p>
      <div className="proposal-list" aria-live="polite">
        {results.map((r) => (
          <Card key={r.index} r={r} legacy={legacy ? (legacy[r.index] ?? null) : undefined} materials={materials} submitted={submitted?.[r.index] ?? null} onRevise={onRevise} nextLinks={nextLinks} />
        ))}
      </div>
      <p className="muted small">
        “Layout verified” means the design compiles, its parts fit this inventory with a complete cut layout confirmed by the independent
        validator, and the assembled pieces share no volume and form one connected object. It does not mean the joints are verified: either
        none were declared or a declared joint did not pass. “Joints verified (each joint on its own)” means, in addition, that every
        declared joint was checked on its own and passed; no assembly order was searched. Object fit is reported separately and never
        changes either label. Strength and stability are never assessed. The layout is a heuristic: a rejection for lack of space means
        no layout was found, not that none exists.
      </p>
    </section>
  );
}
