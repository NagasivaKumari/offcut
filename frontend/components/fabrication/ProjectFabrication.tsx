"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import AssembledView, { sourcesFromPlacement } from "@/components/geometry/AssembledView";
import SvgViewer from "@/components/geometry/SvgViewer";
import { ProjectStatusBadge, VerdictBadge } from "@/components/ui/Badge";
import Dialog from "@/components/ui/Dialog";
import Icon from "@/components/ui/Icon";
import PageHeader from "@/components/ui/PageHeader";
import { ErrorState, Loading, Notice } from "@/components/ui/States";
import { ApiError, getPartSvg, getSheetSvg, partSvgUrl, type DesignSummary } from "@/lib/api";
import { dateTime, dims, plural } from "@/lib/format";
import { useScraps, useStore } from "@/lib/hooks";
import { StorageError } from "@/lib/storage";
import { deriveStatus, isFabricable, layoutUsage, staleReasons, type ProjectRecord } from "@/lib/storage/projectTypes";

type Svg = { status: "idle" } | { status: "loading" } | { status: "error"; error: string } | { status: "ready"; svg: string };

function useSvg(load: (() => Promise<string>) | null, key: string): Svg & { retry: () => void } {
  const [state, setState] = useState<Svg>({ status: "idle" });
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!load) {
      setState({ status: "idle" });
      return;
    }
    let alive = true;
    setState({ status: "loading" });
    load().then(
      (svg) => alive && setState({ status: "ready", svg }),
      (e: unknown) => alive && setState({ status: "error", error: e instanceof ApiError ? [e.message, ...e.details].join(" ") : "Could not load the file." }),
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- keyed explicitly
  }, [key, n]);
  return { ...state, retry: () => setN((x) => x + 1) };
}

