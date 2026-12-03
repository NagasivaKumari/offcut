/**
 * Proposal journey in a real browser against the real engine and a fresh browser profile
 * (empty IndexedDB, no scraps): load the sample proposals, check them against the demo inventory,
 * read the engineering report, open a layout-verified proposal, download its cutting sheet, and
 * come back to the saved check after a reload.
 */
import { expect, test, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";

const runtimeErrors: string[] = [];

function watch(page: Page) {
  page.on("pageerror", (e) => runtimeErrors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => {
    if (m.type() === "error") runtimeErrors.push(`console: ${m.text()}`);
  });
}

function card(page: Page, name: string) {
  return page.getByRole("article", { name });
}

async function checkSamples(page: Page) {
  await page.goto("/proposals");
  await expect(page.getByRole("heading", { level: 1, name: "Check Proposals" })).toBeVisible();
  await expect(page.getByText("No proposals checked yet")).toBeVisible();
  await page.getByRole("button", { name: "Load sample proposals" }).first().click();
  await expect(page.getByLabel("Proposal JSON")).toHaveValue(/flat-sheet\/1/);
  await page.getByRole("button", { name: "Check proposals" }).click();
  await expect(page.getByTestId("proposal-report")).toBeVisible();
}

test.beforeEach(() => {
  runtimeErrors.length = 0;
});

test.afterEach(() => {
  expect(runtimeErrors, "no uncaught exceptions or console errors").toEqual([]);
});

test("sample proposals: report, verified layout, cutting sheet, saved check", async ({ page }) => {
  watch(page);
  await checkSamples(page);

  // Counts are computed by the engine in this run.
  await expect(page.getByTestId("count-proposed")).toHaveText("7");
  await expect(page.getByTestId("count-compiled")).toHaveText("6");    // reached "Compiled" or higher
  await expect(page.getByTestId("count-verified")).toHaveText("3");
  await expect(page.getByTestId("count-rejected")).toHaveText("4");

  // The product never claims more than the engine checked.
  const body = await page.locator("main").innerText();
  expect(body).not.toMatch(/accepted/i);
  expect(body).not.toMatch(/assembly checked|makeable|ready to cut/i);
  await expect(page.getByTestId("proposal-card").filter({ has: page.getByText("Layout verified", { exact: true }) })).toHaveCount(3);

  // Labelled as imported, never as AI output.
  const report = page.getByTestId("proposal-report");
  await expect(report).toContainText("Imported proposals");
  await expect(report).toContainText("did not generate it");
  await expect(report).toContainText("Demo inventory (sample data, not your scraps)");
  expect((await page.locator("main").innerText()).toLowerCase()).not.toContain("gemini");

  // Rejections carry the numbers.
  const tight = card(page, "Tight-slot cross (deliberately infeasible)");
  await expect(tight).toContainText("Rejected: Design compiler");
  await expect(tight.getByText(/width 3 mm, but 4 mm material needs 4\.2 mm/).first()).toBeVisible();
  const collide = card(page, "Unslotted cross (deliberately infeasible)");
  await expect(collide).toContainText("ASSEMBLY_COLLISION");
  await expect(collide).toContainText("Overlap (mm)");
  const bookend = card(page, "Bookend cross (3 mm board)");
  await expect(bookend).toContainText("Rejected: Your material");
  await expect(bookend).toContainText("greater than the 3.2 mm slot width");
  const planter = card(page, "Long planter cross (480 mm)");
  await expect(planter).toContainText("PART_TOO_LARGE");
  await expect(planter).toContainText("480 x 40 mm");
  await expect(planter).toContainText("410 x 287 mm");

  // A collision reaches only "Compiled", and says so.
  await expect(collide).toContainText("Reached: Compiled");

  // Open a layout-verified proposal. It lists what was not checked.
  const verified = card(page, "Pen and brush cross divider");
  await expect(verified).toContainText("Layout verified");
  await expect(verified).toContainText("Joint engagement was not checked or did not pass");
  await verified.getByText(/Not checked \(2\)/).click();
  // W1d milestone 4: C6 and C8 exist; a flat-sheet/1 proposal cannot declare either, and says so
  await expect(verified).toContainText("flat-sheet/1 proposals cannot declare joints, so joint engagement was not checked.");
  await expect(verified).toContainText("flat-sheet/1 proposals cannot declare functional checks, so object fit was not checked.");
  await verified.getByRole("link", { name: /Open layout, assembly and cutting files/ }).click();
  await expect(page).toHaveURL(/\/proposals\/imported%3A[0-9a-f]{16}$/);
  await expect(page.getByTestId("stage-meaning")).toContainText("Joint engagement was not checked or did not pass");
  await expect(page.getByRole("heading", { level: 1, name: "Pen and brush cross divider" })).toBeVisible();
  await expect(page.getByText("Imported proposal", { exact: true }).first()).toBeVisible();
  await expect(page.getByTestId("parts-placed")).toHaveText("2 of 2");
  await expect(page.getByTestId("layout-status")).toContainText("Passed");
  await expect(page.getByText("Join the parts")).toBeVisible();

  // Cutting sheet comes from the validated layout.
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: /Cutting sheet 1 \(SVG/ }).click();
  const file = await download;
  expect(file.suggestedFilename()).toBe("offcut_proposal_sheet_1.svg");
  const svg = await readFile((await file.path())!, "utf-8");
  expect(svg).toContain("<svg");
  expect(svg).toContain("viewBox");
  expect(svg).toContain('id="part-PANEL_A"');
  expect(svg).toContain('id="part-PANEL_B"');

  // The check survives a reload, on both pages.
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "Pen and brush cross divider" })).toBeVisible();
  await expect(page.getByTestId("parts-placed")).toHaveText("2 of 2");
  await page.goto("/proposals");
  await expect(page.getByText(/Showing your last check/)).toBeVisible();
  await expect(page.getByTestId("count-verified")).toHaveText("3");
});

test("a proposal that is not in the saved check says so", async ({ page }) => {
  watch(page);
  await page.goto("/proposals/imported%3A0000000000000000");
  await expect(page.getByText("This proposal is not in your saved check")).toBeVisible();
  await expect(page.getByRole("link", { name: "Check proposals", exact: true })).toBeVisible();
});

test("prompt export contains measurements only; bad input is explained", async ({ page }) => {
  watch(page);
  await page.goto("/proposals");
  await page.getByRole("button", { name: "Copy a prompt with my material" }).click();
  const prompt = page.getByLabel("Prompt to paste into an assistant");
  await expect(prompt).toBeVisible();
  const text = await prompt.inputValue();
  expect(text).toContain("flat-sheet/1");
  expect(text).toContain("420 x 297 mm, 4 mm thick, quantity 1");
  expect(text).not.toContain("Moving-box cardboard");
  expect(text).not.toContain("demo-box");

  await page.getByLabel("Proposal JSON").fill("{nope");
  await page.getByRole("button", { name: "Check proposals" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "not valid JSON" })).toBeVisible();

  await page.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals: [{ name: "Broken", schema: "flat-sheet/9" }] }));
  await page.getByRole("button", { name: "Check proposals" }).click();
  const broken = card(page, "Broken");
  await expect(broken).toContainText("Rejected: Format check");
  await expect(broken).toContainText("SCHEMA_INVALID");
  await expect(broken).toContainText("/schema");               // JSON pointer to the offending field
  await expect(broken).toContainText("C1");
  await expect(broken).toContainText("Not checked");
});
