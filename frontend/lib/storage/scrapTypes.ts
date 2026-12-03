/**
 * Scrap inventory data model and validation (pure, no I/O).
 *
 * Geometry (optional): a piece may carry a real outline, holes, damage and a flute direction (see lib/geometry/scrapGeometry.ts for the
 * rules). A record without them is the plain rectangle length x width, exactly as before. Records only gain these keys when the user
 * described a shape, so older records read back unchanged.
 *
 * Axes: `length_mm` is the horizontal (x) extent and `width_mm` the vertical
 * (y) extent of the sheet as the user measured it. No ordering is imposed
 * (length may be smaller than width). All units are millimetres.
 *
 * Everything read back from IndexedDB is passed through `parseStoredScrap`;
 * stored data is never trusted.
 */

import { regionArea } from "../production/geometry";
import { enginePayloadGeometry, storedGeometryProblems, validateScrapGeometry, type GeometryIssue, type Pt } from "../geometry/scrapGeometry";

export type FluteDir = "length" | "width";
export const FLUTE_LABELS: Record<FluteDir, string> = { length: "Along the length (x)", width: "Along the width (y)" };

export const MATERIAL_CATEGORIES = [
  "cardboard",
  "corrugated_cardboard",
  "plywood",
  "mdf",
  "acrylic",
  "foam_board",
  "plastic",
  "other",
] as const;
export type MaterialCategory = (typeof MATERIAL_CATEGORIES)[number];

export const CATEGORY_LABELS: Record<MaterialCategory, string> = {
  cardboard: "Cardboard",
  corrugated_cardboard: "Corrugated cardboard",
  plywood: "Plywood",
  mdf: "MDF",
  acrylic: "Acrylic",
  foam_board: "Foam board",
  plastic: "Plastic",
  other: "Other",
};

export const CONDITIONS = ["new", "good", "fair", "damaged", "unknown"] as const;
export type MaterialCondition = (typeof CONDITIONS)[number];

export const CONDITION_LABELS: Record<MaterialCondition, string> = {
  new: "New",
  good: "Good",
  fair: "Fair",
  damaged: "Damaged",
  unknown: "Unknown",
};

export const LIMITS = {
  MAX_SCRAPS: 500,
  NAME_MAX: 80,
  MATERIAL_TYPE_MAX: 60,
  NOTES_MAX: 1000,
  DIM_MIN_MM: 1,
  DIM_MAX_MM: 2000, // matches backend placement limit
  THICKNESS_MIN_MM: 0.1,
  THICKNESS_MAX_MM: 50,
  QUANTITY_MIN: 1,
  QUANTITY_MAX: 999,
} as const;

/** Metadata of the image attached to a scrap. The bytes live in the images store. */
export interface ScrapImageMeta {
  mime: ImageMime;
  size_bytes: number;
  file_name: string;
  updated_at: string;
}

export const IMAGE_MIMES = ["image/jpeg", "image/png", "image/webp"] as const;
export type ImageMime = (typeof IMAGE_MIMES)[number];

export interface ScrapRecord {
  id: string;
  name: string;
  category: MaterialCategory;
  material_type: string;
  length_mm: number;
  width_mm: number;
  /** null only for records migrated from the legacy store, which never recorded thickness. */
  thickness_mm: number | null;
  quantity: number;
  condition: MaterialCondition;
  notes: string;
  /** Optional free text. Absent in schema-1 rows; read as "". */
  description: string;
  /** Pieces confirmed as physically consumed by fabrication. Absent in schema-1 rows; read as 0. */
  used_quantity: number;
  image: ScrapImageMeta | null;
  created_at: string;
  updated_at: string;
  origin: "user" | "legacy_migration" | "interim_migration";
  /** Real outer outline in the piece's own frame (lower-left of its bounding box is 0, 0). Absent or null = the rectangle. */
  outline_mm?: Pt[] | null;
  /** Holes: material missing inside the piece, fully inside it and not touching the outline. */
  holes_mm?: Pt[][];
  /** Damaged or unusable regions inside the piece. They may touch the outline. */
  damage_mm?: Pt[][];
  /** Direction the corrugation or grain runs, relative to the length (x) or width (y). Absent or null = unknown. */
  flute_dir?: FluteDir | null;
}

