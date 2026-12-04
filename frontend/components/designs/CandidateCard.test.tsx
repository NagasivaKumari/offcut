/**
 * A candidate card separates the model's words from the engine's result and says it is an AI proposal, never a template. The
 * verified card draws the engine's real layout and numbers; a rejected card has no layout and gives the engine's reasons.
 * Fixture: a stored real engine response (the provenance below is a test value, not a provider call).
 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import stored from "@/test/fixtures/proposals-evaluate-v2.json";
import type { AiCandidate, InventoryReport } from "@/lib/aiApi";
import type { AiProvenance, EvaluateResponse } from "@/lib/api";
import CandidateCard from "./CandidateCard";

const results = (stored as unknown as { response: EvaluateResponse }).response.results;
const prov = (mode: "live" | "recorded" = "live"): AiProvenance => ({
  kind: "ai", claimed_origin: "", statement: "s", mode, run_id: "2026-12-04T11-00-00Z-0123456789ab", provider: "google-gemini", model: "model-under-test",
  prompt_version: "discover-v3", requested_utc: "2026-12-04T11:00:00Z", request_sha256: "a".repeat(64), response_sha256: "b".repeat(64),
  usage: { tokens_in: 1, tokens_visible: 1, tokens_thinking: 0 },
});
const report: InventoryReport = {
  edge_margin_mm: 5, usable_pieces: 1, standing_note: "typed", can_discover: true, blocked_reason: null, stock_class_ids: ["sc-1a83e3fa3254"],
  process: { kind: "k", assumed: [], not_modelled: [] },
  pieces: [{ id: "demo-lids", category: "cardboard", thickness_mm: 4, quantity: 1, shape: "rectangle", bbox_mm: [400, 300], outline_vertices: 4, excluded_regions: 0,
    flute_dir: null, stock_class_id: "sc-1a83e3fa3254", usable: true, usable_area_mm2: 120000, placeable_area_mm2: 110000, measurement: { source: "user_entered", measured: null, note: "typed by the user" },
    unknowns: [{ code: "FLUTE_UNKNOWN", message: "corrugation direction is not recorded", blocks: false }, { code: "NOPE", message: "a blocking one", blocks: true }] }],
};
const cand = (i: number, over: Partial<AiCandidate> = {}): AiCandidate => ({
  index: i, design_id: results[i].design_id, status: results[i].status, duplicate_of: null,
  concept: { title: `Concept ${i + 1}`, problem_solved: "Pens roll around a desk.", why_this_scrap: "The long arm is the right width.",
    intended_use: "u", why_useful: "w", utilization_note: "", remnants_note: "", assumptions: ["sizes as typed"], risks: ["slot fit untested"],
    inventory_pieces_used: ["demo-lids"] },
  ...over,
});
const show = (i: number, over: { candidate?: Partial<AiCandidate>; provenance?: AiProvenance; report?: InventoryReport | null; onOpen?: () => void } = {}) =>
  render(<CandidateCard candidate={cand(i, over.candidate)} result={results[i]} provenance={over.provenance ?? prov()} report={over.report === undefined ? report : over.report}
    onOpen={over.onOpen ?? (() => undefined)} busy={false} />);

describe("CandidateCard", () => {
  it("labels the model's reasoning as the model's and shows the engine's layout for a verified design", () => {
    const onOpen = vi.fn();
    show(0, { onOpen });
    expect(screen.getByRole("heading", { name: "Concept 1" })).toBeInTheDocument();
    expect(screen.getByText(/Pens roll around a desk/)).toBeInTheDocument();
    expect(screen.getByText(/The model's own words \(model-under-test\)/)).toBeInTheDocument();
    const engine = screen.getByTestId("candidate-engine");
    expect(within(engine).getByTestId("candidate-preview")).toHaveAccessibleName(/4 part\(s\) placed on demo-lids/);
    expect(within(engine).getByTestId("candidate-supply")).toHaveTextContent("Cut from: demo-lids");
    expect(within(engine).getByTestId("candidate-usage")).toHaveTextContent(/parts use 48 % of its usable area/);
    expect(screen.getByTestId("candidate").querySelector(".candidate__head")).toHaveTextContent("Layout verified");
    expect(screen.getByTestId("component-product")).toHaveTextContent("Layout verified");    // the same stage, never a second one
    expect(screen.getByText("Experimental")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Open parts, layout and cutting files/ }));
    expect(onOpen).toHaveBeenCalledWith(results[0]);
  });
  it("shows which piece each component is cut from, and the pieces the model named next to the ones the layout used", () => {
    show(0, { candidate: { pieces: { declared: ["demo-lids", "demo-strip"], used: ["demo-lids"], declared_not_used: ["demo-strip"], used_not_declared: [] } } });
    const rows = screen.getAllByTestId("component-row");
    expect(rows.length).toBe(results[0].compatibility!.placement!.placed.length);
    expect(rows.every((r) => r.getAttribute("data-source") === "demo-lids")).toBe(true);
    const named = screen.getByTestId("candidate-pieces");
    expect(named).toHaveTextContent("Pieces the model named: demo-lids, demo-strip.");
    expect(named).toHaveTextContent("Named but not used by the layout: demo-strip.");
    expect(named).toHaveTextContent("Only the engine's layout decides");
  });
  it("says it is an AI proposal and never a template, and says when it is a recording", () => {
    show(0);
    expect(screen.getByText("AI proposal")).toBeInTheDocument();
    expect(screen.queryByText(/Fixed design|template/i)).toBeNull();
    show(0, { provenance: prov("recorded") });
    expect(screen.getByText("AI proposal (recorded, not live)")).toBeInTheDocument();
  });
  it("states the material and cutting process the engine compiled for, as assumed and not measured", () => {
    show(0);
    expect(screen.getByTestId("candidate-material")).toHaveTextContent("cardboard, 4 mm; knife cut, 0.2 mm total slot clearance (process default, not measured)");
  });
  it("calls the leftover predicted, never measured", () => {
    show(0);
    expect(screen.getByTestId("candidate-usage")).toHaveTextContent(/Predicted leftover: about/);
    expect(screen.getByText(/stays predicted until you measure the real remnant/)).toBeInTheDocument();
  });
  it("shows the engine's own warnings with their codes", () => {
    show(0);
    const w = screen.getByTestId("candidate-warnings");
    expect(w).toHaveTextContent("SLOT_UNJOINED");
    expect(within(w).getAllByRole("listitem").length).toBeLessThanOrEqual(4);
  });
  it("lists the limits of the pieces it uses, without the blocking ones, and omits the list when no report is at hand", () => {
    const { unmount } = show(0);
    const limits = screen.getByTestId("candidate-limits");
    expect(limits).toHaveTextContent("demo-lids: corrugation direction is not recorded");
    expect(limits).not.toHaveTextContent("a blocking one");
    unmount();
    show(0, { report: null });
    expect(screen.queryByTestId("candidate-limits")).toBeNull();
  });
  it("draws one polygon per placed part and none for a part the engine did not place", () => {
    show(0);
    const svg = screen.getByTestId("candidate-preview");
    expect(svg.querySelectorAll("path.cp-part")).toHaveLength(results[0].compatibility!.placement!.placed.length);
    expect(svg.querySelectorAll("path.cp-scrap")).toHaveLength(1);
  });
  it("gives a rejected design no layout, no open button and the engine's reasons with numbers", () => {
    show(1);
    expect(screen.queryByTestId("candidate-preview")).toBeNull();
    expect(screen.queryByRole("button", { name: /Open parts/ })).toBeNull();
    expect(screen.getByText(/Not accepted/)).toBeInTheDocument();
    expect(screen.getByText(/Nothing can be cut from it/)).toBeInTheDocument();
    expect(screen.getByTestId("candidate-reasons").querySelectorAll("li").length).toBeGreaterThan(0);
    expect(screen.getByText("AI proposal")).toBeInTheDocument();                       // a rejected proposal is still labelled as the AI's
  });
  it("says when a concept repeats an earlier one instead of counting it as a different design", () => {
    show(0, { candidate: { duplicate_of: { of: 0, reason: "its parts have the same sizes, counts and slots as an earlier concept" } } });
    expect(screen.getByText("Same design as concept 1")).toBeInTheDocument();
    expect(screen.getByText(/It repeats an earlier concept/)).toBeInTheDocument();
  });
  it("lists the model's assumptions and risks as the model's, collapsed", () => {
    show(0);
    expect(screen.getByText(/Assumptions and risks the model names \(2\)/)).toBeInTheDocument();
    expect(screen.getByText("slot fit untested")).toBeInTheDocument();
  });
});
