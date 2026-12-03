import ScrapShape from "@/components/scraps/ScrapShape";
import type { MaterialPayload } from "@/lib/api";
import { dims } from "@/lib/format";
import { categoryText } from "@/lib/proposals/describe";

/** The material every proposal in this check was checked against, each at its real shape (outline, holes and damage, flute direction). */
export default function MaterialsChecked({ materials, inventoryLabel }: { materials: readonly MaterialPayload[]; inventoryLabel: string }) {
  if (materials.length === 0) return null;
  return (
    <section className="materials-checked" aria-label="Material the proposals were checked against" data-testid="materials-checked">
      <h3 className="sub">Checked against {inventoryLabel}</h3>
      <ul className="shape-list">
        {materials.map((m) => (
          <li key={m.id} className="shape-item">
            <span className="shape-item__art">
              <ScrapShape label={m.name} scrap={{ length_mm: m.length_mm, width_mm: m.width_mm, outline_mm: m.outline_mm ?? null, holes_mm: [], damage_mm: m.damaged_mm ?? [], flute_dir: m.flute_dir ?? null }} />
            </span>
            <span>
              <strong>{m.name}</strong><br />
              <span className="mono small">{dims(m.length_mm, m.width_mm, m.thickness_mm)}{m.quantity > 1 ? ` × ${m.quantity}` : ""}</span><br />
              <span className="muted small">{categoryText(m.category)}{m.outline_mm ? ", irregular" : ", rectangle"}</span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
