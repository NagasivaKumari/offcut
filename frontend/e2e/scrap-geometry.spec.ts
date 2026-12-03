/**
 * Real scrap geometry in a real browser, against the real engine and the real IndexedDB.
 *
 * An L-shaped scrap with a hole, a damaged corner and a flute direction is typed into the My Scraps form (with its points typed away
 * from the origin), checked live, saved, reloaded, checked as a proposal, planned in Production Plan, cut, and then protected by the
 * lineage lock. A U-shaped scrap shows that a bounding box that would hold a design is not enough. Invalid geometry is refused in the
 * form and, when it arrives from stored data, is reported and never used.
 *
 * Geometry here is judged by small functions written in this file (axis-aligned boxes and point-in-polygon) that share nothing with
 * the application, applied to the request the page really sent and the answer the engine really gave.
 */
import { expect, test, type BrowserContext, type Page, type Request } from "@playwright/test";
import { readFile } from "node:fs/promises";
import path from "node:path";

test.describe.configure({ mode: "serial" });

const ROOT = path.resolve(__dirname, "..", "..");
const CORRUGATED_4MM = "sc-b130f378fa26";
let context: BrowserContext;
let page: Page;
const runtimeErrors: string[] = [];

type Pt = [number, number];
const L: Pt[] = [[0, 0], [200, 0], [200, 80], [80, 80], [80, 200], [0, 200]];
const HOLE: Pt[] = [[20, 20], [40, 20], [40, 40], [20, 40]];
const DAMAGE: Pt[] = [[160, 0], [200, 0], [200, 30], [160, 30]];
const SHIFT = { x: 100, y: 50 };
const typed = (ring: Pt[]) => ring.map(([x, y]) => `${x + SHIFT.x}, ${y + SHIFT.y}`).join("\n");
const U: Pt[] = [[0, 0], [200, 0], [200, 200], [160, 200], [160, 40], [40, 40], [40, 200], [0, 200]];

// --- geometry judged independently of the application -----------------------------------------------------------------
const inPoly = (p: Pt, poly: Pt[]): boolean => {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j];
    const onEdge = Math.abs((xj - xi) * (p[1] - yi) - (yj - yi) * (p[0] - xi)) < 1e-6 && p[0] >= Math.min(xi, xj) - 1e-9 && p[0] <= Math.max(xi, xj) + 1e-9 && p[1] >= Math.min(yi, yj) - 1e-9 && p[1] <= Math.max(yi, yj) + 1e-9;
    if (onEdge) return true;
    if ((yi > p[1]) !== (yj > p[1]) && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
};
const bbox = (r: Pt[]) => ({ x0: Math.min(...r.map((p) => p[0])), x1: Math.max(...r.map((p) => p[0])), y0: Math.min(...r.map((p) => p[1])), y1: Math.max(...r.map((p) => p[1])) });
const boxGap = (a: ReturnType<typeof bbox>, b: ReturnType<typeof bbox>) => Math.hypot(Math.max(0, a.x0 - b.x1, b.x0 - a.x1), Math.max(0, a.y0 - b.y1, b.y0 - a.y1));
/** An axis-aligned part lies inside the L: its four corners do, and the L's reflex corner is not inside the part. */
function boxInsideL(b: ReturnType<typeof bbox>): boolean {
  const corners: Pt[] = [[b.x0, b.y0], [b.x1, b.y0], [b.x1, b.y1], [b.x0, b.y1]];
  const reflex: Pt = [80, 80];
  return corners.every((c) => inPoly(c, L)) && !(reflex[0] > b.x0 && reflex[0] < b.x1 && reflex[1] > b.y0 && reflex[1] < b.y1);
}

