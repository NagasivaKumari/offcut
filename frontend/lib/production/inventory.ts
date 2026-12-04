/**
 * The stock a production plan may use: every physical scrap piece and every saved remnant that has not been cut.
 *
 * - A scrap record with quantity 3 is three physical pieces, `SCR-ABC123#1` to `#3`, each with a stable id, so a piece
 *   that was cut in an earlier plan stays cut when the others are planned later.
 * - A piece in the cut ledger is never offered again. Its leftover is a saved remnant (if the user saved it).
 * - Nothing here edits a scrap. A scrap is only read.
 *
 * Pure functions. The fingerprint identifies exactly this stock, so a plan can be refused as stale if the stock changed
 * between planning and saving.
 */
import type { MaterialPayload } from "../api";
import { LIMITS, availableQuantity, scrapEngineGeometry, type ScrapRecord } from "../storage/scrapTypes";
import { ENGINE_CATEGORIES, type CutRecord, type EngineCategory, type RemnantRecord } from "../storage/remnantTypes";
import type { Pt } from "./geometry";
import { hash14 } from "./identity";

export interface PlanningPiece {
  /** Unique, stable id sent to the engine as the material id (quantity 1). */
  piece_id: string;
  kind: "scrap_piece" | "remnant";
  /** The scrap record, or the remnant record, this piece comes from. */
  source_id: string;
  /** The user's original scrap, for lineage. */
  root_scrap_id: string;
  label: string;
  /** False for a remnant: its dimensions were derived from a cut layout, not measured. */
  measured: boolean;
  /** Where this piece's own frame sits inside the original scrap's frame. (0, 0) for a whole scrap piece. */
  origin_in_root_mm: Pt;
  payload: MaterialPayload;
}

export interface SkippedStock { id: string; reason: string }

/** The UI's category names are the engine's, except plastic, which the engine calls plastic_sheet. */
export function engineCategory(c: string): EngineCategory | null {
  const name = c === "plastic" ? "plastic_sheet" : c;
  return (ENGINE_CATEGORIES as readonly string[]).includes(name) ? (name as EngineCategory) : null;
}

export function pieceId(scrapId: string, n: number): string {
  return `${scrapId}#${n}`;
}

export function buildPlanningInventory(
  scraps: readonly ScrapRecord[], remnants: readonly RemnantRecord[], cuts: readonly CutRecord[],
): { pieces: PlanningPiece[]; skipped: SkippedStock[] } {
  const cut = new Set(cuts.map((c) => c.piece_id));
  const pieces: PlanningPiece[] = [];
  const skipped: SkippedStock[] = [];
  for (const s of [...scraps].sort((a, b) => a.id.localeCompare(b.id))) {
    const cat = engineCategory(s.category);
    if (s.thickness_mm === null) { skipped.push({ id: s.id, reason: "thickness has not been measured" }); continue; }
    if (!cat) { skipped.push({ id: s.id, reason: `category ${s.category} is not one the engine knows` }); continue; }
    if (s.length_mm > LIMITS.DIM_MAX_MM || s.width_mm > LIMITS.DIM_MAX_MM) { skipped.push({ id: s.id, reason: "larger than the engine's 2000 mm limit" }); continue; }
    if (availableQuantity(s) === 0) continue;
    for (let n = s.used_quantity + 1; n <= s.quantity; n++) {
      const id = pieceId(s.id, n);
      if (cut.has(id)) continue;
      pieces.push({
        piece_id: id, kind: "scrap_piece", source_id: s.id, root_scrap_id: s.id, label: s.quantity > 1 ? `${s.name} (piece ${n} of ${s.quantity})` : s.name,
        measured: true, origin_in_root_mm: [0, 0],
        payload: { id, name: s.name, category: cat, length_mm: s.length_mm, width_mm: s.width_mm, thickness_mm: s.thickness_mm, quantity: 1, ...scrapEngineGeometry(s) },
      });
    }
  }
  for (const r of [...remnants].sort((a, b) => a.id.localeCompare(b.id))) {
    if (cut.has(r.id)) continue;
    pieces.push({
      piece_id: r.id, kind: "remnant", source_id: r.id, root_scrap_id: r.lineage.root_scrap_id, label: r.name, measured: false,
      origin_in_root_mm: r.lineage.origin_in_root_mm,
      payload: {
        id: r.id, name: r.name, category: r.category, length_mm: r.length_mm, width_mm: r.width_mm, thickness_mm: r.thickness_mm, quantity: 1,
        ...(r.outline_mm ? { outline_mm: r.outline_mm } : {}),
        ...(r.excluded_regions_mm.length ? { damaged_mm: r.excluded_regions_mm } : {}),
        ...(r.flute_dir ? { flute_dir: r.flute_dir } : {}),
        // its geometry was derived from a saved cut layout, never measured: the engine says so wherever it describes the piece
        measurement_source: "derived_from_cut_layout",
      },
    });
  }
  return { pieces, skipped };
}

/** Identifies exactly this stock: every piece's id and geometry. Equal stock gives an equal fingerprint, in any order. */
export function inventoryFingerprint(pieces: readonly PlanningPiece[]): string {
  return hash14([...pieces].sort((a, b) => a.piece_id.localeCompare(b.piece_id)).map((p) => [p.piece_id, p.payload]));
}
