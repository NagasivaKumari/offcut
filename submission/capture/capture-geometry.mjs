/**
 * Screenshots of the real scrap-geometry workflow (fresh browser profile, real app on :3000, real engine on :8000).
 * Run from the repository root with both servers up (node scripts/dev.mjs):  node submission/capture/capture-geometry.mjs
 * Output: submission/evidence/geometry/*.png and geometry-journey-log.json. Nothing is mocked or drawn here.
 */
import { createRequire } from "node:module";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..", "..");
const out = path.join(root, "submission", "evidence", "geometry");
const require = createRequire(path.join(root, "frontend", "package.json"));
const { chromium, expect } = require("@playwright/test");
const BASE = process.env.OFFCUT_WEB_URL ?? "http://localhost:3000";
const log = { started_utc: new Date().toISOString(), base: BASE, steps: [], console_errors: [] };
const step = (n, d = {}) => { log.steps.push({ name: n, ...d }); console.log("step:", n, JSON.stringify(d)); };

const L = [[0, 0], [200, 0], [200, 80], [80, 80], [80, 200], [0, 200]];
const U = [[0, 0], [200, 0], [200, 200], [160, 200], [160, 40], [40, 40], [40, 200], [0, 200]];
const typed = (ring, dx = 100, dy = 50) => ring.map(([x, y]) => `${x + dx}, ${y + dy}`).join("\n");
const cross = (name, w, h) => ({
  schema: "flat-sheet/2", name, purpose: "Parametric cross.", stock_group: "sc-b130f378fa26",
  parts: [{ id: "A", label: "A", outline_mm: [[0, 0], [w, 0], [w, h], [0, h]], slots: [{ id: "s1", edge: "v_min", at_mm: w / 2, depth_mm: h / 2 }] },
          { id: "B", label: "B", outline_mm: [[0, 0], [w, 0], [w, h], [0, h]], slots: [{ id: "s1", edge: "v_max", at_mm: w / 2, depth_mm: h / 2 }] }],
  assembly: [{ instance: "A", u_axis: "x", v_axis: "y", n_axis: "z", n_offset_mm: w / 2 - 2 }, { instance: "B", u_axis: "z", v_axis: "y", n_axis: "x", n_offset_mm: w / 2 - 2 }],
  joints: [{ id: "j1", type: "cross_lap", a: "A/s1", b: "B/s1", seat: "mutual_bottoms", insert: "-y" }],
});

await mkdir(out, { recursive: true });
const divider = JSON.parse(await readFile(path.join(root, "prototype", "pen-brush-divider", "proposal.json"), "utf-8"));
const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1280, height: 1000 } });
const page = await ctx.newPage();
page.on("pageerror", (e) => log.console_errors.push(`pageerror: ${e.message}`));
page.on("console", (m) => { if (m.type() === "error") log.console_errors.push(`console: ${m.text()}`); });
const shot = (n, loc = page) => loc.screenshot({ path: path.join(out, n), ...(loc === page ? { fullPage: true } : {}) });

async function addDialog(name) {
  await page.goto(`${BASE}/scraps`);
  await page.getByRole("button", { name: "Add scrap" }).first().click();
  const d = page.getByRole("dialog", { name: "Add a scrap" });
  await d.getByLabel("Scrap name").fill(name);
  await d.getByLabel("Material category").selectOption("corrugated_cardboard");
  await d.getByLabel("Material type").fill("Single wall");
  await d.getByLabel("Thickness (mm)").fill("4");
  await d.getByLabel("Quantity").fill("1");
  return d;
}

