/**
 * Plain-language text for stock classes, compile options, joints (C6) and object fit (C8).
 *
 * Wording rules (W1d design 4.5, 5.3, 6, and the provenance steering):
 *  - "verified" is only ever said of what the server reports as verified, and joints are always "each on its own".
 *  - No text claims an assembly order, strength, stability or fabrication readiness.
 *  - For a `support: none` object check, nothing calls the object supported, resting or held: support is "not checked".
 */
import type {
  CompileOptionsUsed, InsertionCheck, JointRecord, JointsResult, ObjectFitCheck, ObjectFitResult, StockGroup,
} from "../api";
import { plural } from "../format";

const CATEGORY_TEXT: Record<string, string> = {
  cardboard: "cardboard", corrugated_cardboard: "corrugated cardboard", plywood: "plywood", mdf: "MDF", acrylic: "acrylic",
  foam_board: "foam board", plastic_sheet: "plastic sheet", other: "other material",
};
const n = (x: number) => `${Number.isInteger(x) ? x : Number(x.toFixed(3))}`;

export const categoryText = (c: string) => CATEGORY_TEXT[c] ?? c.replace(/_/g, " ");

/** "G1 = cardboard, 4 mm (2 pieces)". A stored pre-W1d group has no category: "G1 = 4 mm (3 pieces)". */
export function stockClassText(g: StockGroup): string {
  const what = g.category ? `${categoryText(g.category)}, ${n(g.thickness_mm)} mm` : `${n(g.thickness_mm)} mm`;
  return `${g.group} = ${what} (${plural(g.pieces, "piece")})`;
}

/** "stock class G2 (corrugated cardboard, 4 mm)". A stored pre-W1d result: "stock group G1 (4 mm)". */
export function compiledForText(o: CompileOptionsUsed): string {
  if (o.stock_label && o.category) return `stock class ${o.stock_label} (${categoryText(o.category)}, ${n(o.thickness_mm)} mm)`;
  return `stock group ${o.stock_group} (${n(o.thickness_mm)} mm)`;
}

/** One line for a card. */
export function jointsSummary(j: JointsResult, evidence?: "complete" | "incomplete"): string {
  const total = j.joints.length;
  const failed = j.joints.filter((x) => !x.passed).length;
  switch (j.status) {
    case "verified":
      return `verified, ${plural(total, "joint")}, each on its own`;
    case "failed":
      return evidence === "incomplete"
        ? "not verified: the record did not show every required check"
        : `${failed} of ${plural(total, "joint")} did not pass`;
    case "not_declared":
      return "none declared, so joint engagement was not checked";
    case "not_applicable":
      return "not applicable: a single piece has no joint";
  }
}

export function objectFitSummary(f: ObjectFitResult): string {
  const total = f.checks.length;
  const failed = f.checks.filter((c) => c.status !== "verified").length;
  const supportNone = f.checks.filter((c) => c.support === "none").length;
  const note = supportNone ? `; support not checked for ${plural(supportNone, "object")} (declared support: none)` : "";
  switch (f.status) {
    case "verified":
      return `${plural(total, "object")} checked as ${total === 1 ? "a box" : "boxes"}, all passed${note}`;
    case "failed":
      return `${failed} of ${plural(total, "object")} did not pass${note}`;
    case "not_declared":
      return "no object declared, so object fit was not checked";
  }
}

export function jointMembers(j: JointRecord): string {
  if (j.type === "notch") return j.host && j.guest ? `${j.guest} into ${j.host}` : "members not recorded";
  return j.a && j.b ? `${j.a} with ${j.b}` : "members not recorded";
}

export const JOINT_TYPE_TEXT: Record<JointRecord["type"], string> = { notch: "Notch", cross_lap: "Cross-lap" };

/** "pairwise, a along -z: passed" style label for one insertion check. */
export function insertionText(scope: "pairwise" | "scene", name: string, c: InsertionCheck): string {
  const who = name === "insert" ? c.moving : `${c.moving} (${name === "insert_a" ? "a" : "b"})`;
  const where = scope === "pairwise" ? "with its partner only" : "last, with every other piece in place";
  if (c.passed) return `${who} inserted along ${c.direction}, ${where}: passed`;
  const reasons: string[] = [];
  if (c.mouth_ok === false) reasons.push("the slot does not open toward that direction");
  for (const b of c.blocked_by) reasons.push(`passes through ${b.instance} (${n(b.swept_mm3)} mm³)`);
  return `${who} inserted along ${c.direction}, ${where}: did not pass, ${reasons.join("; ")}`;
}

/** Free space and support for one object check. Never says "supported" for `support: none`. */
export function objectSupportText(c: ObjectFitCheck): string {
  const s = c.support_result;
  if ("support" in s) return `Support: not checked (${s.reason}).`;
  if (s.status === "verified") {
    return `Support: a flat face lies under the bottom face, gap ${n(s.g_min_mm ?? 0)} mm, contact ${n(s.support_area_mm2)} mm² ` +
      `(a gap up to ${n(s.seat_tolerance_mm)} mm counts, provisional).`;
  }
  return s.g_min_mm === null
    ? "Support: no flat face under the bottom face."
    : `Support: did not pass, nearest face ${n(s.g_min_mm)} mm away (limit ${n(s.seat_tolerance_mm)} mm).`;
}

export function freeSpaceText(c: ObjectFitCheck): string {
  if (c.free_space.status === "verified") {
    return `Free space: no piece overlaps the box or its ${n(c.clearance_mm)} mm clearance (${c.clearance_basis}).`;
  }
  // the server's findings name exactly the offending pieces; volumes below its threshold are not failures
  const hits = c.findings.filter((f) => f.code === "OBJECT_COLLIDES" || f.code === "OBJECT_CLEARANCE_SHORT").map((f) => {
    const who = typeof f.data.instance === "string" ? f.data.instance : "a piece";
    const v = f.measured === null ? "" : ` (${n(f.measured)} mm³)`;
    return f.code === "OBJECT_COLLIDES" ? `${who} overlaps the box${v}` : `${who} is inside the clearance${v}`;
  });
  return `Free space: did not pass, ${hits.join("; ") || "see the findings"}.`;
}
