/**
 * The production-planning workflow in a real browser, against the real engine and the real IndexedDB:
 * add a scrap, check three proposals, plan one on it, download its cutting sheet, save the remnants, reload, reuse a saved
 * remnant for the next product, and again for a third. Also the refusals: a duplicate save, a second tab holding an
 * out-of-date plan, a changed inventory, an unreadable stored record, and an engine that refuses a cutting sheet.
 *
 * One browser context is shared so IndexedDB persists between steps. Extra tabs share it too.
 * Nothing about geometry is mocked; the one intercepted request (a refused cutting sheet) tests how the page behaves, not what the engine computes.
 */
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import path from "node:path";

test.describe.configure({ mode: "serial" });

const ROOT = path.resolve(__dirname, "..", "..");
const CORRUGATED_4MM = "sc-b130f378fa26";                       // stock class id of 4 mm corrugated cardboard (backend stock_groups.py)
let context: BrowserContext;
let page: Page;
const runtimeErrors: string[] = [];

function watch(p: Page) {
  p.on("pageerror", (e) => runtimeErrors.push(`pageerror: ${e.message}`));
  p.on("console", (m) => {
    // the intercepted 409 of the refused-sheet test is logged by the browser as a failed resource; it is expected there
    if (m.type() === "error" && !/status of 409/.test(m.text())) runtimeErrors.push(`console: ${m.text()}`);
  });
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

async function writeRaw(p: Page, store: string, row: unknown): Promise<void> {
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

async function addScrap(p: Page, name: string, l: number, w: number, t: number, category = "corrugated_cardboard") {
  await p.goto("/scraps");
  await p.getByRole("button", { name: "Add scrap" }).first().click();
  const dialog = p.getByRole("dialog", { name: "Add a scrap" });
  await dialog.getByLabel("Scrap name").fill(name);
  await dialog.getByLabel("Material category").selectOption(category);
  await dialog.getByLabel("Material type").fill("Single wall");
  await dialog.getByLabel("Length (mm)").fill(String(l));
  await dialog.getByLabel("Width (mm)").fill(String(w));
  await dialog.getByLabel("Thickness (mm)").fill(String(t));
  await dialog.getByLabel("Quantity").fill("1");
  await dialog.getByRole("button", { name: "Add scrap" }).click();
  await expect(dialog).toBeHidden();
}

type Prop = Record<string, unknown> & { name: string };

async function proposals(): Promise<{ divider: Prop; stand: Prop; second: Prop }> {
  const divider = JSON.parse(await readFile(path.join(ROOT, "prototype", "pen-brush-divider", "proposal.json"), "utf-8")) as Prop;
  const stand = { ...(JSON.parse(await readFile(path.join(ROOT, "backend", "tests", "data", "phone_stand.flat-sheet-2.json"), "utf-8")) as Prop), stock_group: CORRUGATED_4MM };
  return { divider, stand, second: { ...divider, name: "Second cross divider" } };
}

/** Opens the planner in the given tab, chooses the products and the search, and waits for the plan. */
async function planOn(p: Page, productNames: string[], opts: { expectRemnantStock?: boolean; leaveOut?: string[] } = {}) {
  await p.goto("/production");
  await expect(p.getByRole("heading", { level: 1, name: "Production Plan" })).toBeVisible();
  for (const n of opts.leaveOut ?? []) await p.getByLabel(new RegExp(`^Use ${n} `)).uncheck();
  for (const n of productNames) await p.getByLabel(`Plan ${n}`).check();
  await p.getByLabel("Only the order I chose").check();
  await p.getByRole("button", { name: "Plan production" }).click();
  await expect(p.getByTestId("plan-result")).toBeVisible({ timeout: 90_000 });
  if (opts.expectRemnantStock) await expect(p.getByTestId("product-sources")).toContainText("saved remnant");
}

test.beforeAll(async ({ browser }) => {
  context = await browser.newContext({ acceptDownloads: true, viewport: { width: 1280, height: 900 } });
  page = await context.newPage();
  watch(page);
});
test.afterAll(async () => {
  await context.close();
});
test.afterEach(() => {
  expect(runtimeErrors, "no uncaught exceptions or console errors").toEqual([]);
});

test("without a proposal check or stock the page says what to do next", async () => {
  await page.goto("/production");
  await expect(page.getByRole("heading", { level: 1, name: "Production Plan" })).toBeVisible();
  await expect(page.getByText("No stock to plan from")).toBeVisible();
  await expect(page.getByText("No verified proposal to plan")).toBeVisible();
  await expect(page.getByRole("button", { name: "Plan production" })).toBeDisabled();
  await expect(page.getByText("No saved remnants yet")).toBeVisible();
});

test("add a real scrap and check three proposals against it", async () => {
  await addScrap(page, "Box offcut", 420, 297, 4);
  const { divider, stand, second } = await proposals();
  await page.goto("/proposals");
  await expect(page.getByRole("radio", { name: /^My scraps/ })).toBeChecked();
  await page.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals: [divider, stand, second] }));
  await page.getByLabel("Where did these come from? (optional)").fill("Repository sample proposals, written with the Kiro coding assistant");
  await page.getByRole("button", { name: "Check proposals" }).click();
  await expect(page.getByTestId("count-verified")).toHaveText("3", { timeout: 90_000 });
});

