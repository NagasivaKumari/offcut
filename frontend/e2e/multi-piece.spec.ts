/**
 * The whole material-first loop in a real browser, against the real engine and the real IndexedDB, for ONE product cut from
 * SEVERAL pieces:
 *   add original scraps → choose several physical pieces on Discover Designs → (discovery: the live AI step is blocked on this
 *   engine, so the product comes in as an imported proposal that names its source pieces) → the engine allocates each component
 *   to its own piece and the independent validator re-checks it → production plan → cutting files → save the remnants →
 *   reuse a saved remnant in the next discovery. Consumed pieces are never offered again, and a mixed-material product is refused.
 *
 * The proposal is the repository's sample divider (written during development with the Kiro coding assistant; not output of the
 * app, and no AI service is called). Nothing about geometry is mocked.
 */
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import path from "node:path";

test.describe.configure({ mode: "serial" });

const ROOT = path.resolve(__dirname, "..", "..");
let context: BrowserContext;
let page: Page;
const runtimeErrors: string[] = [];
const providerRuns: string[] = [];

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

async function addScrap(name: string, l: number, w: number, t: number, category = "corrugated_cardboard") {
  await page.goto("/scraps");
  await page.getByRole("button", { name: "Add scrap" }).first().click();
  const d = page.getByRole("dialog", { name: "Add a scrap" });
  await d.getByLabel("Scrap name").fill(name);
  await d.getByLabel("Material category").selectOption(category);
  await d.getByLabel("Material type").fill(category);
  await d.getByLabel("Length (mm)").fill(String(l));
  await d.getByLabel("Width (mm)").fill(String(w));
  await d.getByLabel("Thickness (mm)").fill(String(t));
  await d.getByLabel("Quantity").fill("1");
  await d.getByRole("button", { name: "Add scrap" }).click();
  await expect(d).toBeHidden();
}

type Prop = Record<string, unknown> & { name: string; parts: Record<string, unknown>[] };
let ids: Record<string, string> = {};
const piece = (name: string) => `${ids[name]}#1`;

async function divider(sourceA: string, sourceB: string, name?: string): Promise<Prop> {
  const p = JSON.parse(await readFile(path.join(ROOT, "prototype", "pen-brush-divider", "proposal.json"), "utf-8")) as Prop;
  p.parts[0].sources = [sourceA];
  p.parts[1].sources = [sourceB];
  if (name) p.name = name;
  return p;
}

