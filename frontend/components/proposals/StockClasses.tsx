import { ErrorState, Loading } from "@/components/ui/States";
import { stockClassText } from "@/lib/proposals/describe";
import type { StockClassesState } from "@/lib/proposals/useStockClasses";

/**
 * The stock classes a flat-sheet/2 proposal can name, for the selected material. The labels are valid only for the
 * revision shown; a check sends that revision with them.
 */
export default function StockClasses({ state, onRetry }: { state: StockClassesState; onRetry: () => void }) {
  if (state.status === "idle") return null;
  if (state.status === "loading") return <Loading label="Reading the stock classes…" />;
  if (state.status === "error") {
    return (
      <ErrorState title="Stock classes not available" onRetry={onRetry}
        message={`${state.error} flat-sheet/1 proposals can still be checked; a flat-sheet/2 proposal that names a label such as G1 will be refused until the classes are read.`} />
    );
  }
  const { groups, inventory_revision, unmeasured_material_ids } = state.data;
  return (
    <div className="mt" data-testid="stock-classes" aria-live="polite">
      <p className="muted small">
        Stock classes for flat-sheet/2 proposals (category, measured thickness, cutting process). Name one in{" "}
        <code className="code">stock_group</code>:
      </p>
      {groups.length === 0 ? (
        <p className="muted small">None: no material here has a measured thickness.</p>
      ) : (
        <ul className="inventory-list" aria-label="Stock classes">
          {groups.map((g) => (
            <li key={g.stock_class_id}>
              <span>{stockClassText(g)}</span>
              <span className="mono small">{g.stock_class_id}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="hint">
        These labels belong to inventory revision <code className="code" data-testid="inventory-revision">{inventory_revision}</code>. If the
        material changes, the labels can change, and a check with the old ones is refused rather than compiled for other stock.
        {unmeasured_material_ids.length > 0 && ` ${unmeasured_material_ids.length} piece(s) without a measured thickness belong to no class.`}
      </p>
    </div>
  );
}
