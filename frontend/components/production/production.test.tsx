/**
 * The production plan screens on a real engine response (test/fixtures/allocation-plan.json): what they show, and above all what
 * they refuse to offer. The only stubbed thing is fetch, in the cutting-sheet tests, to show how the page behaves when the engine says no.
 */
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import fixture from "@/test/fixtures/allocation-plan.json";
import type { AllocationResponse } from "@/lib/allocationApi";
import type { MaterialPayload, ProposalResult } from "@/lib/api";
import { buildDraft, planIdFor } from "@/lib/production/draft";
import type { PlanningPiece } from "@/lib/production/inventory";
import FabricationPanel, { sheetFileName } from "./FabricationPanel";
import PlanGeometry from "./PlanGeometry";
import PlanSummary from "./PlanSummary";
import ProductPicker from "./ProductPicker";
import SaveRemnantsPanel from "./SaveRemnantsPanel";
import StockPicker from "./StockPicker";
import UtilizationTable from "./UtilizationTable";

const PLAN = fixture.response as unknown as AllocationResponse;
const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v)) as T;
const SENT: PlanningPiece[] = [{
  piece_id: "SCR-DEMO01#1", kind: "scrap_piece", source_id: "SCR-DEMO01", root_scrap_id: "SCR-DEMO01", label: "Moving-box corrugated", measured: true,
  origin_in_root_mm: [0, 0], payload: fixture.request.materials[0] as MaterialPayload,
}];
const PLAN_ID = planIdFor("fp", ["SCR-DEMO01#1"], ["a", "b"], {});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("PlanSummary", () => {
  it("says the result is a heuristic, how many orders were evaluated, and which piece supplies each product", () => {
    render(<PlanSummary plan={PLAN} sent={SENT} />);
    expect(screen.getByText("Heuristic result")).toBeInTheDocument();
    expect(screen.getByTestId("search-summary")).toHaveTextContent("Best among the 2 order(s) evaluated of 2 possible");
    expect(screen.getByTestId("search-summary")).toHaveTextContent("not proven optimal");
    expect(screen.getByText(/The independent plan check passed/)).toBeInTheDocument();
    const sources = screen.getByTestId("product-sources");
    expect(sources).toHaveTextContent("SCR-DEMO01#1");
    expect(sources).toHaveTextContent("Moving-box corrugated");
    expect(sources).toHaveTextContent(/remnant of SCR-DEMO01#1, derived in this plan/);
  });

  it("says plainly when the time limit stopped the search", () => {
    const p = clone(PLAN);
    p.search = { ...p.search, orders_evaluated: 1, orders_possible: 24, stopped_by_time_limit: true };
    render(<PlanSummary plan={p} sent={SENT} />);
    expect(screen.getByTestId("search-summary")).toHaveTextContent("The limit stopped the search before every order was tried.");
    expect(screen.getByTestId("search-summary")).toHaveTextContent("of 24 possible");
  });

  it("shows a failed independent check as a failure with its violations", () => {
    const p = clone(PLAN);
    p.check = { passed: false, violations: ["A5 parts op1:A and op2:B overlap by 12.0 mm2 on SCR-DEMO01#1"], checks: "A1 to A9" };
    render(<PlanSummary plan={p} sent={SENT} />);
    expect(screen.getByText(/The independent plan check FAILED/)).toBeInTheDocument();
    expect(screen.getByText(/A5 parts op1:A and op2:B overlap/)).toBeInTheDocument();
    expect(screen.queryByText(/The independent plan check passed/)).not.toBeInTheDocument();
  });

  it("names a product that was not allocated and why, and says nothing was allocated when none was", () => {
    const p = clone(PLAN);
    for (const prod of p.products) { prod.allocated = false; prod.reason = "does not fit the remaining stock: part too large"; prod.piece_ids = []; delete prod.sheet_request; }
    render(<PlanSummary plan={p} sent={SENT} />);
    expect(screen.getAllByText("Not allocated")).toHaveLength(2);
    expect(screen.getAllByText(/part too large/).length).toBeGreaterThan(0);
    expect(screen.getByText("Nothing was allocated.")).toBeInTheDocument();
  });
});

describe("PlanGeometry", () => {
  it("draws every placed part and every remnant region from the engine's polygons, with a legend", () => {
    render(<PlanGeometry plan={PLAN} />);
    expect(screen.getAllByTestId("part-shape")).toHaveLength(6);
    const rem = screen.getAllByTestId("remnant-shape");
    expect(rem.length).toBeGreaterThan(0);
    expect(rem[0].getAttribute("d")).toMatch(/^M/);
    expect(screen.getByRole("list", { name: "Legend" })).toHaveTextContent("Remnant: usable material left (shape derived, not measured)");
    expect(screen.getByRole("list", { name: "Legend" })).toHaveTextContent("Excluded: damage, a hole, or material already cut in an earlier plan");
    expect(screen.getByRole("img", { name: /6 parts cut/ })).toBeInTheDocument();
  });

  it("says when an original piece was not cut at all", () => {
    const p = clone(PLAN);
    p.operations = [];
    p.pieces = p.pieces.filter((x) => x.parent_id === null);
    render(<PlanGeometry plan={p} />);
    expect(screen.getByText(/not cut in this plan: all of it is still available/)).toBeInTheDocument();
    expect(screen.queryAllByTestId("part-shape")).toHaveLength(0);
  });
});

describe("UtilizationTable", () => {
  it("shows areas in cm2 with the method, and warns when its own figures disagree with the engine's", () => {
    render(<UtilizationTable plan={PLAN} />);
    expect(screen.getByRole("table", { name: "Material quantities per original piece" })).toBeInTheDocument();
    expect(screen.getByText("How these numbers are calculated")).toBeInTheDocument();
    expect(screen.queryByText(/differ from the engine's totals/)).not.toBeInTheDocument();
    cleanup();
    const off = clone(PLAN);
    off.summary[0].parts_area_mm2 += 100;
    render(<UtilizationTable plan={off} />);
    expect(screen.getByText("Areas computed here differ from the engine's totals.")).toBeInTheDocument();
  });
});

describe("FabricationPanel: what it refuses to offer", () => {
  it("builds a file name that states the plan, the product and the piece", () => {
    expect(sheetFileName("PLN-0123456789abcd", "Pen and brush cross divider", "SCR-ABC123#1", 1))
      .toBe("offcut_PLN-0123456789abcd_Pen-and-brush-cross-divider_on-SCR-ABC123-1_sheet1.svg");
    expect(sheetFileName("PLN-0123456789abcd", "../../x", "RMN-1/op1.1", 2)).not.toMatch(/[\\/]/);
  });

  it("offers one button per allocated product and piece, named for both", () => {
    render(<FabricationPanel plan={PLAN} planId={PLAN_ID} blockedReason={null} />);
    const buttons = screen.getAllByRole("button");
    expect(buttons).toHaveLength(2);
    for (const b of buttons) expect(b).toBeEnabled();
    expect(buttons[0]).toHaveTextContent(/Cutting sheet \(SVG\): .+ on SCR-DEMO01#1$/);
  });

  it("offers nothing when the independent plan check failed", () => {
    const p = clone(PLAN);
    p.check = { passed: false, violations: ["A4 part ..."], checks: "A1 to A9" };
    render(<FabricationPanel plan={p} planId={PLAN_ID} blockedReason={null} />);
    expect(screen.getByText("No cutting sheets can be downloaded.")).toBeInTheDocument();
    for (const b of screen.getAllByRole("button")) expect(b).toBeDisabled();
  });

  it("offers nothing when the plan is out of date", () => {
    render(<FabricationPanel plan={PLAN} planId={PLAN_ID} blockedReason="The inventory changed since this plan was made." />);
    for (const b of screen.getAllByRole("button")) expect(b).toBeDisabled();
    expect(screen.getByText("The inventory changed since this plan was made.")).toBeInTheDocument();
  });

  it("has no button for a product that was not allocated", () => {
    const p = clone(PLAN);
    p.products[1].allocated = false;
    p.products[1].reason = "does not fit the remaining stock";
    p.products[1].piece_ids = [];
    delete p.products[1].sheet_request;
    render(<FabricationPanel plan={p} planId={PLAN_ID} blockedReason={null} />);
    expect(screen.getAllByRole("button")).toHaveLength(1);
    expect(screen.getByText(/Not allocated, so there is no cutting sheet/)).toBeInTheDocument();
  });

  it("downloads nothing when the engine refuses the sheet, and says so", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ error: "No valid placement; a cutting sheet cannot be generated." }), { status: 409, headers: { "Content-Type": "application/json" } })));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    render(<FabricationPanel plan={PLAN} planId={PLAN_ID} blockedReason={null} />);
    await userEvent.click(screen.getAllByRole("button")[0]);
    expect(await screen.findByRole("alert")).toHaveTextContent("The engine refused: this layout is not complete and validated, so no cutting sheet was made.");
    expect(click).not.toHaveBeenCalled();
  });

  it("downloads nothing when the engine answers with something that is not a cutting sheet", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("<html>oops</html>", { status: 200 })));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    render(<FabricationPanel plan={PLAN} planId={PLAN_ID} blockedReason={null} />);
    await userEvent.click(screen.getAllByRole("button")[0]);
    expect(await screen.findByRole("alert")).toHaveTextContent("not a cutting sheet");
    expect(click).not.toHaveBeenCalled();
  });

  it("downloads a genuine sheet under the stated file name", async () => {
    const svg = '<svg xmlns="http://www.w3.org/2000/svg" data-units="mm" viewBox="0 0 1 1"></svg>';
    vi.stubGlobal("fetch", vi.fn(async () => new Response(svg, { status: 200 })));
    (URL as unknown as { createObjectURL: () => string }).createObjectURL = () => "blob:x";
    (URL as unknown as { revokeObjectURL: () => void }).revokeObjectURL = () => undefined;
    let name = "";
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { name = this.download; });
    render(<FabricationPanel plan={PLAN} planId={PLAN_ID} blockedReason={null} />);
    await userEvent.click(screen.getAllByRole("button")[0]);
    await waitFor(() => expect(name).toMatch(new RegExp(`^offcut_${PLAN_ID}_.+_on-SCR-DEMO01-1_sheet1\\.svg$`)));
    expect(await screen.findByRole("status")).toHaveTextContent("Downloaded offcut_");
  });
});

