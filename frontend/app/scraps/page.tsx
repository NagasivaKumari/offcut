"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import ScrapCard, { AvailabilityBadge } from "@/components/scraps/ScrapCard";
import ScrapFormDialog from "@/components/scraps/ScrapFormDialog";
import ScrapImage from "@/components/scraps/ScrapImage";
import Icon from "@/components/ui/Icon";
import PageHeader from "@/components/ui/PageHeader";
import { EmptyState, ErrorState, Loading, Notice } from "@/components/ui/States";
import { dims, plural } from "@/lib/format";
import { useRemnants, useScraps } from "@/lib/hooks";
import { scrapLock } from "@/lib/storage/scrapLock";
import {
  availableQuantity, CATEGORY_LABELS, CONDITION_LABELS, MATERIAL_CATEGORIES, type ScrapRecord,
} from "@/lib/storage/scrapTypes";

const SORTS = {
  newest: { label: "Newest first", fn: (a: ScrapRecord, b: ScrapRecord) => b.created_at.localeCompare(a.created_at) },
  oldest: { label: "Oldest first", fn: (a: ScrapRecord, b: ScrapRecord) => a.created_at.localeCompare(b.created_at) },
  name: { label: "Name A–Z", fn: (a: ScrapRecord, b: ScrapRecord) => a.name.localeCompare(b.name) },
  largest: { label: "Largest area", fn: (a: ScrapRecord, b: ScrapRecord) => b.length_mm * b.width_mm - a.length_mm * a.width_mm },
  thickness: { label: "Thickness", fn: (a: ScrapRecord, b: ScrapRecord) => (a.thickness_mm ?? Infinity) - (b.thickness_mm ?? Infinity) },
} as const;
type SortKey = keyof typeof SORTS;

export default function ScrapsPage() {
  const scraps = useScraps();
  const remnants = useRemnants();
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("all");
  const [avail, setAvail] = useState("all");
  const [sort, setSort] = useState<SortKey>("newest");
  const [view, setView] = useState<"grid" | "table">("grid");
  const [adding, setAdding] = useState(false);

  const all = scraps.status === "ready" ? scraps.data.scraps : [];
  const items = useMemo(() => {
    const q = query.trim().toLowerCase();
    return all
      .filter((s) => category === "all" || s.category === category)
      .filter((s) => avail === "all" || (avail === "available" ? availableQuantity(s) > 0 : availableQuantity(s) === 0))
      .filter((s) => !q || [s.id, s.name, CATEGORY_LABELS[s.category], s.material_type, s.description, s.notes].some((f) => f.toLowerCase().includes(q)))
      .sort(SORTS[sort].fn);
  }, [all, query, category, avail, sort]);

  return (
    <div className="page">
      <PageHeader
        title="My Scraps"
        description="Every physical piece of leftover material you have, with its measurements and photo."
        actions={<button type="button" className="btn btn--primary" onClick={() => setAdding(true)}><Icon name="plus" /> Add scrap</button>}
      />

      {scraps.status === "loading" && <Loading label="Loading your scraps…" />}
      {scraps.status === "error" && <ErrorState message={scraps.error} />}
      {scraps.status === "ready" && (
        <>
          {scraps.data.invalid_count > 0 && (
            <Notice tone="warn" title="Some stored records were not used."><span data-testid="invalid-scraps">{plural(scraps.data.invalid_count, "stored record")} could not be read and {scraps.data.invalid_count === 1 ? "was" : "were"} skipped. They have not been deleted or changed.</span>{(scraps.data.invalid_reasons ?? []).length > 0 && <ul>{(scraps.data.invalid_reasons ?? []).slice(0, 5).map((r) => <li key={r} className="mono small">{r}</li>)}</ul>}</Notice>
          )}

          {all.length === 0 ? (
            <EmptyState
              icon="layers"
              title="No scraps yet"
              message="Add the first piece of leftover material you have. Measure its length, width and thickness in millimetres."
              action={{ label: "Add your first scrap", onClick: () => setAdding(true) }}
            />
          ) : (
            <>
              <div className="toolbar" role="search">
                <div className="search">
                  <Icon name="search" size={16} />
                  <input type="search" aria-label="Search scraps" placeholder="Search name, ID, type or notes" value={query} onChange={(e) => setQuery(e.target.value)} />
                </div>
                <select value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Filter by category">
                  <option value="all">All categories</option>
                  {MATERIAL_CATEGORIES.map((c) => <option key={c} value={c}>{CATEGORY_LABELS[c]}</option>)}
                </select>
                <select value={avail} onChange={(e) => setAvail(e.target.value)} aria-label="Filter by availability">
                  <option value="all">Any availability</option>
                  <option value="available">Available</option>
                  <option value="used">Used up</option>
                </select>
                <select value={sort} onChange={(e) => setSort(e.target.value as SortKey)} aria-label="Sort">
                  {(Object.keys(SORTS) as SortKey[]).map((k) => <option key={k} value={k}>{SORTS[k].label}</option>)}
                </select>
                <div className="seg" role="group" aria-label="View">
                  <button type="button" aria-pressed={view === "grid"} onClick={() => setView("grid")}>Cards</button>
                  <button type="button" aria-pressed={view === "table"} onClick={() => setView("table")}>Table</button>
                </div>
              </div>

              <p className="muted small" aria-live="polite" data-testid="scrap-count">
                {items.length !== all.length ? `Showing ${items.length} of ${all.length} scraps` : plural(all.length, "scrap")}
              </p>

              {items.length === 0 ? (
                <EmptyState icon="search" title="No matching scraps" message="Try a different search or clear the filters."
                  action={{ label: "Clear filters", onClick: () => { setQuery(""); setCategory("all"); setAvail("all"); } }} />
              ) : view === "grid" ? (
                <div className="scrap-grid">{items.map((s) => <ScrapCard key={s.id} scrap={s} lock={remnants.status === "ready" ? scrapLock(s.id, remnants.data.cuts, remnants.data.remnants) : undefined} />)}</div>
              ) : (
                <div className="table-wrap">
                  <table className="table">
                    <caption className="sr-only">Scrap inventory</caption>
                    <thead>
                      <tr><th scope="col">Scrap</th><th scope="col">Category</th><th scope="col">Size (L × W × T)</th><th scope="col">Qty</th><th scope="col">Condition</th><th scope="col">Availability</th></tr>
                    </thead>
                    <tbody>
                      {items.map((s) => (
                        <tr key={s.id}>
                          <td>
                            <Link href={`/scraps/${s.id}`} className="table-link">
                              <ScrapImage scrap={s} size="sm" />
                              <span><span className="code">{s.id}</span> {s.name}</span>
                            </Link>
                          </td>
                          <td>{CATEGORY_LABELS[s.category]}</td>
                          <td className="mono">{dims(s.length_mm, s.width_mm, s.thickness_mm)}</td>
                          <td className="mono">{availableQuantity(s)}/{s.quantity}</td>
                          <td>{CONDITION_LABELS[s.condition]}</td>
                          <td><AvailabilityBadge scrap={s} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </>
      )}

      <ScrapFormDialog open={adding} onClose={() => setAdding(false)} />
    </div>
  );
}
