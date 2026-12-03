import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import compatible from "@/test/fixtures/compatible-300x200.json";
import partial from "@/test/fixtures/partial-140x140.json";
import needsInfo from "@/test/fixtures/needs-info.json";
import LayoutCanvas from "@/components/geometry/LayoutCanvas";
import CompatibilityPanel from "@/components/results/CompatibilityPanel";
import LayoutResults from "@/components/results/LayoutResults";
import SettingsForm from "@/components/workspace/SettingsForm";
import type { CompatibilityResult, PlanSettings } from "@/lib/api";

const asResult = (v: unknown) => v as CompatibilityResult;

describe("LayoutCanvas", () => {
  it("draws every placed part from engine coordinates, flipping y for SVG", () => {
    const placement = asResult(compatible).placement!;
    const sheet = placement.sheets[0];
    const { container } = render(<LayoutCanvas placement={placement} sheet={sheet} violated={new Set()} />);
    const parts = container.querySelectorAll("g.lc-part");
    expect([...parts].map((g) => g.getAttribute("data-part"))).toEqual(placement.placed.map((p) => p.instance_id));

    const s1 = placement.placed.find((p) => p.part_id === "S1")!;
    const poly = container.querySelector('g[data-part="S1"] polygon.lc-outline')!;
    const expected = s1.outline.map(([x, y]) => `${x},${sheet.height_mm - y}`).join(" ");
    expect(poly.getAttribute("points")).toBe(expected);
    // Slots are drawn as their own polygons
    expect(container.querySelectorAll('g[data-part="S1"] polygon.lc-slot')).toHaveLength(s1.cutouts.length);
    // Unused material comes from the engine's regions, one path per region
    expect(container.querySelectorAll("path.lc-free")).toHaveLength(sheet.unused_regions.length);
  });

  it("marks parts named in validation violations", () => {
    const placement = asResult(compatible).placement!;
    const { container } = render(<LayoutCanvas placement={placement} sheet={placement.sheets[0]} violated={new Set(["K1"])} />);
    expect(container.querySelector('g[data-part="K1"]')?.classList.contains("is-bad")).toBe(true);
    expect(container.querySelector('g[data-part="S1"]')?.classList.contains("is-bad")).toBe(false);
  });
});

describe("LayoutResults status", () => {
  it("shows Passed only for a complete layout", () => {
    render(<LayoutResults placement={asResult(compatible).placement!} />);
    const status = screen.getByTestId("layout-status");
    expect(status).toHaveTextContent("Passed");
    expect(screen.queryByText(/Not ready to cut/)).toBeNull();
  });

  it("shows Incomplete, not Passed, when validation passed but a part did not fit", () => {
    const placement = asResult(partial).placement!;
    expect(placement.validation.passed).toBe(true);
    render(<LayoutResults placement={placement} />);
    const status = screen.getByTestId("layout-status");
    expect(status).toHaveTextContent("Incomplete");
    expect(status).not.toHaveTextContent("Passed");
    expect(screen.getByText(/Not ready to cut: 3 of 4 parts placed/)).toBeInTheDocument();
  });
});

describe("CompatibilityPanel", () => {
  it("states the verdict and each finding in words, not colour alone", () => {
    render(<CompatibilityPanel result={asResult(partial)} />);
    const panel = screen.getByTestId("verdict");
    expect(within(panel).getByText("Partially compatible")).toBeInTheDocument();
    expect(within(panel).getAllByText("Warning:").length).toBeGreaterThan(0);
    expect(panel).toHaveAttribute("aria-live", "polite");
    expect(within(panel).getByText(/does not establish slot fit/)).toBeInTheDocument();
  });

  it("asks for thickness when it is unknown", () => {
    render(<CompatibilityPanel result={asResult(needsInfo)} />);
    expect(screen.getByText("More information needed")).toBeInTheDocument();
    expect(document.querySelector('[data-code="THICKNESS_UNKNOWN"]')).not.toBeNull();
  });
});

describe("SettingsForm", () => {
  function Harness() {
    const [v, setV] = useState<PlanSettings>({ clearance_mm: 3, edge_margin_mm: 5, rotations: [0, 90, 180, 270] });
    return <><SettingsForm value={v} onChange={setV} idPrefix="t" /><output data-testid="state">{JSON.stringify(v)}</output></>;
  }

  it("labels every input and flags out-of-range clearance", () => {
    render(<Harness />);
    const clearance = screen.getByLabelText("Cutting clearance (mm)");
    fireEvent.change(clearance, { target: { value: "60" } });
    expect(clearance).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText("Use 0 to 50 mm.")).toBeInTheDocument();
  });

  it("toggles rotations and requires at least one", () => {
    render(<Harness />);
    for (const deg of ["0°", "90°", "180°", "270°"]) fireEvent.click(screen.getByLabelText(deg));
    expect(JSON.parse(screen.getByTestId("state").textContent!).rotations).toEqual([]);
    expect(screen.getByRole("alert")).toHaveTextContent("Allow at least one rotation.");
  });
});
