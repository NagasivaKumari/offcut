/**
 * Drives the REAL application (web app :3000, engine :8000) through the production-planning workflow in fresh browser profiles
 * and saves what it sees. Nothing is mocked and nothing is drawn here: every picture is a screenshot of the running app.
 *
 *   Profile A: successive reuse across three plans (original scrap -> divider -> remnant -> phone stand -> remnant -> second divider -> remnant)
 *   Profile B: two products planned together with the full order search
 *
 * Run from the repository root with both servers up (node scripts/dev.mjs):  node submission/capture/capture-production.mjs
 * Output: submission/evidence/production/*.png and production-journey-log.json. Playwright comes from frontend/node_modules.
 */
import { createRequire } from "node:module";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..", "..");
const out = path.join(root, "submission", "evidence", "production");
const require = createRequire(path.join(root, "frontend", "package.json"));
const { chromium, expect } = require("@playwright/test");
const BASE = process.env.OFFCUT_WEB_URL ?? "http://localhost:3000";
const CORRUGATED_4MM = "sc-b130f378fa26";
const log = { started_utc: new Date().toISOString(), base: BASE, steps: [], console_errors: [] };
const step = (name, detail = {}) => { log.steps.push({ name, ...detail }); console.log("step:", name, JSON.stringify(detail)); };

await mkdir(out, { recursive: true });
const divider = JSON.parse(await readFile(path.join(root, "prototype", "pen-brush-divider", "proposal.json"), "utf-8"));
const stand = { ...JSON.parse(await readFile(path.join(root, "backend", "tests", "data", "phone_stand.flat-sheet-2.json"), "utf-8")), stock_group: CORRUGATED_4MM };
const second = { ...divider, name: "Second cross divider" };

const browser = await chromium.launch();

async function newProfile() {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => log.console_errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") log.console_errors.push(`console: ${m.text()}`); });
  return { ctx, page };
}

async function addScrapAndCheck(page, proposals) {
  await page.goto(`${BASE}/scraps`);
  await page.getByRole("button", { name: "Add scrap" }).first().click();
  const d = page.getByRole("dialog", { name: "Add a scrap" });
  await d.getByLabel("Scrap name").fill("Moving-box offcut");
  await d.getByLabel("Material category").selectOption("corrugated_cardboard");
  await d.getByLabel("Material type").fill("Single wall");
  await d.getByLabel("Length (mm)").fill("420");
  await d.getByLabel("Width (mm)").fill("297");
  await d.getByLabel("Thickness (mm)").fill("4");
  await d.getByLabel("Quantity").fill("1");
  await d.getByRole("button", { name: "Add scrap" }).click();
  await page.getByTestId("scrap-count").waitFor();
  await page.goto(`${BASE}/proposals`);
  await page.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals }));
  await page.getByLabel("Where did these come from? (optional)").fill("Repository sample proposals, written with the Kiro coding assistant; no AI service called");
  await page.getByRole("button", { name: "Check proposals" }).click();
  await expect(page.getByTestId("count-verified")).toHaveText(String(proposals.length), { timeout: 90_000 });
}

async function plan(page, names, { all = false } = {}) {
  await page.goto(`${BASE}/production`);
  await page.getByRole("heading", { level: 1, name: "Production Plan" }).waitFor();
  for (const n of names) await page.getByLabel(`Plan ${n}`).check();
  await page.getByLabel(all ? "Try every order of the products" : "Only the order I chose").check();
  const t0 = Date.now();
  await page.getByRole("button", { name: "Plan production" }).click();
  await page.getByTestId("plan-result").waitFor({ timeout: 120_000 });
  return Date.now() - t0;
}

const shotPage = (page, name) => page.screenshot({ path: path.join(out, name), fullPage: true });
const shotEl = (loc, name) => loc.screenshot({ path: path.join(out, name) });