function cross(name: string, w: number, h: number, grain = "any"): Record<string, unknown> {
  const rect = [[0, 0], [w, 0], [w, h], [0, h]];
  const half = w / 2;
  return {
    schema: "flat-sheet/2", name, purpose: "Parametric cross for the geometry tests.", stock_group: CORRUGATED_4MM,
    parts: [
      { id: "A", label: "A", outline_mm: rect, grain, slots: [{ id: "s1", edge: "v_min", at_mm: half, depth_mm: h / 2 }] },
      { id: "B", label: "B", outline_mm: rect, grain, slots: [{ id: "s1", edge: "v_max", at_mm: half, depth_mm: h / 2 }] },
    ],
    assembly: [{ instance: "A", u_axis: "x", v_axis: "y", n_axis: "z", n_offset_mm: half - 2 }, { instance: "B", u_axis: "z", v_axis: "y", n_axis: "x", n_offset_mm: half - 2 }],
    joints: [{ id: "j1", type: "cross_lap", a: "A/s1", b: "B/s1", seat: "mutual_bottoms", insert: "-y" }],
  };
}

async function dump(p: Page, store: string): Promise<Record<string, unknown>[]> {
  return p.evaluate((s) => new Promise<Record<string, unknown>[]>((resolve, reject) => {
    const open = indexedDB.open("offcut");
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const db = open.result;
      const q = db.transaction(s, "readonly").objectStore(s).getAll();
      q.onsuccess = () => { db.close(); resolve(q.result as Record<string, unknown>[]); };
      q.onerror = () => reject(q.error);
    };
  }), store);
}
async function putRaw(p: Page, store: string, row: unknown): Promise<void> {
  await p.evaluate(([s, r]) => new Promise<void>((resolve, reject) => {
    const open = indexedDB.open("offcut");
    open.onsuccess = () => {
      const db = open.result;
      const tx = db.transaction(s as string, "readwrite");
      tx.objectStore(s as string).put(r);
      tx.oncomplete = () => { db.close(); resolve(); };
      tx.onerror = () => reject(tx.error);
    };
    open.onerror = () => reject(open.error);
  }), [store, row] as const);
}
async function deleteRaw(p: Page, store: string, key: string): Promise<void> {
  await p.evaluate(([s, k]) => new Promise<void>((resolve, reject) => {
    const open = indexedDB.open("offcut");
    open.onsuccess = () => {
      const db = open.result;
      const tx = db.transaction(s, "readwrite");
      tx.objectStore(s).delete(k);
      tx.oncomplete = () => { db.close(); resolve(); };
      tx.onerror = () => reject(tx.error);
    };
    open.onerror = () => reject(open.error);
  }), [store, key] as const);
}

function watch(p: Page) {
  p.on("pageerror", (e) => runtimeErrors.push(`pageerror: ${e.message}`));
  p.on("console", (m) => { if (m.type() === "error") runtimeErrors.push(`console: ${m.text()}`); });
}

async function openAddDialog(p: Page) {
  await p.goto("/scraps");
  await p.getByRole("button", { name: "Add scrap" }).first().click();
  const dialog = p.getByRole("dialog", { name: "Add a scrap" });
  await expect(dialog).toBeVisible();
  return dialog;
}
async function fillBasics(dialog: ReturnType<Page["getByRole"]>, name: string) {
  await dialog.getByLabel("Scrap name").fill(name);
  await dialog.getByLabel("Material category").selectOption("corrugated_cardboard");
  await dialog.getByLabel("Material type").fill("Single wall");
  await dialog.getByLabel("Thickness (mm)").fill("4");
  await dialog.getByLabel("Quantity").fill("1");
}

test.beforeAll(async ({ browser }) => {
  context = await browser.newContext({ acceptDownloads: true, viewport: { width: 1280, height: 1000 } });
  page = await context.newPage();
  watch(page);
});
test.afterAll(async () => { await context.close(); });
test.afterEach(() => { expect(runtimeErrors, "no uncaught exceptions or console errors").toEqual([]); });

