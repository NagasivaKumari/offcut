/**
 * flat-sheet/2 through the real application and engine, in a fresh browser profile: paste v2 proposals, read the report,
 * open the verified one (the page re-verifies it on the server), and download its cutting sheet.
 */
import { expect, test, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import path from "node:path";

const PHONE_V2 = path.resolve(__dirname, "..", "..", "backend", "tests", "data", "phone_stand.flat-sheet-2.json");
const runtimeErrors: string[] = [];

function watch(page: Page) {
  page.on("pageerror", (e) => runtimeErrors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => {
    if (m.type() === "error") runtimeErrors.push(`console: ${m.text()}`);
  });
}

test.beforeEach(() => {
  runtimeErrors.length = 0;
});

test.afterEach(() => {
  expect(runtimeErrors, "no uncaught exceptions or console errors").toEqual([]);
});

async function proposals() {
  const phone = JSON.parse(await readFile(PHONE_V2, "utf-8")) as Record<string, unknown> & { assembly: { n_offset_mm: number }[]; parts: Record<string, unknown>[] };
  const collide = structuredClone(phone);
  collide.name = "Phone stand, S2 moved 2 mm";
  collide.assembly[1].n_offset_mm = 65;
  const holes = structuredClone(phone);
  holes.name = "Phone stand with a hole";
  holes.parts[0].holes = [{ x: 20, y: 30, w: 5, h: 5 }];
  const unknownGroup = { ...structuredClone(phone), name: "Phone stand for G9", stock_group: "G9" };
  return [phone, collide, holes, unknownGroup];
}

test("a flat-sheet/2 proposal is evaluated, re-verified live on its page, and its cutting sheet is generated", async ({ page }) => {
  watch(page);
  await page.goto("/proposals");
  await expect(page.getByRole("heading", { level: 1, name: "Check Proposals" })).toBeVisible();
  await page.getByLabel("Demo inventory").check();
  // W1d: the stock classes a flat-sheet/2 proposal can name are shown before the check, with their inventory revision.
  // The fixture names "G1", which in the demo inventory is the 4 mm card (the corrugated board is its own class, G2).
  const classes = page.getByTestId("stock-classes");
  await expect(classes).toContainText("G1 = cardboard, 4 mm (2 pieces)");
  await expect(classes).toContainText("G2 = corrugated cardboard, 4 mm (1 piece)");
  await expect(classes).toContainText("G3 = plywood, 6 mm (1 piece)");
  const revision = (await page.getByTestId("inventory-revision").innerText()).trim();
  expect(revision).toMatch(/^inv-[0-9a-f]{12}$/);
  const evaluateCall = page.waitForRequest((r) => r.url().endsWith("/api/v2/proposals/evaluate") && r.method() === "POST");
  await page.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals: await proposals() }));
  await page.getByLabel("Where did these come from? (optional)").fill("The repository's phone stand fixture and three variants");
  await page.getByRole("button", { name: "Check proposals" }).click();
  // the check sends the revision of the classes shown above
  expect(((await evaluateCall).postDataJSON() as { compile_options: { inventory_revision: string } }).compile_options.inventory_revision).toBe(revision);
  await expect(page.getByTestId("proposal-report")).toBeVisible();

  await expect(page.getByTestId("count-proposed")).toHaveText("4");
  await expect(page.getByTestId("count-verified")).toHaveText("1");
  await expect(page.getByTestId("count-rejected")).toHaveText("3");
  await expect(page.getByTestId("stock-groups")).toContainText(
    "G1 = cardboard, 4 mm (2 pieces), G2 = corrugated cardboard, 4 mm (1 piece), G3 = plywood, 6 mm (1 piece)");

  const card = (name: string) => page.getByRole("article", { name });
  const stand = card("Cardboard phone stand");
  await expect(stand).toContainText("flat-sheet/2");
  await expect(stand).toContainText("Layout verified");
  await expect(stand.getByTestId("compile-options")).toContainText("stock class G1 (cardboard, 4 mm)");
  await expect(stand.getByTestId("joints-summary")).toContainText("none declared, so joint engagement was not checked");
  await expect(stand.getByTestId("compile-options")).toContainText("provisional default");

  const collide = card("Phone stand, S2 moved 2 mm");
  await expect(collide).toContainText("Rejected: Design compiler");
  await expect(collide).toContainText("ASSEMBLY_COLLISION");
  await expect(collide.getByText("86.4 mm³").first()).toBeVisible();
  await expect(card("Phone stand with a hole")).toContainText("interior holes are not supported yet");
  await expect(card("Phone stand for G9")).toContainText("STOCK_GROUP_UNKNOWN");
  const body = await page.locator("main").innerText();
  expect(body).not.toMatch(/accepted|assembly checked|makeable|ready to cut/i);

  // Opening the proposal must re-verify it on the server; the page shows that response.
  const verifyCall = page.waitForResponse((r) => r.url().endsWith("/api/v2/proposals/verify") && r.request().method() === "POST");
  await stand.getByRole("link", { name: /Open layout, assembly and cutting files/ }).click();
  const verified = await verifyCall;
  expect(verified.status()).toBe(200);
  const live = (await verified.json()) as { status: string; verification: { stage: string }; design_id_matches: boolean; schema: string };
  expect([live.status, live.verification.stage, live.design_id_matches, live.schema]).toEqual(["verified", "layout_verified", true, "flat-sheet/2"]);
  await expect(page).toHaveURL(/\/proposals\/imported%3A[0-9a-f]{16}$/);
  await expect(page.getByTestId("live-verification")).toContainText("Verified again on the server when this page opened");
  await expect(page.getByRole("heading", { level: 1, name: "Cardboard phone stand" })).toBeVisible();
  await expect(page.getByTestId("parts-placed")).toHaveText("4 of 4");
  await expect(page.getByTestId("layout-status")).toContainText("Passed");
  await expect(page.getByTestId("compile-options").first()).toContainText("stock class G1 (cardboard, 4 mm)");
  await expect(page.getByTestId("joints-panel")).toContainText("none declared, so joint engagement was not checked");
  await expect(page.getByTestId("object-fit-panel")).toContainText("no object declared, so object fit was not checked");

  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: /Cutting sheet 1 \(SVG/ }).click();
  const svg = await readFile((await (await download).path())!, "utf-8");
  expect(svg).toContain("viewBox");
  for (const id of ["S1", "S2", "B1", "K1"]) expect(svg).toContain(`id="part-${id}"`);
});

