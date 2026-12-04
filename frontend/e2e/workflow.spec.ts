/**
 * Complete Offcut workflow in a real browser, against the real engine:
 * migrate old data, create scraps with separate photos, edit and delete,
 * check compatibility, inspect layouts, save and reopen a project, preview
 * and download fabrication files, and confirm fabrication.
 *
 * One browser context is shared so IndexedDB persists between steps.
 */
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";

test.describe.configure({ mode: "serial" });

let context: BrowserContext;
let page: Page;
/** Uncaught exceptions and console errors seen at any point in the workflow. */
const runtimeErrors: string[] = [];

const LEGACY = JSON.stringify([{ width_mm: 210, height_mm: 160 }, { width_mm: 90, height_mm: 60 }]);
const INTERIM = JSON.stringify({
  version: 1,
  meta: { nextSeq: 2 },
  data: [{
    id: "6f1d2b9e-1c1a-4f0a-9d0e-0a1b2c3d4e5f", code: "SCR-001", name: "Old desk offcut", category: "Cardboard",
    materialType: "Single wall", lengthMm: 400, widthMm: 300, thicknessMm: 4, quantity: 1, usedQuantity: 0,
    condition: "good", description: "", notes: "", image: null,
    createdAt: "2026-11-28T21:00:00.000Z", updatedAt: "2026-11-28T21:00:00.000Z",
  }],
});

async function photo(kind: "png" | "jpeg", colour: string): Promise<Buffer> {
  const dataUrl = await page.evaluate(([k, c]) => {
    const canvas = document.createElement("canvas");
    canvas.width = 64;
    canvas.height = 48;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = c;
    ctx.fillRect(0, 0, 64, 48);
    ctx.fillStyle = "#000";
    ctx.fillRect(8, 8, k === "png" ? 20 : 40, 10);
    return canvas.toDataURL(`image/${k}`);
  }, [kind, colour] as const);
  return Buffer.from(dataUrl.split(",")[1], "base64");
}

async function addScrap(s: { name: string; type: string; l: number; w: number; t: number; qty?: number; image?: { name: string; mimeType: string; buffer: Buffer } }) {
  await page.goto("/scraps");
  await page.getByRole("button", { name: "Add scrap" }).first().click();
  const dialog = page.getByRole("dialog", { name: "Add a scrap" });
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Length (mm)").fill(String(s.l));
  await dialog.getByLabel("Width (mm)").fill(String(s.w));
  await dialog.getByLabel("Thickness (mm)").fill(String(s.t));
  await dialog.getByLabel("Quantity").fill(String(s.qty ?? 1));
  await dialog.getByLabel("Scrap name").fill(s.name);
  await dialog.getByLabel("Material type").fill(s.type);
  if (s.image) {
    await dialog.getByLabel("Photo file").setInputFiles(s.image);
    await expect(dialog.getByAltText("Selected scrap photo")).toBeVisible();
  }
  await dialog.getByRole("button", { name: "Add scrap" }).click();
  await expect(dialog).toBeHidden();
}

async function openScrap(name: string) {
  await page.goto("/scraps");
  await page.getByTestId("scrap-card").filter({ hasText: name }).click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
}

/** Byte length of the image currently shown, read back from its blob URL. */
async function shownImageBytes(testId: string): Promise<number> {
  return page.getByTestId(testId).evaluate(async (img) => (await (await fetch((img as HTMLImageElement).src)).arrayBuffer()).byteLength);
}

async function goToStep(label: string) {
  await page.getByRole("button", { name: new RegExp(`^Next: ${label}`) }).click();
}

test.beforeAll(async ({ browser }) => {
  context = await browser.newContext({ acceptDownloads: true });
  page = await context.newPage();
  page.on("pageerror", (e) => runtimeErrors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => {
    if (m.type() === "error") runtimeErrors.push(`console: ${m.text()}`);
  });
  // Data written by the first prototype and by the interim build, present before the app first loads
  await page.addInitScript(([legacy, interim]) => {
    if (!sessionStorage.getItem("seeded")) {
      localStorage.setItem("offcut_scraps_v1", legacy);
      localStorage.setItem("offcut.scraps", interim);
      sessionStorage.setItem("seeded", "1");
    }
  }, [LEGACY, INTERIM]);
});

test.afterAll(async () => {
  await context.close();
});