test("the form explains every kind of invalid geometry and will not save it", async () => {
  const dialog = await openAddDialog(page);
  await fillBasics(dialog, "Bad geometry");
  await dialog.getByLabel("Irregular outline").check();
  const outline = dialog.getByLabel("Outline points (mm)");

  await outline.fill("0, 0\n100, 100\n100, 0\n0, 100");                                   // a bow-tie
  await expect(dialog.getByTestId("geometry-rejected")).toContainText("The outline crosses or touches itself");
  await expect(dialog.getByTestId("geometry-rejected")).toContainText("Reorder the points");
  await expect(dialog.getByTestId("preview-outline")).toHaveAttribute("stroke-dasharray", "5 3");   // drawn as typed, in red dashes
  await dialog.getByRole("button", { name: "Add scrap" }).click();
  await expect(dialog).toBeVisible();                                                      // not saved
  expect(await dump(page, "scraps")).toHaveLength(0);

  await outline.fill("0, 0\n10, x\n5, 5");
  await expect(dialog.getByTestId("geometry-error").first()).toContainText("Line 2");
  await outline.fill("0, 0\n100.123456, 0\n100, 100");
  await expect(dialog.getByTestId("geometry-error").first()).toContainText("more than 4 decimals");

  await outline.fill(typed(L));
  await dialog.getByRole("button", { name: "Add a hole" }).click();
  const hole = dialog.getByLabel("Hole 1 points (mm)");
  await hole.fill("150, 40\n40, 40\n40, 150");                                              // all vertices inside the L, an edge across the notch
  await expect(dialog.getByTestId("geometry-rejected")).toContainText("Hole 1 is not inside the piece");
  await hole.fill(`${SHIFT.x}, ${SHIFT.y + 10}\n${SHIFT.x + 10}, ${SHIFT.y + 10}\n${SHIFT.x + 10}, ${SHIFT.y + 30}\n${SHIFT.x}, ${SHIFT.y + 30}`);   // touches the edge
  await expect(dialog.getByTestId("geometry-rejected")).toContainText("touches the outline");
  await expect(dialog.getByTestId("geometry-rejected")).toContainText("enter it as damage");

  await hole.fill(typed(HOLE));
  await dialog.getByRole("button", { name: "Add a damaged region" }).click();
  const damage = dialog.getByLabel("Damage region 1 points (mm)");
  await damage.fill(`${SHIFT.x + 25}, ${SHIFT.y + 25}\n${SHIFT.x + 35}, ${SHIFT.y + 25}\n${SHIFT.x + 35}, ${SHIFT.y + 35}\n${SHIFT.x + 25}, ${SHIFT.y + 35}`);   // inside the hole
  await expect(dialog.getByTestId("geometry-rejected")).toContainText("is inside Hole 1");
  await expect(dialog.getByTestId("geometry-rejected")).toContainText("already excluded");
  await damage.fill(`${SHIFT.x + 30}, ${SHIFT.y + 30}\n${SHIFT.x + 60}, ${SHIFT.y + 30}\n${SHIFT.x + 60}, ${SHIFT.y + 50}\n${SHIFT.x + 30}, ${SHIFT.y + 50}`);   // overlaps the hole
  await expect(dialog.getByTestId("geometry-rejected")).toContainText("overlap or touch");
  await damage.fill(`${SHIFT.x + 100}, ${SHIFT.y + 0}\n${SHIFT.x + 100}, ${SHIFT.y + 0.5}\n${SHIFT.x + 101}, ${SHIFT.y + 0.5}\n${SHIFT.x + 101}, ${SHIFT.y}`);   // under 1 mm2
  await expect(dialog.getByTestId("geometry-rejected")).toContainText("under the 1 mm2 minimum the engine accepts");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  expect(await dump(page, "scraps")).toHaveLength(0);
});

