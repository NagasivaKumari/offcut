/**
 * Reading flat-sheet/2 proposals stored in version 3 batches (W1d design 2.5). Pure, in memory only: the stored row is
 * never written.
 *
 * W1c stored v2 slots as `"width": "T"` without an id. A proposal converts only when every slot is exactly that: the width
 * is removed (W1d derives it, and "T" meant thickness + 0.2, the same value) and ids s1, s2, ... are assigned in stored
 * order. Anything else is refused for the whole proposal, with the code and the JSON path, and nothing is compiled:
 *   LEGACY_SLOT_AMBIGUOUS       a width other than exactly "T" (a number, "t", " T", "2T", null), a missing width, or an
 *                               id together with "T"
 *   LEGACY_RECORD_UNEXPECTED    `joints` or `functional_checks` in the proposal, or a slot with an id (W1c could not
 *                               write these, so the record was not produced by W1c)
 *   LEGACY_RECORD_INCONSISTENT  a stored finding names a part or slot the stored proposal does not have, or a part_id
 *                               that does not match the part at that index
 *   LEGACY_SLOT_COUNT           more than 8 slots on a part (the ids would leave the schema limit)
 * Stored findings are never re-keyed to the new ids; they are shown only as the stored result.
 *
 * Stock rebinding (2.5 point 3) needs the server's stock classes for the batch's materials, so it is a separate pure
 * function the detail page calls with them.
 */
import type { MaterialPayload, ProposalFinding, ProposalResult, StockClasses, StockGroup } from "../api";
import { isNum, isRec, isStr } from "../guards";

export const MAX_SLOTS_PER_PART = 8;

export type LegacyCode = "LEGACY_SLOT_AMBIGUOUS" | "LEGACY_RECORD_UNEXPECTED" | "LEGACY_RECORD_INCONSISTENT" | "LEGACY_SLOT_COUNT";
export interface LegacyRejection { code: LegacyCode; path: string; message: string }
/** Old slot position to new id, computed from the stored order: position si (0-based) becomes s{si + 1}. */
export interface SlotMapping { part_id: string; from_path: string; to_id: string }

export type LegacyConversion =
  | { status: "converted"; proposal: Record<string, unknown>; legacy_design_id: string | null; saved_thickness_mm: number | null;
      slot_map: SlotMapping[] }
  | { status: "cannot_convert"; rejections: LegacyRejection[]; legacy_design_id: string | null };

type Json = Record<string, unknown>;

function findingConsistency(f: ProposalFinding, parts: Json[], out: LegacyRejection[], at: string): void {
  const m = f.path ? /^\/parts\/(\d+)(?:\/slots\/(\d+))?(?:\/|$)/.exec(f.path) : null;
  let partIndex: number | null = null;
  if (m) {
    partIndex = Number(m[1]);
    const part = parts[partIndex];
    if (!part) {
      out.push({ code: "LEGACY_RECORD_INCONSISTENT", path: at, message: `A stored finding (${f.code}) points at part ${partIndex}, but the proposal has ${parts.length}.` });
      return;
    }
    const slots = Array.isArray(part.slots) ? part.slots : [];
    if (m[2] !== undefined && Number(m[2]) >= slots.length) {
      out.push({ code: "LEGACY_RECORD_INCONSISTENT", path: at, message: `A stored finding (${f.code}) points at slot ${Number(m[2])} of part ${partIndex}, which has ${slots.length}.` });
    }
    if (f.part_id !== null && f.part_id !== undefined && part.id !== f.part_id) {
      out.push({ code: "LEGACY_RECORD_INCONSISTENT", path: at, message: `A stored finding names part ${f.part_id}, but part ${partIndex} is ${String(part.id)}.` });
    }
  } else if (f.part_id) {
    partIndex = parts.findIndex((p) => p.id === f.part_id);
    if (partIndex < 0) {
      out.push({ code: "LEGACY_RECORD_INCONSISTENT", path: at, message: `A stored finding names part ${f.part_id}, which is not in the proposal.` });
      return;
    }
  }
  const slotNo = f.data.slot;
  if (slotNo !== undefined && partIndex !== null) {
    const slots = Array.isArray(parts[partIndex].slots) ? (parts[partIndex].slots as unknown[]) : [];
    if (!isNum(slotNo) || !Number.isInteger(slotNo) || slotNo < 1 || slotNo > slots.length) {
      out.push({ code: "LEGACY_RECORD_INCONSISTENT", path: at, message: `A stored finding names slot ${String(slotNo)} of part ${partIndex}, which has ${slots.length}.` });
    }
  }
}

