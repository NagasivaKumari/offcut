/**
 * Milestone 3 capture and checks against the REAL running app (web :3000, engine :8000): Check Proposals, proposal vs verification.
 * Real scraps are typed into the real form (an L with a hole and damage, a plywood piece, shoebox lids; in a second browser a U-shaped
 * scrap), real proposals are checked by the real engine, and the page is asserted on what the engine returned.
 * The only test double is a malformed engine answer injected into the network on purpose, to see the app refuse it.
 * Writes screenshots and a log to submission/demo/milestone3/. Never writes to rehearsal/, design-milestone/ or milestone2/.
 *
 * Run from the repository root with both servers up (node scripts/dev.mjs):  node submission/demo/capture-milestone3.mjs
 */
import { createRequire } from "node:module";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..", "..");
const out = path.join(here, "milestone3");
const require = createRequire(path.join(root, "frontend", "package.json"));
const { chromium } = require("@playwright/test");
const BASE = process.env.OFFCUT_WEB_URL ?? "http://localhost:3000";
const log = { started_utc: new Date().toISOString(), base: BASE, checks: [], console_errors: [] };
const t0 = Date.now();
const check = (name, ok, detail = "") => { log.checks.push({ name, ok: !!ok, detail: String(detail).slice(0, 300), at_s: Math.round((Date.now() - t0) / 100) / 10 }); console.log(ok ? "PASS" : "FAIL", name, String(detail).slice(0, 200)); };
await mkdir(out, { recursive: true });

const fixture = JSON.parse(await readFile(path.join(root, "frontend", "test", "fixtures", "proposals-evidence.json"), "utf-8"));
const proposals = fixture.cases.l_scrap.request.proposals.filter((p) => !/label only/.test(p.name));       // nine proposals, real sample data
const divider1 = proposals.find((p) => p.name === "Pen and brush cross divider" && p.schema === "flat-sheet/1");
const OUTLINE = "0, 0\n420, 0\n420, 150\n200, 150\n200, 297\n0, 297";
const HOLE = "30, 30\n60, 30\n60, 60\n30, 60";
const DAMAGE = "380, 0\n420, 0\n420, 30\n380, 30";
const U = "0, 0\n200, 0\n200, 200\n160, 200\n160, 40\n40, 40\n40, 200\n0, 200";

