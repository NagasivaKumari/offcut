/**
 * The demo video's sequence (submission/DEMO_SCRIPT.md), click for click, in a fresh browser profile against the real engine:
 * two small flaps → choose both on Discover Designs (the live AI step is blocked here and nothing is invented) → check the sample
 * divider (submission/demo/divider-only.json, written during development with the Kiro coding assistant) → its two panels are
 * placed on the two different flaps by the engine → plan it → download both cutting sheets → save the remnants → the cut flaps
 * are no longer offered and the remnants are. Nothing is mocked. This is the rehearsal of the script, not a timing of narration.
 */
import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import path from "node:path";

const ROOT = path.resolve(__dirname, "..", "..");

test("the demo sequence runs end to end: one product from two pieces, its files, its remnants, and their reuse", async ({ browser }) => {
  const context = await browser.newContext({ acceptDownloads: true, viewport: { width: 1280, height: 800 } });
  const page = await context.newPage();
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });

  for (const name of ["Flap A", "Flap B"]) {
    await page.goto("/scraps");
    await page.getByRole("button", { name: "Add scrap" }).first().click();
    const d = page.getByRole("dialog", { name: "Add a scrap" });
    await d.getByLabel("Scrap name").fill(name);
    await d.getByLabel("Material category").selectOption("corrugated_cardboard");
    await d.getByLabel("Material type").fill("Single wall");
    await d.getByLabel("Length (mm)").fill("140");
    await d.getByLabel("Width (mm)").fill("70");
    await d.getByLabel("Thickness (mm)").fill("4");
    await d.getByLabel("Quantity").fill("1");
    await d.getByRole("button", { name: "Add scrap" }).click();
    await expect(d).toBeHidden();
  }

  await page.goto("/designs");
  const panel = page.getByTestId("discovery");
  for (const n of ["Flap A", "Flap B"]) await panel.getByRole("checkbox", { name: new RegExp(n) }).check();
  await panel.getByRole("button", { name: "Prepare discovery" }).click();
  await expect(panel.getByTestId("inventory-report").getByTestId("report-piece")).toHaveCount(2);
  await expect(panel.getByTestId("ai-blocked")).toBeVisible();
  await expect(panel.getByText(/Offcut does not invent results/)).toBeVisible();

  await page.goto("/proposals");
  await page.getByLabel("Proposal JSON").fill(await readFile(path.join(ROOT, "submission", "demo", "divider-only.json"), "utf-8"));
  await page.getByRole("button", { name: "Check proposals" }).click();
  await expect(page.getByTestId("count-verified")).toHaveText("1", { timeout: 90_000 });
  await page.getByRole("article", { name: "Pen and brush cross divider" }).getByRole("link", { name: /Open layout, assembly and cutting files/ }).click();
  const rows = page.getByTestId("component-row");
  await expect(rows).toHaveCount(2, { timeout: 60_000 });
  const sources = [await rows.nth(0).getAttribute("data-source"), await rows.nth(1).getAttribute("data-source")];
  expect(new Set(sources).size).toBe(2);                                         // the engine put the two panels on two pieces
  await expect(page.getByTestId("component-product")).toContainText("Joints verified");

  await page.goto("/production");
  await page.getByLabel("Plan Pen and brush cross divider").check();
  await page.getByLabel("Only the order I chose").check();
  await page.getByRole("button", { name: "Plan production" }).click();
  await expect(page.getByTestId("plan-result")).toContainText("The independent plan check passed", { timeout: 90_000 });
  const sheets = page.getByRole("button", { name: /^Cutting sheet \(SVG\): Pen and brush cross divider on SCR-/ });
  await expect(sheets).toHaveCount(2);
  const names: string[] = [];
  for (const b of await sheets.all()) {
    const download = page.waitForEvent("download");
    await b.click();
    names.push((await download).suggestedFilename());
  }
  // one file per piece, numbered within the product: the plan, the product and the piece are in each name
  for (const n of names) expect(n).toMatch(/^offcut_PLN-[0-9a-f]{14}_Pen-and-brush-cross-divider_on-SCR-[A-Z0-9]{6}-1_sheet[12]\.svg$/);
  expect(new Set(names).size).toBe(2);
  await page.getByRole("button", { name: /^Save \d+ remnant\(s\) and mark 2 piece\(s\) as cut$/ }).click();
  await expect(page.getByText("Saved.", { exact: true })).toBeVisible();

  await page.goto("/designs");
  for (const n of ["Flap A", "Flap B"]) await expect(panel.getByRole("checkbox", { name: new RegExp(n) })).toBeDisabled();
  await expect(panel.locator('[data-testid="picker-piece"][data-kind="remnant"]').first()).toContainText("Derived from the cut layout, not physically measured");
  expect(errors).toEqual([]);
  await context.close();
});
