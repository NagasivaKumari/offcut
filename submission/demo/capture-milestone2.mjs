/**
 * Milestone 2 capture and checks against the REAL running app (web :3000, engine :8000). Nothing is mocked.
 * Walks the Production Plan result-first flow, asserts what the page promises, and writes screenshots and a log to
 * submission/demo/milestone2/. It never writes to submission/demo/rehearsal/ or design-milestone/. It is not part of the product.
 *
 * Run from the repository root with both servers up (node scripts/dev.mjs):  node submission/demo/capture-milestone2.mjs
 */
import { createRequire } from "node:module";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..", "..");
const out = path.join(here, "milestone2");
const require = createRequire(path.join(root, "frontend", "package.json"));
const { chromium } = require("@playwright/test");
const BASE = process.env.OFFCUT_WEB_URL ?? "http://localhost:3000";
const log = { started_utc: new Date().toISOString(), base: BASE, checks: [], console_errors: [] };
const t0 = Date.now();
const check = (name, ok, detail = "") => { log.checks.push({ name, ok: !!ok, detail, at_s: Math.round((Date.now() - t0) / 100) / 10 }); console.log(ok ? "PASS" : "FAIL", name, detail); };
await mkdir(out, { recursive: true });
const OUTLINE = "0, 0\n420, 0\n420, 150\n200, 150\n200, 297\n0, 297";
const HOLE = "30, 30\n60, 30\n60, 60\n30, 60";
const DAMAGE = "380, 0\n420, 0\n420, 30\n380, 30";
const proposals = JSON.parse(await readFile(path.join(here, "three-proposals.json"), "utf-8")).proposals;
const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true });
const page = await ctx.newPage();
page.on("pageerror", (e) => log.console_errors.push(`pageerror: ${e.message}`));
page.on("console", (m) => { if (m.type() === "error") log.console_errors.push(`console: ${m.text()}`); });
const shot = (name, full = true) => page.screenshot({ path: path.join(out, name), fullPage: full });
const top = async (sel) => page.evaluate((s) => document.querySelector(s)?.getBoundingClientRect().top ?? null, sel);
let failed = null;
try {
  // 1. empty state: no scraps, no proposals
  await page.goto(`${BASE}/production`);
  await page.getByRole("heading", { level: 1, name: "Production Plan" }).waitFor();
  await page.getByText("No stock to plan from").waitFor();
  check("empty state explains the three steps", await page.getByRole("region", { name: "How planning works" }).isVisible());
  check("empty state: Plan production is disabled", await page.getByRole("button", { name: "Plan production" }).isDisabled());
  await shot("20-production-empty.png");

  // 2. a real irregular scrap and three real proposals
  await page.goto(`${BASE}/scraps`);
  await page.getByRole("button", { name: "Add scrap" }).first().click();
  const d = page.getByRole("dialog", { name: "Add a scrap" });
  await d.getByLabel("Scrap name").fill("Moving-box offcut (L, damaged)");
  await d.getByLabel("Material category").selectOption("corrugated_cardboard");
  await d.getByLabel("Material type").fill("Single wall");
  await d.getByLabel("Thickness (mm)").fill("4");
  await d.getByLabel("Quantity").fill("1");
  await d.getByLabel("Irregular outline").check();
  await d.getByLabel("Outline points (mm)").fill(OUTLINE);
  await d.getByRole("button", { name: "Add a hole" }).click();
  await d.getByLabel("Hole 1 points (mm)").fill(HOLE);
  await d.getByRole("button", { name: "Add a damaged region" }).click();
  await d.getByLabel("Damage region 1 points (mm)").fill(DAMAGE);
  await d.getByLabel("Flute (corrugation) direction").selectOption("length");
  await d.getByRole("button", { name: "Add scrap" }).click();
  await page.getByTestId("scrap-count").waitFor();
  await page.goto(`${BASE}/proposals`);
  await page.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals }));
  await page.getByLabel("Where did these come from? (optional)").fill("Repository sample proposals, written with the Kiro coding assistant; no AI service called");
  await page.getByRole("button", { name: "Check proposals" }).click();
  await page.waitForFunction(() => document.querySelector('[data-testid="count-verified"]')?.textContent === "3", null, { timeout: 90_000 });

  async function planHeading() { return ((await page.getByTestId("plan-result").getByRole("heading", { level: 2 }).first().textContent()) ?? "").match(/PLN-[0-9a-f]{14}/)?.[0] ?? ""; }
  async function planFrom(name) {
    for (const n of [name]) await page.getByLabel(`Plan ${n}`).check();
    await page.getByLabel("Only the order I chose").check();
    await page.getByRole("button", { name: "Plan production" }).click();
    await page.getByTestId("plan-result").waitFor({ timeout: 120_000 });
  }

  // 3. ready to plan, before planning
  await page.goto(`${BASE}/production`);
  await page.getByLabel("Plan Pen and brush cross divider").waitFor();
  check("before a plan the setup is shown", await page.getByRole("heading", { name: "1. Stock to plan from" }).isVisible());
  await shot("21-production-ready.png");

  // 4. first plan: result first
  await planFrom("Pen and brush cross divider");
  const plan1 = await planHeading();
  check("first plan has a plan id", /^PLN-[0-9a-f]{14}$/.test(plan1), plan1);
  const res = page.getByTestId("plan-result");
  const text1 = (await res.textContent()) ?? "";
  check("result header: independent check status visible", /Independent check passed/.test(text1));
  check("result header: heuristic and orders evaluated visible", /Heuristic · best of 1 order\(s\) tried/.test(text1) && /not proven optimal/.test(text1));
  check("result header: allocation status visible", /1 of 1 product\(s\) allocated/.test(text1));
  check("result header: verification label of the product visible", /Joints verified/.test(text1));
  check("result header: says remnants are not saved yet", /Not saved yet/.test(text1));
  check("setup is folded away after a plan", !(await page.getByRole("button", { name: "Plan production" }).isVisible().catch(() => false)));
  check("the way back to the settings is offered", await page.getByRole("button", { name: "Change plan settings" }).isVisible());
  const yHead = await top('[data-testid="plan-result"]');
  check("the result is at the top of the page content (within 400px of the viewport top)", yHead !== null && yHead < 400, `top=${yHead}`);
  check("the reuse chain is on the first screen", await page.getByTestId("reuse-chain").evaluate((el) => el.getBoundingClientRect().top < 900));
  check("limitations are shown with the result", await res.getByText("What this does and does not claim.").isVisible());
  check("existing geometry views are still present", (await page.getByTestId("part-shape").count()) > 0 && (await page.getByTestId("remnant-shape").count()) > 0);
  await page.evaluate(() => window.scrollTo(0, 0));
  await shot("22-first-plan-first-screen.png", false);
  await shot("22-first-plan.png");

  // 5. settings reopen in place
  await page.getByRole("button", { name: "Change plan settings" }).click();
  check("settings reopen", await page.getByRole("button", { name: "Plan production" }).isVisible());
  check("settings reopen above the chain", (await top("#plan-settings")) < (await top('[data-testid="reuse-chain"]')));
  await shot("23-settings-reopened.png");
  await page.getByRole("button", { name: "Hide plan settings" }).click();
  check("settings fold again", !(await page.getByRole("button", { name: "Plan production" }).isVisible().catch(() => false)));

  // 6. save, then plan the next product from the remnant
  await page.getByRole("button", { name: /^Save \d+ remnant\(s\) and mark 1 piece\(s\) as cut$/ }).click();
  await page.getByText("Saved.", { exact: true }).waitFor();
  check("after saving the header says so and offers reuse", /Remnants saved/.test((await res.textContent()) ?? "") && await page.getByRole("button", { name: "Plan the next product from the remnants" }).isVisible());
  await page.evaluate(() => window.scrollTo(0, 0));
  await shot("24-first-plan-saved.png", false);
  await page.getByRole("button", { name: "Plan the next product from the remnants" }).click();
  check("the next-product button opens the settings", await page.getByRole("button", { name: "Plan production" }).isVisible());
  check("the saved remnant is offered as stock", /Remnant of/.test((await page.locator("#plan-settings").textContent()) ?? ""));
  check("the previous result stays until the next plan", await page.getByTestId("plan-result").isVisible());
  await planFrom("Cardboard phone stand");
  const plan2 = await planHeading();
  check("second plan is a different plan", /^PLN-/.test(plan2) && plan2 !== plan1, plan2);
  const trail2 = (await page.getByTestId("reuse-trail").textContent()) ?? "";
  check("second plan: history shows the earlier plan and its saved remnant", trail2.includes(plan1) && /RMN-/.test(trail2) && /Original scrap/.test(trail2), trail2.slice(0, 160));
  check("second plan: stock is a saved remnant", /saved remnant/.test((await page.getByTestId("product-sources").textContent()) ?? ""));
  await page.evaluate(() => window.scrollTo(0, 0));
  await shot("25-second-plan-first-screen.png", false);
  await shot("25-second-plan-remnant-reuse.png");
  await page.getByRole("button", { name: /^Save \d+ remnant\(s\) and mark 1 piece\(s\) as cut$/ }).click();
  await page.getByText("Saved.", { exact: true }).waitFor();

  // 7. remnant of a remnant
  await page.getByRole("button", { name: "Plan the next product from the remnants" }).click();
  await planFrom("Second cross divider");
  const plan3 = await planHeading();
  const trail3 = (await page.getByTestId("reuse-trail").textContent()) ?? "";
  check("third plan: history shows both earlier plans", trail3.includes(plan1) && trail3.includes(plan2), trail3.slice(0, 200));
  check("third plan: history has two saved remnants before this plan", (trail3.match(/Saved remnant/g) ?? []).length === 2);
  check("third plan passed the independent check", /Independent check passed/.test((await page.getByTestId("plan-result").textContent()) ?? ""));
  await page.evaluate(() => window.scrollTo(0, 0));
  await shot("26-third-plan-first-screen.png", false);
  await shot("26-third-plan-remnant-of-remnant.png");
  check("three distinct plans", new Set([plan1, plan2, plan3]).size === 3);

  // 8. mobile
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await shot("27-mobile-third-plan-first-screen.png", false);
  await shot("27-mobile-third-plan.png");
  const wide = await page.evaluate(() => [...document.querySelectorAll("main *")].filter((e) => e.getBoundingClientRect().right > window.innerWidth + 1 && !e.closest(".table-wrap")).slice(0, 6).map((e) => `${e.tagName.toLowerCase()}.${String(e.className?.baseVal ?? e.className).slice(0, 40)} right=${Math.round(e.getBoundingClientRect().right)}`));
  check("mobile: no horizontal scroll", await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), (await page.evaluate(() => `${document.documentElement.scrollWidth} vs ${window.innerWidth}`)) + " " + wide.join("; "));
  await page.goto(`${BASE}/production`);
  await page.getByLabel("Plan Pen and brush cross divider").waitFor();
  await shot("28-mobile-production-setup.png");
} catch (e) {
  failed = String(e).slice(0, 500);
  check("run completed", false, failed);
  await shot("99-failure.png").catch(() => {});
}
check("no console errors or uncaught exceptions", log.console_errors.length === 0, log.console_errors.join(" | ").slice(0, 300));
log.total_s = Math.round((Date.now() - t0) / 100) / 10;
log.passed = log.checks.filter((c) => c.ok).length;
log.failed = log.checks.filter((c) => !c.ok).length;
await writeFile(path.join(out, "milestone2-log.json"), JSON.stringify(log, null, 2), "utf-8");
await browser.close();
process.exit(failed || log.failed ? 1 : 0);