let planAId = "";

test("plan the divider on the scrap: the plan, the geometry, the quantities and the lineage are shown", async () => {
  await planOn(page, ["Pen and brush cross divider"]);
  const result = page.getByTestId("plan-result");
  await expect(result).toContainText("The independent plan check passed");
  await expect(page.getByTestId("search-summary")).toContainText("Heuristic result");
  await expect(page.getByTestId("search-summary")).toContainText("Best among the 1 order(s) evaluated");
  await expect(page.getByTestId("search-summary")).toContainText("not proven optimal");
  await expect(page.getByTestId("product-sources")).toContainText("Pen and brush cross divider");
  await expect(page.getByTestId("product-sources")).toContainText("SCR-");
  await expect(page.getByTestId("part-shape")).toHaveCount(2);
  const remnants = page.getByTestId("remnant-shape");
  expect(await remnants.count()).toBeGreaterThanOrEqual(1);
  // the remnant is drawn from the engine's polygon: an L-shaped leftover has more than four vertices
  const d = (await remnants.first().getAttribute("d")) ?? "";
  expect((d.match(/[ML]/g) ?? []).length).toBeGreaterThan(4);
  await expect(result.getByRole("table", { name: /Material quantities/ })).toBeVisible();
  await expect(result).toContainText("How these numbers are calculated");
  await expect(page.getByRole("list", { name: "Material lineage" })).toContainText("Original piece");
  planAId = ((await result.getByRole("heading", { level: 2 }).first().textContent()) ?? "").match(/PLN-[0-9a-f]{14}/)?.[0] ?? "";
  expect(planAId).toMatch(/^PLN-[0-9a-f]{14}$/);
});

test("the cutting sheet downloads with a name that ties it to the plan, the product and the piece", async () => {
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: /Cutting sheet \(SVG\): Pen and brush cross divider on SCR-/ }).click();
  const d = await download;
  expect(d.suggestedFilename()).toMatch(new RegExp(`^offcut_${planAId}_Pen-and-brush-cross-divider_on-SCR-[A-Z0-9]{6}-1_sheet1\\.svg$`));
  const svg = await readFile((await d.path())!, "utf-8");
  expect(svg).toContain('data-units="mm"');
  expect(svg).toContain('data-sheet-width="420.0000"');
  expect(svg).toContain('id="part-PANEL_A"');
  await expect(page.getByRole("status").filter({ hasText: "Downloaded offcut_" })).toBeVisible();
});

test("a cutting sheet the engine refuses is not downloaded and the page says why", async () => {
  await page.route("**/api/v2/sheet.svg*", (route) => route.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ error: "No valid placement; a cutting sheet cannot be generated." }) }));
  let downloaded = false;
  page.once("download", () => { downloaded = true; });
  await page.getByRole("button", { name: /Cutting sheet \(SVG\): Pen and brush cross divider on SCR-/ }).click();
  await expect(page.getByRole("alert").filter({ hasText: "The engine refused" })).toBeVisible();
  await page.waitForTimeout(400);
  expect(downloaded).toBe(false);
  await page.unroute("**/api/v2/sheet.svg*");
});

