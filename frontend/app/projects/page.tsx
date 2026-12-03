"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { ProjectStatusBadge, VerdictBadge } from "@/components/ui/Badge";
import { ConfirmDialog } from "@/components/ui/Dialog";
import Icon from "@/components/ui/Icon";
import PageHeader from "@/components/ui/PageHeader";
import { EmptyState, ErrorState, Loading, Notice } from "@/components/ui/States";
import { plural, relative } from "@/lib/format";
import { useDesignById, useProjects, useStore } from "@/lib/hooks";
import { StorageError } from "@/lib/storage";
import { deriveStatus, STATUS_LABEL, type ProjectRecord, type ProjectStatus } from "@/lib/storage/projectTypes";

/** Name of a registered or generated design, with its finished size for generated ones. */
function DesignName({ id }: { id: string }) {
  const d = useDesignById(id);
  if (!d) return <span className="muted">Loading…</span>;
  const s = d.assembled_size_mm;
  return <>{d.name}{d.generated && s && <span className="muted small"> · {s.width} × {s.depth} × {s.height} mm</span>}</>;
}

export default function ProjectsPage() {
  const projects = useProjects();
  const { store, changed } = useStore();
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<"all" | ProjectStatus>("all");
  const [toDelete, setToDelete] = useState<ProjectRecord | null>(null);
  const [error, setError] = useState<string | null>(null);


  const all = useMemo(() => (projects.status === "ready" ? projects.data.projects : []), [projects]);
  const items = all.filter((p) =>
    (status === "all" || deriveStatus(p) === status) && (!query.trim() || p.name.toLowerCase().includes(query.trim().toLowerCase())));

  async function run(action: () => Promise<void>) {
    try {
      await action();
      changed();
    } catch (e) {
      setError(e instanceof StorageError ? e.message : "The action failed.");
    }
  }

  return (
    <div className="page">
      <PageHeader
        title="Projects"
        description="Saved combinations of material, design and layout. Reopen one to edit it or send it to fabrication."
        actions={<Link href="/workspace" className="btn btn--primary"><Icon name="plus" /> New project</Link>}
      />
      {error && <Notice tone="danger">{error}</Notice>}

      {projects.status === "loading" && <Loading label="Loading projects…" />}
      {projects.status === "error" && <ErrorState message={projects.error} />}
      {projects.status === "ready" && (all.length === 0 ? (
        <EmptyState icon="folder" title="No projects yet" message="Start in the Workspace: select scraps and a design, check the fit, then save it as a project."
          action={{ label: "Open the Workspace", href: "/workspace" }} />
      ) : (
        <>
          <div className="toolbar" role="search">
            <div className="search">
              <Icon name="search" size={16} />
              <input type="search" aria-label="Search projects" placeholder="Search by name" value={query} onChange={(e) => setQuery(e.target.value)} />
            </div>
            <select value={status} onChange={(e) => setStatus(e.target.value as "all" | ProjectStatus)} aria-label="Filter by status">
              <option value="all">Any status</option>
              {(Object.keys(STATUS_LABEL) as ProjectStatus[]).map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
            </select>
          </div>
          <p className="muted small" aria-live="polite">{plural(items.length, "project")}</p>
          {items.length === 0 ? (
            <EmptyState icon="search" title="No matching projects" message="Try another search or status."
              action={{ label: "Clear filters", onClick: () => { setQuery(""); setStatus("all"); } }} />
          ) : (
            <div className="table-wrap">
              <table className="table">
                <caption className="sr-only">Projects</caption>
                <thead><tr><th scope="col">Project</th><th scope="col">Design</th><th scope="col">Scraps</th><th scope="col">Result</th><th scope="col">Status</th><th scope="col">Updated</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>
                  {items.map((p) => (
                    <tr key={p.id} data-testid="project-row">
                      <td><Link href={`/projects/${p.id}`} className="strong-link">{p.name}</Link></td>
                      <td>{p.design_id ? <DesignName id={p.design_id} /> : "—"}</td>
                      <td className="mono">{p.scrap_ids.length}</td>
                      <td>{p.check ? <VerdictBadge verdict={p.check.result.verdict} /> : <span className="muted">Not checked</span>}</td>
                      <td><ProjectStatusBadge status={deriveStatus(p)} /></td>
                      <td className="muted">{relative(p.updated_at)}</td>
                      <td>
                        <div className="row row--end">
                          <Link href={`/workspace?project=${p.id}`} className="btn btn--ghost btn--sm">Open</Link>
                          <button type="button" className="icon-btn" aria-label={`Duplicate ${p.name}`}
                            onClick={() => void run(async () => {
                              const copy = await store!.projects.duplicate(p.id);
                              await store!.activity.log("project_saved", `Duplicated project “${p.name}”`, `/projects/${copy.id}`);
                            })}><Icon name="copy" size={16} /></button>
                          <button type="button" className="icon-btn icon-btn--danger" aria-label={`Delete ${p.name}`} onClick={() => setToDelete(p)}><Icon name="trash" size={16} /></button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      ))}

      <ConfirmDialog open={!!toDelete} title={`Delete “${toDelete?.name ?? ""}”?`} danger confirmLabel="Delete project"
        onClose={() => setToDelete(null)}
        onConfirm={() => {
          const p = toDelete;
          setToDelete(null);
          if (p && store) void run(async () => {
            await store.projects.delete(p.id);
            await store.activity.log("project_deleted", `Deleted project “${p.name}”`);
          });
        }}
        message={<p>The project and its history are removed from this browser. Your scraps are not affected.</p>} />
    </div>
  );
}
