/**
 * Design-milestone capture (derived from rehearse-demo.mjs; writes to demo/design-milestone/, never to rehearsal/). Rehearsal of the 3-minute demo against the REAL running app (web :3000, engine :8000). Nothing is mocked.
 * It does the same clicks the video does, with timings, and writes screenshots and a log to submission/demo/rehearsal/.
 * Its purpose is to prove the demo sequence works before it is recorded. It is not part of the product.
 *
 * Run from the repository root with both servers up (node scripts/dev.mjs):  node submission/demo/rehearse-demo.mjs
 * Playwright comes from frontend/node_modules.
 */
import { createRequire } from "node:module";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..", "..");
const out = path.join(here, "design-milestone");
const require = createRequire(path.join(root, "frontend", "package.json"));
const { chromium } = require("@playwright/test");
const BASE = process.env.OFFCUT_WEB_URL ?? "http://localhost:3000";
const log = { started_utc: new Date().toISOString(), base: BASE, steps: [], console_errors: [] };
const t0 = Date.now();
const step = (name, detail = {}) => { const s = { name, at_s: Math.round((Date.now() - t0) / 100) / 10, ...detail }; log.steps.push(s); console.log("step:", JSON.stringify(s)); };
await mkdir(out, { recursive: true });

// The demo scrap: a 420 x 297 mm corrugated sheet with a rectangular notch cut from one corner (an L), one hole, one damaged corner.
const OUTLINE = "0, 0\n420, 0\n420, 150\n200, 150\n200, 297\n0, 297";
const HOLE = "30, 30\n60, 30\n60, 60\n30, 60";
const DAMAGE = "380, 0\n420, 0\n420, 30\n380, 30";
const BOWTIE = "0, 0\n100, 100\n100, 0\n0, 100";
const BRIDGE_HOLE = "390, 100\n150, 250\n390, 120"; // every corner inside the L, one edge across the notch
const proposals = JSON.parse(await readFile(path.join(here, "three-proposals.json"), "utf-8")).proposals;

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true });
const page = await ctx.newPage();
page.on("pageerror", (e) => log.console_errors.push(`pageerror: ${e.message}`));
page.on("console", (m) => { if (m.type() === "error") log.console_errors.push(`console: ${m.text()}`); });
const shot = (name) => page.screenshot({ path: path.join(out, name), fullPage: true });
let failed = null;
await page.goto(`${BASE}/`);
await page.getByRole("heading", { level: 1 }).waitFor();
await page.waitForTimeout(800);
await shot("00-overview-empty.png");
try {
  await page.goto(`${BASE}/scraps`);
  await page.getByRole("button", { name: "Add scrap" }).first().click();
  const d = page.getByRole("dialog", { name: "Add a scrap" });
  await d.getByLabel("Scrap name").fill("Moving-box offcut (L, damaged)");
  await d.getByLabel("Material category").selectOption("corrugated_cardboard");
  await d.getByLabel("Material type").fill("Single wall");
  await d.getByLabel("Thickness (mm)").fill("4");
  await d.getByLabel("Quantity").fill("1");
  await d.getByLabel("Irregular outline").check();
  await d.getByLabel("Outline points (mm)").fill(BOWTIE);
  await page.waitForTimeout(400);
  const bow = (await d.textContent()) ?? "";
  step("bow-tie typed", { refused: /crosses or touches itself/i.test(bow) });
  await d.screenshot({ path: path.join(out, "01-bowtie-refused.png") });
  await d.getByLabel("Outline points (mm)").fill(OUTLINE);
  await d.getByRole("button", { name: "Add a hole" }).click();
  await d.getByLabel("Hole 1 points (mm)").fill(BRIDGE_HOLE);
  await page.waitForTimeout(400);
  const br = (await d.textContent()) ?? "";
  step("notch-bridging hole typed", { refused: /not inside the piece/i.test(br) });
  await d.screenshot({ path: path.join(out, "02-bridging-hole-refused.png") });
  await d.getByLabel("Hole 1 points (mm)").fill(HOLE);
  await d.getByRole("button", { name: "Add a damaged region" }).click();
  await d.getByLabel("Damage region 1 points (mm)").fill(DAMAGE);
  await d.getByLabel("Flute (corrugation) direction").selectOption("length");
  await page.waitForTimeout(400);
  const ok = (await d.textContent()) ?? "";
  step("valid geometry", { shown: /Valid geometry/i.test(ok), text: (ok.match(/Valid geometry[^.]*\.[0-9]*[^.]*\./i) ?? [""])[0].slice(0, 120) });
  await d.screenshot({ path: path.join(out, "03-valid-geometry.png") });
  await d.getByRole("button", { name: "Add scrap" }).click();
  await page.getByTestId("scrap-count").waitFor();
  await shot("04-scraps-list.png");
  step("scrap saved");

  await page.goto(`${BASE}/proposals`);
  await page.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals }));
  await page.getByLabel("Where did these come from? (optional)").fill("Repository sample proposals, written with the Kiro coding assistant; no AI service called");
  await page.getByRole("button", { name: "Check proposals" }).click();
  await page.getByTestId("count-verified").waitFor({ timeout: 90_000 });
  await page.waitForFunction(() => document.querySelector('[data-testid="count-verified"]')?.textContent === "3", null, { timeout: 90_000 });
  step("three proposals verified on the irregular scrap");
  await shot("05-proposals-verified.png");

  async function plan(names) {
    await page.goto(`${BASE}/production`);
    await page.getByRole("heading", { level: 1, name: "Production Plan" }).waitFor();
    for (const n of names) await page.getByLabel(`Plan ${n}`).check();
    await page.getByLabel("Only the order I chose").check();
    await page.getByRole("button", { name: "Plan production" }).click();
    await page.getByTestId("plan-result").waitFor({ timeout: 120_000 });
    return ((await page.getByTestId("plan-result").textContent()) ?? "");
  }
  async function save(n) {
    await page.getByRole("button", { name: /^Save \d+ remnant\(s\) and mark 1 piece\(s\) as cut$/ }).click();
    await page.getByText("Saved.", { exact: true }).waitFor();
    step(`plan ${n} saved`);
  }
  let txt = await plan(["Pen and brush cross divider"]);
  step("plan 1 divider on the irregular scrap", { checkPassed: /independent plan check passed/i.test(txt), heuristic: /Heuristic/i.test(txt) });
  await shot("06-plan-1.png");
  await save(1);
  await page.reload();
  await page.getByTestId("remnant-ledger").waitFor();
  await shot("07-plan-1-saved-ledger.png");
  txt = await plan(["Cardboard phone stand"]);
  step("plan 2 stand on the saved remnant", { checkPassed: /independent plan check passed/i.test(txt), fromRemnant: /RMN-/.test(txt) });
  await shot("08-plan-2.png");
  await save(2);
  txt = await plan(["Second cross divider"]);
  step("plan 3 second divider on the remnant of the remnant", { checkPassed: /independent plan check passed/i.test(txt) });
  await shot("09-plan-3.png");
  await save(3);
  await page.reload();
  await page.getByTestId("remnant-ledger").waitFor();
  const ledger = (await page.getByTestId("remnant-ledger").textContent()) ?? "";
  step("ledger after three plans", { remnantIds: (ledger.match(/RMN-[0-9a-f]+/g) ?? []).length });
  await shot("10-ledger.png");

  await page.goto(`${BASE}/scraps`);
  await page.getByRole("link", { name: /Moving-box offcut/ }).first().click();
  await page.getByRole("heading", { level: 1, name: /Moving-box offcut/ }).waitFor();
  const det = (await page.locator("main").textContent()) ?? "";
  step("scrap detail", { lockNotice: /locked|cannot be deleted|saved plan/i.test(det) });
  await shot("11-scrap-locked.png");
  await page.goto(`${BASE}/scraps`);
  await page.getByTestId("scrap-lineage").waitFor();
  await page.waitForTimeout(500);
  await shot("12-scraps-locked.png");
  await page.goto(`${BASE}/`);
  await page.getByTestId("reuse-summary").waitFor();
  await page.waitForTimeout(800);
  await shot("13-overview-with-ledger.png");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${BASE}/`);
  await page.getByTestId("reuse-summary").waitFor();
  await shot("14-overview-mobile.png");
  await page.goto(`${BASE}/scraps`);
  await page.getByTestId("scrap-card").first().waitFor();
  await shot("15-scraps-mobile.png");
} catch (e) {
  failed = String(e).slice(0, 400);
  step("FAILED", { error: failed });
  await shot("99-failure.png").catch(() => {});
}
log.total_s = Math.round((Date.now() - t0) / 100) / 10;
await writeFile(path.join(out, "rehearsal-log.json"), JSON.stringify(log, null, 2), "utf-8");
await browser.close();
process.exit(failed ? 1 : 0);