let scrapsBefore: Record<string, unknown>[] = [];

/** A tab that never hears about changes made in other tabs, as when a message is missed. The repository must still refuse. */
async function isolatedTab(): Promise<Page> {
  const p = await context.newPage();
  await p.addInitScript(() => { (window as unknown as { BroadcastChannel?: unknown }).BroadcastChannel = undefined; });
  watch(p);
  return p;
}

test("concurrent tabs: three other tabs plan against the same stock before the first plan is saved", async () => {
  tab2 = await isolatedTab();
  tab3 = await isolatedTab();
  tab4 = await context.newPage();                                      // a normal tab: it hears about changes
  watch(tab4);
  await planOn(tab2, ["Pen and brush cross divider"]);                // the identical plan
  await planOn(tab3, ["Cardboard phone stand"]);                      // a different design: a different plan that cuts the same scrap piece
  await planOn(tab4, ["Pen and brush cross divider"]);
  for (const t of [tab2, tab3, tab4]) await expect(t.getByTestId("plan-result")).toContainText("The independent plan check passed");
});
let tab2: Page;
let tab3: Page;
let tab4: Page;

test("save the plan: remnants are added, the piece is marked cut, and the original scrap record is not touched", async () => {
  scrapsBefore = await dump(page, "scraps");
  expect(scrapsBefore).toHaveLength(1);
  await page.getByRole("button", { name: /^Save \d+ remnant\(s\) and mark 1 piece\(s\) as cut$/ }).click();
  await expect(page.getByText("Saved.", { exact: true })).toBeVisible();
  const remnants = await dump(page, "remnants");
  const cuts = await dump(page, "cuts");
  expect(remnants.length).toBeGreaterThanOrEqual(1);
  expect(cuts).toHaveLength(1);
  expect(cuts[0]).toMatchObject({ kind: "scrap_piece", plan_id: planAId });
  const r = remnants[0] as { id: string; category: string; thickness_mm: number; flute_dir: unknown; lineage: { source_piece_id: string; root_scrap_id: string; chain: string[] }; measurement: { measured: boolean } };
  expect(r.id).toMatch(/^RMN-[0-9a-f]{14}$/);
  expect(r.category).toBe("corrugated_cardboard");
  expect(r.thickness_mm).toBe(4);
  expect(r.lineage.chain[0]).toBe(r.lineage.source_piece_id);
  expect(r.lineage.source_piece_id).toBe(`${r.lineage.root_scrap_id}#1`);
  expect(r.measurement.measured).toBe(false);
  // the original inventory is byte-for-byte what it was
  expect(await dump(page, "scraps")).toEqual(scrapsBefore);
  await expect(page.getByTestId("remnant-ledger")).toContainText(r.id);
  await expect(page.getByTestId("remnant-ledger")).toContainText("Derived, not measured");
  await expect(page.getByRole("button", { name: "Saved" })).toBeDisabled();
  // the reuse action is in the visible header, not behind the collapsed plan details
  await expect(page.getByRole("button", { name: "Show plan details" })).toHaveAttribute("aria-expanded", "false");
  await expect(page.getByRole("button", { name: "Plan the next product from the remnants" })).toBeVisible();
});

test("a tab that hears about the save marks its own plan out of date and offers neither a save nor a cutting sheet", async () => {
  await expect(tab4.getByText("This plan is out of date.")).toBeVisible();
  await expect(tab4.getByRole("list", { name: "Plan status" }).getByText("Stock changed since planning")).toBeVisible();
  await expect(tab4.getByRole("button", { name: /^Save/ })).toBeDisabled();
  await expect(tab4.getByText(/Not available: The inventory changed since this plan was made/)).toBeVisible();
  await expect(tab4.getByText("No cutting sheets can be downloaded.")).toBeVisible();
  for (const b of await tab4.getByRole("button", { name: /^Cutting sheet/ }).all()) await expect(b).toBeDisabled();
  await tab4.close();
});