describe("SaveRemnantsPanel", () => {
  const draft = buildDraft({ plan: PLAN, sent: SENT, fingerprint: "fp", planId: PLAN_ID, createdAt: "2026-12-03T18:00:00.000Z" });
  const base = { draft, checkPassed: true, blockedReason: null, saving: false, outcome: null, onSave: () => undefined };

  it("lists what would be added and what would be marked as cut, and says the sizes are derived", () => {
    render(<SaveRemnantsPanel {...base} />);
    expect(screen.getByTestId("draft-remnants")).toHaveTextContent(/RMN-[0-9a-f]{14}/);
    expect(screen.getAllByText("Derived, not measured").length).toBeGreaterThan(0);
    expect(screen.getByText(/Your original scrap records are not\s+edited or deleted/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Save \d+ remnant\(s\) and mark 1 piece\(s\) as cut$/ })).toBeEnabled();
  });

  it.each([
    ["the independent check failed", { checkPassed: false }, "The independent plan check failed."],
    ["the plan is out of date", { blockedReason: "The inventory changed since this plan was made." }, "The inventory changed since this plan was made."],
  ])("cannot be saved when %s", (_n, over, why) => {
    render(<SaveRemnantsPanel {...base} {...over} />);
    expect(screen.getByRole("button", { name: /^Save/ })).toBeDisabled();
    expect(screen.getByText(`Not available: ${why}`)).toBeInTheDocument();
  });

  it("cannot be saved when the draft has problems, or nothing was cut", () => {
    const bad = { ...draft, problems: ["the engine cut X, which was not part of the stock sent to it"] };
    render(<SaveRemnantsPanel {...base} draft={bad} />);
    expect(screen.getByRole("button", { name: /^Save/ })).toBeDisabled();
    cleanup();
    render(<SaveRemnantsPanel {...base} draft={{ ...draft, draft: { ...draft.draft, remnants: [], cuts: [] } }} />);
    expect(screen.getByText("Nothing to save.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Save/ })).toBeDisabled();
  });

  it("reports each refusal in words, as 'nothing was saved'", () => {
    const cases: [Parameters<typeof SaveRemnantsPanel>[0]["outcome"], RegExp][] = [
      [{ ok: false, code: "duplicate", message: "This plan was already saved. Nothing was added.", details: [] }, /already saved/],
      [{ ok: false, code: "stale", message: "The inventory changed since this plan was made.", details: [] }, /changed since this plan was made/],
      [{ ok: false, code: "consumed", message: "A piece this plan cuts has already been cut in a saved plan.", details: ["SCR-DEMO01#1"] }, /already been cut/],
      [{ ok: false, code: "invalid", message: "This plan cannot be saved: a record failed validation.", details: ["RMN-x: outline crosses or touches itself"] }, /crosses or touches itself/],
    ];
    for (const [outcome, text] of cases) {
      render(<SaveRemnantsPanel {...base} outcome={outcome} />);
      expect(screen.getByText(text)).toBeInTheDocument();
      expect(screen.getByText(/Nothing was saved/)).toBeInTheDocument();
      cleanup();
    }
  });

  it("after a successful save the button says Saved and cannot be pressed again", () => {
    render(<SaveRemnantsPanel {...base} outcome={{ ok: true, saved_remnants: 1, saved_cuts: 1 }} />);
    expect(screen.getByRole("button", { name: "Saved" })).toBeDisabled();
    expect(screen.getByText("Saved.")).toBeInTheDocument();
  });
});

describe("pickers", () => {
  it("StockPicker shows remnants as derived, not measured, and warns about unreadable records", () => {
    const pieces: PlanningPiece[] = [
      ...SENT,
      { ...SENT[0], piece_id: "RMN-00000000000001", kind: "remnant", label: "Remnant of Box (op1)", measured: false, payload: { ...SENT[0].payload, id: "RMN-00000000000001", outline_mm: [[0, 0], [10, 0], [10, 10], [0, 5]] } },
    ];
    render(<StockPicker pieces={pieces} skipped={[{ id: "SCR-X", reason: "thickness has not been measured" }]} unreadable={2} excluded={new Set()} onToggle={() => undefined} disabled={false} />);
    expect(screen.getByText("Remnant: derived, not measured")).toBeInTheDocument();
    expect(screen.getByText("Some saved records could not be read.")).toBeInTheDocument();
    expect(screen.getByText(/SCR-X \(thickness has not been measured\)/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Use Moving-box corrugated/)).toBeChecked();
  });

  it("StockPicker and ProductPicker say what to do next when empty", () => {
    render(<StockPicker pieces={[]} skipped={[]} unreadable={0} excluded={new Set()} onToggle={() => undefined} disabled={false} />);
    expect(screen.getByText("No stock to plan from")).toBeInTheDocument();
    cleanup();
    render(<ProductPicker candidates={[]} selected={[]} onToggle={() => undefined} disabled={false} checkedAgainst="your scraps" />);
    expect(screen.getByText("No verified proposal to plan")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Check proposals" })).toHaveAttribute("href", "/proposals");
  });

  it("ProductPicker allows at most four products", async () => {
    const mk = (i: number) => ({ index: i, name: `P${i}`, schema: "flat-sheet/2", design_id: `d${i}`, design: { part_count: 2 }, verification: { label: "Layout verified" } }) as unknown as ProposalResult;
    const toggled: number[] = [];
    render(<ProductPicker candidates={[0, 1, 2, 3, 4].map(mk)} selected={[0, 1, 2, 3]} onToggle={(i) => toggled.push(i)} disabled={false} checkedAgainst="your scraps" />);
    expect(screen.getByLabelText("Plan P4")).toBeDisabled();
    expect(screen.getByLabelText("Plan P0")).toBeEnabled();
    await userEvent.click(screen.getByLabelText("Plan P0"));
    expect(toggled).toEqual([0]);
  });
});
