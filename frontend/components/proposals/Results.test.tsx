import { fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { isEvaluateResponse, isJointsResult, isObjectFitResult, isVerifyResponse, type EvaluateResponse, type VerifyResponse } from "@/lib/api";
import { jointsSummary, objectFitSummary } from "@/lib/proposals/describe";
import { useReopenRequest, type ReopenState } from "@/lib/proposals/reopen";
import { useLiveVerification } from "@/lib/proposals/useLiveVerification";
import { revisionFor, type StockClassesState } from "@/lib/proposals/useStockClasses";
import { parseBatch } from "@/lib/storage/proposalRepository";
import fitFixture from "../../test/fixtures/proposals-verify-objectfit.json";
import stagesFixture from "../../test/fixtures/proposals-evaluate-stages.json";
import storedV2 from "../../test/fixtures/proposals-evaluate-v2-v3-stored.json";
import currentV2 from "../../test/fixtures/proposals-evaluate-v2.json";
import JointsPanel from "./JointsPanel";
import LegacyStockChoice from "./LegacyStockChoice";
import ObjectFitPanel from "./ObjectFitPanel";
import ProposalReport from "./ProposalReport";
import StockClasses from "./StockClasses";

// Every record here is real engine output (W1d milestones 4 and 5 captures). Nothing is hand-written as a result.
const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v)) as T;
const stages = stagesFixture.response as unknown;
if (!isEvaluateResponse(stages)) throw new Error("stages fixture is not a valid engine response");
const fit = fitFixture.response as unknown;
if (!isVerifyResponse(fit)) throw new Error("object-fit fixture is not a valid verify response");
const S: EvaluateResponse = stages;
const FIT: VerifyResponse = fit;
const byName = (name: string) => S.results.filter((r) => r.name === name);
// "supported", "resting", "rests", "held": the words that would claim support (design 5.3); plus claims never made
const SUPPORT_WORDS = /\b(supported|resting|rests|held)\b/i;
const CLAIMS = /assembly checked|assembly verified|can be assembled|makeable|ready to cut|\bsafe\b|\bstrong\b|structurally sound/i;

afterEach(() => vi.unstubAllGlobals());
function deepFreeze<T>(v: T): T {
  if (v !== null && typeof v === "object") {
    Object.values(v as Record<string, unknown>).forEach(deepFreeze);
    Object.freeze(v);
  }
  return v;
}