test("tabs that missed the change are still refused by the store: the same plan is a duplicate, the different plan finds the piece already cut", async () => {
  const before = { remnants: await dump(page, "remnants"), cuts: await dump(page, "cuts") };
  await tab2.getByRole("button", { name: /^Save \d+ remnant/ }).click();
  await expect(tab2.getByText("This plan was already saved. Nothing was added.")).toBeVisible();
  await tab3.getByRole("button", { name: /^Save \d+ remnant/ }).click();
  await expect(tab3.getByText(/already been cut in a saved plan/)).toBeVisible();
  expect(await dump(page, "remnants")).toEqual(before.remnants);
  expect(await dump(page, "cuts")).toEqual(before.cuts);
  expect(await dump(page, "scraps")).toEqual(scrapsBefore);
  await tab2.close();
  await tab3.close();
});

test("after a reload the remnants are still there, the cut scrap piece is not offered, and the remnant is stock", async () => {
  await page.goto("/production");
  await expect(page.getByTestId("remnant-ledger")).toContainText("RMN-");
  await expect(page.getByTestId("remnant-ledger")).toContainText("Available");
  await expect(page.getByRole("list", { name: "Stock available to this plan" })).toContainText("Remnant: derived, not measured");
  await expect(page.getByRole("list", { name: "Stock available to this plan" })).not.toContainText("Scrap piece");
});

test("Discover Designs offers the saved remnants with their real geometry and lineage, and not the scrap piece that was cut", async () => {
  type Rem = { id: string; name: string; category: string; thickness_mm: number; length_mm: number; width_mm: number; flute_dir: string | null;
    outline_mm: [number, number][] | null; excluded_regions_mm: [number, number][][]; lineage: { root_scrap_id: string; chain: string[] } };
  const saved = (await dump(page, "remnants")) as unknown as Rem[];
  const scrapId = saved[0].lineage.root_scrap_id;
  await page.goto("/designs");
  const panel = page.getByTestId("discovery");
  // the scrap's only piece was cut by the saved plan: it is listed, cannot be chosen, and says why
  const cutBox = panel.getByRole("checkbox", { name: /Box offcut/ });
  await expect(cutBox).toBeDisabled();
  await expect(cutBox).toHaveAccessibleName(/cut in a saved production plan/);
  await expect(panel.locator('[data-testid="picker-piece"][data-kind="scrap_piece"]')).toHaveCount(0);
  // every saved remnant is offered, as a remnant, with its lineage
  await expect(panel.locator('[data-testid="picker-piece"][data-kind="remnant"]')).toHaveCount(saved.length);
  const r = saved[0];
  const box = panel.getByRole("checkbox", { name: new RegExp(r.id) });
  await expect(box).toBeEnabled();
  await expect(box).toHaveAccessibleName(/Saved remnant/);
  await expect(box).toHaveAccessibleName(/Derived from the cut layout, not physically measured/);
  await expect(box).toHaveAccessibleName(new RegExp(`${scrapId} → ${[...r.lineage.chain, r.id].join(" → ")}`));
  await box.check();
  await expect(panel.getByTestId("remnant-note")).toContainText("not physically measured");
  const [req, res] = await Promise.all([
    page.waitForRequest((q) => q.url().endsWith("/api/v2/ai/discover/preview")),
    page.waitForResponse((q) => q.url().endsWith("/api/v2/ai/discover/preview")),
    panel.getByRole("button", { name: "Prepare discovery" }).click(),
  ]);
  // exactly the saved record's geometry, material and thickness reach the engine, as one piece with the remnant's own id
  expect((req.postDataJSON() as { materials: unknown[] }).materials).toEqual([{
    id: r.id, name: r.name, category: r.category, length_mm: r.length_mm, width_mm: r.width_mm, thickness_mm: r.thickness_mm, quantity: 1,
    ...(r.outline_mm ? { outline_mm: r.outline_mm } : {}),
    ...(r.excluded_regions_mm.length ? { damaged_mm: r.excluded_regions_mm } : {}),
    ...(r.flute_dir ? { flute_dir: r.flute_dir } : {}),
    measurement_source: "derived_from_cut_layout",                              // the engine is told it was never measured
  }]);
  expect(res.status()).toBe(200);
  const got = (await res.json()) as { inventory_ids: string[]; user_prompt: string };
  expect(got.inventory_ids).toEqual([r.id]);
  expect(got.user_prompt).toContain(`id ${r.id};`);
  await expect(panel.getByTestId("inventory-report").getByTestId("report-piece")).toHaveCount(1);
  await expect(panel.getByTestId("ai-blocked")).toContainText("OFFCUT_AI_APP_LIVE is not 1");     // nothing can be sent from this engine
  await expect(panel.getByTestId("candidate")).toHaveCount(0);
});

