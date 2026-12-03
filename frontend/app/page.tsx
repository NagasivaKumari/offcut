"use client";

import Link from "next/link";
import { useState } from "react";
import { designHref } from "@/components/designs/IdeaCard";
import AssembledView from "@/components/geometry/AssembledView";
import ScrapFormDialog from "@/components/scraps/ScrapFormDialog";
import ScrapImage from "@/components/scraps/ScrapImage";
import { Badge, ProjectStatusBadge, VerdictBadge } from "@/components/ui/Badge";
import Icon, { type IconName } from "@/components/ui/Icon";
import { EmptyState, ErrorState, Loading } from "@/components/ui/States";
import { area, dims, plural, relative } from "@/lib/format";
import { useActivity, useIdeas, useProjects, useRemnants, useScraps } from "@/lib/hooks";
import type { ActivityType } from "@/lib/storage/activityRepository";
import { deriveStatus } from "@/lib/storage/projectTypes";
import { availableQuantity, CATEGORY_LABELS, scrapUsableArea } from "@/lib/storage/scrapTypes";

const ACTIVITY_ICON: Record<ActivityType, IconName> = {
  scrap_added: "plus", scrap_updated: "edit", scrap_deleted: "trash", image_added: "image", image_removed: "image",
  design_selected: "grid", compatibility_checked: "ruler", project_saved: "folder", project_deleted: "trash",
  fabrication_started: "scissors", fabrication_confirmed: "check", data_migrated: "box",
};

