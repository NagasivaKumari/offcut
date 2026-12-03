import { describe, expect, it } from "vitest";
import { convertInterimProject, convertInterimScrap, readEnvelope } from "./interimMigration";

const interimScrap = {
  id: "0b8f0a1e-5c1d-4c55-9a0e-6c2f7f6d9a10",
  code: "SCR-001",
  name: "Shoebox lid",
  category: "Corrugated cardboard",
  materialType: "",
  lengthMm: 300,
  widthMm: 250,
  thicknessMm: null,
  quantity: 2,
  usedQuantity: 1,
  condition: "poor",
  description: "Lid of a shoebox",
  notes: "",
  image: null,
  createdAt: "2026-11-28T21:00:00.000Z",
  updatedAt: "2026-11-28T21:00:00.000Z",
};

describe("readEnvelope", () => {
  it("reads version-1 envelopes and ignores anything else", () => {
    expect(readEnvelope(JSON.stringify({ version: 1, data: [1, 2] }))).toEqual([1, 2]);
    expect(readEnvelope(JSON.stringify({ version: 2, data: [1] }))).toEqual([]);
    expect(readEnvelope("{oops")).toEqual([]);
    expect(readEnvelope(null)).toEqual([]);
  });
});

describe("convertInterimScrap", () => {
  it("maps every field without inventing measurements", () => {
    const r = convertInterimScrap(interimScrap, "SCR-NEW234");
    expect(r).toMatchObject({
      id: "SCR-NEW234",
      name: "Shoebox lid",
      category: "corrugated_cardboard",
      material_type: "Unspecified",
      length_mm: 300,
      width_mm: 250,
      thickness_mm: null,
      quantity: 2,
      used_quantity: 1,
      condition: "damaged",
      description: "Lid of a shoebox",
      origin: "interim_migration",
      created_at: interimScrap.createdAt,
    });
    expect(r?.notes).toContain("was SCR-001");
  });

  it.each([
    ["unknown category", { ...interimScrap, category: "Steel" }],
    ["negative length", { ...interimScrap, lengthMm: -1 }],
    ["missing dates", { ...interimScrap, createdAt: undefined }],
    ["not an object", "x"],
  ])("skips a record with %s", (_l, raw) => {
    expect(convertInterimScrap(raw, "SCR-NEW234")).toBeNull();
  });
});

describe("convertInterimProject", () => {
  const project = {
    id: "p-old", name: "Desk stand", notes: "", designId: "phone_stand",
    scrapIds: [interimScrap.id, "gone"],
    settings: { clearance_mm: 3, edge_margin_mm: 5, rotations: [0, 90, 180, 270] },
    check: { anything: "old contract" },
    fabricationStartedAt: null, completedAt: null, consumed: [],
    history: [{ at: interimScrap.createdAt, text: "Project created" }],
    createdAt: interimScrap.createdAt, updatedAt: interimScrap.updatedAt,
  };

  it("remaps scrap IDs and the design ID, drops the old check and records the import", () => {
    const idMap = new Map([[interimScrap.id, "SCR-NEW234"]]);
    const r = convertInterimProject(project, idMap, "2026-11-29T00:00:00.000Z");
    expect(r?.design_id).toBe("phone-stand");
    expect(r?.scrap_ids).toEqual(["SCR-NEW234"]);
    expect(r?.check).toBeNull();
    expect(r?.history.at(-1)?.text).toMatch(/re-check/);
  });
});