test("a cross-lap reaches Joints verified, its joint and object checks are shown, and nothing claims support or an assembly order", async ({ page }) => {
  watch(page);
  const rect = [[0, 0], [100, 0], [100, 60], [0, 60]];
  const cross = {
    schema: "flat-sheet/2", name: "Cross with a joint", purpose: "Two interlocking strips.", stock_group: "G2",
    parts: [{ id: "A", label: "Strip A", outline_mm: rect, slots: [{ id: "s1", edge: "v_min", at_mm: 50, depth_mm: 30 }] },
            { id: "B", label: "Strip B", outline_mm: rect, slots: [{ id: "s1", edge: "v_max", at_mm: 50, depth_mm: 30 }] }],
    assembly: [{ instance: "A", u_axis: "x", v_axis: "z", n_axis: "y", n_offset_mm: 48 },
               { instance: "B", u_axis: "y", v_axis: "z", n_axis: "x", n_offset_mm: 48 }],
    joints: [{ id: "j1", type: "cross_lap", a: "A/s1", b: "B/s1", seat: "mutual_bottoms", insert: "-z" }],
    functional_checks: [{ id: "f1", kind: "object_fits", object: "card", box_mm: [10, 10, 10], at_mm: [200, 200, 0],
                          up_axis: "+z", support: "none" }],
  };
  await page.goto("/proposals");
  await page.getByLabel("Demo inventory").check();
  await expect(page.getByTestId("stock-classes")).toContainText("G2 = corrugated cardboard, 4 mm (1 piece)");
  await page.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals: [cross] }));
  await page.getByRole("button", { name: "Check proposals" }).click();
  const card = page.getByRole("article", { name: "Cross with a joint" });
  await expect(card).toHaveAttribute("data-stage", "joints_verified");
  await expect(card).toContainText("Joints verified (each joint on its own)");
  await expect(card.getByTestId("joints-summary")).toContainText("verified, 1 joint, each on its own");
  await expect(card.getByTestId("object-fit-summary")).toContainText("support not checked for 1 object (declared support: none)");
  await card.getByText(/Never checked \(3\)/).click();
  await expect(card.getByTestId("never-checked")).toContainText("Assembly order");
  await expect(card.getByTestId("never-checked")).toContainText("declared support: none");
  await card.getByRole("link", { name: /Open layout, assembly and cutting files/ }).click();
  const joints = page.getByTestId("joints-panel");
  await expect(joints).toContainText("verified, 1 joint, each on its own");
  for (const id of ["insertion-pairwise-insert_a", "insertion-pairwise-insert_b", "insertion-scene-insert_a", "insertion-scene-insert_b"]) {
    await expect(joints.getByTestId(id)).toHaveAttribute("data-passed", "true");
  }
  await expect(joints.getByTestId("joint-seat")).toContainText("gap 0 mm, contact 16 mm²");
  await expect(joints.getByTestId("assembly-sequence")).toContainText("Assembly order: not checked.");
  await expect(page.getByTestId("object-support")).toHaveText("Support: not checked (declared support: none).");
  const body = await page.locator("main").innerText();
  expect(body).not.toMatch(/\b(supported|resting|rests|held)\b/i);
  // "can be assembled" may appear only inside the disclaimer that says it was not checked; anywhere else it is a claim
  const disclaimer = /whether (?:the object|it) can be assembled in this order has not been checked/gi;
  expect(body).toMatch(disclaimer);
  expect(body.replace(disclaimer, "")).not.toMatch(/accepted|assembly checked|assembly verified|can be assembled|makeable|ready to cut/i);
});