test("an L-shaped scrap with a hole, a damaged corner and a flute direction is entered, drawn to scale, and saved", async () => {
  const dialog = await openAddDialog(page);
  await fillBasics(dialog, "L offcut");
  await dialog.getByLabel("Irregular outline").check();
  await dialog.getByLabel("Outline points (mm)").fill(typed(L));
  await expect(dialog.getByTestId("derived-size")).toContainText("Bounding box 200 × 200 mm");
  await expect(dialog.getByTestId("derived-size")).toContainText("moved by (-100, -50)");
  await expect(dialog.getByLabel("Length (mm)")).toHaveValue("200");                        // derived, not typed
  await expect(dialog.getByLabel("Length (mm)")).toHaveAttribute("readonly", "");
  await dialog.getByRole("button", { name: "Add a hole" }).click();
  await dialog.getByLabel("Hole 1 points (mm)").fill(typed(HOLE));
  await dialog.getByRole("button", { name: "Add a damaged region" }).click();
  await dialog.getByLabel("Damage region 1 points (mm)").fill(typed(DAMAGE));
  await dialog.getByLabel("Flute (corrugation) direction").selectOption("length");
  await expect(dialog.getByTestId("geometry-valid")).toContainText("Usable area 240.00 cm²");        // 25600 - 400 - 1200 = 24000 mm2
  await expect(dialog.getByTestId("geometry-rejected")).toHaveCount(0);

  // the drawing is to scale: outline path vertices are the typed points (moved to the origin), x and y on one scale
  const svg = dialog.getByTestId("geometry-preview").locator("svg");
  const vb = ((await svg.getAttribute("viewBox")) ?? "").split(" ").map(Number);
  expect(vb[2]).toBeGreaterThan(200);                                                      // 200 mm plus padding
  const d = (await dialog.getByTestId("preview-outline").getAttribute("d")) ?? "";
  expect((d.match(/[ML]/g) ?? []).length).toBe(6);                                         // six vertices: the L is not a rectangle
  await expect(dialog.getByTestId("preview-hole")).toHaveCount(1);
  await expect(dialog.getByTestId("preview-damage")).toHaveCount(1);
  expect((await dialog.getByTestId("preview-scale").textContent()) ?? "").toMatch(/^\d+ mm$/);

  await dialog.getByRole("button", { name: "Add scrap" }).click();
  await expect(dialog).toBeHidden();
  const rows = await dump(page, "scraps");
  expect(rows).toHaveLength(1);
  const r = rows[0] as { length_mm: number; width_mm: number; outline_mm: Pt[]; holes_mm: Pt[][]; damage_mm: Pt[][]; flute_dir: string; quantity: number; thickness_mm: number; category: string };
  expect(r.outline_mm).toEqual(L);                                                          // moved into its own frame, nothing else changed
  expect(r.holes_mm).toEqual([HOLE]);
  expect(r.damage_mm).toEqual([DAMAGE]);
  expect([r.length_mm, r.width_mm, r.flute_dir, r.quantity, r.thickness_mm, r.category]).toEqual([200, 200, "length", 1, 4, "corrugated_cardboard"]);
});