export default function OverviewPage() {
  const scraps = useScraps();
  const projects = useProjects();
  const activity = useActivity();
  const ideas = useIdeas();
  const remnants = useRemnants();
  const [adding, setAdding] = useState(false);

  if (scraps.status === "loading" || projects.status === "loading" || activity.status === "loading") {
    return <div className="page"><Loading /></div>;
  }
  if (scraps.status === "error") return <div className="page"><ErrorState message={scraps.error} /></div>;
  if (projects.status === "error") return <div className="page"><ErrorState message={projects.error} /></div>;

  const items = scraps.data.scraps;
  const projectList = projects.data.projects;
  const events = activity.status === "ready" ? activity.data : [];
  const available = items.filter((s) => availableQuantity(s) > 0);
  const pieces = available.reduce((n, s) => n + availableQuantity(s), 0);
  const totalArea = available.reduce((n, s) => n + scrapUsableArea(s) * availableQuantity(s), 0);
  const categories = [...new Set(items.map((s) => s.category))];
  const recent = [...items].sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, 4);
  const isNew = items.length === 0 && projectList.length === 0;

  return (
    <div className="page">
      <section className="loop-hero" aria-labelledby="hero-title">
        <div className="loop-hero__intro">
          <p className="eyebrow">Useful designs. Unexpected second lives.</p>
          <h1 id="hero-title">{isNew ? "Welcome to Offcut" : "Overview"}</h1>
          <p className="loop-hero__lead">
            Start from the material you already have. Offcut checks whether a design fits your actual pieces, tracks what is left, and lets that
            leftover become stock for the next product.
          </p>
          <div className="row">
            <button type="button" className="btn btn--primary btn--lg" onClick={() => setAdding(true)}><Icon name="plus" /> Add scrap</button>
            <Link href="/production" className="btn btn--secondary btn--lg"><Icon name="box" /> Plan production</Link>
          </div>
        </div>
        <ol className="loop" aria-label="How a piece of scrap becomes a chain of products">
          <li><span className="loop__n" aria-hidden>1</span><strong>Scrap</strong><span>You enter a real piece: its outline, holes, damage and grain.</span></li>
          <li><span className="loop__n" aria-hidden>2</span><strong>Product A</strong><span>Offcut verifies a proposed design against that exact geometry and cuts only what fits.</span></li>
          <li><span className="loop__n" aria-hidden>3</span><strong>Remnant</strong><span>What is left is saved with its parent. Its shape is derived from the cut layout, not measured.</span></li>
          <li><span className="loop__n" aria-hidden>4</span><strong>Product B</strong><span>The remnant is stock for the next product, and leaves a new remnant.</span></li>
        </ol>
      </section>

      <section className="evidence" aria-label="What Offcut checks">
        <div><h2>Checked, not suggested</h2><p>A proposal is only a proposal. Offcut compiles it, places its parts on your real stock, and an independent validator recomputes overlap, containment and clearance from the output coordinates.</p></div>
        <div><h2>Tracked, not discarded</h2><p>Every remnant records its parent piece and the operation that made it. A scrap that has been cut is locked, so the history stays true.</p></div>
        <div><h2>Not claimed</h2><p>Strength, assembly and physical performance are not checked. No prototype has been built or tested. Placement is a heuristic, not a proven optimum.</p></div>
      </section>

      <section className="panel" aria-labelledby="reuse-title">
        <div className="row row--between">
          <h2 id="reuse-title" className="panel__title">Reuse ledger</h2>
          <Link href="/production" className="link">Open the planner <Icon name="arrowRight" size={14} /></Link>
        </div>
        {remnants.status === "loading" && <Loading label="Reading saved remnants…" />}
        {remnants.status === "error" && <ErrorState title="Saved remnants could not be read" message={remnants.error} />}
        {remnants.status === "ready" && remnants.data.remnants.length === 0 && (
          <EmptyState icon="layers" title="No remnants saved yet" message="Plan a product on a scrap and save the plan. The leftover then appears here as stock for the next product."
            action={{ label: "Open the planner", href: "/production" }} />
        )}
        {remnants.status === "ready" && remnants.data.remnants.length > 0 && (
          <>
            <p data-testid="reuse-summary">
              <strong className="mono">{remnants.data.remnants.length}</strong> saved remnant(s) from <strong className="mono">{new Set(remnants.data.remnants.map((r) => r.lineage.root_scrap_id)).size}</strong> scrap(s),{" "}
              <strong className="mono">{remnants.data.cuts.length}</strong> piece(s) already cut.
            </p>
            <ul className="ledger-chain">
              {remnants.data.remnants.slice(0, 4).map((r) => {
                const cut = remnants.data.cuts.some((c) => c.piece_id === r.id);
                return (
                  <li key={r.id}>
                    <span className="mono">{[r.lineage.root_scrap_id, ...r.lineage.chain, r.id].join(" → ")}</span>
                    <span className="mono muted small">{(r.usable_area_mm2 / 100).toFixed(1)} cm² usable · derived, not measured</span>
                    {cut ? <Badge tone="accent">Cut in a later plan</Badge> : <Badge tone="ok">Available as stock</Badge>}
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </section>
      <section className="panel" aria-labelledby="inv-title">
        <div className="row row--between">
          <h2 id="inv-title" className="panel__title">Material inventory</h2>
          <Link href="/scraps" className="link">All scraps <Icon name="arrowRight" size={14} /></Link>
        </div>
        <div className="kpis" data-testid="kpis">
          <div className="kpi"><span>Scrap records</span><strong>{items.length}</strong></div>
          <div className="kpi"><span>Material categories</span><strong>{categories.length}</strong><small>{categories.map((c) => CATEGORY_LABELS[c]).join(", ") || "—"}</small></div>
          <div className="kpi"><span>Pieces available</span><strong>{pieces}</strong></div>
          <div className="kpi"><span>Area available</span><strong>{area(totalArea)}</strong></div>
        </div>
        {recent.length === 0 ? (
          <EmptyState icon="layers" title="No scraps recorded" message="Measure a leftover piece and add it to begin." action={{ label: "Add scrap", onClick: () => setAdding(true) }} />
        ) : (
          <>
            <h3 className="sub">Recently added</h3>
            <ul className="recent">
              {recent.map((s) => (
                <li key={s.id}>
                  <Link href={`/scraps/${s.id}`} className="recent__item">
                    <ScrapImage scrap={s} size="sm" />
                    <span><span className="code">{s.id}</span> {s.name}<br /><span className="mono small">{dims(s.length_mm, s.width_mm, s.thickness_mm)}</span></span>
                    <span className="muted small">{relative(s.created_at)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      <div className="detail-grid">
        <section className="panel" aria-labelledby="designs-title">
          <div className="row row--between">
            <h2 id="designs-title" className="panel__title">Built-in designs that fit your scraps</h2>
            <Link href="/designs" className="link">All ideas <Icon name="arrowRight" size={14} /></Link>
          </div>
          {ideas.status === "no_material" && <p className="muted">Add a scrap with its measurements to see which built-in designs fit.</p>}
          {ideas.status === "loading" && <Loading label="Checking built-in designs against your scraps…" />}
          {ideas.status === "error" && <ErrorState message={ideas.error} onRetry={ideas.retry} />}
          {ideas.status === "ready" && ideas.data.ideas.length === 0 && (
            <p className="muted">Nothing fits yet. <Link href="/designs">See why</Link>.</p>
          )}
          {ideas.status === "ready" && ideas.data.ideas.slice(0, 4).map((i) => {
            const s = i.design.assembled_size_mm;
            return (
              <Link key={i.design.id} href={designHref(i.design.id, i.material_ids)} className="design-row">
                <span className="design-row__art"><AssembledView assembly={i.design.assembly} size={s} compact /></span>
                <span><strong>{i.design.name}</strong><br />
                  <span className="muted small mono">{s ? `${s.width} × ${s.depth} × ${s.height} mm` : ""}</span>
                  <span className="muted small"> · from {i.uses.join(", ")}</span></span>
                <VerdictBadge verdict={i.verdict} />
              </Link>
            );
          })}
        </section>

        <section className="panel" aria-labelledby="projects-title">
          <div className="row row--between">
            <h2 id="projects-title" className="panel__title">Recent projects</h2>
            <Link href="/projects" className="link">All projects <Icon name="arrowRight" size={14} /></Link>
          </div>
          {projectList.length === 0 ? (
            <EmptyState icon="folder" title="No projects yet" message="Save a checked design in the Workspace to see it here." action={{ label: "Start a project", href: "/workspace" }} />
          ) : (
            <ul className="link-list link-list--rows">
              {projectList.slice(0, 5).map((p) => (
                <li key={p.id}>
                  <Link href={`/projects/${p.id}`}>{p.name}</Link>
                  <span className="row"><ProjectStatusBadge status={deriveStatus(p)} /><span className="muted small">{relative(p.updated_at)}</span></span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section className="panel" aria-labelledby="act-title">
        <h2 id="act-title" className="panel__title">Activity</h2>
        {events.length === 0 ? (
          <p className="muted">Nothing yet. Your actions, such as adding scraps and saving projects, appear here.</p>
        ) : (
          <ol className="activity" data-testid="activity">
            {events.slice(0, 10).map((e) => (
              <li key={e.id}>
                <span className="activity__icon"><Icon name={ACTIVITY_ICON[e.type]} size={15} /></span>
                {e.href ? <Link href={e.href}>{e.text}</Link> : <span>{e.text}</span>}
                <time dateTime={e.at} className="muted small">{relative(e.at)}</time>
              </li>
            ))}
          </ol>
        )}
      </section>

      <ScrapFormDialog open={adding} onClose={() => setAdding(false)} />
    </div>
  );
}
