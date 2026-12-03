"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import AssembledView, { sourcesFromPlacement } from "@/components/geometry/AssembledView";
import PartsDrawing from "@/components/geometry/PartsDrawing";
import { Badge, FeatureStatus, VerdictBadge } from "@/components/ui/Badge";
import Icon from "@/components/ui/Icon";
import PageHeader from "@/components/ui/PageHeader";
import { ErrorState, Loading, Notice } from "@/components/ui/States";
import { partSvgUrl, type PartGeometry } from "@/lib/api";
import { area, mm } from "@/lib/format";
import { useDesign, useDesignFit } from "@/lib/hooks";
import { CATEGORY_LABELS, type MaterialCategory } from "@/lib/storage/scrapTypes";

/** One row per distinct part, with how many identical copies are cut. */
function uniqueParts(geometry: PartGeometry[]): { part: PartGeometry; count: number }[] {
  const out = new Map<string, { part: PartGeometry; count: number }>();
  for (const g of geometry) {
    const row = out.get(g.part_id);
    if (row) row.count++;
    else out.set(g.part_id, { part: g, count: 1 });
  }
  return [...out.values()];
}

function safeDecode(v: string): string {
  try {
    return decodeURIComponent(v);
  } catch {
    return v;
  }
}

export default function DesignDetailPage() {
  return (
    <Suspense fallback={<div className="page"><Loading label="Loading design…" /></div>}>
      <DesignDetail />
    </Suspense>
  );
}