test("migrates old data once, without losing or duplicating records", async () => {
  await page.goto("/scraps");
  await expect(page.getByTestId("scrap-count")).toHaveText("3 scraps");
  for (const name of ["Imported scrap 1", "Imported scrap 2", "Old desk offcut"]) {
    await expect(page.getByTestId("scrap-card").filter({ hasText: name })).toHaveCount(1);
  }
  // Legacy dimensions are preserved exactly (width -> length, height -> width), thickness is not invented
  const imported = page.getByTestId("scrap-card").filter({ hasText: "Imported scrap 1" });
  await expect(imported).toContainText("210 × 160 × ? mm");
  await expect(imported).toContainText("Thickness not measured");
  await expect(page.getByTestId("scrap-card").filter({ hasText: "Old desk offcut" })).toContainText("400 × 300 × 4 mm");

  // Reload: migration flags prevent a second import; source data is left untouched
  await page.reload();
  await expect(page.getByTestId("scrap-count")).toHaveText("3 scraps");
  expect(await page.evaluate(() => localStorage.getItem("offcut_scraps_v1"))).toBe(LEGACY);
  expect(await page.evaluate(() => localStorage.getItem("offcut.scraps"))).toBe(INTERIM);
});

test("creates several scraps, each with its own photo that survives a reload", async () => {
  const png = await photo("png", "#c0392b");
  const jpeg = await photo("jpeg", "#2e86c1");
  expect(png.length).not.toBe(jpeg.length);

  await addScrap({ name: "Shoebox lid", type: "Single wall", l: 300, w: 200, t: 4, image: { name: "lid.png", mimeType: "image/png", buffer: png } });
  await addScrap({ name: "Cereal box side", type: "Folding board", l: 140, w: 140, t: 4, image: { name: "cereal.jpg", mimeType: "image/jpeg", buffer: jpeg } });
  await addScrap({ name: "Plywood strip", type: "Birch ply", l: 400, w: 200, t: 6 });

  await page.reload();
  await expect(page.getByTestId("scrap-count")).toHaveText("6 scraps");

  await openScrap("Shoebox lid");
  expect(await shownImageBytes("detail-photo")).toBe(png.length);
  await openScrap("Cereal box side");
  expect(await shownImageBytes("detail-photo")).toBe(jpeg.length);
  await openScrap("Plywood strip");
  await expect(page.getByText("No photo", { exact: true })).toBeVisible();
});

test("rejects a file that is not really an image", async () => {
  await page.goto("/scraps");
  await page.getByRole("button", { name: "Add scrap" }).first().click();
  const dialog = page.getByRole("dialog", { name: "Add a scrap" });
  await dialog.getByLabel("Photo file").setInputFiles({ name: "fake.png", mimeType: "image/png", buffer: Buffer.from("not an image at all") });
  await expect(dialog.getByRole("alert")).toContainText("not a JPG, PNG or WebP image");
  await dialog.getByRole("button", { name: "Cancel" }).click();
});