/** Converts the flat-sheet/2 proposal of one stored version 3 result, or says exactly why it cannot. */
export function convertV3Result(result: ProposalResult): LegacyConversion | null {
  if (result.schema !== "flat-sheet/2" || !isRec(result.proposal)) return null;        // nothing to convert
  const p = result.proposal;
  const legacy_design_id = result.design_id;
  const out: LegacyRejection[] = [];
  for (const key of ["joints", "functional_checks"]) {
    if (key in p) out.push({ code: "LEGACY_RECORD_UNEXPECTED", path: `/${key}`, message: `A version 3 proposal cannot contain ${key}.` });
  }
  const parts = Array.isArray(p.parts) ? (p.parts.filter(isRec) as Json[]) : [];
  if (!Array.isArray(p.parts) || parts.length !== p.parts.length) {
    out.push({ code: "LEGACY_RECORD_UNEXPECTED", path: "/parts", message: "The stored proposal has no list of parts." });
  }
  const slot_map: SlotMapping[] = [];
  const converted: Json[] = parts.map((part, pi) => {
    const slots = part.slots === undefined ? [] : part.slots;
    if (!Array.isArray(slots)) {
      out.push({ code: "LEGACY_RECORD_UNEXPECTED", path: `/parts/${pi}/slots`, message: "Slots are not a list." });
      return part;
    }
    if (slots.length > MAX_SLOTS_PER_PART) {
      out.push({ code: "LEGACY_SLOT_COUNT", path: `/parts/${pi}/slots`, message: `${slots.length} slots on one part; at most ${MAX_SLOTS_PER_PART} can get ids.` });
    }
    const newSlots = slots.map((s: unknown, si: number) => {
      const path = `/parts/${pi}/slots/${si}`;
      if (!isRec(s)) {
        out.push({ code: "LEGACY_SLOT_AMBIGUOUS", path, message: "The slot is not an object." });
        return s;
      }
      if ("id" in s) {
        out.push({ code: "LEGACY_RECORD_UNEXPECTED", path: `${path}/id`, message: "A version 3 slot has no id." });
        if (s.width === "T") out.push({ code: "LEGACY_SLOT_AMBIGUOUS", path: `${path}/id`, message: "A slot with both an id and \"T\" is not a W1c slot." });
      }
      if (!("width" in s)) {
        out.push({ code: "LEGACY_SLOT_AMBIGUOUS", path: `${path}/width`, message: "The slot has no width, so it is not known what was cut." });
      } else if (s.width !== "T") {
        out.push({ code: "LEGACY_SLOT_AMBIGUOUS", path: `${path}/width`, message: `The slot width is ${JSON.stringify(s.width)}, not exactly "T".` });
      }
      const { width: _w, ...rest } = s;
      const id = `s${si + 1}`;
      slot_map.push({ part_id: isStr(part.id) ? part.id : `#${pi}`, from_path: path, to_id: id });
      return { id, ...rest };
    });
    return { ...part, slots: newSlots };
  });
  result.findings.forEach((f, fi) => findingConsistency(f, parts, out, `/findings/${fi}`));
  if (out.length > 0) return { status: "cannot_convert", rejections: out, legacy_design_id };
  const saved = result.compile_options;
  return { status: "converted", proposal: { ...p, parts: converted }, legacy_design_id,
           saved_thickness_mm: saved ? saved.thickness_mm : null, slot_map };
}

/** Conversions for every flat-sheet/2 result of a stored version 3 response, keyed by the result's index. */
export function convertV3Results(results: ProposalResult[]): Record<number, LegacyConversion> {
  const out: Record<number, LegacyConversion> = {};
  for (const r of results) {
    const c = convertV3Result(r);
    if (c) out[r.index] = c;
  }
  return out;
}

/**
 * What a stored result establishes about the stock it was compiled for. Everything is read from the stored row; nothing
 * is assumed. A W1c row records the thickness, the stock group (whose materials give the categories) and the slot
 * clearance value, but not the process kind or the clearance basis: those are then `null`, and `processEstablished` is
 * false.
 */
export interface StoredStock {
  thickness_mm: number;
  /** The categories of the materials that formed the stored group. Never empty. */
  categories: string[];
  slot_clearance_total_mm: number;
  process_kind: string | null;
  slot_clearance_basis: string | null;
  processEstablished: boolean;
}

const hundredths = (x: number) => Math.round(x * 100);

/**
 * Reads the stored stock of one result from its own batch: the result's compile options, the stored stock groups and the
 * stored materials. Refuses (returns the reason) when anything needed is missing or inconsistent: no thickness, no
 * clearance, a group that is not in the stored groups, a group whose thickness differs from the result's, a material id
 * that is not in the stored materials, a material without a category, or a material whose thickness is not the group's.
 */