test.beforeAll(async ({ browser }) => {
  context = await browser.newContext({ acceptDownloads: true, viewport: { width: 1280, height: 1000 } });
  page = await context.newPage();
  page.on("pageerror", (e) => runtimeErrors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") runtimeErrors.push(`console: ${m.text()}`); });
  page.on("request", (r) => { if (r.url().includes("/api/v2/ai/discover/run")) providerRuns.push(r.url()); });
});
test.afterAll(async () => { await context.close(); });
test.afterEach(() => {
  expect(runtimeErrors, "no uncaught exceptions or console errors").toEqual([]);
  expect(providerRuns, "no live AI run was requested").toEqual([]);
});

test("1. add original scraps: two small cardboard flaps, a larger cardboard sheet and a plywood strip", async () => {
  await addScrap("Flap A", 140, 70, 4);
  await addScrap("Flap B", 140, 70, 4);
  await addScrap("Spare sheet", 300, 200, 4);
  await addScrap("Ply strip", 140, 70, 6, "plywood");
  ids = Object.fromEntries((await dump(page, "scraps")).map((s) => [s.name as string, s.id as string]));
  expect(Object.keys(ids).sort()).toEqual(["Flap A", "Flap B", "Ply strip", "Spare sheet"]);
});

test("2–3. choose several physical pieces on Discover Designs: each is sent as its own piece; the live AI step is blocked here", async () => {
  await page.goto("/designs");
  const panel = page.getByTestId("discovery");
  for (const n of ["Flap A", "Flap B"]) {
    const box = panel.getByRole("checkbox", { name: new RegExp(n) });
    await expect(box).toBeEnabled();
    await expect(box).toHaveAccessibleName(/Original scrap/);
    await box.check();
  }
  const [req] = await Promise.all([
    page.waitForRequest((r) => r.url().endsWith("/api/v2/ai/discover/preview")),
    panel.getByRole("button", { name: "Prepare discovery" }).click(),
  ]);
  const sent = req.postDataJSON() as { materials: { id: string; quantity: number; measurement_source?: string }[] };
  expect(sent.materials.map((m) => [m.id, m.quantity])).toEqual([[piece("Flap A"), 1], [piece("Flap B"), 1]]);
  await expect(panel.getByTestId("mixed-note")).toHaveCount(0);                  // both 4 mm corrugated: one stock class
  const report = panel.getByTestId("inventory-report");
  await expect(report.getByTestId("report-piece")).toHaveCount(2);
  await expect(report).toContainText("Typed by you");
  await expect(panel.getByTestId("ai-blocked")).toContainText("OFFCUT_AI_APP_LIVE is not 1");
  await expect(panel.getByTestId("candidate")).toHaveCount(0);                     // nothing is invented when the AI is unavailable
});

test("4–5. one product allocated across two pieces of one class is verified; a mixed-material product is refused", async () => {
  const good = await divider(piece("Flap A"), piece("Flap B"));
  const mixed = await divider(piece("Flap A"), piece("Ply strip"), "Mixed divider");
  await page.goto("/proposals");
  await expect(page.getByRole("radio", { name: /^My scraps/ })).toBeChecked();
  const stock = page.getByRole("list", { name: "Material used for the check" });
  for (const n of ["Flap A", "Flap B", "Spare sheet", "Ply strip"]) await expect(stock).toContainText(piece(n));
  await page.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals: [good, mixed] }));
  await page.getByLabel("Where did these come from? (optional)").fill("Repository sample divider with declared source pieces");
  await page.getByRole("button", { name: "Check proposals" }).click();
  await expect(page.getByTestId("count-verified")).toHaveText("1", { timeout: 90_000 });
  const refused = page.getByRole("article", { name: "Mixed divider" });
  await expect(refused).toContainText("SOURCE_CLASS_MISMATCH");
  await expect(refused).toContainText("no joining method between different materials or thicknesses has been validated");

  await page.getByRole("article", { name: good.name }).getByRole("link", { name: /Open layout, assembly and cutting files/ }).click();
  await expect(page).toHaveURL(/\/proposals\/imported%3A[0-9a-f]{16}$/);
  const table = page.getByTestId("component-sources");
  await expect(table).toBeVisible({ timeout: 60_000 });
  const rows = table.getByTestId("component-row");
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toHaveAttribute("data-source", piece("Flap A"));
  await expect(rows.nth(1)).toHaveAttribute("data-source", piece("Flap B"));
  await expect(rows.nth(0)).toContainText("Original scrap");
  await expect(table.getByTestId("component-checks")).toContainText("Each part is on one of its declared source pieces (passed)");
  await expect(table.getByTestId("component-product")).toContainText("Joints verified");
  await expect(table.getByTestId("component-unused")).toContainText(piece("Spare sheet"));
  await expect(table.getByTestId("component-used")).toContainText("not measured");
});

let planId = "";