describe("joints panel (C6)", () => {
  it("shows a verified cross-lap: each joint on its own, all four insertion checks, and that no order was searched", () => {
    const cross = byName("Cross")[0];
    render(<JointsPanel joints={cross.joints!} evidence={cross.joints_evidence} />);
    const panel = screen.getByTestId("joints-panel");
    expect(panel).toHaveTextContent("verified, 1 joint, each on its own");
    expect(within(panel).getByText("Passed, on its own")).toBeInTheDocument();
    for (const id of ["insertion-pairwise-insert_a", "insertion-pairwise-insert_b", "insertion-scene-insert_a", "insertion-scene-insert_b"]) {
      expect(within(panel).getByTestId(id)).toHaveAttribute("data-passed", "true");
    }
    // real seat numbers from the engine: gap 0 mm, contact 16 mm² (4 x 4 where the two slot bottoms meet)
    expect(within(panel).getByTestId("joint-seat")).toHaveTextContent("gap 0 mm, contact 16 mm²");
    expect(within(panel).getByTestId("assembly-sequence")).toHaveTextContent("Assembly order: not checked. Each joint was checked for insertion last");
    expect(panel.textContent).not.toMatch(CLAIMS);
  });

  it("shows which joint failed and why, with the swept volume", () => {
    const grid = byName("Grid")[0];
    render(<JointsPanel joints={grid.joints!} evidence={grid.joints_evidence} />);
    const panel = screen.getByTestId("joints-panel");
    expect(panel).toHaveTextContent("1 of 2 joints did not pass");
    const joints = within(panel).getAllByTestId("joint");
    expect(joints.map((j) => [j.getAttribute("data-joint"), j.getAttribute("data-passed")])).toEqual([["j1", "true"], ["j2", "false"]]);
    expect(within(joints[1]).getByTestId("insertion-pairwise-insert_a")).toHaveTextContent(
      "did not pass, the slot does not open toward that direction; passes through C (480 mm³)");
    expect(panel.textContent).not.toMatch(CLAIMS);
  });

  it("says so for no joints and for a single piece", () => {
    const none = byName("Cross")[2].joints!;
    expect(jointsSummary(none)).toBe("none declared, so joint engagement was not checked");
    const single = { ...clone(none), status: "not_applicable" as const, message: "Single-piece design: there is no joint to check." };
    expect(isJointsResult(single)).toBe(true);
    expect(jointsSummary(single)).toBe("not applicable: a single piece has no joint");
    expect(jointsSummary(byName("Grid")[0].joints!, "incomplete")).toBe("not verified: the record did not show every required check");
  });

  it("refuses a joints record that contradicts itself", () => {
    const j = clone(byName("Grid")[0].joints!) as unknown as { status: string };
    j.status = "verified";                                        // one joint failed: the record cannot be verified
    expect(isJointsResult(j)).toBe(false);
    const k = clone(byName("Cross")[0].joints!) as unknown as { joints: { insertion: { scene: Record<string, unknown> } }[] };
    delete k.joints[0].insertion.scene.insert_b;                  // a passing joint missing a scene check
    expect(isJointsResult(k)).toBe(false);
  });
});

describe("object-fit panel (C8)", () => {
  it("shows support below, support none and a failure, from the server's numbers", () => {
    render(<ObjectFitPanel fit={FIT.object_fit!} />);
    const checks = screen.getAllByTestId("object-check");
    expect(checks.map((c) => [c.getAttribute("data-check"), c.getAttribute("data-status"), c.getAttribute("data-support")])).toEqual([
      ["f1", "verified", "below"], ["f2", "verified", "none"], ["f3", "failed", "below"]]);
    // f1: the pot rests on the base: gap 0, contact 40 x 40 = 1600 mm²
    expect(within(checks[0]).getByTestId("object-support")).toHaveTextContent("gap 0 mm, contact 1600 mm²");
    // f2: support declared "none": not checked, and nothing calls it supported or resting
    expect(within(checks[1]).getByTestId("object-support")).toHaveTextContent("Support: not checked (declared support: none).");
    expect(checks[1].textContent).not.toMatch(SUPPORT_WORDS);
    expect(checks[1]).toHaveTextContent("free space verified; support not checked");
    // f3: raised 0.6 mm, beyond the 0.5 mm seat tolerance
    expect(within(checks[2]).getByTestId("object-support")).toHaveTextContent("did not pass, nearest face 0.6 mm away (limit 0.5 mm)");
    expect(screen.getByTestId("object-fit-panel")).toHaveTextContent("1 of 3 objects did not pass; support not checked for 1 object (declared support: none)");
    expect(screen.getByTestId("object-fit-panel").textContent).not.toMatch(CLAIMS);
  });

  it("refuses a support-none check that carries a support result", () => {
    const f = clone(FIT.object_fit!) as unknown as { checks: { support_result: Record<string, unknown> }[] };
    f.checks[1].support_result = { status: "verified", g_min_mm: 0, support_area_mm2: 400, seat_tolerance_mm: 0.5, note: "x" };
    expect(isObjectFitResult(f)).toBe(false);
    expect(objectFitSummary(FIT.object_fit!)).not.toMatch(SUPPORT_WORDS);
  });
});

