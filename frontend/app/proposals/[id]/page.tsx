"use client";

import { useParams } from "next/navigation";
import { useState } from "react";
import AssembledView, { sourcesFromPlacement } from "@/components/geometry/AssembledView";
import PartsDrawing from "@/components/geometry/PartsDrawing";
import FindingList from "@/components/proposals/FindingList";
import JointsPanel from "@/components/proposals/JointsPanel";
import LegacyStockChoice from "@/components/proposals/LegacyStockChoice";
import NeverChecked from "@/components/proposals/NeverChecked";
import ObjectFitPanel from "@/components/proposals/ObjectFitPanel";
import ProposalFiles from "@/components/proposals/ProposalFiles";
import { NotChecked, STORED_LABEL } from "@/components/proposals/ProposalReport";
import LayoutResults from "@/components/results/LayoutResults";
import { Badge, FeatureStatus, VerdictBadge } from "@/components/ui/Badge";
import PageHeader from "@/components/ui/PageHeader";
import { EmptyState, ErrorState, Loading, Notice } from "@/components/ui/States";
import { placementStatus, type PlanRequest } from "@/lib/api";
import { area, mm } from "@/lib/format";
import { useProposalBatch, useRemnants } from "@/lib/hooks";
import ComponentSources from "@/components/proposals/ComponentSources";
import { compiledForText } from "@/lib/proposals/describe";
import { useReopenRequest } from "@/lib/proposals/reopen";
import { useLiveVerification } from "@/lib/proposals/useLiveVerification";

function safeDecode(v: string): string {
  try {
    return decodeURIComponent(v);
  } catch {
    return v;
  }
}

