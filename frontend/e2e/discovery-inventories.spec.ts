/**
 * Five different inventories through the real browser and the real engine: each one is entered in the scrap form, chosen on Discover
 * Designs, and prepared. For each, the request the page sends carries that scrap's own geometry, the engine's report shows its own
 * usable area, and nothing is suggested. The live step is not reachable here: the test engine has no AI configuration, so the page
 * says why and shows no design. No provider is called, and candidate cards are never shown without a real provider reply, which
 * this suite does not have. (With mocked provider replies the same five inventories are verified end to end in
 * backend/tests/test_discovery_inventories.py.)
 */
import { expect, test, type BrowserContext, type Page } from "@playwright/test";

test.describe.configure({ mode: "serial" });

type Pt = [number, number];
const text = (ring: Pt[]) => ring.map(([x, y]) => `${x}, ${y}`).join("\n");
const rect = (w: number, h: number): Pt[] => [[0, 0], [w, 0], [w, h], [0, h]];
const L: Pt[] = [[0, 0], [180, 0], [180, 60], [80, 60], [80, 140], [0, 140]];
const HOLE: Pt[] = [[60, 40], [90, 40], [90, 60], [60, 60]];
const DAMAGE: Pt[] = [[0, 0], [60, 0], [60, 40], [0, 40]];

interface Inv { key: string; name: string; category: string; thickness: number; quantity: number; length: number; width: number; outline?: Pt[]; hole?: Pt[]; damage?: Pt[]; usableCm2: string }
const INVENTORIES: Inv[] = [
  { key: "A", name: "Inv A cardboard", category: "cardboard", thickness: 4, quantity: 1, length: 300, width: 200, usableCm2: "600 cm²" },
  { key: "B", name: "Inv B L cardboard", category: "cardboard", thickness: 4, quantity: 1, length: 180, width: 140, outline: L, usableCm2: "172 cm²" },
  { key: "C", name: "Inv C plywood", category: "plywood", thickness: 6, quantity: 2, length: 220, width: 120, usableCm2: "264 cm²" },
  { key: "D", name: "Inv D acrylic hole", category: "acrylic", thickness: 3, quantity: 1, length: 150, width: 100, outline: rect(150, 100), hole: HOLE, usableCm2: "144 cm²" },
  { key: "E", name: "Inv E mdf damaged", category: "mdf", thickness: 5, quantity: 1, length: 200, width: 100, outline: rect(200, 100), damage: DAMAGE, usableCm2: "176 cm²" },
];

let context: BrowserContext;
let page: Page;
const providerRequests: string[] = [];
const runtimeErrors: string[] = [];
const failedRequests: string[] = [];