try {
  // invalid geometry, explained
  let d = await addDialog("Rejected example");
  await d.getByLabel("Irregular outline").check();
  await d.getByLabel("Outline points (mm)").fill("0, 0\n100, 100\n100, 0\n0, 100");
  await d.getByTestId("geometry-rejected").waitFor();
  await shot("01-invalid-outline-explained.png", d);
  await d.getByLabel("Outline points (mm)").fill(typed(L));
  await d.getByRole("button", { name: "Add a hole" }).click();
  await d.getByLabel("Hole 1 points (mm)").fill("150, 40\n40, 40\n40, 150");
  await d.getByTestId("geometry-rejected").waitFor();
  await shot("02-hole-bridging-the-notch-rejected.png", d);
  await d.getByRole("button", { name: "Cancel" }).click();

  // the L, valid, drawn to scale, saved
  d = await addDialog("L offcut");
  await d.getByLabel("Irregular outline").check();
  await d.getByLabel("Outline points (mm)").fill(typed(L));
  await d.getByRole("button", { name: "Add a hole" }).click();
  await d.getByLabel("Hole 1 points (mm)").fill(typed([[20, 20], [40, 20], [40, 40], [20, 40]]));
  await d.getByRole("button", { name: "Add a damaged region" }).click();
  await d.getByLabel("Damage region 1 points (mm)").fill(typed([[160, 0], [200, 0], [200, 30], [160, 30]]));
  await d.getByLabel("Flute (corrugation) direction").selectOption("length");
  await d.getByTestId("geometry-valid").waitFor();
  await shot("03-l-shape-valid-to-scale.png", d);
  await d.getByRole("button", { name: "Add scrap" }).click();
  await d.waitFor({ state: "hidden" });

  d = await addDialog("U offcut");
  await d.getByLabel("Irregular outline").check();
  await d.getByLabel("Outline points (mm)").fill(U.map(([x, y]) => `${x}, ${y}`).join("\n"));
  await d.getByRole("button", { name: "Add scrap" }).click();
  await d.waitFor({ state: "hidden" });
  d = await addDialog("Plain sheet");
  await d.getByLabel("Length (mm)").fill("420");
  await d.getByLabel("Width (mm)").fill("297");
  await d.getByRole("button", { name: "Add scrap" }).click();
  await d.waitFor({ state: "hidden" });
  await page.goto(`${BASE}/scraps`);
  await page.getByTestId("scrap-count").waitFor();
  await shot("04-scraps-list-with-shapes.png");
  await page.getByTestId("scrap-card").filter({ hasText: "L offcut" }).click();
  await page.getByRole("region", { name: /Shape/ }).waitFor();
  await shot("05-scrap-detail-shape.png");
  step("scraps-entered", { count: 3 });

  // proposals and plans
  await page.goto(`${BASE}/proposals`);
  await page.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals: [divider, cross("Small cross", 60, 30)] }));
  await page.getByRole("button", { name: "Check proposals" }).click();
  await expect(page.getByTestId("count-verified")).toHaveText("2", { timeout: 90_000 });

  async function plan(stock, product) {
    await page.goto(`${BASE}/production`);
    await page.getByRole("heading", { level: 1, name: "Production Plan" }).waitFor();
    for (const s of ["L offcut", "U offcut", "Plain sheet"]) if (!stock.includes(s)) await page.getByLabel(new RegExp(`^Use ${s} `)).uncheck();
    await page.getByLabel(`Plan ${product}`).check();
    await page.getByLabel("Only the order I chose").check();
    await page.getByRole("button", { name: "Plan production" }).click();
    await page.getByTestId("plan-result").waitFor({ timeout: 90_000 });
  }
  await plan(["L offcut"], "Small cross");
  await shot("06-plan-on-the-l-shape.png", page.getByRole("region", { name: /Manufacturing plan/ }));
  await shot("07-plan-on-the-l-shape-full-page.png");
  await plan(["U offcut"], "Pen and brush cross divider");
  await shot("08-u-shape-refused-for-the-divider.png", page.getByTestId("plan-result"));
  await plan(["Plain sheet"], "Pen and brush cross divider");
  await shot("09-same-bounding-box-plain-sheet-accepted.png", page.getByRole("region", { name: /Manufacturing plan/ }));

  // save the L plan, then the lock
  await plan(["L offcut"], "Small cross");
  await page.getByRole("button", { name: /^Save \d+ remnant\(s\) and mark 1 piece\(s\) as cut$/ }).click();
  await page.getByText("Saved.", { exact: true }).waitFor();
  await page.goto(`${BASE}/scraps`);
  await page.getByTestId("scrap-card").filter({ hasText: "L offcut" }).click();
  await page.getByTestId("scrap-locked").waitFor();
  await shot("10-scrap-locked-by-saved-plan.png");
  await page.getByRole("button", { name: "Edit" }).click();
  await page.getByTestId("stock-locked").waitFor();
  await shot("11-edit-dialog-stock-read-only.png", page.getByRole("dialog"));
  step("done");
} catch (e) {
  log.failure = String(e);
  console.error("capture failed:", e);
  process.exitCode = 1;
} finally {
  log.finished_utc = new Date().toISOString();
  await writeFile(path.join(out, "geometry-journey-log.json"), JSON.stringify(log, null, 2) + "\n", "utf-8");
  await browser.close();
}