try {
  // ---- Profile A: successive reuse across plans ----
  const A = await newProfile();
  const pa = A.page;
  await addScrapAndCheck(pa, [divider, stand, second]);
  await pa.goto(`${BASE}/production`);
  await pa.getByRole("heading", { level: 1, name: "Production Plan" }).waitFor();
  await pa.getByText("Verified proposals").first().waitFor().catch(() => {});
  await shotPage(pa, "01-production-before-planning.png");

  let ms = await plan(pa, ["Pen and brush cross divider"]);
  step("plan-1-divider-on-original", { ms });
  await shotPage(pa, "02-plan-1-divider-full-page.png");
  await shotEl(pa.getByRole("region", { name: /Manufacturing plan/ }), "03-plan-1-geometry.png");
  await shotEl(pa.getByRole("region", { name: /Material quantities and utilization/ }), "04-plan-1-quantities.png");
  await shotEl(pa.getByRole("region", { name: /Material lineage/ }), "05-plan-1-lineage.png");
  const dl = pa.waitForEvent("download");
  await pa.getByRole("button", { name: /Cutting sheet \(SVG\): Pen and brush cross divider on SCR-/ }).click();
  const d = await dl;
  await d.saveAs(path.join(out, d.suggestedFilename()));
  step("downloaded-sheet", { file: d.suggestedFilename() });
  await shotEl(pa.getByRole("region", { name: /Fabrication files/ }), "06-plan-1-fabrication.png");
  await shotEl(pa.getByRole("region", { name: /Remnants for reuse/ }), "07-plan-1-save-panel.png");
  await pa.getByRole("button", { name: /^Save \d+ remnant\(s\) and mark 1 piece\(s\) as cut$/ }).click();
  await pa.getByText("Saved.", { exact: true }).waitFor();
  await shotPage(pa, "08-plan-1-saved.png");

  await pa.reload();
  await pa.getByTestId("remnant-ledger").waitFor();
  await shotEl(pa.getByRole("region", { name: /Stock to plan from/ }), "09-after-reload-stock-is-the-remnant.png");

  ms = await plan(pa, ["Cardboard phone stand"]);
  step("plan-2-stand-on-saved-remnant", { ms });
  await shotEl(pa.getByTestId("plan-result"), "10-plan-2-stand-on-remnant.png");
  await pa.getByRole("button", { name: /^Save \d+ remnant\(s\) and mark 1 piece\(s\) as cut$/ }).click();
  await pa.getByText("Saved.", { exact: true }).waitFor();

  ms = await plan(pa, ["Second cross divider"]);
  step("plan-3-divider-on-remnant-of-remnant", { ms });
  await shotEl(pa.getByTestId("plan-result"), "11-plan-3-on-remnant-of-remnant.png");
  await pa.getByRole("button", { name: /^Save \d+ remnant\(s\) and mark 1 piece\(s\) as cut$/ }).click();
  await pa.getByText("Saved.", { exact: true }).waitFor();
  await pa.reload();
  await shotEl(pa.getByRole("region", { name: /Saved remnants and cut ledger/ }), "12-ledger-after-three-plans.png");
  const ledger = await pa.getByTestId("remnant-ledger").innerText();
  step("ledger", { remnant_ids: [...new Set(ledger.match(/RMN-[0-9a-f]{14}/g) ?? [])].length });
  await A.ctx.close();

  // ---- Profile B: two products in one plan, every order tried ----
  const B = await newProfile();
  await addScrapAndCheck(B.page, [divider, stand]);
  ms = await plan(B.page, ["Pen and brush cross divider", "Cardboard phone stand"], { all: true });
  step("plan-two-products-all-orders", { ms });
  await shotPage(B.page, "13-two-products-one-plan.png");
  await shotEl(B.page.getByTestId("search-summary"), "14-search-summary-heuristic.png");
  await shotEl(B.page.getByRole("region", { name: /Manufacturing plan/ }), "15-two-products-geometry.png");
  await B.ctx.close();
} catch (e) {
  log.failure = String(e);
  console.error("capture failed:", e);
  process.exitCode = 1;
} finally {
  log.finished_utc = new Date().toISOString();
  await writeFile(path.join(out, "production-journey-log.json"), JSON.stringify(log, null, 2) + "\n", "utf-8");
  await browser.close();
}