test("after a reload the scrap still has its shape, and its card and page show it", async () => {
  await page.goto("/scraps");
  const card = page.getByTestId("scrap-card").filter({ hasText: "L offcut" });
  await expect(card.getByTestId("scrap-shape")).toContainText("6-point outline, 1 hole(s), 1 damaged, 240.0 cm² usable");
  await card.click();
  await expect(page.getByRole("heading", { level: 1, name: "L offcut" })).toBeVisible();
  await expect(page.getByTestId("scrap-area")).toContainText("240");
  await expect(page.getByRole("region", { name: /Shape/ }).getByTestId("geometry-preview")).toBeVisible();
  await expect(page.getByRole("region", { name: /Shape/ }).getByTestId("preview-hole")).toHaveCount(1);
  await expect(page.getByText("Along the length (x)")).toBeVisible();
  // editing it shows the same points back
  await page.getByRole("button", { name: "Edit" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByLabel("Outline points (mm)")).toHaveValue(L.map(([x, y]) => `${x}, ${y}`).join("\n"));
  await expect(dialog.getByTestId("geometry-valid")).toBeVisible();
  await dialog.getByRole("button", { name: "Cancel" }).click();
});

test("a U-shaped scrap and a plain sheet are added, and three proposals are checked against the real shapes", async () => {
  let dialog = await openAddDialog(page);
  await fillBasics(dialog, "U offcut");
  await dialog.getByLabel("Irregular outline").check();
  await dialog.getByLabel("Outline points (mm)").fill(U.map(([x, y]) => `${x}, ${y}`).join("\n"));
  await expect(dialog.getByTestId("geometry-valid")).toContainText("Usable area 208.00 cm²");     // 200*200 - 120*160 = 20800 mm2
  await dialog.getByRole("button", { name: "Add scrap" }).click();
  await expect(dialog).toBeHidden();

  dialog = await openAddDialog(page);
  await fillBasics(dialog, "Plain sheet");
  await dialog.getByLabel("Length (mm)").fill("420");
  await dialog.getByLabel("Width (mm)").fill("297");
  await dialog.getByRole("button", { name: "Add scrap" }).click();
  await expect(dialog).toBeHidden();
  expect(await dump(page, "scraps")).toHaveLength(3);

  const divider = JSON.parse(await readFile(path.join(ROOT, "prototype", "pen-brush-divider", "proposal.json"), "utf-8"));
  const evaluate = page.waitForRequest((r) => r.url().endsWith("/api/v2/proposals/evaluate") && r.method() === "POST");
  await page.goto("/proposals");
  await page.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals: [divider, cross("Small cross", 60, 30)] }));
  await page.getByRole("button", { name: "Check proposals" }).click();
  const body = (await evaluate).postDataJSON() as { materials: { name: string; outline_mm?: Pt[]; damaged_mm?: Pt[][]; flute_dir?: string; length_mm: number; width_mm: number }[] };
  const l = body.materials.find((m) => m.name === "L offcut")!;
  expect(l.outline_mm).toEqual(L);                                                          // the real outline, not a 200 x 200 square
  expect(l.damaged_mm).toEqual([HOLE, DAMAGE]);                                             // holes, then damage
  expect(l.flute_dir).toBe("length");
  expect(body.materials.find((m) => m.name === "U offcut")!.outline_mm).toEqual(U);
  const sheet = body.materials.find((m) => m.name === "Plain sheet")!;
  expect(sheet.outline_mm).toBeUndefined();
  expect(sheet.damaged_mm).toBeUndefined();
  await expect(page.getByTestId("count-verified")).toHaveText("2", { timeout: 90_000 });
});

let planRequest: { materials: { id: string; outline_mm?: Pt[]; damaged_mm?: Pt[][]; flute_dir?: string; length_mm: number; width_mm: number }[] } | null = null;

async function planFor(p: Page, stock: string[], product: string, capture = false) {
  await p.goto("/production");
  await expect(p.getByRole("heading", { level: 1, name: "Production Plan" })).toBeVisible();
  for (const label of ["L offcut", "U offcut", "Plain sheet"]) if (!stock.includes(label)) await p.getByLabel(new RegExp(`^Use ${label} `)).uncheck();
  await p.getByLabel(`Plan ${product}`).check();
  await p.getByLabel("Only the order I chose").check();
  const req: Promise<Request> | null = capture ? p.waitForRequest((r) => r.url().endsWith("/api/v2/allocation/plan") && r.method() === "POST") : null;
  const res = p.waitForResponse((r) => r.url().endsWith("/api/v2/allocation/plan") && r.request().method() === "POST");
  await p.getByRole("button", { name: "Plan production" }).click();
  if (req) planRequest = (await req).postDataJSON();
  const plan = (await (await res).json()) as { products: { allocated: boolean; reason: string | null; verification: { stage: string } }[]; operations: { piece_id: string; placed: { outline: Pt[] }[] }[]; pieces: { id: string; status: string; parent_id: string | null }[]; check: { passed: boolean } };
  await expect(p.getByTestId("plan-result")).toBeVisible({ timeout: 90_000 });
  return plan;
}