describe("stock classes in the checker", () => {
  const ready: StockClassesState = { status: "ready", key: "k", data: currentV2.response.stock_groups as never };
  it("lists the classes with their IDs and the revision the labels belong to", () => {
    render(<StockClasses state={ready} onRetry={() => undefined} />);
    const box = screen.getByTestId("stock-classes");
    expect(box).toHaveTextContent("G1 = cardboard, 4 mm (2 pieces)");
    expect(box).toHaveTextContent("G2 = corrugated cardboard, 4 mm (1 piece)");
    expect(box).toHaveTextContent("G3 = plywood, 6 mm (1 piece)");
    expect(screen.getByTestId("inventory-revision")).toHaveTextContent(currentV2.response.stock_groups.inventory_revision);
  });
  it("shows loading and error states with a next action", () => {
    const retry = vi.fn();
    const { rerender } = render(<StockClasses state={{ status: "loading", key: "k" }} onRetry={retry} />);
    expect(screen.getByText(/Reading the stock classes/)).toBeInTheDocument();
    rerender(<StockClasses state={{ status: "error", key: "k", error: "Not reachable." }} onRetry={retry} />);
    fireEvent.click(screen.getByRole("button", { name: /try again|retry/i }));
    expect(retry).toHaveBeenCalledOnce();
  });
  it("sends a revision only when it was read for exactly these materials", () => {
    const materials = currentV2.request.materials as never[];
    const key = JSON.stringify(materials);
    const state: StockClassesState = { status: "ready", key, data: currentV2.response.stock_groups as never };
    expect(revisionFor(state, materials)).toBe(currentV2.response.stock_groups.inventory_revision);
    expect(revisionFor(state, materials.slice(1))).toBeNull();
    expect(revisionFor({ status: "loading", key }, materials)).toBeNull();
    expect(revisionFor({ status: "error", key, error: "x" }, materials)).toBeNull();
  });
});

