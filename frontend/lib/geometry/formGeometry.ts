/**
 * From what the user typed in the "Shape, holes and damage" section to a validated shape, an engine-ready input and a drawing.
 * Pure. The scrap form holds the text; everything it shows (errors, preview, derived size) comes from `evaluateGeometryForm`.
 *
 * What is drawn while the geometry is invalid: the points as typed, with the offending region marked, so the user can see
 * what the rejection is about. Nothing is repaired or reordered on their behalf.
 */
import type { FluteDir, ScrapRecord } from "../storage/scrapTypes";
import { formatPoints, parsePoints, validateScrapGeometry, type GeometryIssue, type Pt, type ScrapShape } from "./scrapGeometry";

export interface RegionForm { key: string; kind: "hole" | "damage"; text: string }
export interface GeometryForm {
  mode: "rectangle" | "outline";
  outlineText: string;
  regions: RegionForm[];
  flute: "" | FluteDir;
}

export const EMPTY_GEOMETRY: GeometryForm = { mode: "rectangle", outlineText: "", regions: [], flute: "" };

export function geometryFormFromScrap(s: Pick<ScrapRecord, "outline_mm" | "holes_mm" | "damage_mm" | "flute_dir">): GeometryForm {
  const regions: RegionForm[] = [
    ...(s.holes_mm ?? []).map((r, i) => ({ key: `h${i}`, kind: "hole" as const, text: formatPoints(r) })),
    ...(s.damage_mm ?? []).map((r, i) => ({ key: `d${i}`, kind: "damage" as const, text: formatPoints(r) })),
  ];
  return { mode: s.outline_mm ? "outline" : "rectangle", outlineText: s.outline_mm ? formatPoints(s.outline_mm) : "", regions, flute: s.flute_dir ?? "" };
}

export interface DrawnRegion { key: string; kind: "hole" | "damage"; label: string; ring: Pt[]; bad: boolean }
export interface GeometryEvaluation {
  /** Lines the user must fix before the points can even be read, per field. */
  parseErrors: { outline: string[]; regions: Record<string, string[]> };
  /** Rule violations once every list of points was read. */
  issues: GeometryIssue[];
  /** The same issues, by the region they concern. */
  issuesByRegion: Record<string, string[]>;
  issuesOutline: string[];
  notes: string[];
  /** The validated, normalised shape, or null while anything is wrong. */
  shape: ScrapShape | null;
  /** What to draw: the normalised shape when valid, the points as typed otherwise. */
  drawing: { rect: [number, number] | null; outline: Pt[] | null; outlineBad: boolean; regions: DrawnRegion[] };
  /** Is there anything wrong at all? */
  invalid: boolean;
  /** True when the form describes any shape beyond a plain rectangle. */
  described: boolean;
}

const labelOf = (kind: "hole" | "damage", n: number) => (kind === "hole" ? `Hole ${n}` : `Damage ${n}`);