function DesignDetail() {
  const raw = useParams<{ id: string }>().id;
  const id = safeDecode(raw);
  const query = useSearchParams();
  const design = useDesign(id);
  const fit = useDesignFit(id);

  if (design.status === "loading") return <div className="page"><Loading label="Loading design…" /></div>;
  if (design.status === "error") {
    return (
      <div className="page">
        <PageHeader back={{ href: "/designs", label: "Discover Designs" }} title="Design" />
        <ErrorState message={design.error} onRetry={design.retry} />
      </div>
    );
  }
  const d = design.data;
  const result = fit.status === "ready" ? fit.result : undefined;
  const scrapIds = (query.get("scraps") ?? "").split(",").filter(Boolean);
  const useIds = scrapIds.length ? scrapIds : fit.status === "ready" ? fit.materialIds : [];
  const workspaceHref = `/workspace?design=${encodeURIComponent(d.id)}${useIds.length ? `&scraps=${useIds.map(encodeURIComponent).join(",")}` : ""}`;
  const fits = result?.verdict === "compatible" || result?.verdict === "compatible_with_warnings";

  return (
    <div className="page">
      <PageHeader
        back={{ href: "/designs", label: "Discover Designs" }}
        title={d.name}
        description={d.summary}
        actions={
          <Link href={workspaceHref} className="btn btn--primary">
            <Icon name="ruler" /> {fits ? "Make this from my scraps" : "Check compatibility in Workspace"}
          </Link>
        }
      />

      <div className="detail-grid detail-grid--wide">
        <section className="panel">
          <div className="row row--between">
            <h2 className="panel__title">Finished {d.name.toLowerCase()}</h2>
            <span className="row">
              {d.generated && <Badge tone="accent">Sized from your scraps</Badge>}
              <FeatureStatus status={d.status} />
            </span>
          </div>
          <AssembledView assembly={d.assembly} size={d.assembled_size_mm}
            sources={result?.placement && fits ? sourcesFromPlacement(result.placement) : undefined} />
          <h3 className="sub">Flat parts to cut</h3>
          <div className="drawing-box"><PartsDrawing parts={d.geometry} /></div>
          <p className="hint">To scale, drawn from the fabrication geometry. Blue rectangles are slots.</p>
          <p className="prose">{d.description}</p>
        </section>

        <section className="panel">
          <h2 className="panel__title">Material requirements</h2>
          <dl className="spec">
            <div><dt>Material</dt><dd>{d.recommended_categories.map((c) => CATEGORY_LABELS[c as MaterialCategory] ?? c).join(" or ")}</dd></div>
            <div><dt>Design thickness</dt><dd className="mono">{mm(d.thickness_mm)}</dd></div>
            <div><dt>Accepted thickness</dt><dd className="mono">{d.min_thickness_mm}–{d.max_thickness_mm} mm</dd></div>
            <div><dt>Slot clearance</dt><dd className="mono">{mm(d.slot_clearance_mm)}</dd></div>
            <div><dt>Parts</dt><dd className="mono">{d.part_count}</dd></div>
            <div><dt>Material area</dt><dd className="mono">{area(d.total_part_area_mm2)}</dd></div>
            <div><dt>Largest part</dt><dd className="mono">{d.largest_part_mm[0]} × {d.largest_part_mm[1]} mm</dd></div>
            {d.assembled_size_mm && (
              <div><dt>Finished size (W × D × H)</dt><dd className="mono">{d.assembled_size_mm.width} × {d.assembled_size_mm.depth} × {d.assembled_size_mm.height} mm</dd></div>
            )}
            <div><dt>Complexity</dt><dd>{d.complexity}</dd></div>
          </dl>
          <h3 className="sub">Against your scraps</h3>
          {fit.status === "loading" && <Badge>Checking your scraps…</Badge>}
          {fit.status === "error" && <Badge tone="danger" icon="alert">Fit check unavailable</Badge>}
          {result && <VerdictBadge verdict={result.verdict} />}
          {result && <p className="muted mt">{result.summary}</p>}
          {fit.status === "no_material" && <p className="muted">Add scraps to see whether this design fits them. <Link href="/scraps">Go to My Scraps</Link></p>}
        </section>
      </div>

      <section className="panel">
        <h2 className="panel__title">Components</h2>
        <div className="table-wrap">
          <table className="table">
            <caption className="sr-only">Components of {d.name}</caption>
            <thead><tr><th scope="col">Part</th><th scope="col">Name</th><th scope="col">Qty</th><th scope="col">Bounding box</th><th scope="col">Area each</th><th scope="col">Slots</th><th scope="col">File</th></tr></thead>
            <tbody>
              {uniqueParts(d.geometry).map(({ part: p, count }) => (
                <tr key={p.part_id}>
                  <td className="code">{p.part_id}</td>
                  <td>{p.label}</td>
                  <td className="mono">{count}</td>
                  <td className="mono">{p.bbox_width_mm} × {p.bbox_height_mm} mm</td>
                  <td className="mono">{area(p.solid_area_mm2)}</td>
                  <td className="mono">
                    {p.cutouts.length === 0 ? "None" : p.cutouts.map((c, i) => <div key={i}>{c.width.toFixed(1)} × {c.height.toFixed(1)} mm</div>)}
                  </td>
                  <td><a href={partSvgUrl(d.id, p.part_id, true)} className="btn btn--ghost btn--sm" download><Icon name="download" size={15} /> SVG</a></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="detail-grid">
        <section className="panel" id="assembly">
          <h2 className="panel__title">Assembly</h2>
          <Notice tone="warn" title="Not a tested procedure.">These steps describe the design intent. No prototype has been built.</Notice>
          <ol className="steps-list">
            {d.assembly_steps.map((s, i) => (
              <li key={s.title}>
                <span className="steps-list__num" aria-hidden="true">{i + 1}</span>
                <div><h3>{s.title}</h3><p>{s.body}</p></div>
              </li>
            ))}
          </ol>
        </section>

        <section className="panel">
          <h2 className="panel__title">Fabrication constraints</h2>
          <ul className="bullets">{d.constraints.map((r) => <li key={r}>{r}</li>)}</ul>
          <p className="warn-text small">{d.disclaimer}</p>
        </section>
      </div>
    </div>
  );
}