function saveText(text: string, filename: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "image/svg+xml" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

interface Props { project: ProjectRecord; design: DesignSummary | undefined; designsError: string | null }

export default function ProjectFabrication({ project: p, design, designsError }: Props) {
  const scraps = useScraps();
  const { store, changed } = useStore();
  const placement = p.check?.result.placement ?? null;
  const fabricable = isFabricable(p.check);
  const usedSheets = useMemo(() => (placement ? placement.sheets.filter((s) => s.parts_placed > 0) : []), [placement]);
  const partIds = [...new Set(design?.geometry.map((g) => g.part_id) ?? [])];
  const tabs = [...(fabricable ? usedSheets.map((s) => `sheet:${s.index}`) : []), ...partIds.map((id) => `part:${id}`)];
  const [tab, setTab] = useState<string | null>(null);
  const active = tab && tabs.includes(tab) ? tab : tabs[0] ?? null;
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [physical, setPhysical] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const request = p.check ? { design_id: p.design_id, materials: p.check.materials, settings: p.settings } : null;
  const [kind, ref] = active ? active.split(":") : ["", ""];
  const svg = useSvg(
    !active ? null : kind === "sheet" ? (request ? () => getSheetSvg(request, Number(ref)) : null) : () => getPartSvg(p.design_id, ref),
    `${p.id}:${p.updated_at}:${active}`,
  );

  const usage = useMemo(() => layoutUsage(p.check), [p.check]);
  const nameOf = (id: string) => p.check?.materials.find((m) => m.id === id)?.name ?? id;
  const status = deriveStatus(p);
  const stale = scraps.status === "ready" ? staleReasons(p, scraps.data.scraps) : [];
  const tabLabel = (t: string) => (t.startsWith("sheet:") ? `Cutting sheet ${Number(t.slice(6)) + 1}` : `Part ${t.slice(5)}`);

  async function act(fn: () => Promise<void>) {
    try {
      await fn();
      changed();
    } catch (e) {
      setError(e instanceof StorageError ? e.message : "The action failed.");
    }
  }

  const start = () => act(async () => {
    await store!.projects.patch(p.id, { fabrication_started_at: new Date().toISOString() }, "Fabrication started");
    await store!.activity.log("fabrication_started", `Started fabricating “${p.name}”`, `/fabrication?project=${p.id}`);
  });

  const confirmDone = () => act(async () => {
    await store!.scraps.consume(usage);
    const now = new Date().toISOString();
    await store!.projects.patch(p.id, {
      completed_at: now,
      fabrication_started_at: p.fabrication_started_at ?? now,
      consumed: usage,
    }, `Fabrication confirmed; ${usage.map((u) => `${u.count} × ${nameOf(u.scrap_id)}`).join(", ")} marked as used`);
    await store!.activity.log("fabrication_confirmed", `Confirmed fabrication of “${p.name}”`, `/projects/${p.id}`);
    setConfirmOpen(false);
  });

  return (
    <div className="page">
      <PageHeader
        back={{ href: "/fabrication", label: "All fabrication projects" }}
        title={p.name}
        description={<>Fabrication Studio · <ProjectStatusBadge status={status} /></>}
        actions={<Link href={`/workspace?project=${p.id}`} className="btn btn--secondary"><Icon name="ruler" /> Edit in Workspace</Link>}
      />
      {error && <Notice tone="danger">{error}</Notice>}
      {designsError && <ErrorState message={designsError} />}
      {stale.length > 0 && (
        <Notice tone="warn" title="Material changed since this layout was checked.">
          {stale.join(" ")} Files below use the measurements from the check. <Link href={`/workspace?project=${p.id}`}>Re-check first</Link>.
        </Notice>
      )}

      <section className="panel">
        <h2 className="panel__title">Fabrication summary</h2>
        <dl className="spec spec--wide">
          <div><dt>Design</dt><dd>{design ? <Link href={`/designs/${design.id}`}>{design.name}</Link> : p.design_id}</dd></div>
          <div><dt>Components</dt><dd className="mono">{design?.part_count ?? "—"}</dd></div>
          <div><dt>Compatibility</dt><dd>{p.check ? <VerdictBadge verdict={p.check.result.verdict} /> : "Not checked"}</dd></div>
          <div><dt>Status</dt><dd><ProjectStatusBadge status={status} /></dd></div>
          <div><dt>Clearance / margin</dt><dd className="mono">{p.settings.clearance_mm} / {p.settings.edge_margin_mm} mm</dd></div>
          <div><dt>Checked</dt><dd>{p.check ? dateTime(p.check.at) : "—"}</dd></div>
        </dl>
        <h3 className="sub">Selected scraps</h3>
        <ul className="bullets">
          {(p.check?.materials ?? []).map((m) => (
            <li key={m.id}>{m.name} <span className="code">{m.id}</span>: <span className="mono">{dims(m.length_mm, m.width_mm, m.thickness_mm)}</span>, {plural(m.quantity, "piece")}</li>
          ))}
          {!p.check && <li className="muted">Run a check in the Workspace to record the material used.</li>}
        </ul>
      </section>

      {design && design.assembly.length > 0 && (
        <section className="panel">
          <h2 className="panel__title">What you will build</h2>
          <AssembledView assembly={design.assembly} size={design.assembled_size_mm}
            sources={placement ? sourcesFromPlacement(placement) : undefined} />
        </section>
      )}

      <section className="panel">
        <div className="row row--between">
          <h2 className="panel__title">Cutting files</h2>
          <div className="tabs" role="tablist" aria-label="Files">
            {tabs.map((t) => (
              <button key={t} type="button" role="tab" aria-selected={active === t} onClick={() => setTab(t)}>{tabLabel(t)}</button>
            ))}
          </div>
        </div>

        {!fabricable && (
          <Notice tone="warn">
            {p.check
              ? "A combined cutting sheet is generated only when every part is placed and the layout passes independent validation. This project's layout does not."
              : "Check this project in the Workspace to generate combined cutting sheets."}
            {" "}Individual part files are still available.
          </Notice>
        )}

        <div role="tabpanel" aria-label={active ? tabLabel(active) : "Files"}>
          {!active ? <Loading label="Loading design…" />
            : svg.status === "loading" || svg.status === "idle" ? <Loading label="Generating file…" />
              : svg.status === "error" ? <ErrorState message={svg.error} onRetry={svg.retry} />
                : <SvgViewer svg={svg.svg} label={tabLabel(active)} />}
        </div>

        <div className="downloads">
          {fabricable && usedSheets.map((s) => (
            <button key={s.index} type="button" className="btn btn--primary"
              onClick={() => request && void getSheetSvg(request, s.index).then(
                (text) => saveText(text, `offcut_${p.design_id}_sheet_${s.index + 1}.svg`),
                (e: unknown) => setError(e instanceof ApiError ? e.message : "Download failed."),
              )}>
              <Icon name="download" /> Cutting sheet {s.index + 1} (SVG)
            </button>
          ))}
          {partIds.map((id) => (
            <a key={id} href={partSvgUrl(p.design_id, id, true)} className="btn btn--secondary" download><Icon name="download" /> Part {id}</a>
          ))}
        </div>
        <p className="hint">
          Files are full scale: 1 unit = 1 mm. Print at 100 % and check that the red calibration line measures 50 mm.
          Combined sheets are regenerated from the project&apos;s saved check and validated again on the server.
          The layout is a heuristic, not optimal nesting. Downloading does not change the project status.
        </p>
      </section>

      <section className="panel">
        <h2 className="panel__title">Record fabrication</h2>
        {p.completed_at ? (
          <Notice tone="ok" title="Completed.">
            You confirmed physical fabrication on {dateTime(p.completed_at)}.
            {p.consumed.length > 0 && ` Marked as used: ${p.consumed.map((c) => `${c.count} × ${nameOf(c.scrap_id)}`).join(", ")}.`}
          </Notice>
        ) : (
          <>
            <p className="muted">
              Your inventory changes only when you confirm here that you have actually cut the material.
              Previews and downloads never change it.
            </p>
            <div className="row">
              {!p.fabrication_started_at && (
                <button type="button" className="btn btn--secondary" onClick={() => void start()} disabled={!fabricable || !store}>Mark fabrication as started</button>
              )}
              <button type="button" className="btn btn--primary" onClick={() => { setPhysical(false); setConfirmOpen(true); }} disabled={!fabricable || !store}>
                <Icon name="check" /> Confirm parts were cut
              </button>
            </div>
          </>
        )}
      </section>

      <Dialog open={confirmOpen} title="Confirm fabrication" onClose={() => setConfirmOpen(false)}
        footer={
          <>
            <button type="button" className="btn btn--secondary" onClick={() => setConfirmOpen(false)}>Cancel</button>
            <button type="button" className="btn btn--primary" disabled={!physical} onClick={() => void confirmDone()}>Confirm and update inventory</button>
          </>
        }>
        <div className="stack">
          <p>The following pieces will be marked as used in My Scraps:</p>
          <ul className="bullets">{usage.map((u) => <li key={u.scrap_id}><strong>{u.count}</strong> × {nameOf(u.scrap_id)}</li>)}</ul>
          <label className="check">
            <input type="checkbox" checked={physical} onChange={(e) => setPhysical(e.target.checked)} />
            I have physically cut these parts from my material.
          </label>
        </div>
      </Dialog>
    </div>
  );
}
