/**
 * Content-addressed identities for remnants and plans.
 *
 * An id is derived from what the thing IS (its lineage and geometry), so saving the same remnant twice produces the same
 * id and the second save is refused as a duplicate. The hash is a fast 53-bit mixing hash (cyrb53): it detects
 * accidental duplicates and stale inventories. It is not a security hash and is never used as one.
 */

/** JSON with sorted keys, so equal values give equal text. */
export function canonical(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(canonical).join(",")}]`;
  if (v !== null && typeof v === "object") {
    const o = v as Record<string, unknown>;
    return `{${Object.keys(o).filter((k) => o[k] !== undefined).sort().map((k) => `${JSON.stringify(k)}:${canonical(o[k])}`).join(",")}}`;
  }
  return JSON.stringify(v) ?? "null";
}

export function cyrb53(str: string, seed = 0): number {
  let h1 = 0xdeadbeef ^ seed, h2 = 0x41c6ce57 ^ seed;
  for (let i = 0; i < str.length; i++) {
    const ch = str.charCodeAt(i);
    h1 = Math.imul(h1 ^ ch, 2654435761);
    h2 = Math.imul(h2 ^ ch, 1597334677);
  }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
  return 4294967296 * (2097151 & h2) + (h1 >>> 0);
}

/** 14 lower-case hex digits (53 bits). */
export function hash14(v: unknown): string {
  return cyrb53(canonical(v)).toString(16).padStart(14, "0");
}

export const REMNANT_ID_RE = /^RMN-[0-9a-f]{14}$/;
export const PLAN_ID_RE = /^PLN-[0-9a-f]{14}$/;