/** Fields the user edits. Everything else is managed by the repository. */
export interface ScrapInput {
  name: string;
  category: MaterialCategory;
  material_type: string;
  length_mm: number;
  width_mm: number;
  thickness_mm: number;
  quantity: number;
  condition: MaterialCondition;
  notes: string;
  description?: string;
  outline_mm?: Pt[] | null;
  holes_mm?: Pt[][];
  damage_mm?: Pt[][];
  flute_dir?: FluteDir | null;
}

export type ScrapField = keyof ScrapInput;
export type ScrapFieldErrors = Partial<Record<ScrapField, string>>;

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function isOneOf<T extends string>(list: readonly T[], v: unknown): v is T {
  return typeof v === "string" && (list as readonly string[]).includes(v);
}

function isFiniteNumber(v: unknown): v is number {
  return typeof v === "number" && Number.isFinite(v);
}

function isIsoDate(v: unknown): v is string {
  return typeof v === "string" && v.length > 0 && !Number.isNaN(Date.parse(v));
}

/** Validates user input. Returns an empty object when valid. */
export function validateScrapInput(input: unknown): ScrapFieldErrors {
  const errors: ScrapFieldErrors = {};
  if (!isRecord(input)) {
    return { name: "Invalid scrap data" };
  }

  const name = typeof input.name === "string" ? input.name.trim() : "";
  if (name.length === 0) errors.name = "Name is required";
  else if (name.length > LIMITS.NAME_MAX) errors.name = `Name must be at most ${LIMITS.NAME_MAX} characters`;

  if (!isOneOf(MATERIAL_CATEGORIES, input.category)) errors.category = "Choose a material category";

  const mt = typeof input.material_type === "string" ? input.material_type.trim() : "";
  if (mt.length === 0) errors.material_type = "Material type is required";
  else if (mt.length > LIMITS.MATERIAL_TYPE_MAX)
    errors.material_type = `Material type must be at most ${LIMITS.MATERIAL_TYPE_MAX} characters`;

  // A piece with an outline takes its length and width from the outline's bounding box.
  const geo = readGeometry(input);
  if (geo.malformed) errors[geo.malformed] = "Geometry must be a list of [x, y] points in millimetres.";
  for (const key of geo.hasOutline ? [] : (["length_mm", "width_mm"] as const)) {
    const label = key === "length_mm" ? "Length" : "Width";
    const v = input[key];
    if (!isFiniteNumber(v)) errors[key] = `${label} must be a number`;
    else if (v < LIMITS.DIM_MIN_MM) errors[key] = `${label} must be at least ${LIMITS.DIM_MIN_MM} mm`;
    else if (v > LIMITS.DIM_MAX_MM) errors[key] = `${label} must be at most ${LIMITS.DIM_MAX_MM} mm`;
  }

  const t = input.thickness_mm;
  if (!isFiniteNumber(t)) errors.thickness_mm = "Thickness must be a number";
  else if (t < LIMITS.THICKNESS_MIN_MM) errors.thickness_mm = `Thickness must be at least ${LIMITS.THICKNESS_MIN_MM} mm`;
  else if (t > LIMITS.THICKNESS_MAX_MM) errors.thickness_mm = `Thickness must be at most ${LIMITS.THICKNESS_MAX_MM} mm`;

  const q = input.quantity;
  if (!isFiniteNumber(q) || !Number.isInteger(q)) errors.quantity = "Quantity must be a whole number";
  else if (q < LIMITS.QUANTITY_MIN) errors.quantity = `Quantity must be at least ${LIMITS.QUANTITY_MIN}`;
  else if (q > LIMITS.QUANTITY_MAX) errors.quantity = `Quantity must be at most ${LIMITS.QUANTITY_MAX}`;

  if (!isOneOf(CONDITIONS, input.condition)) errors.condition = "Choose a condition";

  if (typeof input.notes !== "string") errors.notes = "Notes must be text";
  else if (input.notes.length > LIMITS.NOTES_MAX) errors.notes = `Notes must be at most ${LIMITS.NOTES_MAX} characters`;

  if (input.description !== undefined) {
    if (typeof input.description !== "string") errors.description = "Description must be text";
    else if (input.description.length > LIMITS.NOTES_MAX)
      errors.description = `Description must be at most ${LIMITS.NOTES_MAX} characters`;
  }

  if (input.flute_dir !== undefined && input.flute_dir !== null && input.flute_dir !== "length" && input.flute_dir !== "width") {
    errors.flute_dir = "Flute direction must be along the length, along the width, or unknown";
  }

  if (!geo.malformed && geo.present) {
    const res = validateScrapGeometry({
      length_mm: isFiniteNumber(input.length_mm) ? input.length_mm : NaN, width_mm: isFiniteNumber(input.width_mm) ? input.width_mm : NaN,
      outline: geo.outline, holes: geo.holes, damage: geo.damage,
    });
    const by = (parts: GeometryIssue["part"][]) => res.issues.filter((i) => parts.includes(i.part)).map((i) => i.message).join(" ");
    if (by(["outline"])) errors.outline_mm = by(["outline"]);
    if (by(["hole"])) errors.holes_mm = by(["hole"]);
    if (by(["damage"])) errors.damage_mm = by(["damage"]);
    if (by(["stock"])) errors[geo.hasOutline ? "outline_mm" : "length_mm"] = by(["stock"]);
  }

  return errors;
}