describe("a stored W1c batch", () => {
  const row = (response: unknown) => ({
    version: 3, saved_at: "2026-12-01T10:00:00.000Z", inventory: "demo", materials: storedV2.request.materials,
    settings: { clearance_mm: 3, edge_margin_mm: 5, rotations: [0, 90, 180, 270] }, compile_options: null, response,
  });

  it("is shown as the stored result, and a proposal that cannot be converted is not offered for opening", () => {
    const response = clone(storedV2.response) as unknown as { results: { proposal: { parts: { slots?: Record<string, unknown>[] }[] } }[] };
    response.results[0].proposal.parts[0].slots![0].width = 4.2;
    const b = parseBatch(row(response))!;
    render(<ProposalReport response={b.response} inventoryLabel="Demo inventory" legacy={b.legacy} />);
    expect(screen.getByTestId("stored-before-update")).toBeInTheDocument();
    const card = screen.getByRole("article", { name: "Cardboard phone stand" });
    expect(within(card).getByTestId("cannot-convert")).toHaveTextContent("LEGACY_SLOT_AMBIGUOUS at /parts/0/slots/0/width");
    expect(within(card).queryByRole("link")).toBeNull();
  });

  it("reopens with a stock-class choice when two classes share the saved thickness, and verifies only after it", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(currentV2.response.stock_groups), { status: 200 })));
    const b = parseBatch(row(clone(storedV2.response)))!;
    const saved = b.response.results[0];
    const { result, rerender } = renderHook(({ chosen }) => useReopenRequest(b, saved, chosen), { initialProps: { chosen: null as string | null } });
    await waitFor(() => expect(result.current.status).toBe("choose"));
    if (result.current.status !== "choose") return;
    expect(result.current.candidates.map((c) => c.group)).toEqual(["G1", "G2"]);   // both 4 mm classes
    const corrugated = result.current.candidates[1].stock_class_id;
    rerender({ chosen: corrugated });
    await waitFor(() => expect(result.current.status).toBe("ready"));
    const current = (): ReopenState => result.current;               // read afresh after the rerender
    const after = current();
    if (after.status !== "ready") return;
    expect(after.request.design_id).toBeUndefined();                                // the ID changes by the update
    expect(after.legacyDesignId).toBe(storedV2.response.results[0].design_id);
    expect(after.request.proposal.stock_group).toBe(corrugated);
    const slots = (after.request.proposal.parts as { slots?: Record<string, unknown>[] }[]).flatMap((p) => p.slots ?? []);
    expect(slots.every((s) => !("width" in s) && /^s[0-9]$/.test(String(s.id)))).toBe(true);
  });

  it("no compile or verify request is made before the choice; only after it, exactly one verify", async () => {
    // the page's composition: useReopenRequest decides what to verify, useLiveVerification sends it
    const calls: string[] = [];
    const classes = JSON.stringify(currentV2.response.stock_groups);
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      calls.push(String(url).replace(/^.*\/api\/v2\/proposals\//, ""));
      if (String(url).endsWith("/stock-groups")) return new Response(classes, { status: 200 });
      return new Response(JSON.stringify({ error: "not used" }), { status: 500 });
    }));
    const b = deepFreeze(parseBatch(row(clone(storedV2.response)))!);
    const before = JSON.stringify(b);
    const saved = b.response.results[0];
    const { result, rerender } = renderHook(({ chosen }) => {
      const reopen = useReopenRequest(b, saved, chosen);
      useLiveVerification(reopen.status === "ready" ? reopen.request : null);
      return reopen;
    }, { initialProps: { chosen: null as string | null } });
    await waitFor(() => expect(result.current.status).toBe("choose"));
    expect(calls).toEqual(["stock-groups"]);                          // classes read; nothing compiled or verified
    rerender({ chosen: "sc-ffffffffffff" });                          // a class that is not a candidate is not a choice
    await waitFor(() => expect(result.current.status).toBe("choose"));
    expect(calls).toEqual(["stock-groups"]);
    rerender({ chosen: currentV2.response.stock_groups.groups[1].stock_class_id });
    await waitFor(() => expect(calls).toEqual(["stock-groups", "verify"]));
    expect(JSON.stringify(b)).toBe(before);                           // the stored batch object was not written to
  });

  it("the choice lists the candidates and acts only on a selection", () => {
    const onChoose = vi.fn();
    const candidates = (currentV2.response.stock_groups.groups as never[]).slice(0, 2);
    render(<LegacyStockChoice candidates={candidates} reason="several_match" onChoose={onChoose} />);
    expect(screen.getByTestId("legacy-choice-reason")).toHaveTextContent("Several classes now match its thickness, the categories of its material and its slot clearance");
    const button = screen.getByRole("button", { name: "Check against this stock class" });
    expect(button).toBeDisabled();
    fireEvent.click(screen.getByLabelText(/G2 = corrugated cardboard/));
    fireEvent.click(button);
    expect(onChoose).toHaveBeenCalledWith(currentV2.response.stock_groups.groups[1].stock_class_id);
  });

  it("a row saved since W1d reopens with its saved options for flat-sheet/2 only, and its design ID", () => {
    const now = parseBatch({ ...row(clone(stagesFixture.response)), version: 4,
                             compile_options: { min_feature_mm: null, inventory_revision: "inv-0123456789ab" } })!;
    const { result } = renderHook(() => useReopenRequest(now, now.response.results[0], null));
    expect(result.current.status).toBe("ready");
    if (result.current.status !== "ready") return;
    expect(result.current.request.compile_options).toEqual({ min_feature_mm: null, inventory_revision: "inv-0123456789ab" });
    expect(result.current.request.design_id).toBe(now.response.results[0].design_id);
    const v1 = parseBatch({ ...row(clone(currentV2.response)), version: 4 })!;
    const v1Result = { ...v1.response.results[0], schema: "flat-sheet/1" as const };
    const { result: r1 } = renderHook(() => useReopenRequest({ ...v1, compile_options: { min_feature_mm: null, inventory_revision: "inv-0123456789ab" } }, v1Result, null));
    expect(r1.current.status === "ready" && r1.current.request.compile_options).toBeNull();   // never for flat-sheet/1
  });
});
