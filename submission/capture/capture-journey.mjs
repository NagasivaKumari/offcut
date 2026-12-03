/**
 * Drives the real application (web app on :3000, engine on :8000) in a fresh browser profile and saves what it sees.
 * Nothing is mocked: it types a scrap into the real form, asks the real engine for the prompt, pastes the real
 * flat-sheet/2 divider proposal, checks it, opens the verified design and downloads the cutting sheet.
 *
 * Run from the repository root, with both servers already running (node scripts/dev.mjs):
 *   node submission/capture/capture-journey.mjs
 * Output: submission/evidence/screenshots/*.png, submission/evidence/downloaded-cutting-sheet.svg,
 *         submission/evidence/journey-log.json
 * Playwright is taken from frontend/node_modules (no new dependency).
 */
import { createRequire } from "node:module";
import { mkdir, readFile, writeFile, copyFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..", "..");
const out = path.join(root, "submission", "evidence");
const shots = path.join(out, "screenshots");
const require = createRequire(path.join(root, "frontend", "package.json"));
const { chromium } = require("@playwright/test");

const BASE = process.env.OFFCUT_WEB_URL ?? "http://localhost:3000";
const proposal = JSON.parse(await readFile(path.join(root, "prototype", "pen-brush-divider", "proposal.json"), "utf-8"));
const log = { started_utc: new Date().toISOString(), base: BASE, steps: [], console_errors: [] };
const step = (name, detail = {}) => { log.steps.push({ name, ...detail }); console.log("step:", name, JSON.stringify(detail)); };

await mkdir(shots, { recursive: true });
const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true });
const page = await ctx.newPage();
page.on("pageerror", (e) => log.console_errors.push(`pageerror: ${e.message}`));
page.on("console", (m) => { if (m.type() === "error") log.console_errors.push(`console: ${m.text()}`); });
const shot = (name) => page.screenshot({ path: path.join(shots, name), fullPage: true });

try {
  // 1. Inventory: a real scrap typed into the real form (stored in this fresh profile's IndexedDB)
  await page.goto(`${BASE}/scraps`);
  await page.getByRole("button", { name: "Add scrap" }).first().click();
  const dialog = page.getByRole("dialog", { name: "Add a scrap" });
  await dialog.getByLabel("Scrap name").fill("Cardboard piece 150 x 130");
  await dialog.getByLabel("Material category").selectOption("corrugated_cardboard");
  await dialog.getByLabel("Material type").fill("Single wall corrugated");
  await dialog.getByLabel("Length (mm)").fill("150");
  await dialog.getByLabel("Width (mm)").fill("130");
  await dialog.getByLabel("Thickness (mm)").fill("4");
  await dialog.getByLabel("Quantity").fill("1");
  await dialog.getByRole("button", { name: "Add scrap" }).click();
  await page.getByTestId("scrap-count").waitFor();
  step("inventory", { count: await page.getByTestId("scrap-count").innerText() });
  await shot("01-inventory.png");

  // 2. Discover: the real engine builds a prompt from the inventory. The app calls no AI service.
  await page.goto(`${BASE}/proposals`);
  await page.getByRole("heading", { level: 1, name: "Check Proposals" }).waitFor();
  await page.getByRole("button", { name: /Copy a prompt with my material/ }).click();
  const prompt = await page.getByLabel("Prompt to paste into an assistant").inputValue();
  step("prompt-built", { characters: prompt.length, mentions_inventory: prompt.includes("150") && prompt.includes("130") });
  await shot("02-prompt-from-inventory.png");

  // 3. Import the proposal (external, written with the Kiro coding assistant) and check it
  await page.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals: [proposal] }));
  await page.getByLabel("Where did these come from? (optional)").fill("Written during development with the Kiro coding assistant; no AI service called");
  await page.getByRole("button", { name: "Check proposals" }).click();
  await page.getByTestId("proposal-report").waitFor();
  const card = page.getByRole("article", { name: "Pen and brush cross divider" });
  await card.waitFor();
  const cardText = await card.innerText();
  step("checked", { verified: await page.getByTestId("count-verified").innerText(), rejected: await page.getByTestId("count-rejected").innerText(),
                    shows_joints_verified: /Joints verified/.test(cardText) });
  await shot("03-verification-report.png");

  // 4. Open the verified design (the page re-verifies on the server), view the layout, download the sheet
  const verifyResp = page.waitForResponse((r) => r.url().endsWith("/api/v2/proposals/verify") && r.request().method() === "POST");
  await card.getByRole("link", { name: /Open layout, assembly and cutting files/ }).click();
  const live = await (await verifyResp).json();
  step("reverified", { status: live.status, stage: live.verification.stage, design_id: live.design_id, matches: live.design_id_matches });
  await page.getByRole("heading", { level: 1, name: "Pen and brush cross divider" }).waitFor();
  await page.getByTestId("layout-status").waitFor();
  await page.getByRole("button", { name: /Cutting sheet 1 \(SVG/ }).waitFor();   // the sheet is built by the engine after the page opens
  await shot("04-design-layout-and-checks.png");
  const dl = page.waitForEvent("download");
  await page.getByRole("button", { name: /Cutting sheet 1 \(SVG/ }).click();
  const download = await dl;
  const target = path.join(out, "downloaded-cutting-sheet.svg");
  await copyFile(await download.path(), target);
  const svg = await readFile(target, "utf-8");
  const committed = await readFile(path.join(root, "prototype", "pen-brush-divider", "cutting-sheet.svg"), "utf-8");
  step("downloaded", { file: path.relative(root, target), bytes: svg.length, identical_to_prototype_sheet: svg === committed,
                       has_viewBox: svg.includes("viewBox"), suggested_name: download.suggestedFilename() });
} catch (e) {
  log.failure = String(e);
  await shot("FAILURE.png").catch(() => {});
  console.error("journey failed:", e);
  process.exitCode = 1;
} finally {
  log.finished_utc = new Date().toISOString();
  await writeFile(path.join(out, "journey-log.json"), JSON.stringify(log, null, 2) + "\n", "utf-8");
  await browser.close();
}
