/**
 * A version 3 batch written by W1c, read by the W1d app (design 2.5), through the real application and engine.
 * The stored row is the real W1c capture (test/fixtures/proposals-evaluate-v2-v3-stored.json). The test checks that:
 *  - opening its proposal asks for a stock-class choice, and nothing is compiled or verified before the choice;
 *  - after the choice the converted proposal is verified live, with a new design ID shown next to the stored one, and the
 *    stored findings shown apart from the live result;
 *  - the stored row, and the whole meta store, are byte-identical after conversion, reopening, the choice and the
 *    re-verification: nothing is written.
 */
import { expect, test, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import path from "node:path";

const FIXTURE = path.resolve(__dirname, "..", "test", "fixtures", "proposals-evaluate-v2-v3-stored.json");

async function v3Row() {
  const f = JSON.parse(await readFile(FIXTURE, "utf-8")) as { request: { materials: unknown[] }; response: { results: { design_id: string | null; status: string }[] } };
  return {
    version: 3, saved_at: "2026-12-01T10:00:00.000Z", inventory: "demo", materials: f.request.materials,
    settings: { clearance_mm: 3, edge_margin_mm: 5, rotations: [0, 90, 180, 270] }, compile_options: null, response: f.response,
  };
}

/** Every row of the meta store, as JSON text. */
function readMeta(page: Page): Promise<string> {
  return page.evaluate(() => new Promise<string>((resolve, reject) => {
    const open = indexedDB.open("offcut");
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const req = open.result.transaction("meta", "readonly").objectStore("meta").getAll();
      req.onsuccess = () => {
        const rows = (req.result as { key: string }[]).sort((a, b) => a.key.localeCompare(b.key));
        open.result.close();
        resolve(JSON.stringify(rows));
      };
      req.onerror = () => reject(req.error);
    };
  }));
}

test("a W1c version 3 batch: choice before any compile, a new ID beside the stored one, and storage never written", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  const engineCalls: string[] = [];
  page.on("request", (r) => {
    const m = /\/api\/v2\/proposals\/(verify|compile|evaluate|stock-groups)$/.exec(r.url());
    if (m && r.method() === "POST") engineCalls.push(m[1]);
  });

  const row = await v3Row();
  const oldId = row.response.results[0].design_id!;
  await page.goto("/proposals");                                   // the app creates the database
  await expect(page.getByRole("heading", { level: 1, name: "Check Proposals" })).toBeVisible();
  await page.evaluate((value) => new Promise<void>((resolve, reject) => {
    const open = indexedDB.open("offcut");
    open.onsuccess = () => {
      const tx = open.result.transaction("meta", "readwrite");
      tx.objectStore("meta").put({ key: "proposal_batch", value });
      tx.oncomplete = () => { open.result.close(); resolve(); };
      tx.onerror = () => reject(tx.error);
    };
    open.onerror = () => reject(open.error);
  }), row);
  const seeded = await readMeta(page);
  expect(seeded).toContain('"width":"T"');                         // the stored W1c form

  // the report reads the stored row as the stored result
  await page.reload();
  await expect(page.getByTestId("stored-before-update")).toBeVisible();
  expect(await readMeta(page)).toBe(seeded);

  // reopening: two 4 mm classes now (card, corrugated), so the user must choose; nothing is compiled or verified first
  engineCalls.length = 0;
  await page.goto(`/proposals/${encodeURIComponent(oldId)}`);
  const choice = page.getByTestId("legacy-stock-choice");
  await expect(choice).toBeVisible();
  await expect(choice).toContainText("G1 = cardboard, 4 mm (2 pieces)");
  await expect(choice).toContainText("G2 = corrugated cardboard, 4 mm (1 piece)");
  // the stored group was demo-box (corrugated) + demo-lids (card), clearance 0.2 mm: both 4 mm classes match all three
  await expect(page.getByTestId("legacy-choice-reason")).toContainText(
    "Several classes now match its thickness, the categories of its material and its slot clearance");
  await expect(choice).not.toContainText("plywood");               // 6 mm: not a candidate
  await expect(page.getByRole("button", { name: "Check against this stock class" })).toBeDisabled();
  expect(engineCalls).toEqual(["stock-groups"]);                   // classes read; no compile, no verify
  expect(await readMeta(page)).toBe(seeded);

  // the choice, then the live re-verification of the converted proposal
  await page.getByLabel(/G2 = corrugated cardboard/).check();
  expect(engineCalls).toEqual(["stock-groups"]);                   // selecting alone sends nothing
  expect(await readMeta(page)).toBe(seeded);                       // and writes nothing
  const verifyCall = page.waitForRequest((r) => r.url().endsWith("/api/v2/proposals/verify"));
  const verifyResponse = page.waitForResponse((r) => r.url().endsWith("/api/v2/proposals/verify"));
  await page.getByRole("button", { name: "Check against this stock class" }).click();
  const sent = (await verifyCall).postDataJSON() as { design_id?: string; proposal: { stock_group: string; parts: { slots?: Record<string, unknown>[] }[] } };
  expect(sent.design_id).toBeUndefined();                          // the ID changes by the update; none is claimed
  expect(sent.proposal.stock_group).toMatch(/^sc-[0-9a-f]{12}$/);
  const slots = sent.proposal.parts.flatMap((p) => p.slots ?? []);
  expect(slots.map((s) => s.id)).toEqual(["s1", "s2", "s1", "s2"]);
  expect(slots.every((s) => !("width" in s))).toBe(true);
  const live = (await (await verifyResponse).json()) as { status: string; design_id: string; findings: { code: string }[] };
  expect(live.status).toBe("verified");
  expect(live.design_id).not.toBe(oldId);

  // the new ID beside the stored one, and the stored findings apart from the live result
  await expect(page.getByTestId("id-changed")).toContainText(oldId);
  await expect(page.getByTestId("id-changed")).toContainText(live.design_id);
  const stored = page.getByTestId("stored-findings");
  await stored.getByText("Stored result (before the format update)").first().click();
  await expect(stored).toContainText("THICKNESS_TOO_THICK");       // a stored W1c finding: the 6 mm plywood was a candidate
  expect(live.findings.map((f) => f.code)).not.toContain("THICKNESS_TOO_THICK");   // W1d places on the bound class only
  expect(engineCalls).toEqual(["stock-groups", "verify"]);

  // after conversion, reopening, the choice and the re-verification: byte-identical storage
  expect(await readMeta(page)).toBe(seeded);
  await page.reload();
  await expect(page.getByTestId("legacy-stock-choice")).toBeVisible();   // the choice was not saved
  expect(await readMeta(page)).toBe(seeded);
  expect(errors).toEqual([]);
});