type Rings = Pt[][];
const isPoint = (v: unknown): v is Pt => Array.isArray(v) && v.length === 2 && isFiniteNumber(v[0]) && isFiniteNumber(v[1]);
const isRingList = (v: unknown): v is Pt[] => Array.isArray(v) && v.every(isPoint);

/** What the input says about shape, without judging it. `malformed` names the first field that is not a list of points. */
function readGeometry(input: Record<string, unknown>): {
  present: boolean; hasOutline: boolean; outline: Pt[] | null; holes: Rings; damage: Rings; malformed: "outline_mm" | "holes_mm" | "damage_mm" | null;
} {
  const o = input.outline_mm;
  const hasOutline = o !== undefined && o !== null;
  if (hasOutline && !isRingList(o)) return { present: true, hasOutline, outline: null, holes: [], damage: [], malformed: "outline_mm" };
  const rings = (v: unknown): Rings | null => (v === undefined ? [] : Array.isArray(v) && v.every(isRingList) ? (v as Rings) : null);
  const holes = rings(input.holes_mm);
  if (holes === null) return { present: true, hasOutline, outline: null, holes: [], damage: [], malformed: "holes_mm" };
  const damage = rings(input.damage_mm);
  if (damage === null) return { present: true, hasOutline, outline: null, holes: [], damage: [], malformed: "damage_mm" };
  return { present: hasOutline || holes.length > 0 || damage.length > 0, hasOutline, outline: hasOutline ? (o as Pt[]) : null, holes, damage, malformed: null };
}

/**
 * Normalises validated input: trims strings, and moves a described shape into the piece's own frame (lower-left of its outline 0, 0)
 * with length and width taken from the outline. A rectangle with no holes or damage and no grain gets no geometry keys at all, so
 * its record is exactly what it always was. Call only after `validateScrapInput` passed.
 */
