"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { AvailabilityBadge } from "@/components/scraps/ScrapCard";
import ScrapFormDialog from "@/components/scraps/ScrapFormDialog";
import { ProjectStatusBadge } from "@/components/ui/Badge";
import Dialog, { ConfirmDialog } from "@/components/ui/Dialog";
import Icon from "@/components/ui/Icon";
import PageHeader from "@/components/ui/PageHeader";
import { EmptyState, ErrorState, Loading, Notice } from "@/components/ui/States";
import { area, dateTime, mm } from "@/lib/format";
import { useProjects, useScrapImage, useScrapLock, useScraps, useStore } from "@/lib/hooks";
import { deriveStatus } from "@/lib/storage/projectTypes";
import { availableQuantity, CATEGORY_LABELS, CONDITION_LABELS, FLUTE_LABELS, isIrregular, scrapUsableArea, StorageError } from "@/lib/storage";
import GeometryPreview from "@/components/scraps/GeometryPreview";

export default function ScrapDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const scraps = useScraps();
  const projects = useProjects();
  const lockQuery = useScrapLock(id);
  const lock = lockQuery.status === "ready" ? lockQuery.data : null;
  const { store, changed } = useStore();
  const scrap = scraps.status === "ready" ? scraps.data.scraps.find((s) => s.id === id) : undefined;
  const imageUrl = useScrapImage(id, scrap?.image?.updated_at);
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [zoomed, setZoomed] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (scraps.status === "loading") return <div className="page"><Loading /></div>;
  if (scraps.status === "error") return <div className="page"><ErrorState message={scraps.error} /></div>;
  if (!scrap) {
    return (
      <div className="page">
        <EmptyState icon="layers" title="Scrap not found" message="It may have been deleted, or this link is from another browser."
          action={{ label: "Back to My Scraps", href: "/scraps" }} />
      </div>
    );
  }

  const usedIn = projects.status === "ready" ? projects.data.projects.filter((p) => p.scrap_ids.includes(scrap.id)) : [];

  async function onDelete() {
    if (!store || !scrap) return;
    try {
      await store.scraps.delete(scrap.id);
      await store.activity.log("scrap_deleted", `Deleted ${scrap.name} (${scrap.id})`);
      changed();
      router.push("/scraps");
    } catch (e) {
      setError(e instanceof StorageError ? e.message : "The scrap could not be deleted.");
      setConfirmDelete(false);
    }
  }

  return (
    <div className="page">
      <PageHeader
        back={{ href: "/scraps", label: "My Scraps" }}
        title={scrap.name}
        description={<><span className="code">{scrap.id}</span> · {CATEGORY_LABELS[scrap.category]} · {scrap.material_type}</>}
        actions={
          <>
            <Link href={`/workspace?scraps=${encodeURIComponent(scrap.id)}`} className="btn btn--primary"><Icon name="ruler" /> Find designs for this scrap</Link>
            <button type="button" className="btn btn--secondary" onClick={() => setEditing(true)}><Icon name="edit" /> Edit</button>
            <button type="button" className="btn btn--danger-ghost" disabled={!!lock?.locked} title={lock?.locked ? "Locked: saved production plans refer to this scrap" : undefined} onClick={() => setConfirmDelete(true)}><Icon name="trash" /> Delete</button>
          </>
        }
      />
      {error && <Notice tone="danger">{error}</Notice>}
      {lock?.locked && (
        <Notice tone="warn" title="This scrap is locked by saved production plans.">
          <span data-testid="scrap-locked">{lock.reason}</span> You can still edit its name, material type, condition, description and notes.
        </Notice>
      )}
      {scrap.origin !== "user" && (
        <Notice tone="warn" title="Imported record.">Check the material, type and thickness, then save it with Edit.</Notice>
      )}

      <div className="detail-grid">
        <section className="panel">
          <h2 className="panel__title">Photo</h2>
          {imageUrl ? (
            <button type="button" className="photo-large" onClick={() => setZoomed(true)} aria-label="View photo full size">
              {/* eslint-disable-next-line @next/next/no-img-element -- local blob URL */}
              <img src={imageUrl} alt={`Photo of ${scrap.name}`} data-testid="detail-photo" />
            </button>
          ) : (
            <EmptyState icon="image" title={scrap.image ? "Loading photo…" : "No photo"} message="A photo helps you recognise this piece later."
              action={scrap.image ? undefined : { label: "Add a photo", onClick: () => setEditing(true) }} />
          )}
          {scrap.image && <p className="hint">{scrap.image.file_name} · {(scrap.image.size_bytes / 1024).toFixed(0)} KB. Photos are for reference only; Offcut never measures from them.</p>}
        </section>

        <section className="panel">
          <h2 className="panel__title">Measurements <span className="tag">Used by the geometry engine</span></h2>
          <dl className="spec">
            <div><dt>Length</dt><dd className="mono">{mm(scrap.length_mm)}</dd></div>
            <div><dt>Width</dt><dd className="mono">{mm(scrap.width_mm)}</dd></div>
            <div><dt>Thickness</dt><dd className="mono">{scrap.thickness_mm === null ? <span className="warn-text">Not measured</span> : mm(scrap.thickness_mm)}</dd></div>
            <div><dt>{isIrregular(scrap) ? "Usable area per piece" : "Area per piece"}</dt><dd className="mono" data-testid="scrap-area">{area(scrapUsableArea(scrap))}</dd></div>
            <div><dt>Flute direction</dt><dd>{scrap.flute_dir ? FLUTE_LABELS[scrap.flute_dir] : "Unknown"}</dd></div>
            <div><dt>Quantity</dt><dd className="mono">{availableQuantity(scrap)} available of {scrap.quantity}</dd></div>
            <div><dt>Category</dt><dd>{CATEGORY_LABELS[scrap.category]}</dd></div>
          </dl>
          {scrap.thickness_mm === null && (
            <Notice tone="warn">Thickness is unknown. Designs with slots need it, so compatibility checks will ask for it.</Notice>
          )}

          <h2 className="panel__title">Details <span className="tag">For your reference</span></h2>
          <dl className="spec">
            <div><dt>Availability</dt><dd><AvailabilityBadge scrap={scrap} /></dd></div>
            <div><dt>Condition</dt><dd>{CONDITION_LABELS[scrap.condition]}</dd></div>
            <div><dt>Added</dt><dd>{dateTime(scrap.created_at)}</dd></div>
            <div><dt>Updated</dt><dd>{dateTime(scrap.updated_at)}</dd></div>
          </dl>
          {scrap.description && <><h3 className="sub">Description</h3><p className="prose">{scrap.description}</p></>}
          {scrap.notes && <><h3 className="sub">Notes</h3><p className="prose pre">{scrap.notes}</p></>}
        </section>
      </div>

      {isIrregular(scrap) && (
        <section className="panel" aria-labelledby="shape-h">
          <h2 id="shape-h" className="panel__title">Shape <span className="tag">Used by the geometry engine</span></h2>
          <GeometryPreview rect={scrap.outline_mm ? null : [scrap.length_mm, scrap.width_mm]} outline={scrap.outline_mm ?? null}
            regions={[...(scrap.holes_mm ?? []).map((r, i) => ({ key: `h${i}`, kind: "hole" as const, label: `Hole ${i + 1}`, ring: r, bad: false })),
                      ...(scrap.damage_mm ?? []).map((r, i) => ({ key: `d${i}`, kind: "damage" as const, label: `Damage ${i + 1}`, ring: r, bad: false }))]} />
          <p className="hint">{scrap.outline_mm ? `${scrap.outline_mm.length}-point outline` : "Rectangle"}, {scrap.holes_mm?.length ?? 0} hole(s), {scrap.damage_mm?.length ?? 0} damaged region(s). This exact shape, not its bounding box, is what plans use.</p>
        </section>
      )}
      <section className="panel">
        <h2 className="panel__title">Used in projects</h2>
        {usedIn.length === 0 ? (
          <p className="muted">Not used in any project yet.</p>
        ) : (
          <ul className="link-list">
            {usedIn.map((p) => (
              <li key={p.id}><Link href={`/projects/${p.id}`}>{p.name}</Link> <ProjectStatusBadge status={deriveStatus(p)} /></li>
            ))}
          </ul>
        )}
      </section>

      <ScrapFormDialog open={editing} scrap={scrap} lock={lock} onClose={() => setEditing(false)} />
      <ConfirmDialog
        open={confirmDelete}
        title={`Delete ${scrap.name}?`}
        danger
        confirmLabel="Delete scrap"
        onClose={() => setConfirmDelete(false)}
        onConfirm={() => void onDelete()}
        message={
          <>
            <p>This removes the record and its photo from this browser. It cannot be undone.</p>
            {usedIn.length > 0 && <p><strong>It is used in {usedIn.length} project(s).</strong> Those projects will ask you to re-check their layout.</p>}
          </>
        }
      />
      <Dialog open={zoomed} title={scrap.name} onClose={() => setZoomed(false)} wide>
        {/* eslint-disable-next-line @next/next/no-img-element -- local blob URL */}
        {imageUrl && <img src={imageUrl} alt={`Photo of ${scrap.name}, full size`} className="photo-full" />}
      </Dialog>
    </div>
  );
}
