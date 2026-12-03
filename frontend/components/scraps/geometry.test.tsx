/**
 * The geometry preview and editor: exact scale, honest drawing of invalid input, and live explanations while typing.
 */
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { EMPTY_GEOMETRY, evaluateGeometryForm, type GeometryForm } from "@/lib/geometry/formGeometry";
import GeometryFields from "./GeometryFields";
import GeometryPreview, { scaleBarMm } from "./GeometryPreview";

afterEach(cleanup);

type Pt = [number, number];
const extents = (d: string) => {
  const nums = [...d.matchAll(/[ML]([-0-9.]+) ([-0-9.]+)/g)].map((m) => [Number(m[1]), Number(m[2])] as Pt);
  const xs = nums.map((p) => p[0]), ys = nums.map((p) => p[1]);
  return { w: Math.max(...xs) - Math.min(...xs), h: Math.max(...ys) - Math.min(...ys), n: nums.length };
};

describe("GeometryPreview", () => {
  it("draws a 100 x 50 rectangle at one scale in both directions: twice as wide as tall", () => {
    render(<GeometryPreview rect={[100, 50]} outline={null} regions={[]} />);
    const e = extents(screen.getByTestId("preview-outline").getAttribute("d")!);
    expect(e.w).toBeCloseTo(100, 3);
    expect(e.h).toBeCloseTo(50, 3);
  });

  it("draws every vertex of an L-shape, holes and damage included, in millimetres", () => {
    const L: Pt[] = [[0, 0], [200, 0], [200, 80], [80, 80], [80, 200], [0, 200]];
    render(<GeometryPreview rect={null} outline={L} regions={[
      { key: "h", kind: "hole", label: "Hole 1", ring: [[20, 20], [40, 20], [40, 40], [20, 40]], bad: false },
      { key: "d", kind: "damage", label: "Damage 1", ring: [[160, 0], [200, 0], [200, 30], [160, 30]], bad: false },
    ]} />);
    const o = extents(screen.getByTestId("preview-outline").getAttribute("d")!);
    expect([o.n, Math.round(o.w), Math.round(o.h)]).toEqual([6, 200, 200]);
    expect(extents(screen.getByTestId("preview-hole").getAttribute("d")!)).toMatchObject({ n: 4, w: 20, h: 20 });
    expect(extents(screen.getByTestId("preview-damage").getAttribute("d")!)).toMatchObject({ n: 4, w: 40, h: 30 });
    expect(screen.getByRole("img").getAttribute("aria-label")).toContain("200.0 by 200.0 millimetres");
  });

  it("is y-up: the first vertex of the L is at the bottom of the drawing", () => {
    render(<GeometryPreview rect={null} outline={[[0, 0], [100, 0], [100, 10], [0, 10]]} regions={[]} />);
    const d = screen.getByTestId("preview-outline").getAttribute("d")!;
    const ys = [...d.matchAll(/[ML]([-0-9.]+) ([-0-9.]+)/g)].map((m) => Number(m[2]));
    expect(ys[0]).toBeGreaterThan(ys[2]);                       // (0,0) is lower on the screen than (100,10)
  });

  it("draws invalid input as typed, dashed and red, and marks the rejected region", () => {
    render(<GeometryPreview rect={null} outline={[[0, 0], [100, 100], [100, 0], [0, 100]]} outlineBad
      regions={[{ key: "h", kind: "hole", label: "Hole 1", ring: [[10, 10], [20, 10], [20, 20]], bad: true }]} />);
    expect(screen.getByTestId("preview-outline")).toHaveAttribute("stroke-dasharray", "5 3");
    expect(screen.getByTestId("preview-hole")).toHaveAttribute("data-bad", "true");
    expect(screen.getByText(/Red dashed shapes are the parts that were rejected/)).toBeInTheDocument();
  });

  it("says so when there is nothing to draw", () => {
    render(<GeometryPreview rect={null} outline={null} regions={[]} />);
    expect(screen.getByText("Enter a size or an outline to see the shape.")).toBeInTheDocument();
  });

  it("picks a scale bar of 1, 2 or 5 times a power of ten that is at most a fifth of the width", () => {
    expect([scaleBarMm(200), scaleBarMm(1000), scaleBarMm(30), scaleBarMm(100), scaleBarMm(2000)]).toEqual([20, 200, 5, 20, 200]);
    for (const w of [7, 33, 120, 420, 1999]) expect(scaleBarMm(w)).toBeLessThanOrEqual(w / 5);
  });
});