export function normaliseScrapInput(input: ScrapInput): ScrapInput {
  const { outline_mm, holes_mm, damage_mm, flute_dir, ...rest } = input;
  const out: ScrapInput = {
    ...rest,
    name: input.name.trim(),
    material_type: input.material_type.trim(),
    notes: input.notes.trim(),
    description: (input.description ?? "").trim(),
  };
  const geo = readGeometry({ outline_mm, holes_mm, damage_mm });
  if (geo.present && !geo.malformed) {
    const res = validateScrapGeometry({ length_mm: input.length_mm, width_mm: input.width_mm, outline: geo.outline, holes: geo.holes, damage: geo.damage });
    if (res.shape) {
      const s = res.shape;
      out.length_mm = s.length_mm;
      out.width_mm = s.width_mm;
      if (s.outline) out.outline_mm = s.outline;
      if (s.holes.length) out.holes_mm = s.holes;
      if (s.damage.length) out.damage_mm = s.damage;
    }
  }
  if (flute_dir === "length" || flute_dir === "width") out.flute_dir = flute_dir;
  return out;
}

/** The geometry of a record as the engine receives it: the real outline and every excluded region, never a bounding box. */
export function scrapEngineGeometry(s: Pick<ScrapRecord, "outline_mm" | "holes_mm" | "damage_mm" | "flute_dir">) {
  return enginePayloadGeometry({ outline_mm: s.outline_mm ?? null, holes_mm: s.holes_mm ?? [], damage_mm: s.damage_mm ?? [], flute_dir: s.flute_dir ?? null });
}

/** Usable area of ONE piece: the outline (or rectangle) minus holes and damage. mm2. */
export function scrapUsableArea(s: Pick<ScrapRecord, "length_mm" | "width_mm" | "outline_mm" | "holes_mm" | "damage_mm">): number {
  return regionArea(s.length_mm, s.width_mm, s.outline_mm ?? null, [...(s.holes_mm ?? []), ...(s.damage_mm ?? [])]);
}

/** Does the record describe more than a plain rectangle? */
export function isIrregular(s: Pick<ScrapRecord, "outline_mm" | "holes_mm" | "damage_mm">): boolean {
  return !!s.outline_mm || (s.holes_mm?.length ?? 0) > 0 || (s.damage_mm?.length ?? 0) > 0;
}

/** Pieces still available for new projects. */
export function availableQuantity(s: Pick<ScrapRecord, "quantity" | "used_quantity">): number {
  return Math.max(0, s.quantity - s.used_quantity);
}

export type Availability = "Available" | "Partly used" | "Used up";

export function availability(s: Pick<ScrapRecord, "quantity" | "used_quantity">): Availability {
  const left = availableQuantity(s);
  if (left === 0) return "Used up";
  return s.used_quantity > 0 ? "Partly used" : "Available";
}

function parseImageMeta(v: unknown): ScrapImageMeta | null | undefined {
  if (v === null) return null;
  if (!isRecord(v)) return undefined;
  if (!isOneOf(IMAGE_MIMES, v.mime)) return undefined;
  if (!isFiniteNumber(v.size_bytes) || v.size_bytes < 0) return undefined;
  if (typeof v.file_name !== "string" || !isIsoDate(v.updated_at)) return undefined;
  return { mime: v.mime, size_bytes: v.size_bytes, file_name: v.file_name, updated_at: v.updated_at };
}