test.beforeAll(async ({ browser }) => {
  context = await browser.newContext({ viewport: { width: 1280, height: 1000 } });
  page = await context.newPage();
  page.on("request", (r) => { if (/\/api\/v2\/ai\/discover\/run/.test(r.url())) providerRequests.push(r.url()); });
  page.on("requestfailed", (r) => {
    // Next prefetches the pages that links point to (`?_rsc=`); the browser cancels a prefetch still in flight when this test navigates
    // away. That is a cancelled prefetch, not a failed request. Any other failure, and any cancelled non-prefetch, is recorded.
    const cancelledPrefetch = r.failure()?.errorText === "net::ERR_ABORTED" && r.method() === "GET" && new URL(r.url()).searchParams.has("_rsc");
    if (!cancelledPrefetch) failedRequests.push(`${r.method()} ${r.url()} ${r.failure()?.errorText ?? ""}`);
  });
  page.on("response", (r) => { if (r.status() >= 500) failedRequests.push(`${r.status()} ${r.url()}`); });
  page.on("pageerror", (e) => runtimeErrors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") runtimeErrors.push(`console: ${m.text()}`); });
});
test.afterAll(async () => { await context.close(); });
test.afterEach(() => {
  expect(runtimeErrors, "no uncaught exceptions or console errors").toEqual([]);
  expect(failedRequests, "no failed network requests").toEqual([]);
});

async function addScrap(inv: Inv) {
  await page.goto("/scraps");
  await page.getByRole("button", { name: "Add scrap" }).first().click();
  const d = page.getByRole("dialog", { name: "Add a scrap" });
  await d.getByLabel("Scrap name").fill(inv.name);
  await d.getByLabel("Material category").selectOption(inv.category);
  await d.getByLabel("Material type").fill(inv.category);
  await d.getByLabel("Thickness (mm)").fill(String(inv.thickness));
  await d.getByLabel("Quantity").fill(String(inv.quantity));
  if (inv.outline) {
    await d.getByLabel("Irregular outline").check();
    await d.getByLabel("Outline points (mm)").fill(text(inv.outline));
    if (inv.hole) {
      await d.getByRole("button", { name: "Add a hole" }).click();
      await d.getByLabel("Hole 1 points (mm)").fill(text(inv.hole));
    }
    if (inv.damage) {
      await d.getByRole("button", { name: "Add a damaged region" }).click();
      await d.getByLabel("Damage region 1 points (mm)").fill(text(inv.damage));
    }
  } else {
    await d.getByLabel("Length (mm)").fill(String(inv.length));
    await d.getByLabel("Width (mm)").fill(String(inv.width));
  }
  await d.getByRole("button", { name: "Add scrap" }).click();
  await expect(d).toBeHidden();
}

type Sent = { concepts: number; materials: { id: string; category: string; thickness_mm: number; quantity: number; length_mm: number; width_mm: number; outline_mm?: Pt[]; damaged_mm?: Pt[][] }[] };

async function prepare(names: string[]) {
  await page.goto("/designs");
  const panel = page.getByTestId("discovery");
  // every physical piece of the named scraps: a scrap with quantity 2 is two pieces, each with its own id
  for (const n of names) {
    const boxes = panel.getByRole("checkbox", { name: new RegExp(n) });
    await expect(boxes.first()).toBeEnabled();                                 // .all() does not wait: wait until the picker has rendered
    for (const box of await boxes.all()) await box.check();
  }
  const [req, res] = await Promise.all([
    page.waitForRequest((r) => r.url().endsWith("/api/v2/ai/discover/preview")),
    page.waitForResponse((r) => r.url().endsWith("/api/v2/ai/discover/preview")),
    panel.getByRole("button", { name: "Prepare discovery" }).click(),
  ]).then(([a, b]) => [a, b] as const);
  const sent = req.postDataJSON() as Sent;
  const got = (await res.json()) as { request_sha256: string; prompt_version: string; concepts_asked: number; live: { allowed: boolean }; user_prompt: string };
  await expect(panel.getByTestId("inventory-report")).toBeVisible();
  return { panel, sent, got };
}

test("the five inventories are entered with their real shapes", async () => {
  for (const inv of INVENTORIES) await addScrap(inv);
  await page.goto("/scraps");
  for (const inv of INVENTORIES) await expect(page.getByText(inv.name).first()).toBeVisible();
});

const hashes: string[] = [];
for (const inv of INVENTORIES) {
  test(`${inv.key}: ${inv.name}: the request carries this scrap's own geometry and the report its own area`, async () => {
    const { panel, sent, got } = await prepare([inv.name]);
    expect(sent.concepts).toBe(3);
    expect(sent.materials).toHaveLength(inv.quantity);                          // one material per physical piece, never grouped
    expect(new Set(sent.materials.map((x) => x.id)).size).toBe(inv.quantity);
    sent.materials.forEach((x, i) => expect(x.id).toMatch(new RegExp(`^SCR-[A-Z0-9]{6}#${i + 1}$`)));
    const m = sent.materials[0];
    expect([m.category, m.thickness_mm, m.quantity]).toEqual([inv.category, inv.thickness, 1]);
    if (inv.key === "B") expect(m.outline_mm).toEqual(L);                       // the concave outline, never the 180 x 140 box
    if (inv.hole) expect(m.damaged_mm).toEqual([HOLE]);                         // a hole is sent as an excluded region
    if (inv.damage) expect(m.damaged_mm).toEqual([DAMAGE]);
    if (!inv.outline) { expect(m.outline_mm).toBeUndefined(); expect([m.length_mm, m.width_mm]).toEqual([inv.length, inv.width]); }
    expect(got.prompt_version).toBe("discover-v3");
    expect(got.concepts_asked).toBe(3);
    expect(got.user_prompt).toContain(`id ${m.id};`);
    const report = panel.getByTestId("inventory-report");
    await expect(report.getByTestId("report-piece")).toHaveCount(inv.quantity);
    await expect(report).toContainText(inv.usableCm2);
    if (inv.key === "A") await expect(report).toContainText("corrugation direction is not recorded");   // an unknown is reported, not assumed
    // nothing is suggested, nothing can be started on this engine, and no design appears
    await expect(panel.getByTestId("ai-blocked")).toContainText("OFFCUT_AI_APP_LIVE is not 1");
    await expect(panel.getByRole("button", { name: /Start discovery/ })).toHaveCount(0);
    await expect(panel.getByTestId("candidate")).toHaveCount(0);
    await expect(panel.getByText(/phone stand/i)).toHaveCount(0);
    hashes.push(got.request_sha256);
  });
}

test("each inventory produced a different request, and several scraps can be chosen together", async () => {
  expect(hashes).toHaveLength(5);
  expect(new Set(hashes).size).toBe(5);
  const { panel, sent } = await prepare(INVENTORIES.map((i) => i.name));
  const pieces = INVENTORIES.reduce((n, i) => n + i.quantity, 0);              // 6: the plywood record is two pieces
  expect(sent.materials).toHaveLength(pieces);
  await expect(panel.getByTestId("inventory-report").getByTestId("report-piece")).toHaveCount(pieces);
  expect(providerRequests, "no provider run was requested").toEqual([]);
});
