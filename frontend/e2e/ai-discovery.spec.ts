/**
 * Discovery in a real browser against the real engine: ordinary use never asks the engine to call a provider and never runs the
 * built-in design search, the preview shows exactly what would be sent for the real L-shaped scrap (its outline, hole and
 * damage, not a bounding box) with the engine's own report of what it knows, the live action stays blocked on an engine where the
 * operator has not enabled it, and no design (the phone stand included) is shown as a suggestion. No provider is ever called here:
 * the test engine has no AI configuration, and the start button never appears.
 */
import { expect, test, type BrowserContext, type Page } from "@playwright/test";

test.describe.configure({ mode: "serial" });

type Pt = [number, number];
const L: Pt[] = [[0, 0], [420, 0], [420, 150], [200, 150], [200, 297], [0, 297]];
const HOLE: Pt[] = [[30, 30], [60, 30], [60, 60], [30, 60]];
const DAMAGE: Pt[] = [[380, 0], [420, 0], [420, 30], [380, 30]];
const text = (ring: Pt[]) => ring.map(([x, y]) => `${x}, ${y}`).join("\n");
const PAGES = ["/", "/scraps", "/proposals", "/production", "/designs", "/workspace", "/projects", "/fabrication", "/settings"];

let context: BrowserContext;
let page: Page;
const aiRequests: string[] = [];
const ideaRequests: string[] = [];
const runtimeErrors: string[] = [];

test.beforeAll(async ({ browser }) => {
  context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  page = await context.newPage();
  page.on("request", (r) => {
    if (r.url().includes("/api/v2/ai/")) aiRequests.push(new URL(r.url()).pathname);
    if (r.url().includes("/api/v2/ideas")) ideaRequests.push(new URL(r.url()).pathname);
  });
  page.on("pageerror", (e) => runtimeErrors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") runtimeErrors.push(`console: ${m.text()}`); });
});
test.afterAll(async () => {
  await context.close();
});
test.afterEach(() => {
  expect(runtimeErrors, "no uncaught exceptions or console errors").toEqual([]);
});

test("the demo L-shaped scrap is entered with its outline, hole and damaged corner", async () => {
  await page.goto("/scraps");
  await page.getByRole("button", { name: "Add scrap" }).first().click();
  const d = page.getByRole("dialog", { name: "Add a scrap" });
  await d.getByLabel("Scrap name").fill("Moving-box offcut (L, damaged)");
  await d.getByLabel("Material category").selectOption("corrugated_cardboard");
  await d.getByLabel("Material type").fill("Single wall");
  await d.getByLabel("Thickness (mm)").fill("4");
  await d.getByLabel("Quantity").fill("1");
  await d.getByLabel("Irregular outline").check();
  await d.getByLabel("Outline points (mm)").fill(text(L));
  await d.getByRole("button", { name: "Add a hole" }).click();
  await d.getByLabel("Hole 1 points (mm)").fill(text(HOLE));
  await d.getByRole("button", { name: "Add a damaged region" }).click();
  await d.getByLabel("Damage region 1 points (mm)").fill(text(DAMAGE));
  await d.getByLabel("Flute (corrugation) direction").selectOption("length");
  await expect(d.getByTestId("geometry-valid")).toContainText("Usable area 903.00 cm²");
  await d.getByRole("button", { name: "Add scrap" }).click();
  await expect(d).toBeHidden();
});

test("ordinary navigation of every page asks the engine for nothing AI-related", async () => {
  for (const p of PAGES) {
    await page.goto(p);
    await page.waitForLoadState("networkidle");
  }
  await page.reload();
  await page.waitForLoadState("networkidle");
  expect(aiRequests).toEqual([]);
  expect(ideaRequests, "the built-in design search runs only when the user opens the examples").toEqual([]);
});
test("no design, the phone stand included, is suggested until the user asks, and the built-in examples are opt-in", async () => {
  await page.goto("/designs");
  await page.waitForLoadState("networkidle");
  await expect(page.getByTestId("candidate")).toHaveCount(0);
  await expect(page.getByTestId("idea-card")).toHaveCount(0);
  await expect(page.getByText("Cardboard phone stand")).toHaveCount(0);
  expect(ideaRequests).toEqual([]);
  await page.goto("/");
  await page.waitForLoadState("networkidle");
  await expect(page.getByRole("heading", { name: "Discover what to make" })).toBeVisible();
  await expect(page.getByText("Cardboard phone stand")).toHaveCount(0);
  expect(ideaRequests).toEqual([]);
});

test("the preview sends the real L geometry, shows the exact request, and the live action is blocked", async () => {
  await page.goto("/designs");
  const panel = page.getByTestId("discovery");
  await panel.getByRole("checkbox", { name: /Moving-box offcut \(L, damaged\)/ }).check();
  expect(aiRequests).toEqual([]);                                             // choosing a scrap sends nothing
  const sent = page.waitForRequest((r) => r.url().endsWith("/api/v2/ai/discover/preview"));
  await panel.getByRole("button", { name: "Prepare discovery" }).click();
  const body = (await sent).postDataJSON() as { concepts: number; materials: { outline_mm: Pt[]; damaged_mm: Pt[][]; flute_dir: string; name: string }[] };
  expect(body.concepts).toBe(3);
  expect(body.materials).toHaveLength(1);
  expect(body.materials[0].outline_mm).toEqual(L);
  expect(body.materials[0].damaged_mm).toEqual([HOLE, DAMAGE]);
  expect(body.materials[0].flute_dir).toBe("length");

  const report = panel.getByTestId("inventory-report");
  await expect(report).toContainText("6-point outline");
  await expect(report).toContainText("903 cm²");                                 // the real usable area, not the 420 x 297 box
  await expect(panel.getByTestId("candidate")).toHaveCount(0);
  await panel.getByText(/Exactly what the AI would be told/).click();
  const prompt = panel.getByTestId("ai-user-prompt");
  await expect(prompt).toContainText("[[0,0], [420,0], [420,150], [200,150], [200,297], [0,297]]");
  await expect(prompt).toContainText("NOT its 420 x 297 bounding box");
  await expect(prompt).toContainText("[[30,30], [60,30], [60,60], [30,60]]");
  await expect(prompt).not.toContainText("Moving-box");                     // the scrap's name is never sent to a provider
  await expect(panel.getByTestId("ai-blocked")).toContainText("OFFCUT_AI_APP_LIVE is not 1");
  await expect(panel.getByRole("button", { name: /Start discovery/ })).toHaveCount(0);

  await panel.getByRole("button", { name: "Recorded AI runs" }).click();
  await expect(panel.getByTestId("ai-runs")).toBeVisible();
  expect(aiRequests).toEqual(["/api/v2/ai/discover/preview", "/api/v2/ai/runs"]);
});

test("the engine refuses a live run from this test engine, and nothing is called", async () => {
  const res = await page.request.post("/api/v2/ai/discover/run", {
    data: { materials: [{ id: "demo-L", name: "x", category: "corrugated_cardboard", length_mm: 420, width_mm: 297, thickness_mm: 4,
      quantity: 1, outline_mm: L, damaged_mm: [HOLE, DAMAGE] }], approval: "0".repeat(64) },
  });
  expect(res.status()).toBe(403);
  const j = (await res.json()) as { code: string; blocked: string[] };
  expect(j.code).toBe("AI_BLOCKED");
  expect(j.blocked.join(" ")).toContain("OFFCUT_AI_APP_LIVE is not 1");
});