/** Validates a record read from storage. Returns null if it is not a well-formed record. */
export function parseStoredScrap(raw: unknown): ScrapRecord | null {
  if (!isRecord(raw)) return null;
  if (typeof raw.id !== "string" || raw.id.length === 0) return null;
  const image = parseImageMeta(raw.image);
  if (image === undefined) return null;
  if (raw.thickness_mm !== null && !isFiniteNumber(raw.thickness_mm)) return null;
  if (!isIsoDate(raw.created_at) || !isIsoDate(raw.updated_at)) return null;
  if (raw.origin !== "user" && raw.origin !== "legacy_migration" && raw.origin !== "interim_migration") return null;
  // Fields added in schema 2 are optional on read so schema-1 rows stay valid
  if (raw.description !== undefined && typeof raw.description !== "string") return null;
  const used = raw.used_quantity === undefined ? 0 : raw.used_quantity;
  if (!isFiniteNumber(used) || !Number.isInteger(used) || used < 0) return null;
  if (typeof raw.name !== "string" || typeof raw.material_type !== "string" || typeof raw.notes !== "string") return null;
  if (!isOneOf(MATERIAL_CATEGORIES, raw.category) || !isOneOf(CONDITIONS, raw.condition)) return null;
  if (!isFiniteNumber(raw.length_mm) || raw.length_mm <= 0) return null;
  if (!isFiniteNumber(raw.width_mm) || raw.width_mm <= 0) return null;
  if (!isFiniteNumber(raw.quantity) || !Number.isInteger(raw.quantity) || raw.quantity < 1) return null;
  // Geometry (optional). Anything present must be valid and already in the piece's own frame; otherwise the whole row is refused,
  // counted as unreadable and shown to the user, never silently repaired or simplified.
  const geo = readGeometry(raw);
  if (geo.malformed) return null;
  if (raw.flute_dir !== undefined && raw.flute_dir !== null && raw.flute_dir !== "length" && raw.flute_dir !== "width") return null;
  if (geo.present && storedGeometryProblems({ length_mm: raw.length_mm, width_mm: raw.width_mm, outline: geo.outline, holes: geo.holes, damage: geo.damage }).length > 0) return null;
  return {
    id: raw.id,
    name: raw.name,
    category: raw.category,
    material_type: raw.material_type,
    length_mm: raw.length_mm,
    width_mm: raw.width_mm,
    thickness_mm: raw.thickness_mm as number | null,
    quantity: raw.quantity,
    condition: raw.condition,
    notes: raw.notes,
    description: typeof raw.description === "string" ? raw.description : "",
    used_quantity: Math.min(used, raw.quantity),
    image,
    created_at: raw.created_at,
    updated_at: raw.updated_at,
    origin: raw.origin,
    ...(geo.outline ? { outline_mm: geo.outline } : {}),
    ...(geo.holes.length ? { holes_mm: geo.holes } : {}),
    ...(geo.damage.length ? { damage_mm: geo.damage } : {}),
    ...(raw.flute_dir === "length" || raw.flute_dir === "width" ? { flute_dir: raw.flute_dir } : {}),
  };
}

/** Why a stored row cannot be used, for the notice on the scraps page. Best effort: names the first thing wrong with its geometry or fields. */
export function explainInvalidScrap(raw: unknown): string {
  if (!isRecord(raw)) return "not a record";
  const id = typeof raw.id === "string" && raw.id ? raw.id : "(no id)";
  const geo = readGeometry(raw);
  if (geo.malformed) return `${id}: ${geo.malformed} is not a list of points`;
  if (geo.present && isFiniteNumber(raw.length_mm) && isFiniteNumber(raw.width_mm)) {
    const p = storedGeometryProblems({ length_mm: raw.length_mm, width_mm: raw.width_mm, outline: geo.outline, holes: geo.holes, damage: geo.damage });
    if (p.length) return `${id}: invalid stored geometry. ${p[0]}`;
  }
  return `${id}: a field is missing or invalid`;
}

const ID_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"; // no 0/O/1/I/L
const ID_LENGTH = 6;

/** Human-readable unique-ish ID such as `SCR-7K2M9Q`. Uniqueness is enforced by the repository. */
export function generateScrapId(
  getRandomValues: (a: Uint8Array) => Uint8Array = (a) => crypto.getRandomValues(a),
): string {
  const bytes = getRandomValues(new Uint8Array(ID_LENGTH));
  let s = "";
  for (let i = 0; i < ID_LENGTH; i++) s += ID_ALPHABET[bytes[i] % ID_ALPHABET.length];
  return `SCR-${s}`;
}
