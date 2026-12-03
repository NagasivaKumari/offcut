/**
 * Legacy localStorage scraps (`offcut_scraps_v1`): a list of {width_mm, height_mm}
 * written by the first single-page prototype.
 *
 * Read only by `migration.ts`, which copies the records into IndexedDB once.
 * This key is never modified or deleted.
 */

export const LEGACY_STORAGE_KEY = "offcut_scraps_v1";

export interface LegacyScrap {
  width_mm: number;
  height_mm: number;
}

function isLegacyScrap(s: unknown): s is LegacyScrap {
  if (typeof s !== "object" || s === null) return false;
  const { width_mm, height_mm } = s as Record<string, unknown>;
  return (
    typeof width_mm === "number" &&
    typeof height_mm === "number" &&
    Number.isFinite(width_mm) &&
    Number.isFinite(height_mm) &&
    width_mm > 0 &&
    height_mm > 0
  );
}

/** Parses raw legacy JSON. `invalid` counts entries that were dropped. */
export function parseLegacyScraps(raw: string | null): { scraps: LegacyScrap[]; invalid: number } {
  if (!raw) return { scraps: [], invalid: 0 };
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return { scraps: [], invalid: 1 };
    const scraps = parsed.filter(isLegacyScrap);
    return { scraps, invalid: parsed.length - scraps.length };
  } catch {
    return { scraps: [], invalid: 1 };
  }
}