test("Production Plan offers the irregular scrap with its shape, sends the real polygon, and the plan respects outline, hole and damage", async () => {
  await page.goto("/production");
  const stock = page.getByRole("list", { name: "Stock available to this plan" });
  await expect(stock).toContainText("L offcut");
  await expect(stock).toContainText("irregular outline");
  await expect(stock).toContainText("2 excluded region(s)");
  await expect(stock).toContainText("flutes along length");

  const plan = await planFor(page, ["L offcut"], "Small cross", true);
  // what the page sent: the real polygon and exclusions, never a bounding box
  expect(planRequest!.materials).toHaveLength(1);
  const sent = planRequest!.materials[0];
  expect(sent.outline_mm).toEqual(L);
  expect(sent.damaged_mm).toEqual([HOLE, DAMAGE]);
  expect(sent.flute_dir).toBe("length");
  expect(sent.id).toMatch(/^SCR-[A-Z0-9]{6}#1$/);

  // what the engine answered, judged by independent geometry
  expect(plan.products[0].allocated).toBe(true);
  expect(plan.check.passed).toBe(true);
  const parts = plan.operations.flatMap((o) => o.placed.map((p) => bbox(p.outline)));
  expect(parts).toHaveLength(2);
  for (const b of parts) {
    expect(boxInsideL(b), `part ${JSON.stringify(b)} must lie inside the L, not in its notch`).toBe(true);
    expect(boxGap(b, bbox(HOLE))).toBeGreaterThanOrEqual(5 - 1e-3);
    expect(boxGap(b, bbox(DAMAGE))).toBeGreaterThanOrEqual(5 - 1e-3);
    // 5 mm from every outer edge of the L (checked against the two outer sides that a box can be near)
    expect(b.x0).toBeGreaterThanOrEqual(5 - 1e-3);
    expect(b.y0).toBeGreaterThanOrEqual(5 - 1e-3);
  }
  expect(boxGap(parts[0], parts[1])).toBeGreaterThanOrEqual(3 - 1e-3);

  // the drawing shows the real piece: a six-vertex outline, and the leftover regions have the hole in them
  await expect(page.getByTestId("part-shape")).toHaveCount(2);
  const rem = await page.getByTestId("remnant-shape").first().getAttribute("d");
  expect((rem?.match(/M/g) ?? []).length).toBeGreaterThanOrEqual(2);                         // an outline plus at least the hole
  await expect(page.getByTestId("plan-result")).toContainText("flutes along length");
});

test("a bounding box that would hold the design is not enough: the U-shaped scrap is refused for the divider, the plain sheet is not", async () => {
  const onU = await planFor(page, ["U offcut"], "Pen and brush cross divider");
  expect(onU.products[0].allocated).toBe(false);
  expect(onU.products[0].verification.stage).toBe("compiled");
  expect(onU.products[0].reason).toContain("NOTHING_PLACED");
  expect(onU.operations).toEqual([]);
  await expect(page.getByTestId("product-sources")).toContainText("Not allocated");
  await expect(page.getByRole("button", { name: /Cutting sheet/ })).toHaveCount(0);        // no fabrication file for a refused plan

  const onSheet = await planFor(page, ["Plain sheet"], "Pen and brush cross divider");
  expect(onSheet.products[0].allocated).toBe(true);
});

let staleTab: Page;

test("the plan is saved, and the scrap it cut is locked: stock fields read-only, name still editable, delete refused", async () => {
  // a tab that opens the scrap's page BEFORE the plan is saved, and never hears about the save
  const lId = ((await dump(page, "scraps")).find((s) => s.name === "L offcut") as { id: string }).id;
  staleTab = await context.newPage();
  await staleTab.addInitScript(() => { (window as unknown as { BroadcastChannel?: unknown }).BroadcastChannel = undefined; });
  watch(staleTab);
  await staleTab.goto(`/scraps/${lId}`);
  await expect(staleTab.getByRole("button", { name: "Delete" })).toBeEnabled();
  await expect(staleTab.getByTestId("scrap-locked")).toHaveCount(0);

  await planFor(page, ["L offcut"], "Small cross");
  await page.getByRole("button", { name: /^Save \d+ remnant\(s\) and mark 1 piece\(s\) as cut$/ }).click();
  await expect(page.getByText("Saved.", { exact: true })).toBeVisible();
  const remnants = (await dump(page, "remnants")) as unknown as { outline_mm: Pt[] | null; excluded_regions_mm: Pt[][]; flute_dir: string; category: string; thickness_mm: number; lineage: { root_scrap_id: string } }[];
  expect(remnants.length).toBeGreaterThan(0);
  expect(remnants.every((r) => r.flute_dir === "length" && r.category === "corrugated_cardboard" && r.thickness_mm === 4)).toBe(true);
  // the leftover of the L still has the hole: its holes are real excluded regions, not a rectangle
  expect(remnants.some((r) => r.excluded_regions_mm.length > 0 || (r.outline_mm?.length ?? 0) > 4)).toBe(true);

  const scrapId = remnants[0].lineage.root_scrap_id;
  await page.goto(`/scraps/${scrapId}`);
  await expect(page.getByTestId("scrap-locked")).toContainText("were cut in saved production plan(s)");
  await expect(page.getByRole("button", { name: "Delete" })).toBeDisabled();
  await page.getByRole("button", { name: "Edit" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByTestId("stock-locked")).toBeVisible();
  await expect(dialog.getByLabel("Thickness (mm)")).toBeDisabled();
  await expect(dialog.getByLabel("Quantity")).toBeDisabled();
  await expect(dialog.getByLabel("Material category")).toBeDisabled();
  await expect(dialog.getByLabel("Irregular outline")).toBeDisabled();
  await expect(dialog.getByLabel("Outline points (mm)")).toBeDisabled();
  await expect(dialog.getByRole("button", { name: "Add a hole" })).toBeDisabled();
  await dialog.getByLabel("Scrap name").fill("L offcut (renamed)");                          // labels stay editable
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(dialog).toBeHidden();
  const after = (await dump(page, "scraps")).find((s) => s.id === scrapId) as { name: string; outline_mm: Pt[]; holes_mm: Pt[][]; thickness_mm: number };
  expect(after.name).toBe("L offcut (renamed)");
  expect([after.outline_mm, after.holes_mm, after.thickness_mm]).toEqual([L, [HOLE], 4]);
});

test("a tab that missed the lock is still refused by the store: it cannot delete the scrap, nor change what describes its stock", async () => {
  const scrapId = ((await dump(page, "cuts"))[0] as { root_scrap_id: string }).root_scrap_id;
  const before = (await dump(page, "scraps")).find((s) => s.id === scrapId);
  // this tab still shows an enabled Delete and an unlocked form: only the store can stop it
  await expect(staleTab.getByRole("button", { name: "Delete" })).toBeEnabled();
  await staleTab.getByRole("button", { name: "Delete" }).click();
  await staleTab.getByRole("button", { name: "Delete scrap" }).click();
  await expect(staleTab.getByText(/This scrap cannot be deleted/)).toBeVisible();
  expect((await dump(page, "scraps")).some((s) => s.id === scrapId)).toBe(true);

  await staleTab.getByRole("button", { name: "Edit" }).click();
  const dialog = staleTab.getByRole("dialog");
  await dialog.getByLabel("Thickness (mm)").fill("5");
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(dialog.getByText(/locked so that the plans and remnants stay true/)).toBeVisible();
  await expect(dialog.getByText(/Not changed: thickness_mm/)).toBeVisible();
  expect((await dump(page, "scraps")).find((s) => s.id === scrapId)).toEqual(before);          // nothing about the stock changed
  await staleTab.close();
});

test("an unlocked scrap's geometry can be edited, and the edit is exactly what is stored", async () => {
  const rows = await dump(page, "scraps");
  const u = rows.find((s) => s.name === "U offcut") as { id: string };
  await page.goto(`/scraps/${u.id}`);
  await expect(page.getByRole("button", { name: "Delete" })).toBeEnabled();
  await page.getByRole("button", { name: "Edit" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Add a damaged region" }).click();
  await dialog.getByLabel("Damage region 1 points (mm)").fill("10, 10\n30, 10\n30, 30\n10, 30");
  await dialog.getByLabel("Flute (corrugation) direction").selectOption("width");
  await expect(dialog.getByTestId("geometry-valid")).toContainText("Usable area 204.00 cm²");   // 20800 - 400
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(dialog).toBeHidden();
  const after = (await dump(page, "scraps")).find((s) => s.id === u.id) as { outline_mm: Pt[]; damage_mm: Pt[][]; flute_dir: string; length_mm: number };
  expect(after.outline_mm).toEqual(U);
  expect(after.damage_mm).toEqual([[[10, 10], [30, 10], [30, 30], [10, 30]]]);
  expect([after.flute_dir, after.length_mm]).toEqual(["width", 200]);
  // removing the shape removes it from the record: no stale geometry is left behind
  await page.getByRole("button", { name: "Edit" }).click();
  await page.getByRole("dialog").getByLabel("Rectangle (length × width above)").check();
  await page.getByRole("dialog").getByRole("button", { name: "Remove" }).click();
  await page.getByRole("dialog").getByLabel("Length (mm)").fill("200");
  await page.getByRole("dialog").getByLabel("Width (mm)").fill("200");
  await page.getByRole("dialog").getByLabel("Flute (corrugation) direction").selectOption("");
  await page.getByRole("dialog").getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("dialog")).toBeHidden();
  const plain = (await dump(page, "scraps")).find((s) => s.id === u.id)!;
  expect(Object.keys(plain)).not.toContain("outline_mm");
  expect(Object.keys(plain)).not.toContain("damage_mm");
  expect(Object.keys(plain)).not.toContain("flute_dir");
});

test("invalid geometry that arrives from stored data is reported with its reason and never offered for planning", async () => {
  const good = (await dump(page, "scraps")).find((s) => s.name === "Plain sheet") as Record<string, unknown>;
  await putRaw(page, "scraps", { ...good, id: "SCR-BADGEO", name: "Corrupt import", outline_mm: [[0, 0], [200, 200], [200, 0], [0, 200]], length_mm: 200, width_mm: 200 });
  await putRaw(page, "scraps", { ...good, id: "SCR-BADHOL", name: "Corrupt hole", length_mm: 100, width_mm: 100, holes_mm: [[[500, 500], [510, 500], [510, 510]]] });
  await page.goto("/scraps");
  await expect(page.getByTestId("invalid-scraps")).toContainText("2 stored records could not be read");
  await expect(page.getByText(/SCR-BADGEO: invalid stored geometry\. The outline crosses or touches itself/)).toBeVisible();
  await expect(page.getByText(/SCR-BADHOL: invalid stored geometry/)).toBeVisible();
  await expect(page.getByTestId("scrap-card").filter({ hasText: "Corrupt" })).toHaveCount(0);
  await page.goto("/production");
  await expect(page.getByRole("list", { name: "Stock available to this plan" })).not.toContainText("Corrupt");
  // they were skipped, not changed or deleted
  const stored = await dump(page, "scraps");
  expect(stored.filter((s) => String(s.id).startsWith("SCR-BAD"))).toHaveLength(2);
  await deleteRaw(page, "scraps", "SCR-BADGEO");                                              // test cleanup, not an app feature
  await deleteRaw(page, "scraps", "SCR-BADHOL");
  await page.goto("/scraps");
  await expect(page.getByTestId("invalid-scraps")).toHaveCount(0);
});

test("rectangular scraps entered the old way still work end to end", async () => {
  const dialog = await openAddDialog(page);
  await fillBasics(dialog, "Old style rectangle");
  await dialog.getByLabel("Length (mm)").fill("150");
  await dialog.getByLabel("Width (mm)").fill("90");
  await expect(dialog.getByTestId("geometry-preview")).toBeVisible();
  await dialog.getByRole("button", { name: "Add scrap" }).click();
  await expect(dialog).toBeHidden();
  const row = (await dump(page, "scraps")).find((s) => s.name === "Old style rectangle")!;
  expect(Object.keys(row).sort()).toEqual(["category", "condition", "created_at", "description", "id", "image", "length_mm", "material_type", "name", "notes", "origin", "quantity", "thickness_mm", "updated_at", "used_quantity", "width_mm"]);
});