const browser = await chromium.launch();
function newPage(ctx) {
  const page = ctx.newPage();
  return page.then((p) => { p.on("pageerror", (e) => log.console_errors.push(`pageerror: ${e.message}`)); p.on("console", (m) => { if (m.type() === "error") log.console_errors.push(`console: ${m.text()}`); }); return p; });
}
async function addScrap(page, { name, category, type, thickness, length, width, qty = 1, outline, hole, damage, flute }) {
  await page.goto(`${BASE}/scraps`);
  await page.getByRole("button", { name: "Add scrap" }).first().click();
  const d = page.getByRole("dialog", { name: "Add a scrap" });
  await d.getByLabel("Scrap name").fill(name);
  await d.getByLabel("Material category").selectOption(category);
  await d.getByLabel("Material type").fill(type);
  await d.getByLabel("Thickness (mm)").fill(String(thickness));
  await d.getByLabel("Quantity").fill(String(qty));
  if (outline) {
    await d.getByLabel("Irregular outline").check();
    await d.getByLabel("Outline points (mm)").fill(outline);
    if (hole) { await d.getByRole("button", { name: "Add a hole" }).click(); await d.getByLabel("Hole 1 points (mm)").fill(hole); }
    if (damage) { await d.getByRole("button", { name: "Add a damaged region" }).click(); await d.getByLabel("Damage region 1 points (mm)").fill(damage); }
    if (flute) await d.getByLabel("Flute (corrugation) direction").selectOption(flute);
  } else {
    await d.getByLabel("Length (mm)").fill(String(length));
    await d.getByLabel("Width (mm)").fill(String(width));
  }
  await d.getByRole("button", { name: "Add scrap" }).click();
  await d.waitFor({ state: "hidden" });
}
const card = (page, name, nth = 0) => page.getByRole("article", { name }).nth(nth);
const pathVertices = (d) => (d.match(/[ML]/g) ?? []).length;
let failed = null;
try {
  // ---------------------------------------------------------------- 1. empty state, then real material
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true });
  const page = await newPage(ctx);
  await page.goto(`${BASE}/proposals`);
  await page.getByRole("heading", { level: 1, name: "Check Proposals" }).waitFor();
  await page.getByText("No proposals checked yet").waitFor();
  check("empty state: no report, a next action", await page.getByRole("button", { name: "Load sample proposals" }).first().isVisible());
  await page.screenshot({ path: path.join(out, "30-proposals-empty.png"), fullPage: true });

  await addScrap(page, { name: "Moving-box offcut (L, damaged)", category: "corrugated_cardboard", type: "Single wall", thickness: 4, outline: OUTLINE, hole: HOLE, damage: DAMAGE, flute: "length" });
  await addScrap(page, { name: "Plywood offcut", category: "plywood", type: "Birch", thickness: 6, length: 300, width: 200 });
  await addScrap(page, { name: "Shoebox lids", category: "cardboard", type: "Lid", thickness: 4, length: 200, width: 150, qty: 2 });

  // ---------------------------------------------------------------- 2. check nine real proposals
  await page.goto(`${BASE}/proposals`);
  await page.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals }));
  await page.getByLabel("Where did these come from? (optional)").fill("Repository sample proposals, written with the Kiro coding assistant; no AI service called");
  await page.getByRole("button", { name: "Check proposals" }).click();
  await page.getByTestId("proposal-report").waitFor({ timeout: 120_000 });
  const counts = await page.getByTestId("proposal-counts").textContent();
  check("nine proposals were checked by the engine", /Proposed\s*9/.test(counts ?? ""), counts);

  // result first
  const yReport = await page.getByTestId("proposal-report").evaluate((el) => el.getBoundingClientRect().top + window.scrollY);   // position on the page, not in the scrolled window
  const yInput = await page.getByLabel("Proposal JSON").count();
  check("result first: the report is at the top and the editor is folded away", yReport < 400 && yInput === 0, `report top on page=${Math.round(yReport)} editor mounted=${yInput}`);
  check("after the check the window is at the report, not left at the Check button", await page.evaluate(() => { const r = document.querySelector("[data-testid=proposal-report]").getBoundingClientRect(); return r.top < 300 && r.bottom > 0; }));
  check("the way back to the editor is offered", await page.getByRole("button", { name: /Edit proposals or material/ }).isVisible());
  check("the material checked against is shown at its real shape", (await page.getByTestId("materials-checked").locator("[data-testid=scrap-shape-svg]").count()) === 3);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: path.join(out, "31-checked-first-screen.png") });
  await page.screenshot({ path: path.join(out, "31-checked-full.png"), fullPage: true });

  // ---------------------------------------------------------------- 3. every card shows the ladder from the engine's stage
  const cards = page.getByTestId("proposal-card");
  const n = await cards.count();
  let ladderOk = 0, stageOk = 0;
  for (let i = 0; i < n; i++) {
    const c = cards.nth(i);
    const stage = await c.getAttribute("data-stage");
    const order = ["rejected", "compiled", "parts_fit_stock", "layout_verified", "joints_verified"];
    const reached = await c.locator('[data-testid="verification-ladder"] [data-state="reached"]').count();
    if (await c.getByTestId("verification-ladder").isVisible()) ladderOk++;
    if (reached === order.indexOf(stage)) stageOk++;
  }
  check("every card has a verification ladder", ladderOk === n, `${ladderOk}/${n}`);
  check("the rungs shown as reached equal the engine's stage on every card", stageOk === n, `${stageOk}/${n}`);

  // ---------------------------------------------------------------- 4. a verified proposal: geometry evidence at the real outline
  const stand = card(page, "Cardboard phone stand");
  check("verified: the badge is the engine's label", /Layout verified/.test((await stand.textContent()) ?? "") && (await stand.getAttribute("data-stage")) === "layout_verified");
  check("verified: the joints rung says why it was not reached, without calling it verified", /Joint check \(each joint on its own\)/.test((await stand.getByTestId("verification-ladder").textContent()) ?? "") && !/Joints verified/.test((await stand.textContent()) ?? ""));
  const outlineD = await stand.getByTestId("evidence-outline").first().getAttribute("d");
  check("evidence: the sheet is drawn at the L's real six-point outline, not a rectangle", pathVertices(outlineD ?? "") === 6, outlineD);
  check("evidence: the hole and the damaged corner are drawn", (await stand.getByTestId("evidence-excluded").count()) === 2);
  check("evidence: all four parts are drawn", (await stand.locator(".lc-part").count()) === 4);
  await stand.scrollIntoViewIfNeeded();
  await stand.screenshot({ path: path.join(out, "32-verified-card.png") });

  // joints verified
  const crossV2 = card(page, "Pen and brush cross divider", 1);
  check("joints verified: every rung reached", (await crossV2.getAttribute("data-stage")) === "joints_verified" && (await crossV2.locator('[data-testid="verification-ladder"] [data-state="reached"]').count()) === 4);
  await crossV2.screenshot({ path: path.join(out, "33-joints-verified-card.png") });

  // ---------------------------------------------------------------- 5. failures: what failed, why, measured value and limit, which part
  const planter = card(page, "Long planter cross (480 mm)");
  check("stock failure: stopped at 'Parts fit stock' and names C4", /Needs C4 Fit to stock sizes, C9/.test((await planter.getByTestId("ladder-why").textContent()) ?? "") && /C4 Fit to stock sizes: did not pass/.test((await planter.getByTestId("ladder-why").textContent()) ?? ""));
  const planterText = (await planter.textContent()) ?? "";
  check("failure shows the part, the measured value and the limit", /PANEL_A/.test(planterText) && /Measured/.test(planterText) && /480 mm/.test(planterText) && /410 mm/.test(planterText), planterText.match(/Measured[^L]{0,40}Limit[^A-Z]{0,20}/)?.[0]);
  check("no layout: the real shapes and the 480 mm part are drawn side by side and labelled 'not a layout'",
    (await planter.getByTestId("evidence-side-by-side").count()) === 1 && /Not a layout/.test(planterText) && (await planter.getByTestId("side-part").count()) === 2);
  await planter.scrollIntoViewIfNeeded();
  await planter.screenshot({ path: path.join(out, "34-stock-failure-card.png") });

  const bookend = card(page, "Bookend cross (3 mm board)");
  check("thickness incompatibility: material verdict and thickness numbers", /Not compatible/.test((await bookend.textContent()) ?? "") && /THICKNESS_TOO_THICK/.test((await bookend.textContent()) ?? ""));
  const tight = card(page, "Tight-slot cross (deliberately infeasible)");
  check("geometry compilation failure: rejected at the compiler with numbers", (await tight.getAttribute("data-stage")) === "rejected" && /SLOT_WIDTH/.test((await tight.textContent()) ?? "") && /3 mm/.test((await tight.textContent()) ?? "") && /4\.2 mm/.test((await tight.textContent()) ?? ""));
  check("a rejection before the material check says there is no geometry to show", (await tight.getByTestId("no-geometry").count()) === 1);
  await tight.scrollIntoViewIfNeeded();
  await tight.screenshot({ path: path.join(out, "35-compile-failure-card.png") });
  const collide = card(page, "Unslotted cross (deliberately infeasible)");
  check("assembly collision: compiled, then stopped before 'Parts fit stock'", (await collide.getAttribute("data-stage")) === "compiled" && /ASSEMBLY_COLLISION/.test((await collide.textContent()) ?? ""));

  // ---------------------------------------------------------------- 6. next actions
  check("verified: it can be opened and used in Production Plan", (await stand.getByRole("link", { name: /Open layout, assembly and cutting files/ }).count()) === 1 && (await stand.getByRole("link", { name: "Use in Production Plan" }).count()) === 1);
  check("rejected: it can be edited, and cannot be planned", (await tight.getByRole("button", { name: "Edit this proposal" }).count()) === 1 && (await tight.getByRole("link", { name: "Use in Production Plan" }).count()) === 0);
  check("a stock rejection offers adding or changing a scrap", (await planter.getByRole("link", { name: "Add or change a scrap" }).count()) === 1);

  // ---------------------------------------------------------------- 7. revise a rejected proposal and check again
  await tight.getByRole("button", { name: "Edit this proposal" }).click();
  const editor = page.getByLabel("Proposal JSON");
  await editor.waitFor();
  const loaded = await editor.inputValue();
  check("the rejected proposal's JSON is in the editor", /Tight-slot cross/.test(loaded) && !/Long planter/.test(loaded));
  check("editing after a check warns that the report is for the earlier text", await page.getByTestId("edited-since-check").isVisible());
  await page.screenshot({ path: path.join(out, "36-revise-editor.png") });
  await editor.fill(loaded.replace(/"width_mm": 3(\.0)?\b/g, '"width_mm": 4.2'));
  await page.getByRole("button", { name: "Check proposals" }).click();
  await page.waitForFunction(() => document.querySelector('[data-testid="count-proposed"]')?.textContent === "1", null, { timeout: 120_000 });
  const fixedCard = page.getByTestId("proposal-card").first();
  const fixedStage = await fixedCard.getAttribute("data-stage");
  check("rechecked after the edit: the engine now reaches a verified stage", /layout_verified|joints_verified/.test(fixedStage ?? ""), fixedStage);
  check("the warning is gone after rechecking", (await page.getByTestId("edited-since-check").count()) === 0);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: path.join(out, "37-rechecked.png") });

  // ---------------------------------------------------------------- 8. add a verified proposal to Production Plan
  await fixedCard.getByRole("link", { name: "Use in Production Plan" }).click();
  await page.getByRole("heading", { level: 1, name: "Production Plan" }).waitFor();
  check("Production Plan lists the verified proposal for planning", (await page.getByLabel(/^Plan Tight-slot cross/).count()) === 1);
  await page.screenshot({ path: path.join(out, "38-production-lists-it.png") });

  // ---------------------------------------------------------------- 9. incomplete or malformed engine answer
  await page.route("**/api/v2/proposals/evaluate", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ counts: { proposed: 1 }, results: [{ name: "x" }] }) }));
  await page.goto(`${BASE}/proposals`);
  await page.getByRole("button", { name: /Edit proposals or material|Check proposals/ }).first().waitFor();
  if (await page.getByLabel("Proposal JSON").count() === 0) await page.getByRole("button", { name: /Edit proposals or material/ }).click();
  await page.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals: [divider1] }));
  const before = await page.getByTestId("proposal-counts").textContent();
  await page.getByRole("button", { name: "Check proposals" }).click();
  await page.getByRole("alert").first().waitFor({ timeout: 30_000 });
  const alertText = (await page.getByRole("alert").first().textContent()) ?? "";
  check("an incomplete engine answer is refused with a message, not shown as a result", alertText.length > 10, alertText);
  check("the earlier saved report is not replaced by it", (await page.getByTestId("proposal-counts").textContent()) === before);
  await page.screenshot({ path: path.join(out, "39-malformed-answer.png"), fullPage: false });
  await page.unroute("**/api/v2/proposals/evaluate");
  await ctx.close();

  // ---------------------------------------------------------------- 10. a U-shaped scrap: the bounding box would hold the part, the polygon does not
  const ctx2 = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const p2 = await newPage(ctx2);
  await addScrap(p2, { name: "U offcut", category: "corrugated_cardboard", type: "Single wall", thickness: 4, outline: U });
  await p2.goto(`${BASE}/proposals`);
  await p2.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals: [divider1] }));
  await p2.getByRole("button", { name: "Check proposals" }).click();
  await p2.getByTestId("proposal-report").waitFor({ timeout: 120_000 });
  const u = p2.getByTestId("proposal-card").first();
  const uText = (await u.textContent()) ?? "";
  check("layout failure on a U-shaped scrap: C9 stopped it, NOTHING_PLACED", /C9 Cut layout and independent validation: did not pass/.test(uText) && /NOTHING_PLACED/.test(uText), uText.match(/NOTHING_PLACED[^.]{0,80}/)?.[0]);
  const sideMat = u.getByTestId("side-material").first();
  check("the U is drawn as an eight-point polygon, beside the real 120 mm part", pathVertices((await sideMat.getAttribute("d")) ?? "") === 8 && (await u.getByTestId("side-part").count()) === 2);
  check("it is labelled as not a layout", /Not a layout/.test(uText));
  await u.screenshot({ path: path.join(out, "40-u-scrap-layout-failure.png") });
  await ctx2.close();

  // ---------------------------------------------------------------- 11. mobile
  const ctx3 = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const p3 = await newPage(ctx3);
  await addScrap(p3, { name: "Moving-box offcut (L, damaged)", category: "corrugated_cardboard", type: "Single wall", thickness: 4, outline: OUTLINE, hole: HOLE, damage: DAMAGE, flute: "length" });
  await addScrap(p3, { name: "Plywood offcut", category: "plywood", type: "Birch", thickness: 6, length: 300, width: 200 });
  await p3.goto(`${BASE}/proposals`);
  await p3.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals: proposals.filter((p) => /phone stand|Long planter|Tight-slot/.test(p.name)) }));
  await p3.getByRole("button", { name: "Check proposals" }).click();
  await p3.getByTestId("proposal-report").waitFor({ timeout: 120_000 });
  await p3.evaluate(() => window.scrollTo(0, 0));
  await p3.screenshot({ path: path.join(out, "41-mobile-first-screen.png") });
  await p3.screenshot({ path: path.join(out, "41-mobile-full.png"), fullPage: true });
  const over = await p3.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth, who: [...document.querySelectorAll("main *")].filter((e) => e.getBoundingClientRect().right > window.innerWidth + 1 && !e.closest(".table-wrap")).slice(0, 5).map((e) => `${e.tagName.toLowerCase()}.${String(e.className?.baseVal ?? e.className).slice(0, 36)} right=${Math.round(e.getBoundingClientRect().right)}`) }));
  check("mobile: no horizontal scroll", over.sw <= over.iw + 1, `${over.sw} vs ${over.iw} ${over.who.join("; ")}`);
  await ctx3.close();
} catch (e) {
  failed = String(e).slice(0, 600);
  check("run completed", false, failed);
}
check("no console errors or uncaught exceptions", log.console_errors.filter((e) => !/Failed to load resource|ERR_|the server responded/.test(e)).length === 0, log.console_errors.join(" | ").slice(0, 300));
log.total_s = Math.round((Date.now() - t0) / 100) / 10;
log.passed = log.checks.filter((c) => c.ok).length;
log.failed = log.checks.filter((c) => !c.ok).length;
await writeFile(path.join(out, "milestone3-log.json"), JSON.stringify(log, null, 2), "utf-8");
await browser.close();
process.exit(failed || log.failed ? 1 : 0);
