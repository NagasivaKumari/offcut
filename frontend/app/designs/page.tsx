"use client";

import Link from "next/link";
import { useState } from "react";
import IdeaCard from "@/components/designs/IdeaCard";
import Icon from "@/components/ui/Icon";
import PageHeader from "@/components/ui/PageHeader";
import { EmptyState, ErrorState, Loading, Notice } from "@/components/ui/States";
import { plural } from "@/lib/format";
import { useIdeas } from "@/lib/hooks";

export default function DesignsPage() {
  const ideas = useIdeas();
  const [category, setCategory] = useState("all");
  const [complexity, setComplexity] = useState("all");

  const list = ideas.status === "ready" ? ideas.data.ideas : [];
  const categories = [...new Set(list.map((i) => i.design.category))];
  const complexities = [...new Set(list.map((i) => i.design.complexity))];
  const shown = list.filter((i) =>
    (category === "all" || i.design.category === category) && (complexity === "all" || i.design.complexity === complexity));

  return (
    <div className="page">
      <PageHeader
        title="Discover Designs"
        description="Offcut's built-in design families, sized to the scraps you entered and checked against them by the layout engine. Only these families are searched, so this is not a list of everything you could make."
        actions={<Link href="/scraps" className="btn btn--secondary"><Icon name="layers" /> My Scraps</Link>}
      />

      {ideas.status === "no_material" && (
        <EmptyState icon="layers" title="Add your scraps first"
          message="Offcut sizes its built-in designs to the pieces you have. Add at least one scrap with its length, width and thickness."
          action={{ label: "Add a scrap", href: "/scraps" }} />
      )}
      {ideas.status === "loading" && (
        <Loading label={ideas.scrapCount ? `Checking built-in designs against ${plural(ideas.scrapCount, "scrap")}…` : "Loading your scraps…"} />
      )}
      {ideas.status === "error" && <ErrorState message={ideas.error} onRetry={ideas.retry} />}

      {ideas.status === "ready" && (
        <>
          {list.length === 0 ? (
            <EmptyState icon="grid" title="Nothing fits yet"
              message="Your pieces are too small, too few or have no recorded thickness for any built-in design. The reasons are listed below."
              action={{ label: "Add a bigger piece", href: "/scraps" }} />
          ) : (
            <>
              <div className="toolbar">
                <select value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Product category">
                  <option value="all">Any category</option>
                  {categories.map((c) => <option key={c}>{c}</option>)}
                </select>
                <select value={complexity} onChange={(e) => setComplexity(e.target.value)} aria-label="Complexity">
                  <option value="all">Any complexity</option>
                  {complexities.map((c) => <option key={c}>{c}</option>)}
                </select>
                <span className="muted small" aria-live="polite">{plural(shown.length, "built-in design")} fit your scraps</span>
              </div>
              <div className="idea-grid" data-testid="ideas">
                {shown.map((i) => <IdeaCard key={i.design.id} idea={i} />)}
              </div>
            </>
          )}

          {ideas.data.unavailable.length > 0 && (
            <section className="panel" aria-labelledby="not-yet">
              <h2 id="not-yet" className="panel__title">Not possible with your scraps yet</h2>
              <ul className="not-yet">
                {ideas.data.unavailable.map((u) => (
                  <li key={u.kind}><strong>{u.name}:</strong> <span className="muted">{u.reason}</span></li>
                ))}
              </ul>
            </section>
          )}

          <Notice>
            Sizes, part counts and slot widths are calculated from your measurements, and every idea shown has a
            cutting layout on your pieces that passed independent validation. Generated designs are experimental:
            none has been built or physically tested.
          </Notice>
        </>
      )}
    </div>
  );
}