function Harness({ initial = EMPTY_GEOMETRY, length = "", width = "", lockedReason = null }: { initial?: GeometryForm; length?: string; width?: string; lockedReason?: string | null }) {
  const [form, setForm] = useState<GeometryForm>(initial);
  return <GeometryFields form={form} evaluation={evaluateGeometryForm(form, length, width)} onChange={setForm} disabled={false} lockedReason={lockedReason} />;
}

describe("GeometryFields", () => {
  it("starts as a rectangle with nothing to explain, and offers an irregular outline", async () => {
    render(<Harness length="100" width="50" />);
    expect(screen.getByLabelText(/Rectangle/)).toBeChecked();
    expect(screen.queryByLabelText("Outline points (mm)")).not.toBeInTheDocument();
    expect(screen.queryByTestId("geometry-rejected")).not.toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Irregular outline"));
    expect(screen.getByLabelText("Outline points (mm)")).toBeInTheDocument();
  });

  it("explains a self-crossing outline while it is typed, and a good one turns the message into the derived size", async () => {
    render(<Harness initial={{ ...EMPTY_GEOMETRY, mode: "outline" }} />);
    const box = screen.getByLabelText("Outline points (mm)");
    await userEvent.type(box, "0, 0{enter}100, 100{enter}100, 0{enter}0, 100");
    expect(await screen.findByTestId("geometry-rejected")).toHaveTextContent("The outline crosses or touches itself");
    await userEvent.clear(box);
    await userEvent.type(box, "10, 10{enter}210, 10{enter}210, 60{enter}10, 60");
    expect(screen.queryByTestId("geometry-rejected")).not.toBeInTheDocument();
    expect(screen.getByTestId("derived-size")).toHaveTextContent("Bounding box 200 × 50 mm; moved by (-10, -10)");
    expect(screen.getByTestId("geometry-valid")).toHaveTextContent("Usable area 100.00 cm²");
  });

  it("names the line that cannot be read", async () => {
    render(<Harness initial={{ ...EMPTY_GEOMETRY, mode: "outline", outlineText: "0, 0\n10, x\n5, 5" }} />);
    expect(screen.getByTestId("geometry-error")).toHaveTextContent("Line 2");
  });

  it("adds a hole and a damaged region, numbers them, and shows what is wrong with the one that is wrong", async () => {
    render(<Harness length="100" width="100" />);
    await userEvent.click(screen.getByRole("button", { name: "Add a hole" }));
    await userEvent.click(screen.getByRole("button", { name: "Add a damaged region" }));
    expect(screen.getByLabelText("Hole 1 points (mm)")).toBeInTheDocument();
    expect(screen.getByLabelText("Damage region 1 points (mm)")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Hole 1 points (mm)"), "20, 20{enter}40, 20{enter}40, 40{enter}20, 40");
    await userEvent.type(screen.getByLabelText("Damage region 1 points (mm)"), "30, 30{enter}60, 30{enter}60, 50{enter}30, 50");
    expect(await screen.findByTestId("geometry-rejected")).toHaveTextContent("Hole 1 and Damage region 1 overlap or touch");
    expect(screen.getByTestId("preview-hole")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Remove Damage region 1" }));
    expect(screen.queryByTestId("geometry-rejected")).not.toBeInTheDocument();
    expect(screen.getByTestId("geometry-valid")).toHaveTextContent("1 hole(s) and 0 damaged region(s)");
  });

  it("limits the number of regions to the engine's 20", async () => {
    const regions = Array.from({ length: 20 }, (_, i) => ({ key: `r${i}`, kind: "hole" as const, text: "" }));
    render(<Harness initial={{ ...EMPTY_GEOMETRY, regions }} length="100" width="100" />);
    expect(screen.getByRole("button", { name: "Add a hole" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Add a damaged region" })).toBeDisabled();
  });

  it("is read-only when the stock is locked, and the shape is still drawn", () => {
    render(<Harness initial={{ ...EMPTY_GEOMETRY, mode: "outline", outlineText: "0, 0\n100, 0\n100, 50\n0, 50", flute: "length" }} lockedReason="locked by plans" />);
    expect(screen.getByLabelText("Outline points (mm)")).toBeDisabled();
    expect(screen.getByLabelText("Irregular outline")).toBeDisabled();
    expect(screen.getByLabelText("Flute (corrugation) direction")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Add a hole" })).toBeDisabled();
    expect(screen.getByTestId("preview-outline")).toBeInTheDocument();
  });
});