export function evaluateGeometryForm(form: GeometryForm, lengthText: string, widthText: string): GeometryEvaluation {
  const parseErrors: GeometryEvaluation["parseErrors"] = { outline: [], regions: {} };
  const notes: string[] = [];
  let outline: Pt[] | null = null;
  if (form.mode === "outline") {
    if (form.outlineText.trim() === "") parseErrors.outline = ["Enter the outline points, one per line: x, y."];
    else {
      const p = parsePoints(form.outlineText);
      if (p.ok) { outline = p.points; notes.push(...p.notes); } else parseErrors.outline = p.errors;
    }
  }
  const holeRings: Pt[][] = [];
  const damageRings: Pt[][] = [];
  const order: { key: string; kind: "hole" | "damage"; n: number }[] = [];
  const typed: { r: RegionForm; n: number; ring: Pt[] | null }[] = [];
  let nh = 0, nd = 0;
  for (const r of form.regions) {
    const n = r.kind === "hole" ? ++nh : ++nd;
    if (r.text.trim() === "") { parseErrors.regions[r.key] = [`Enter the points of ${labelOf(r.kind, n).toLowerCase()}, one per line: x, y.`]; typed.push({ r, n, ring: null }); continue; }
    const p = parsePoints(r.text);
    if (!p.ok) { parseErrors.regions[r.key] = p.errors; typed.push({ r, n, ring: null }); continue; }
    notes.push(...p.notes.map((x) => `${labelOf(r.kind, n)}: ${x}`));
    typed.push({ r, n, ring: p.points });
    order.push({ key: r.key, kind: r.kind, n });
    (r.kind === "hole" ? holeRings : damageRings).push(p.points);
  }
  const hasParseErrors = parseErrors.outline.length > 0 || Object.keys(parseErrors.regions).length > 0;
  const length = Number(lengthText);
  const width = Number(widthText);
  // A plain rectangle with nothing else typed is not "geometry": its length and width are checked by the ordinary field rules,
  // so an untouched form shows no geometry message at all.
  const described = form.mode === "outline" || form.regions.length > 0;
  const res = hasParseErrors || !described
    ? { issues: [] as GeometryIssue[], shape: null as ScrapShape | null }
    : validateScrapGeometry({ length_mm: lengthText.trim() === "" ? NaN : length, width_mm: widthText.trim() === "" ? NaN : width, outline, holes: holeRings, damage: damageRings });

  const issuesByRegion: Record<string, string[]> = {};
  const issuesOutline: string[] = [];
  for (const i of res.issues) {
    if (i.part === "outline" || i.part === "stock") { issuesOutline.push(i.message); continue; }
    const key = order.filter((o) => o.kind === i.part)[(i.index ?? 1) - 1]?.key;
    if (key) (issuesByRegion[key] ??= []).push(i.message);
  }

  const shape = res.shape;
  const drawn: DrawnRegion[] = shape
    ? [...shape.holes.map((ring, i) => ({ kind: "hole" as const, ring, i })), ...shape.damage.map((ring, i) => ({ kind: "damage" as const, ring, i }))]
        .map((x) => ({ key: `${x.kind}${x.i}`, kind: x.kind, label: labelOf(x.kind, x.i + 1), ring: x.ring, bad: false }))
    : typed.filter((t) => t.ring).map((t) => ({ key: t.r.key, kind: t.r.kind, label: labelOf(t.r.kind, t.n), ring: t.ring as Pt[], bad: (issuesByRegion[t.r.key]?.length ?? 0) > 0 }));
  const rectOk = Number.isFinite(length) && Number.isFinite(width) && length >= 1 && width >= 1 && lengthText.trim() !== "" && widthText.trim() !== "";
  return {
    parseErrors, issues: res.issues, issuesByRegion, issuesOutline, notes, shape,
    drawing: {
      rect: form.mode === "rectangle" && rectOk ? [length, width] : null,
      outline: shape ? shape.outline : outline,
      outlineBad: issuesOutline.length > 0,
      regions: drawn,
    },
    invalid: hasParseErrors || res.issues.length > 0,
    described,
  };
}

/** The geometry part of a ScrapInput, from a valid evaluation; an empty object for a plain rectangle. */
export function geometryInput(form: GeometryForm, ev: GeometryEvaluation): {
  outline_mm?: Pt[] | null; holes_mm?: Pt[][]; damage_mm?: Pt[][]; flute_dir?: FluteDir | null; length_mm?: number; width_mm?: number;
} {
  const out: ReturnType<typeof geometryInput> = {};
  if (form.flute) out.flute_dir = form.flute;
  const s = ev.shape;
  if (s) {
    if (s.outline) { out.outline_mm = s.outline; out.length_mm = s.length_mm; out.width_mm = s.width_mm; }
    if (s.holes.length) out.holes_mm = s.holes;
    if (s.damage.length) out.damage_mm = s.damage;
  }
  return out;
}