export default function ProposalDetailPage() {
  const id = safeDecode(useParams<{ id: string }>().id);
  const batch = useProposalBatch();
  const remnants = useRemnants();
  const data = batch.status === "ready" ? batch.data : null;
  const saved = data ? data.response.results.find((r) => r.design_id === id) : undefined;
  const [chosen, setChosen] = useState<string | null>(null);          // LEGACY_STOCK_AMBIGUOUS choice, memory only
  // The saved result only says which proposal to verify. Everything shown below comes from the live result.
  const reopen = useReopenRequest(data, saved, chosen);
  const verifyRequest = reopen.status === "ready" ? reopen.request : null;
  const live = useLiveVerification(verifyRequest);

  const back = { href: "/proposals", label: "Check Proposals" };
  if (batch.status === "loading") return <div className="page"><Loading label="Opening the saved check…" /></div>;
  if (batch.status === "error") return <div className="page"><PageHeader back={back} title="Proposal" /><ErrorState message={batch.error} /></div>;
  if (!saved || !saved.proposal || reopen.status === "absent") {
    return (
      <div className="page">
        <PageHeader back={back} title="Proposal" />
        <EmptyState icon="search" title="This proposal is not in your saved check"
          message="Only layout-verified proposals from your most recent check can be opened. Check the proposals again to rebuild it." action={{ label: "Check proposals", href: "/proposals" }} />
      </div>
    );
  }
  const title = saved.name;
  if (reopen.status === "cannot_convert") {
    return (
      <div className="page">
        <PageHeader back={back} title={title} />
        <Notice tone="danger" title="This saved proposal cannot be converted. Nothing was compiled.">
          It was saved before the format update, and its stored data cannot be read unambiguously under the current rules.
          <ul className="small" data-testid="cannot-convert">
            {reopen.rejections.map((x, i) => (
              <li key={`${x.code}${x.path}${i}`}><code className="code">{x.code}</code> at <code className="code">{x.path}</code>: {x.message}</li>
            ))}
          </ul>
        </Notice>
      </div>
    );
  }
  if (reopen.status === "loading") {
    return <div className="page"><PageHeader back={back} title={title} /><Loading label="Reading the stock classes of the saved material…" /></div>;
  }
  if (reopen.status === "error") {
    return <div className="page"><PageHeader back={back} title={title} /><ErrorState message={reopen.error} onRetry={reopen.retry} /></div>;
  }
  if (reopen.status === "out_of_date") {
    return (
      <div className="page">
        <PageHeader back={back} title={title} />
        <Notice tone="warn" title="This saved result is out of date.">{reopen.reason} Check the proposals again.</Notice>
      </div>
    );
  }
  if (reopen.status === "refused") {
    return (
      <div className="page">
        <PageHeader back={back} title={title} />
        <Notice tone="danger" title="This saved proposal cannot be matched to a stock class. Nothing was compiled.">
          <span data-testid="stock-refused">{reopen.reason}</span> The stored record does not establish its stock reliably, so no class
          is bound or offered. Check the proposals again.
        </Notice>
      </div>
    );
  }
  if (reopen.status === "choose") {
    return (
      <div className="page">
        <PageHeader back={back} title={title} />
        <LegacyStockChoice candidates={reopen.candidates} reason={reopen.reason} onChoose={setChosen} />
      </div>
    );
  }
  if (live.state.status === "loading" || !verifyRequest) {
    return <div className="page"><PageHeader back={back} title={title} /><Loading label="Verifying the proposal again on the server…" /></div>;
  }
  if (live.state.status === "stale") {
    return (
      <div className="page">
        <PageHeader back={back} title={title} />
        <Notice tone="warn" title="This saved result is out of date.">
          {live.state.error} The material, the options or the proposal changed since it was checked. Check the proposals again.
        </Notice>
      </div>
    );
  }
  if (live.state.status === "error") {
    return <div className="page"><PageHeader back={back} title={title} /><ErrorState message={live.state.error} onRetry={live.retry} /></div>;
  }

  const r = live.state.result;
  const prov = r.provenance;
  const placement = r.compatibility?.placement ?? null;
  if (r.status !== "verified" || !r.design || !placement || !r.compatibility) {
    return (
      <div className="page">
        <PageHeader back={back} title={title} />
        <Notice tone="danger" title={`Verified again just now: ${r.verification.label}, not layout verified.`}>
          The server checked this proposal again and it no longer passes. Nothing can be cut from it.
        </Notice>
        <section className="panel">
          <FindingList findings={r.findings} label="Reasons from the engine" />
          <NotChecked v={r.verification} />
          <NeverChecked items={r.not_checked} />
        </section>
      </div>
    );
  }

  const d = r.design;
  const complete = placementStatus(placement) === "complete";
  const usedSheets = placement.sheets.filter((s) => s.parts_placed > 0);
  const planRequest: PlanRequest = {
    design_id: d.id, materials: verifyRequest.materials, settings: verifyRequest.settings, proposal: verifyRequest.proposal,
    ...(r.schema === "flat-sheet/2" ? { compile_options: verifyRequest.compile_options } : {}),
  };

  return (
    <div className="page">
      <PageHeader back={back} title={d.name} description={d.summary}
        actions={
          <span className="row">
            <Badge tone="neutral">Imported proposal</Badge>
            {r.schema && <Badge>{r.schema}</Badge>}
            <Badge tone="ok" icon="check">{r.verification.label}</Badge>
            <FeatureStatus status={d.status} />
          </span>
        } />

      {saved && batchAi(batch) ? (
        <Notice tone="neutral" title="AI proposal, checked by Offcut's engine.">{batchAi(batch)}</Notice>
      ) : (
        <Notice tone="neutral" title="Imported proposal.">
          {prov.statement}{saved && batchClaim(batch) && <> The importer says: “{batchClaim(batch)}” (claimed, not verified).</>}
        </Notice>
      )}
      <p className="muted small" data-testid="live-verification">
        Verified again on the server when this page opened: compiled, placed and checked by the independent validator for the material below.
      </p>
      {reopen.legacyDesignId !== null && (
        <Notice tone="warn" title="ID changed by the format update.">
          <span data-testid="id-changed">
            Saved as <code className="code">{reopen.legacyDesignId}</code>, checked now as <code className="code">{r.design_id}</code>
            {reopen.rebound && <> for stock class {reopen.rebound.label} ({reopen.rebound.category.replace(/_/g, " ")})</>}. The
            slots were given ids in their stored order and the width is derived; the geometry is the same.
          </span>
        </Notice>
      )}

      <div className="detail-grid detail-grid--wide">
        <section className="panel">
          <h2 className="panel__title">Finished object</h2>
          <AssembledView assembly={d.assembly} size={d.assembled_size_mm} sources={sourcesFromPlacement(placement)} />
          <h3 className="sub">Flat parts to cut</h3>
          <div className="drawing-box"><PartsDrawing parts={d.geometry} /></div>
          <p className="hint">Drawn from the compiled geometry, to scale. Blue rectangles are slots.</p>
        </section>
        <section className="panel">
          <h2 className="panel__title">Verification</h2>
          <p><Badge tone="ok" icon="check">{r.verification.label}</Badge></p>
          <p className="muted mt" data-testid="stage-meaning">{r.verification.meaning}</p>
          <NotChecked v={r.verification} />
          <NeverChecked items={r.not_checked} />
          {r.compile_options && (
            <p className="muted small" data-testid="compile-options">
              Compiled for {compiledForText(r.compile_options)}. Minimum feature width{" "}
              {r.compile_options.min_feature_mm} mm: {r.compile_options.min_feature_source}.
            </p>
          )}
          <h3 className="sub">Verdict on your material</h3>
          <p><VerdictBadge verdict={r.compatibility.verdict} /></p>
          <p className="muted mt">{r.compatibility.summary}</p>
          <dl className="spec">
            <div><dt>Thickness</dt><dd className="mono">{mm(d.thickness_mm)}</dd></div>
            <div><dt>Parts</dt><dd className="mono">{d.part_count}</dd></div>
            <div><dt>Material area</dt><dd className="mono">{area(d.total_part_area_mm2)}</dd></div>
            {d.assembled_size_mm && (
              <div><dt>Finished size (W × D × H)</dt><dd className="mono">{d.assembled_size_mm.width} × {d.assembled_size_mm.depth} × {d.assembled_size_mm.height} mm</dd></div>
            )}
          </dl>
          <FindingList findings={r.findings} label="Notes from the engine" />
        </section>
      </div>

      <section className="panel" aria-labelledby="sources-h">
        <h2 id="sources-h" className="panel__title">Components and the pieces they are cut from</h2>
        <ComponentSources product={d.name} stageLabel={r.verification.label} verified={r.status === "verified"} placement={placement}
          materials={verifyRequest.materials} remnants={remnants.status === "ready" ? remnants.data.remnants : []} />
      </section>

      {r.joints && <JointsPanel joints={r.joints} evidence={r.joints_evidence} />}
      {r.object_fit && <ObjectFitPanel fit={r.object_fit} />}
      {reopen.legacyDesignId !== null && saved.findings.length > 0 && (
        <section className="panel">
          <details className="not-checked" data-testid="stored-findings">
            <summary>{STORED_LABEL}</summary>
            <p className="muted small">As saved, before the slots had ids. Not re-keyed and not part of the result above.</p>
            <FindingList findings={saved.findings} label={STORED_LABEL} />
          </details>
        </section>
      )}

      <section className="panel">
        <h2 className="panel__title">Layout on your material</h2>
        <LayoutResults placement={placement} designParts={d.geometry} />
      </section>

      <section className="panel">
        <h2 className="panel__title">Cutting files</h2>
        {complete
          ? <ProposalFiles request={planRequest} sheets={usedSheets} />
          : <Notice tone="danger" title="No cutting files.">The layout is not complete and validated, so the engine will not produce them.</Notice>}
      </section>

      <section className="panel">
        <h2 className="panel__title">Assembly</h2>
        <Notice tone="warn" title="Not a tested procedure.">
          These steps are derived from which parts touch in the proposal. Whether the object can be assembled in this order has not been checked, and nothing has been built.
        </Notice>
        <ol className="steps-list">
          {d.assembly_steps.map((s, i) => (
            <li key={`${i}-${s.title}`}>
              <span className="steps-list__num" aria-hidden="true">{i + 1}</span>
              <div><h3>{s.title}</h3><p>{s.body}</p></div>
            </li>
          ))}
        </ol>
        <h3 className="sub">Constraints</h3>
        <ul className="bullets">{d.constraints.map((c) => <li key={c}>{c}</li>)}</ul>
        <p className="warn-text small">{d.disclaimer}</p>
      </section>
    </div>
  );
}

/** The saved batch's AI statement (provider, model, time and hashes of the recorded call), or "" when it is not an AI batch. */
function batchAi(batch: ReturnType<typeof useProposalBatch>): string {
  return batch.status === "ready" && batch.data && batch.data.response.provenance.kind === "ai" ? batch.data.response.provenance.statement : "";
}

function batchClaim(batch: ReturnType<typeof useProposalBatch>): string {
  return batch.status === "ready" && batch.data ? batch.data.response.provenance.claimed_origin : "";
}