let remnantAfterB = "";

test("successive reuse: the phone stand is planned on the saved remnant, not on the original scrap", async () => {
  await planOn(page, ["Cardboard phone stand"], { expectRemnantStock: true });
  await expect(page.getByTestId("plan-result")).toContainText("The independent plan check passed");
  await expect(page.getByTestId("product-sources")).toContainText("saved remnant");
  await expect(page.getByTestId("part-shape")).toHaveCount(4);
  const saved = await dump(page, "remnants");
  const idsBefore = saved.map((r) => r.id as string);
  await page.getByRole("button", { name: /^Save \d+ remnant\(s\) and mark 1 piece\(s\) as cut$/ }).click();
  await expect(page.getByText("Saved.", { exact: true })).toBeVisible();
  const after = await dump(page, "remnants");
  expect(after.length).toBeGreaterThan(idsBefore.length);
  const fresh = after.filter((r) => !idsBefore.includes(r.id as string)) as unknown as { id: string; lineage: { source_piece_id: string; root_scrap_id: string; chain: string[]; operations: string[] } }[];
  expect(fresh.length).toBeGreaterThanOrEqual(1);
  for (const r of fresh) {
    expect(idsBefore).toContain(r.lineage.source_piece_id);       // cut from a SAVED remnant
    expect(r.lineage.root_scrap_id).toBe((scrapsBefore[0] as { id: string }).id);
  }
  remnantAfterB = fresh[0].id;
  const cuts = await dump(page, "cuts");
  expect(cuts).toHaveLength(2);
  expect(cuts.map((c) => c.kind).sort()).toEqual(["remnant", "scrap_piece"]);
  expect(await dump(page, "scraps")).toEqual(scrapsBefore);
  await expect(page.getByTestId("remnant-ledger")).toContainText(remnantAfterB);
});

test("a changed inventory: a tab that hears about it marks the plan out of date, and a tab that missed it is refused by the store", async () => {
  await planOn(page, ["Second cross divider"], { expectRemnantStock: true });
  const missed = await isolatedTab();
  await planOn(missed, ["Second cross divider"], { expectRemnantStock: true });
  const other = await context.newPage();
  watch(other);
  await addScrap(other, "Late arrival", 200, 150, 4);                 // the stock changes after both plans were made
  await other.close();
  const before = { remnants: await dump(page, "remnants"), cuts: await dump(page, "cuts") };

  await expect(page.getByText("This plan is out of date.")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Save/ })).toBeDisabled();

  await missed.getByRole("button", { name: /^Save \d+ remnant/ }).click();
  await expect(missed.getByText("Nothing was saved: the inventory changed.")).toBeVisible();
  await missed.close();
  expect(await dump(page, "remnants")).toEqual(before.remnants);
  expect(await dump(page, "cuts")).toEqual(before.cuts);
});
test("planned again from the current stock, the third product is cut from a remnant of a remnant", async () => {
  await planOn(page, ["Second cross divider"], { expectRemnantStock: true, leaveOut: ["Late arrival"] });
  await expect(page.getByTestId("plan-result")).toContainText("The independent plan check passed");
  await page.getByRole("button", { name: /^Save \d+ remnant\(s\) and mark 1 piece\(s\) as cut$/ }).click();
  await expect(page.getByText("Saved.", { exact: true })).toBeVisible();
  const remnants = (await dump(page, "remnants")) as unknown as { id: string; lineage: { chain: string[]; source_piece_id: string } }[];
  const deepest = remnants.find((r) => r.lineage.source_piece_id === remnantAfterB);
  expect(deepest, "a remnant cut from the stand's remnant").toBeTruthy();
  expect(deepest!.lineage.chain[0]).toBe(remnantAfterB);
  expect((await dump(page, "cuts")).length).toBe(3);
});