test("6–8. the production plan cuts the product from both pieces, its cutting files download, and its remnants are saved", async () => {
  await page.goto("/production");
  await page.getByLabel("Plan Pen and brush cross divider").check();
  await page.getByLabel("Only the order I chose").check();
  await page.getByRole("button", { name: "Plan production" }).click();
  const result = page.getByTestId("plan-result");
  await expect(result).toBeVisible({ timeout: 90_000 });
  await expect(result).toContainText("The independent plan check passed");
  const sources = page.getByTestId("product-sources");
  await expect(sources).toContainText(piece("Flap A"));
  await expect(sources).toContainText(piece("Flap B"));
  planId = ((await result.getByRole("heading", { level: 2 }).first().textContent()) ?? "").match(/PLN-[0-9a-f]{14}/)?.[0] ?? "";
  expect(planId).toMatch(/^PLN-[0-9a-f]{14}$/);

  for (const n of ["Flap A", "Flap B"]) {
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: new RegExp(`Cutting sheet \\(SVG\\): Pen and brush cross divider on ${ids[n]}`) }).click();
    const d = await download;
    const svg = await readFile((await d.path())!, "utf-8");
    expect(svg).toContain('data-units="mm"');
    expect(svg).toContain('data-sheet-width="140.0000"');
    expect(svg).toContain(n === "Flap A" ? 'id="part-PANEL_A"' : 'id="part-PANEL_B"');
    expect(svg).not.toContain(n === "Flap A" ? 'id="part-PANEL_B"' : 'id="part-PANEL_A"');   // each piece carries only its own part
  }

  await page.getByRole("button", { name: /^Save \d+ remnant\(s\) and mark 2 piece\(s\) as cut$/ }).click();
  await expect(page.getByText("Saved.", { exact: true })).toBeVisible();
  const cuts = (await dump(page, "cuts")) as { piece_id: string; kind: string; plan_id: string }[];
  expect(cuts.map((c) => c.piece_id).sort()).toEqual([piece("Flap A"), piece("Flap B")].sort());
  expect(cuts.every((c) => c.kind === "scrap_piece" && c.plan_id === planId)).toBe(true);
  const remnants = (await dump(page, "remnants")) as { lineage: { source_piece_id: string; root_scrap_id: string }; measurement: { measured: boolean } }[];
  expect(remnants.length).toBeGreaterThan(0);
  for (const r of remnants) {
    expect([piece("Flap A"), piece("Flap B")]).toContain(r.lineage.source_piece_id);
    expect(r.lineage.source_piece_id).toBe(`${r.lineage.root_scrap_id}#1`);
    expect(r.measurement.measured).toBe(false);
  }
});

test("9. the cut pieces are never offered again, and a saved remnant is offered and sent with its derived geometry", async () => {
  await page.goto("/designs");
  const panel = page.getByTestId("discovery");
  for (const n of ["Flap A", "Flap B"]) {
    const box = panel.getByRole("checkbox", { name: new RegExp(n) });
    await expect(box).toBeDisabled();
    await expect(box).toHaveAccessibleName(/cut in a saved production plan/);
  }
  const rem = panel.locator('[data-testid="picker-piece"][data-kind="remnant"]');
  await expect(rem.first()).toBeVisible();
  const box = rem.first().getByRole("checkbox");
  await expect(box).toHaveAccessibleName(/Derived from the cut layout, not physically measured/);
  await box.check();
  const [req] = await Promise.all([
    page.waitForRequest((r) => r.url().endsWith("/api/v2/ai/discover/preview")),
    panel.getByRole("button", { name: "Prepare discovery" }).click(),
  ]);
  const sent = req.postDataJSON() as { materials: { id: string; measurement_source?: string }[] };
  expect(sent.materials).toHaveLength(1);
  expect(sent.materials[0].id).toMatch(/^RMN-[0-9a-f]{14}$/);
  expect(sent.materials[0].measurement_source).toBe("derived_from_cut_layout");
  await expect(panel.getByTestId("inventory-report")).toContainText("Derived from a cut layout, not measured");

  // Check Proposals offers the same stock: the remnants, never the cut flaps
  await page.goto("/proposals");
  const stock = page.getByRole("list", { name: "Material used for the check" });
  await expect(stock).toContainText(sent.materials[0].id);
  await expect(stock).not.toContainText(piece("Flap A"));
  await expect(stock).not.toContainText(piece("Flap B"));
});