test("a saved v2 result that no longer matches the material is reported as out of date, not shown as verified", async ({ page }) => {
  watch(page);
  await page.goto("/proposals");
  await page.getByLabel("Demo inventory").check();
  await page.getByLabel("Proposal JSON").fill(JSON.stringify({ proposals: [(await proposals())[0]] }));
  await page.getByRole("button", { name: "Check proposals" }).click();
  await expect(page.getByTestId("count-verified")).toHaveText("1");
  // Make the server see a different inventory for the next verification: a thinner board changes the inventory revision
  // (and renumbers the labels), so the saved revision is stale and the server refuses with 409 INVENTORY_STALE rather than
  // compiling "G1" for other stock. The request is changed in flight; the response is real.
  await page.route("**/api/v2/proposals/verify", async (route) => {
    const req = route.request().postDataJSON() as { materials: Record<string, unknown>[] };
    req.materials.push({ id: "thin", name: "Thin", category: "cardboard", length_mm: 300, width_mm: 200, thickness_mm: 3, quantity: 1 });
    await route.continue({ postData: JSON.stringify(req) });
  });
  const verifyCall = page.waitForResponse((r) => r.url().endsWith("/api/v2/proposals/verify"));
  await page.getByRole("article", { name: "Cardboard phone stand" }).getByRole("link", { name: /Open layout/ }).click();
  const stale = await verifyCall;
  expect(stale.status()).toBe(409);
  expect(((await stale.json()) as { code: string }).code).toBe("INVENTORY_STALE");
  await expect(page.getByText("This saved result is out of date.")).toBeVisible();
  await expect(page.getByTestId("parts-placed")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Cutting sheet/ })).toHaveCount(0);
  // the 409 is an expected answer, not a runtime error; the browser logs failed requests as console errors
  runtimeErrors.splice(0, runtimeErrors.length, ...runtimeErrors.filter((e) => !/409/.test(e)));
});