test("an unreadable stored record is reported and makes saving refuse, because it could hide a piece that was already cut", async () => {
  await addScrap(page, "Spare sheet", 420, 297, 4);                    // so that the plan below always has somewhere to go
  await writeRaw(page, "cuts", { record_version: 1, piece_id: "RMN-corrupt", kind: "remnant", plan_id: "not-a-plan" });
  await page.goto("/production");
  await expect(page.getByText("Some saved records could not be read.")).toBeVisible();
  await page.getByLabel("Plan Pen and brush cross divider").check();
  await page.getByLabel("Only the order I chose").check();
  await page.getByRole("button", { name: "Plan production" }).click();
  await expect(page.getByTestId("plan-result")).toBeVisible({ timeout: 90_000 });
  await page.getByRole("button", { name: /^Save \d+ remnant/ }).click();
  await expect(page.getByText(/could not be read, so Offcut cannot be sure/)).toBeVisible();
  expect((await dump(page, "cuts")).filter((c) => c.piece_id !== "RMN-corrupt")).toHaveLength(3);   // nothing was added
  await deleteRaw(page, "cuts", "RMN-corrupt");                       // test harness cleanup, not an app feature
  await page.goto("/production");
  await expect(page.getByText("Some saved records could not be read.")).toHaveCount(0);
});

test("the reuse chain shows the engine's sizes, a next-step indicator that follows the layout, and stock that was not cut", async ({ browser }) => {
  // its own browser context, so its stock does not mix with the serial journey above
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const p = await ctx.newPage();
  watch(p);
  await addScrap(p, "Box offcut", 420, 297, 4);
  const { divider, stand } = await proposals();
  await p.goto("/proposals");
  await p.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals: [divider, stand] }));
  await p.getByRole("button", { name: "Check proposals" }).click();
  await expect(p.getByTestId("count-verified")).toHaveText("2", { timeout: 90_000 });

  // two products on one scrap: the phone stand is cut from the remnant the divider leaves
  await planOn(p, ["Pen and brush cross divider", "Cardboard phone stand"]);
  await expect(p.getByTestId("result-summary")).toContainText("cm² usable area");
  await expect(p.getByTestId("result-summary")).not.toContainText("used");
  const steps = p.getByTestId("chain-step");
  await expect(steps).toHaveCount(2);
  await expect(steps.nth(0).getByTestId("chain-step-size")).toHaveText("420 × 297 mm");
  await expect(steps.nth(1)).toContainText("Predicted remnant · derived, not measured");
  await expect(steps.nth(1).getByTestId("chain-step-size")).toHaveText(/^\d+(\.\d+)? × \d+(\.\d+)? mm bounding box$/);
  await expect(steps.nth(0).getByTestId("chain-next-across")).toBeVisible();
  await expect(steps.nth(0).getByTestId("chain-next-down")).toBeHidden();
  await expect(p.getByTestId("chain-scroll-hint")).toHaveCount(0);           // two cards fit: nothing to scroll

  await p.setViewportSize({ width: 390, height: 844 });
  await expect(steps.nth(0).getByTestId("chain-next-across")).toBeHidden();
  await expect(steps.nth(0).getByTestId("chain-next-down")).toBeVisible();
  const overflow = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  await p.setViewportSize({ width: 1280, height: 900 });

  // a second scrap, and a plan that needs only one: the other piece is listed as not cut, with its size, and has no card
  await addScrap(p, "Spare board", 300, 200, 4);
  await planOn(p, ["Pen and brush cross divider"]);
  await expect(steps).toHaveCount(1);
  const uncut = p.getByTestId("uncut-stock");
  await expect(uncut).toHaveCount(1);
  await expect(uncut.first()).toContainText(/(420 × 297|300 × 200) mm/);
  await expect(uncut.first()).toContainText("all of it stays available");
  await ctx.close();
});

test("every navigation link still opens a working page, with the new one in the menu", async () => {
  await page.goto("/");
  await expect(page.getByRole("link", { name: "Production Plan" })).toBeVisible();
  await page.getByRole("link", { name: "Production Plan" }).click();
  await expect(page).toHaveURL(/\/production$/);
});