export function establishStoredStock(result: ProposalResult, groups: StockGroup[], materials: MaterialPayload[]
): { ok: true; stock: StoredStock } | { ok: false; reason: string } {
  const o = result.compile_options;
  if (!o || !isNum(o.thickness_mm)) return { ok: false, reason: "The stored result does not record the thickness it was compiled for." };
  if (!isNum(o.slot_clearance_mm)) return { ok: false, reason: "The stored result does not record its slot clearance." };
  const group = groups.find((g) => g.group === o.stock_group);
  if (!group) return { ok: false, reason: `The stored stock group ${o.stock_group} is not in the stored stock groups.` };
  if (hundredths(group.thickness_mm) !== hundredths(o.thickness_mm)) {
    return { ok: false, reason: `The stored group ${group.group} is ${group.thickness_mm} mm, but the result was compiled for ${o.thickness_mm} mm.` };
  }
  if (group.material_ids.length === 0) return { ok: false, reason: `The stored group ${group.group} lists no materials.` };
  const categories = new Set<string>();
  for (const id of group.material_ids) {
    const m = materials.find((x) => x.id === id);
    if (!m) return { ok: false, reason: `Material ${id} of the stored group is not in the stored materials.` };
    if (!isStr(m.category) || m.category.length === 0) return { ok: false, reason: `Material ${id} has no category.` };
    if (m.thickness_mm === null || hundredths(m.thickness_mm) !== hundredths(group.thickness_mm)) {
      return { ok: false, reason: `Material ${id} is not ${group.thickness_mm} mm thick, so it cannot have been in group ${group.group}.` };
    }
    categories.add(m.category);
  }
  const kind = o.process?.kind ?? null;
  const basis = o.slot_clearance_basis ?? o.process?.slot_clearance_basis ?? null;
  return { ok: true, stock: { thickness_mm: o.thickness_mm, categories: [...categories].sort(), slot_clearance_total_mm: o.slot_clearance_mm,
                              process_kind: kind, slot_clearance_basis: basis, processEstablished: kind !== null && basis !== null } };
}

type LiveClass = StockClasses["groups"][number];

/**
 * THE MATCHING PREDICATE. A current stock class can stand for the stored stock only if all three hold:
 *  1. thickness: equal to 0.01 mm;
 *  2. category: one of the categories of the materials that formed the stored group;
 *  3. process: the same slot clearance (to 0.01 mm), and the same process kind and clearance basis wherever the stored
 *     record establishes them. What it does not record is not assumed.
 */
export function classMatches(c: LiveClass, s: StoredStock): boolean {
  return hundredths(c.thickness_mm) === hundredths(s.thickness_mm) &&
    s.categories.includes(c.category) &&
    hundredths(c.process.slot_clearance_total_mm) === hundredths(s.slot_clearance_total_mm) &&
    (s.process_kind === null || c.process.kind === s.process_kind) &&
    (s.slot_clearance_basis === null || c.process.slot_clearance_basis === s.slot_clearance_basis);
}

export type Rebinding =
  | { status: "bound"; stock_class_id: string; label: string; category: string }
  | { status: "out_of_date"; reason: string }
  | { status: "refused"; reason: string }
  | { status: "ambiguous"; candidates: LiveClass[]; reason: "several_match" | "process_not_recorded" };

/**
 * Which stock class a stored W1c proposal means now (design 2.5 point 3, tightened in the milestone 5 review).
 *  - Stored stock not established (missing or inconsistent metadata): refused, no automatic binding and no choice.
 *  - No class satisfies `classMatches`: out of date.
 *  - Exactly one does and the stored record establishes the process: bound.
 *  - Otherwise (several match, or the process kind or clearance basis is not recorded): the user must choose among the
 *    matching classes. A W1c record never records the process kind or basis, so it is never bound automatically.
 */
export function rebindStock(stored: ReturnType<typeof establishStoredStock>, classes: StockClasses): Rebinding {
  if (!stored.ok) return { status: "refused", reason: stored.reason };
  const s = stored.stock;
  const matches = classes.groups.filter((c) => classMatches(c, s));
  if (matches.length === 0) {
    return { status: "out_of_date", reason: `No stock class here is ${s.thickness_mm} mm ${s.categories.join(" or ").replace(/_/g, " ")} ` +
      `with a ${s.slot_clearance_total_mm} mm slot clearance.` };
  }
  if (matches.length === 1 && s.processEstablished) {
    const g = matches[0];
    return { status: "bound", stock_class_id: g.stock_class_id, label: g.group, category: g.category };
  }
  return { status: "ambiguous", candidates: matches, reason: matches.length > 1 ? "several_match" : "process_not_recorded" };
}

/** The converted proposal bound to a stock class: its stock_group becomes the class ID, which needs no revision. */
export function bindProposal(proposal: Record<string, unknown>, stockClassId: string): Record<string, unknown> {
  if (!/^sc-[0-9a-f]{12}$/.test(stockClassId)) throw new Error("not a stock class ID");
  return { ...proposal, stock_group: stockClassId };
}
