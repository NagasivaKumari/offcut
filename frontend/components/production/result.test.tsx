/**
 * The Production Plan result header and reuse chain on a real engine response (test/fixtures/allocation-plan.json):
 * warnings and the reuse action are never hidden, areas are labelled for what they are, and chain cards show the engine's sizes.
 * Responsive behaviour that depends on CSS media queries is covered in e2e/production.spec.ts.
 */
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import fixture from "@/test/fixtures/allocation-plan.json";
import type { AllocationResponse } from "@/lib/allocationApi";
import type { MaterialPayload } from "@/lib/api";
import type { PlanningPiece } from "@/lib/production/inventory";
import { utilization } from "@/lib/production/view";
import ResultHeader from "./ResultHeader";
import ReuseChain, { pieceSize } from "./ReuseChain";

const PLAN = fixture.response as unknown as AllocationResponse;
const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v)) as T;
const SENT: PlanningPiece[] = [{
  piece_id: "SCR-DEMO01#1", kind: "scrap_piece", source_id: "SCR-DEMO01", root_scrap_id: "SCR-DEMO01", label: "Moving-box corrugated", measured: true,
  origin_in_root_mm: [0, 0], payload: fixture.request.materials[0] as MaterialPayload,
}];
const header = (over: Partial<Parameters<typeof ResultHeader>[0]> = {}) => (
  <ResultHeader plan={PLAN} sent={SENT} planId="PLN-0123456789abcd" remnantIds={["RMN-00000000000001"]} saved={false} stale={false}
    settingsOpen={false} onToggleSettings={() => undefined} onNext={() => undefined} {...over} />
);

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("ResultHeader", () => {
  it("shows no time-limit or stale warning when neither applies", () => {
    render(header());
    const chips = screen.getByRole("list", { name: "Plan status" });
    expect(chips).toHaveTextContent("Independent check passed");
    expect(chips).toHaveTextContent("Heuristic · best of 2 order(s) tried of 2, not proven optimal");
    expect(chips).not.toHaveTextContent("Time limit reached");
    expect(chips).not.toHaveTextContent("Stock changed since planning");
  });

  it("shows the time-limit and stale warnings in the visible status, not behind the details", () => {
    const p = clone(PLAN);
    p.search = { ...p.search, stopped_by_time_limit: true };
    render(header({ plan: p, stale: true }));
    const chips = screen.getByRole("list", { name: "Plan status" });
    expect(within(chips).getByText("Time limit reached before every order was tried")).toBeVisible();
    expect(within(chips).getByText("Stock changed since planning")).toBeVisible();
    expect(screen.getByRole("button", { name: /Show plan details/ })).toHaveAttribute("aria-expanded", "false");
  });

  it("keeps the reuse action visible while the details are collapsed, once the remnants are saved", async () => {
    const onNext = vi.fn();
    render(header({ saved: true, onNext }));
    expect(document.getElementById("result-details")).not.toBeVisible();
    const next = screen.getByRole("button", { name: "Plan the next product from the remnants" });
    expect(next).toBeVisible();
    await userEvent.click(next);
    expect(onNext).toHaveBeenCalledOnce();
    expect(screen.getAllByRole("button", { name: "Plan the next product from the remnants" })).toHaveLength(1);
  });

  it("offers no reuse action before saving, or when the plan is out of date", () => {
    render(header());
    expect(screen.queryByRole("button", { name: "Plan the next product from the remnants" })).not.toBeInTheDocument();
    cleanup();
    render(header({ saved: true, stale: true }));
    expect(screen.queryByRole("button", { name: "Plan the next product from the remnants" })).not.toBeInTheDocument();
  });

  it("labels the stock figure as the usable area of the pieces cut, never as material used up", () => {
    render(header());
    const summary = screen.getByTestId("result-summary");
    // the figure is the usable area (outline minus excluded regions) of the cut piece, as utilization() computes it;
    // it is larger than the parts cut, so it cannot be the material consumed
    const [root] = utilization(PLAN).roots;
    expect(root.usable_mm2).toBeGreaterThan(root.parts_mm2);
    expect(summary).toHaveTextContent(`Stock cut: 1 piece(s), ${(root.usable_mm2 / 100).toFixed(1)} cm² usable area`);
    expect(summary).toHaveTextContent("predicted, not measured");
    expect(summary).not.toHaveTextContent(/used/);
  });

  it("opens and closes the details with a labelled, supported button", async () => {
    render(header());
    const toggle = screen.getByRole("button", { name: /Show plan details/ });
    expect(toggle).toHaveClass("btn", "btn--ghost", "btn--sm");
    await userEvent.click(toggle);
    expect(document.getElementById("result-details")).toBeVisible();
    expect(screen.getByRole("button", { name: /Hide plan details/ })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Material used")).toBeVisible();
  });
});

describe("ReuseChain", () => {
  it("shows the engine's size on every card, and labels a polygon's size as its bounding box", () => {
    render(<ReuseChain plan={PLAN} sent={SENT} />);
    const steps = screen.getAllByTestId("chain-step");
    expect(steps).toHaveLength(2);
    // step 1: the original 420 x 297 mm sheet, a rectangle (outline null), so no bounding-box label
    expect(within(steps[0]).getByTestId("chain-step-size")).toHaveTextContent(/^420 × 297 mm$/);
    // step 2: the remnant the engine derived. It has a polygon outline, so its length x width are its bounding box
    const rem = PLAN.pieces.find((p) => p.id === "SCR-DEMO01#1/op1.1")!;
    expect(rem.outline_mm).not.toBeNull();
    expect(within(steps[1]).getByTestId("chain-step-size")).toHaveTextContent(`${pieceSize(rem)}`);
    expect(within(steps[1]).getByTestId("chain-step-size")).toHaveTextContent(/bounding box$/);
    expect(within(steps[1]).getByText("Predicted remnant · derived, not measured")).toBeInTheDocument();
  });

  it("pieceSize uses the engine's numbers and says 'bounding box' only for a polygon", () => {
    expect(pieceSize({ length_mm: 420, width_mm: 297, outline_mm: null })).toBe("420 × 297 mm");
    expect(pieceSize({ length_mm: 180.5, width_mm: 60, outline_mm: [[0, 0], [180.5, 0], [180.5, 60], [0, 30]] })).toBe("180.5 × 60 mm bounding box");
  });

  it("links a step to the next cut with an across and a down indicator, and the last step has none", () => {
    render(<ReuseChain plan={PLAN} sent={SENT} />);
    const [first, last] = screen.getAllByTestId("chain-step");
    expect(within(first).getByTestId("chain-next-across")).toHaveTextContent("→");
    expect(within(first).getByTestId("chain-next-down")).toHaveTextContent("↓");
    expect(within(last).queryByTestId("chain-next-across")).not.toBeInTheDocument();
    expect(within(last).queryByTestId("chain-next-down")).not.toBeInTheDocument();
  });

  it("shows the scroll hint only when the strip is wider than its container", () => {
    render(<ReuseChain plan={PLAN} sent={SENT} />);
    expect(screen.queryByTestId("chain-scroll-hint")).not.toBeInTheDocument();
    cleanup();
    vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockReturnValue(900);
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(600);
    render(<ReuseChain plan={PLAN} sent={SENT} />);
    expect(screen.getByTestId("chain-scroll-hint")).toHaveTextContent("Scroll sideways for more steps");
    expect(screen.getByTestId("chain-scroll-hint").textContent).not.toMatch(/[→›]/);
  });

  it("lists stock that was not cut separately, with its size, and draws no card for it", () => {
    const p = clone(PLAN);
    p.operations = [];
    p.pieces = p.pieces.filter((x) => x.parent_id === null);
    for (const x of p.pieces) x.status = "available";
    render(<ReuseChain plan={p} sent={SENT} />);
    expect(screen.queryAllByTestId("chain-step")).toHaveLength(0);
    const uncut = screen.getAllByTestId("uncut-stock");
    expect(uncut).toHaveLength(1);
    expect(uncut[0]).toHaveTextContent("SCR-DEMO01#1");
    expect(uncut[0]).toHaveTextContent("420 × 297 mm");
    expect(uncut[0]).toHaveTextContent("all of it stays available");
  });
});
