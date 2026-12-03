"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import CompatibilityPanel from "@/components/results/CompatibilityPanel";
import LayoutResults from "@/components/results/LayoutResults";
import ScrapImage from "@/components/scraps/ScrapImage";
import { ProjectStatusBadge } from "@/components/ui/Badge";
import Dialog, { ConfirmDialog } from "@/components/ui/Dialog";
import Icon from "@/components/ui/Icon";
import PageHeader from "@/components/ui/PageHeader";
import { EmptyState, ErrorState, Loading, Notice } from "@/components/ui/States";
import { dateTime, dims } from "@/lib/format";
import { useDesignById, useProjects, useScraps, useStore } from "@/lib/hooks";
import { StorageError } from "@/lib/storage";
import { deriveStatus, staleReasons, validateProjectName } from "@/lib/storage/projectTypes";

export default function ProjectDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const projects = useProjects();
  const scraps = useScraps();
  const design = useDesignById(projects.status === "ready" ? projects.data.projects.find((x) => x.id === id)?.design_id : undefined);
  const { store, changed } = useStore();
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [notes, setNotes] = useState("");
  const [nameErr, setNameErr] = useState<string | undefined>();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (projects.status === "loading" || scraps.status === "loading") return <div className="page"><Loading /></div>;
  if (projects.status === "error") return <div className="page"><ErrorState message={projects.error} /></div>;
  if (scraps.status === "error") return <div className="page"><ErrorState message={scraps.error} /></div>;
  const p = projects.data.projects.find((x) => x.id === id);
  if (!p) {
    return <div className="page"><EmptyState icon="folder" title="Project not found" message="It may have been deleted, or this link is from another browser." action={{ label: "All projects", href: "/projects" }} /></div>;
  }

  const list = scraps.data.scraps;
  const status = deriveStatus(p);
  const stale = staleReasons(p, list);
  const projectScraps = p.scrap_ids.map((sid) => ({ sid, s: list.find((x) => x.id === sid) }));

  async function act(fn: () => Promise<void>) {
    try {
      await fn();
      changed();
    } catch (e) {
      setError(e instanceof StorageError ? e.message : "The action failed.");
    }
  }

  function onSaveEdit(e: React.FormEvent) {
    e.preventDefault();
    const err = validateProjectName(name);
    setNameErr(err);
    if (err || !p || !store) return;
    void act(async () => {
      await store.projects.patch(p.id, { name: name.trim(), notes: notes.trim() }, "Name or notes edited");
      setEditing(false);
    });
  }

  return (
    <div className="page">
      <PageHeader
        back={{ href: "/projects", label: "Projects" }}
        title={p.name}
        description={<>{design?.name ?? p.design_id} · <ProjectStatusBadge status={status} /></>}
        actions={
          <>
            <Link href={`/fabrication?project=${p.id}`} className="btn btn--primary"><Icon name="scissors" /> Fabrication Studio</Link>
            <Link href={`/workspace?project=${p.id}`} className="btn btn--secondary"><Icon name="ruler" /> Open in Workspace</Link>
            <button type="button" className="btn btn--ghost" onClick={() => { setName(p.name); setNotes(p.notes); setNameErr(undefined); setEditing(true); }}><Icon name="edit" /> Edit</button>
            <button type="button" className="btn btn--ghost" onClick={() => void act(async () => {
              const copy = await store!.projects.duplicate(p.id);
              router.push(`/projects/${copy.id}`);
            })}><Icon name="copy" /> Duplicate</button>
            <button type="button" className="btn btn--danger-ghost" onClick={() => setConfirmDelete(true)}><Icon name="trash" /> Delete</button>
          </>
        }
      />
      {error && <Notice tone="danger">{error}</Notice>}
      {stale.length > 0 && (
        <Notice tone="warn" title="This result is out of date.">
          {stale.join(" ")} <Link href={`/workspace?project=${p.id}`}>Re-check in the Workspace</Link>.
        </Notice>
      )}
      {p.notes && <p className="prose pre">{p.notes}</p>}

      <div className="detail-grid">
        <section className="panel">
          <h2 className="panel__title">Materials</h2>
          {projectScraps.length === 0 ? <p className="muted">No scraps selected.</p> : (
            <ul className="mat-list">
              {projectScraps.map(({ sid, s }) => (
                <li key={sid}>
                  {s ? (
                    <Link href={`/scraps/${s.id}`} className="mat-row">
                      <ScrapImage scrap={s} size="sm" />
                      <span><span className="code">{s.id}</span> {s.name}<br /><span className="mono small">{dims(s.length_mm, s.width_mm, s.thickness_mm)}</span></span>
                    </Link>
                  ) : <span className="warn-text">{sid}: this scrap has been deleted.</span>}
                </li>
              ))}
            </ul>
          )}
          <h2 className="panel__title">Settings</h2>
          <dl className="spec">
            <div><dt>Clearance</dt><dd className="mono">{p.settings.clearance_mm} mm</dd></div>
            <div><dt>Edge margin</dt><dd className="mono">{p.settings.edge_margin_mm} mm</dd></div>
            <div><dt>Rotations</dt><dd className="mono">{p.settings.rotations.join(", ")}°</dd></div>
          </dl>
        </section>

        <section className="panel">
          <h2 className="panel__title">History</h2>
          <ol className="timeline">
            {[...p.history].reverse().map((h, i) => (
              <li key={`${h.at}-${i}`}><time dateTime={h.at}>{dateTime(h.at)}</time><span>{h.text}</span></li>
            ))}
          </ol>
          {p.completed_at && <Notice tone="ok">Physical fabrication confirmed on {dateTime(p.completed_at)}.</Notice>}
        </section>
      </div>

      <section className="panel">
        <h2 className="panel__title">Compatibility and layout {p.check && <span className="muted small">checked {dateTime(p.check.at)}</span>}</h2>
        {p.check ? (
          <div className="stack">
            <CompatibilityPanel result={p.check.result} />
            {p.check.result.placement && <LayoutResults placement={p.check.result.placement} designParts={design?.geometry} />}
          </div>
        ) : (
          <EmptyState icon="ruler" title="Not checked yet" message="Run a compatibility check in the Workspace to see the layout." action={{ label: "Open in Workspace", href: `/workspace?project=${p.id}` }} />
        )}
      </section>

      <Dialog open={editing} title="Edit project" onClose={() => setEditing(false)}
        footer={<><button type="button" className="btn btn--secondary" onClick={() => setEditing(false)}>Cancel</button><button type="submit" form="edit-project" className="btn btn--primary">Save</button></>}>
        <form id="edit-project" onSubmit={onSaveEdit} noValidate className="stack">
          <div className="field">
            <label htmlFor="pn">Project name</label>
            <input id="pn" type="text" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} aria-invalid={nameErr ? true : undefined} aria-describedby={nameErr ? "pn-err" : undefined} />
            {nameErr && <p id="pn-err" className="field__error" role="alert">{nameErr}</p>}
          </div>
          <div className="field">
            <label htmlFor="pnotes">Notes</label>
            <textarea id="pnotes" rows={4} maxLength={1000} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </div>
        </form>
      </Dialog>
      <ConfirmDialog open={confirmDelete} title={`Delete “${p.name}”?`} danger confirmLabel="Delete project" onClose={() => setConfirmDelete(false)}
        onConfirm={() => void act(async () => {
          await store!.projects.delete(p.id);
          await store!.activity.log("project_deleted", `Deleted project “${p.name}”`);
          router.push("/projects");
        })}
        message={<p>The project and its history are removed from this browser. Your scraps are not affected.</p>} />
    </div>
  );
}
