"use client";

import { useState } from "react";
import IdeaCard from "@/components/designs/IdeaCard";
import { EmptyState, ErrorState, Loading, Notice } from "@/components/ui/States";
import { plural } from "@/lib/format";
import { useIdeas } from "@/lib/hooks";

/**
 * Offcut's fixed design families, sized to the scraps and checked by the layout engine. This is an example library, not discovery:
 * only these families are searched. It is mounted only when the user opens it, so the search does not run on every visit.
 */
export default function BuiltInExamples() {
  const ideas = useIdeas();
  const [category, setCategory] = useState("all");
  const [complexity, setComplexity] = useState("all");
  if (ideas.status === "no_material") {
    return <EmptyState icon="layers" title="Add your scraps first" message="Offcut sizes its built-in designs to the pieces you have. Add at least one scrap with its length, width and thickness." action={{ label: "Add a scrap", href: "/scraps" }} />;
  }
  if (ideas.status === "loading") return <Loading label={ideas.scrapCount ? `Checking built-in designs against ${plural(ideas.scrapCount, "scrap")}…` : "Loading your scraps…"} />;
  if (ideas.status === "error") return <ErrorState message={ideas.error} onRetry={ideas.retry} />;
  const list = ideas.data.ideas;
  const categories = [...new Set(list.map((i) => i.design.category))];
  const complexities = [...new Set(list.map((i) => i.design.complexity))];
  const shown = list.filter((i) => (category === "all" || i.design.category === category) && (complexity === "all" || i.design.complexity === complexity));
  return (
    <div className="stack">
      {list.length === 0 ? (
        <EmptyState icon="grid" title="Nothing fits yet" message="Your pieces are too small, too few or have no recorded thickness for any built-in design. The reasons are listed below." action={{ label: "Add a bigger piece", href: "/scraps" }} />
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
        <section aria-labelledby="not-yet">
          <h3 id="not-yet" className="sub">Not possible with your scraps yet</h3>
          <ul className="not-yet">
            {ideas.data.unavailable.map((u) => <li key={u.kind}><strong>{u.name}:</strong> <span className="muted">{u.reason}</span></li>)}
          </ul>
        </section>
      )}
      <Notice>
        Sizes, part counts and slot widths are calculated from your measurements, and every design shown has a cutting layout on your pieces that
        passed independent validation. These designs are experimental: none has been built or physically tested.
      </Notice>
    </div>
  );
}