test("validates the scrap form and edits a migrated scrap", async () => {
  await openScrap("Imported scrap 2");
  await page.getByRole("button", { name: "Edit" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Save changes" }).click();
  // Thickness was never recorded, so saving requires measuring it
  await expect(dialog.getByText("Thickness must be a number")).toBeVisible();
  await expect(dialog.getByLabel("Thickness (mm)")).toHaveAttribute("aria-invalid", "true");

  await dialog.getByLabel("Thickness (mm)").fill("4");
  await dialog.getByLabel("Material category").selectOption("cardboard");
  await dialog.getByLabel("Material type").fill("Single wall");
  await dialog.getByLabel("Scrap name").fill("Small tray");
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("heading", { level: 1, name: "Small tray" })).toBeVisible();
  await expect(page.getByText("4 mm", { exact: true })).toBeVisible();
});

test("deletes a scrap and its photo", async () => {
  await openScrap("Imported scrap 1");
  await page.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete scrap" }).click();
  await expect(page).toHaveURL(/\/scraps$/);
  await page.reload();
  await expect(page.getByTestId("scrap-count")).toHaveText("5 scraps");
  await expect(page.getByTestId("scrap-card").filter({ hasText: "Imported scrap 1" })).toHaveCount(0);
});

test("checks compatibility and shows real layouts that update with the selection", async () => {
  await page.goto("/workspace");
  await page.getByRole("checkbox", { name: /Shoebox lid/ }).check();
  await goToStep("Select a design");
  await page.getByRole("radio", { name: "Cardboard phone stand" }).check();
  await goToStep("Check compatibility");
  const verdict = page.getByTestId("verdict");
  await expect(verdict).toContainText("Compatible");
  await expect(verdict.locator('[data-code="FITS"]')).toBeVisible();

  await goToStep("Fabrication layout");
  await expect(page.getByTestId("parts-placed")).toHaveText("4 of 4");
  await expect(page.getByTestId("layout-results")).toContainText("Passed");
  const sheet = page.getByTestId("layout-sheet-0");
  await expect(sheet.locator("g.lc-part")).toHaveCount(4);
  // S2 is nested next to S1 at 180 degrees: closer than a bounding box (x >= 88 mm) would allow
  await expect(sheet).toHaveAttribute("aria-label", /S2 at [\d.]+, [\d.]+ mm rotated 180 degrees/);
  const label = await sheet.getAttribute("aria-label");
  const s2x = Number(/S2 at ([\d.]+),/.exec(label ?? "")?.[1]);
  expect(s2x).toBeLessThan(88);

  // The finished stand, built from the selected scrap, with its real overall size
  const finished = page.getByTestId("assembled-view");
  await expect(finished).toContainText("71 × 80 × 100 mm");
  await expect(finished.getByLabel("Where each part comes from")).toContainText("S1, S2, B1, K1 cut from Shoebox lid (sheet 1)");
  const before = await finished.locator("polygon").first().getAttribute("points");
  await finished.getByRole("button", { name: "Rotate right" }).click();
  expect(await finished.locator("polygon").first().getAttribute("points")).not.toBe(before);

  // Change the material: the preview re-runs against the engine
  await page.getByRole("button", { name: /Select materials/ }).click();
  await page.getByRole("checkbox", { name: /Shoebox lid/ }).uncheck();
  await page.getByRole("checkbox", { name: /Cereal box side/ }).check();
  await page.getByRole("button", { name: /Check compatibility/ }).click();
  await expect(verdict).toContainText("Partially compatible");
  await goToStep("Fabrication layout");
  await expect(page.getByTestId("parts-placed")).toHaveText("3 of 4");
  await expect(page.getByTestId("unplaced")).toContainText("Did not fit: K1");

  // Thicker material is rejected with the numbers that decide it
  await page.getByRole("button", { name: /Select materials/ }).click();
  await page.getByRole("checkbox", { name: /Cereal box side/ }).uncheck();
  await page.getByRole("checkbox", { name: /Plywood strip/ }).check();
  await page.getByRole("button", { name: /Check compatibility/ }).click();
  await expect(verdict).toContainText("Not compatible");
  await expect(verdict.locator('[data-code="THICKNESS_TOO_THICK"]')).toContainText("6 mm");
});

test("saves a project and reopens it with its layout", async () => {
  await page.getByRole("button", { name: /Select materials/ }).click();
  await page.getByRole("checkbox", { name: /Plywood strip/ }).uncheck();
  await page.getByRole("checkbox", { name: /Shoebox lid/ }).check();
  await page.getByRole("button", { name: /Check compatibility/ }).click();
  await expect(page.getByTestId("verdict")).toContainText("Compatible");
  await goToStep("Fabrication layout");
  await expect(page.getByTestId("parts-placed")).toHaveText("4 of 4");
  await goToStep("Save project");
  await page.getByLabel("Project name").fill("Desk phone stand");
  await page.getByRole("form", { name: "Save project" }).getByRole("button", { name: "Save project" }).click();
  await expect(page.getByText("Saved “Desk phone stand”.")).toBeVisible();

  await page.goto("/projects");
  const row = page.getByTestId("project-row").filter({ hasText: "Desk phone stand" });
  await expect(row).toContainText("Ready for fabrication");
  await row.getByRole("link", { name: "Open" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Desk phone stand" })).toBeVisible();
  await expect(page.getByTestId("parts-placed")).toHaveText("4 of 4");
});

test("previews and downloads full-scale fabrication files", async () => {
  await page.goto("/projects");
  await page.getByTestId("project-row").filter({ hasText: "Desk phone stand" }).getByRole("link", { name: "Desk phone stand" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Desk phone stand" })).toBeVisible();
  await page.getByRole("main").getByRole("link", { name: "Fabrication Studio" }).click();
  await expect(page).toHaveURL(/\/fabrication\?project=/);
  await expect(page.getByRole("tab", { name: "Cutting sheet 1" })).toHaveAttribute("aria-selected", "true");
  const viewerImg = page.getByRole("img", { name: "Cutting sheet 1" });
  await expect(viewerImg).toBeVisible();
  expect(await viewerImg.evaluate((img) => (img as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);

  await page.getByRole("button", { name: "Zoom in" }).click();
  await expect(page.locator(".viewer__scale")).not.toHaveText("0 %");
  await page.getByRole("button", { name: "Fit to screen" }).click();

  const [sheetDl] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Cutting sheet 1 (SVG)" }).click(),
  ]);
  const sheetSvg = await readFile((await sheetDl.path())!, "utf-8");
  expect(sheetDl.suggestedFilename()).toBe("offcut_phone-stand_sheet_1.svg");
  expect(sheetSvg).toContain('width="300.0000mm"');
  expect(sheetSvg).toMatch(/viewBox="0 0 300\.0000 \d+\.\d+"/);
  expect(sheetSvg.match(/class="cut"/g)).toHaveLength(4);
  expect(sheetSvg).toContain('id="calibration"');

  await page.getByRole("tab", { name: "Part S1" }).click();
  await expect(page.getByRole("img", { name: "Part S1" })).toBeVisible();
  const [partDl] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Part S1" }).click()]);
  expect(partDl.suggestedFilename()).toBe("S1_fab.svg");
  expect(await readFile((await partDl.path())!, "utf-8")).toContain("<svg");

  // Downloads never change the project status
  await expect(page.getByText("Ready for fabrication").first()).toBeVisible();
});

test("confirms fabrication and only then marks material as used", async () => {
  await page.getByRole("button", { name: "Confirm parts were cut" }).click();
  const dialog = page.getByRole("dialog", { name: "Confirm fabrication" });
  const confirm = dialog.getByRole("button", { name: "Confirm and update inventory" });
  await expect(confirm).toBeDisabled();
  await dialog.getByLabel("I have physically cut these parts from my material.").check();
  await confirm.click();
  await expect(page.getByText(/You confirmed physical fabrication/)).toBeVisible();

  await openScrap("Shoebox lid");
  await expect(page.getByText("Used up")).toBeVisible();
  await expect(page.getByText("0 available of 1")).toBeVisible();
  await page.goto("/projects");
  await expect(page.getByTestId("project-row").filter({ hasText: "Desk phone stand" })).toContainText("Completed");
});

test("refuses a cutting sheet for a partial layout", async () => {
  await page.goto("/workspace");
  await page.getByRole("checkbox", { name: /Cereal box side/ }).check();
  await goToStep("Select a design");
  // The Workspace no longer chooses a template for the user (product correction 2026-12-04): the template is picked explicitly.
  await page.getByRole("radio", { name: "Cardboard phone stand" }).check();
  await goToStep("Check compatibility");
  await expect(page.getByTestId("verdict")).toContainText("Partially compatible");
  await goToStep("Fabrication layout");
  // Placed parts pass the geometry checks, but the layout must not read as ready to cut
  await expect(page.getByTestId("layout-status")).toContainText("Incomplete");
  await expect(page.getByTestId("layout-status")).not.toContainText("Passed");
  await expect(page.getByText(/Not ready to cut: \d+ of \d+ parts placed/)).toBeVisible();
  await goToStep("Save project");
  await page.getByLabel("Project name").fill("Too small");
  await page.getByRole("form", { name: "Save project" }).getByRole("button", { name: "Save project" }).click();
  await page.getByRole("link", { name: "Open in Fabrication Studio" }).click();
  await expect(page.getByText(/combined cutting sheet is generated only when every part is placed/)).toBeVisible();
  await expect(page.getByRole("tab", { name: /Cutting sheet/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Confirm parts were cut" })).toBeDisabled();
});

test("overview shows real counts and the activity log", async () => {
  await page.goto("/");
  const kpis = page.getByTestId("kpis");
  await expect(kpis).toContainText("Scrap records5");
  await expect(page.getByTestId("activity")).toContainText("Confirmed fabrication of “Desk phone stand”");
  // The overview lists the latest 10 events; the migration events are older, so read the store directly
  const migrated = await page.evaluate(() => new Promise<string[]>((resolve, reject) => {
    const req = indexedDB.open("offcut");
    req.onerror = () => reject(req.error);
    req.onsuccess = () => {
      const all = req.result.transaction("activity").objectStore("activity").getAll();
      all.onsuccess = () => {
        resolve((all.result as { type: string; text: string }[]).filter((e) => e.type === "data_migrated").map((e) => e.text));
        req.result.close();
      };
    };
  }));
  expect(migrated).toEqual(expect.arrayContaining([
    expect.stringContaining("Imported 2 scrap(s) from the first prototype"),
    expect.stringContaining("Imported 1 scrap(s), 0 photo(s) and 0 project(s) from an earlier version"),
  ]));
  expect(migrated).toHaveLength(2);
});

test("shows what can be made from the scraps, sized from them, and makes one end to end", async () => {
  // Available now: Old desk offcut 400 x 300, Cereal box side 140 x 140, Small tray 90 x 60 (4 mm),
  // Plywood strip 400 x 200 x 6 mm. The shoebox lid is used up.
  await page.goto("/designs");
  await page.getByText("Show the template library").click();         // the library is opt-in: it is not discovery
  const cards = page.getByTestId("idea-card");
  await expect(cards.first()).toBeVisible({ timeout: 60_000 });
  const kinds = await cards.evaluateAll((els) => els.map((e) => e.getAttribute("data-kind")));
  expect(kinds).toEqual(expect.arrayContaining(["tray", "organizer", "divider", "coasters"]));

  // Each idea shows a picture of the finished object and a size derived from the scraps
  const organizer = cards.filter({ hasText: "Compartment organizer" });
  await expect(organizer.locator("svg[role=img]")).toBeVisible();
  await expect(organizer).toContainText("Sized from your scraps");
  const sizeText = await organizer.locator(".idea-card__size").textContent();
  const [w, d] = (sizeText ?? "").match(/\d+/g)!.map(Number);
  expect(w).toBeGreaterThanOrEqual(60);
  expect(Math.max(w, d)).toBeLessThanOrEqual(400); // cannot exceed the largest scrap

  // Pick it: dimensions, parts with quantities, and where each part comes from
  await organizer.click();
  await expect(page.getByRole("heading", { level: 1, name: "Compartment organizer" })).toBeVisible();
  const view = page.getByTestId("assembled-view");
  await expect(view).toContainText(`${w} × ${d}`);
  await expect(view.getByLabel("Where each part comes from")).toContainText("cut from");
  await expect(page.getByRole("row", { name: /^A Wall A/ })).toContainText("3");

  // Make it: the workspace opens with this design and the scraps it needs
  await page.getByRole("link", { name: "Make this from my scraps" }).click();
  await expect(page).toHaveURL(/\/workspace\?design=grid/);
  await expect(page.getByTestId("verdict")).toContainText("Compatible", { timeout: 30_000 });
  await goToStep("Fabrication layout");
  await expect(page.getByTestId("layout-results")).toContainText("Passed");
  await expect(page.getByTestId("parts-placed")).toHaveText("7 of 7");
  await goToStep("Save project");
  await page.getByLabel("Project name").fill("Desk organizer");
  await page.getByRole("form", { name: "Save project" }).getByRole("button", { name: "Save project" }).click();
  await page.getByRole("link", { name: "Open in Fabrication Studio" }).click();
  await expect(page.getByRole("tab", { name: "Cutting sheet 1" })).toHaveAttribute("aria-selected", "true");
  const [dl] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Cutting sheet 1 (SVG)" }).click()]);
  const svg = await readFile((await dl.path())!, "utf-8");
  expect(svg.match(/class="cut"/g)?.length).toBeGreaterThan(0);
  expect(svg).toContain('id="calibration"');

  await page.goto("/projects");
  await expect(page.getByTestId("project-row").filter({ hasText: "Desk organizer" })).toContainText("Compartment organizer");
});

test("every navigation link opens a working page, with no runtime errors during the whole workflow", async () => {
  for (const [link, heading] of [
    ["Overview", "Overview"], ["My Scraps", "My Scraps"], ["Discover Designs", "Discover Designs"],
    ["Workspace", "Workspace"], ["Projects", "Projects"], ["Fabrication Studio", "Fabrication Studio"], ["Settings", "Settings"],
  ]) {
    await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: link }).click();
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
  }
  await page.goto("/designs/phone-stand");
  await expect(page.getByRole("heading", { level: 1, name: "Cardboard phone stand" })).toBeVisible();
  await expect(page.getByTestId("assembled-view")).toContainText("Finished size: 71 × 80 × 100 mm");
  await expect(page.getByText("Finished size (W × D × H)")).toBeVisible();
  await page.goto("/template");
  await expect(page).toHaveURL(/\/designs\/phone-stand$/);
  expect(runtimeErrors).toEqual([]);
});
