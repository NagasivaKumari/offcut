import type { NotCheckedItem } from "@/lib/api";

const ITEM_TEXT: Record<string, string> = { assembly_sequence: "Assembly order", structural: "Strength and stability" };

/** What is never checked for this result, from the server: assembly order, structure, support declared "none". */
export default function NeverChecked({ items }: { items: NotCheckedItem[] | undefined }) {
  if (!items || items.length === 0) return null;
  return (
    <details className="not-checked" data-testid="never-checked">
      <summary>Never checked ({items.length})</summary>
      <ul>
        {items.map((x) => (
          <li key={x.item}><strong>{ITEM_TEXT[x.item] ?? x.item}</strong>: {x.reason}</li>
        ))}
      </ul>
    </details>
  );
}
