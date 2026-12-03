import Link from "next/link";
import AssembledView from "@/components/geometry/AssembledView";
import { Badge, VerdictBadge } from "@/components/ui/Badge";
import type { Idea } from "@/lib/api";

export const designHref = (id: string, scrapIds?: string[]) =>
  `/designs/${encodeURIComponent(id)}${scrapIds?.length ? `?scraps=${scrapIds.map(encodeURIComponent).join(",")}` : ""}`;

export default function IdeaCard({ idea }: { idea: Idea }) {
  const d = idea.design;
  const s = d.assembled_size_mm;
  return (
    <Link href={designHref(d.id, idea.material_ids)} className="idea-card" data-testid="idea-card" data-kind={idea.kind}>
      <div className="idea-card__art">
        <AssembledView assembly={d.assembly} size={s} compact />
      </div>
      <div className="idea-card__body">
        <div className="row row--between">
          <span className="muted small">{d.category}</span>
          {idea.generated ? <Badge tone="accent">Sized from your scraps</Badge> : <Badge>Fixed design</Badge>}
        </div>
        <h3>{d.name}</h3>
        {s && <p className="idea-card__size mono">{s.width} × {s.depth} × {s.height} mm</p>}
        <p className="muted small">{d.part_count} parts · {d.complexity} · from {idea.uses.join(", ")}</p>
        <VerdictBadge verdict={idea.verdict} />
      </div>
    </Link>
  );
}
