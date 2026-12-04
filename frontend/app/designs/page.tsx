"use client";

import Link from "next/link";
import { useState } from "react";
import BuiltInExamples from "@/components/designs/BuiltInExamples";
import DiscoveryWorkspace from "@/components/designs/DiscoveryWorkspace";
import Icon from "@/components/ui/Icon";
import PageHeader from "@/components/ui/PageHeader";

export default function DesignsPage() {
  const [examples, setExamples] = useState(false);
  return (
    <div className="page">
      <PageHeader
        title="Discover Designs"
        description="Choose your scraps and see what could be made from exactly those pieces. Every proposal is checked by Offcut's engine against your real outlines, holes and damage."
        actions={<Link href="/scraps" className="btn btn--secondary"><Icon name="layers" /> My Scraps</Link>}
      />
      <DiscoveryWorkspace />
      <section className="panel" aria-labelledby="examples-title">
        <h2 id="examples-title" className="panel__title">Template library: fixed designs, not discovery</h2>
        <p className="muted">
          A small fixed library: one registered phone stand and four families (tray, organiser, divider, coaster set) whose sizes Offcut fits to your scraps. Only
          these are searched, so nothing here is a suggestion made for your particular pieces, and none of it is produced by the AI. Open it only if you
          want one of these designs.
        </p>
        <details onToggle={(e) => setExamples((e.currentTarget as HTMLDetailsElement).open)}>
          <summary>Show the template library</summary>
          {examples && <BuiltInExamples />}
        </details>
      </section>
    </div>
  );
}
