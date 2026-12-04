/**
 * The Discover Designs workspace: it sends nothing on render or on choosing a scrap, builds each request from the chosen scraps'
 * real geometry, shows what the engine knows, needs an explicit approval before a live run, shows a loading state while it waits,
 * and shows candidates only from what the engine returned. fetch answers like the engine; the engine's gates and verification are
 * tested in backend/tests (test_ai_api.py, test_discovery_inventories.py). Nothing here calls a provider.
 */
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import stored from "@/test/fixtures/proposals-evaluate-v2.json";
import type { EvaluateResponse } from "@/lib/api";

const set = vi.fn(async () => undefined);
const push = vi.fn();
const L = [[0, 0], [420, 0], [420, 150], [200, 150], [200, 297], [0, 297]];
const base = { material_type: "", quantity: 1, used_quantity: 0, condition: "good", description: "", notes: "", image: null, created_at: "", updated_at: "" };
const SCRAPS = [
  { ...base, id: "SCR-L00001", name: "L offcut", category: "corrugated_cardboard", length_mm: 420, width_mm: 297, thickness_mm: 4, outline_mm: L,
    holes_mm: [[[30, 30], [60, 30], [60, 60], [30, 60]]], damage_mm: [[[380, 0], [420, 0], [420, 30], [380, 30]]], flute_dir: "length" },
  { ...base, id: "SCR-PLY002", name: "Plywood strip", category: "plywood", length_mm: 220, width_mm: 120, thickness_mm: 6, quantity: 2 },
  { ...base, id: "SCR-NOTH03", name: "Unmeasured board", category: "mdf", length_mm: 200, width_mm: 100, thickness_mm: null },
  { ...base, id: "SCR-CUT004", name: "Box already cut", category: "corrugated_cardboard", length_mm: 400, width_mm: 300, thickness_mm: 4, flute_dir: "width" },
];
// A remnant saved from SCR-CUT004#1 by a plan, with a concave outline and an excluded region (the hole it inherited).
const REM_OUTLINE = [[0, 0], [250, 0], [250, 120], [100, 120], [100, 300], [0, 300]];
const REM_EXCLUDED = [[[20, 200], [60, 200], [60, 240], [20, 240]]];
const remnant = (id: string, source: string, chain: string[]) => ({
  record_version: 1, id, name: `Remnant of SCR-CUT004 (op1, plan aaaaaa)`, category: "corrugated_cardboard", thickness_mm: 4, flute_dir: "width",
  length_mm: 250, width_mm: 300, outline_mm: REM_OUTLINE, excluded_regions_mm: REM_EXCLUDED, usable_area_mm2: 46400,   // 250 x 120 + 100 x 180, minus the 40 x 40 excluded region

  lineage: { source_piece_id: source, root_scrap_id: "SCR-CUT004", chain, produced_by: "op1", operations: ["op1"],
    origin_in_parent_mm: [150, 0], origin_in_source_mm: [150, 0], origin_in_root_mm: [150, 0] },
  plan: { plan_id: "PLN-aaaaaaaaaaaaaa", created_at: "2026-12-04T10:00:00.000Z", products: [{ label: "Pen divider", design_id: "d1" }], inventory_fingerprint: "fp" },
  measurement: { source: "derived_from_cut_layout", measured: false, note: "engine" }, saved_at: "2026-12-04T10:00:00.000Z",
});
const cut = (piece_id: string, kind: "scrap_piece" | "remnant", plan_id = "PLN-aaaaaaaaaaaaaa") => ({
  record_version: 1, piece_id, kind, root_scrap_id: "SCR-CUT004", plan_id, operation_ids: ["op1"], products: ["Pen divider"], saved_at: "2026-12-04T10:00:00.000Z",
});
const REM_A = remnant("RMN-0000000000000a", "SCR-CUT004#1", ["SCR-CUT004#1"]);
const REM_GONE = remnant("RMN-0000000000000b", "SCR-CUT004#1", ["SCR-CUT004#1"]);       // saved, then cut by a later plan
const REMNANTS = { remnants: [REM_A, REM_GONE], cuts: [cut("SCR-CUT004#1", "scrap_piece"), cut(REM_GONE.id, "remnant", "PLN-bbbbbbbbbbbbbb"),
  { ...cut("SCR-PLY002#2", "scrap_piece"), root_scrap_id: "SCR-PLY002" }], unreadable: 0 };
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/lib/hooks", () => ({
  useScraps: () => ({ status: "ready", data: { scraps: SCRAPS, unreadable: 0 } }),
  useRemnants: () => ({ status: "ready", data: REMNANTS }),
  usePreferences: () => ({ status: "ready", data: {} }),
  useStore: () => ({ store: { proposals: { set } }, changed: () => undefined }),
}));
import DiscoveryWorkspace from "./DiscoveryWorkspace";

const SHA = "c".repeat(64);
const RUN_ID = "2026-12-04T11-00-00Z-0123456789ab";
const imported = (stored as unknown as { response: EvaluateResponse }).response;
const prov = (mode: "live" | "recorded") => ({
  kind: "ai", claimed_origin: "", statement: `Proposed by gemini-3.8-flash (google-gemini) in one real call on 2026-12-04 UTC.${mode === "recorded" ? " Recorded, not live." : ""}`,
  mode, run_id: RUN_ID, provider: "google-gemini", model: "gemini-3.8-flash", prompt_version: "discover-v3", requested_utc: "2026-12-04T11:00:00Z",
  request_sha256: SHA, response_sha256: SHA, usage: { tokens_in: 900, tokens_visible: 1500, tokens_thinking: 300 } });
const evaluation = (mode: "live" | "recorded" = "live") => ({ ...imported, provenance: prov(mode) });
const concept = (i: number) => ({ title: `Concept ${i + 1}`, problem_solved: `Problem ${i + 1}`, why_this_scrap: `Because piece ${i + 1}`, intended_use: "u", why_useful: "w",
  utilization_note: "", remnants_note: "", assumptions: [], risks: [], inventory_pieces_used: ["SCR-L00001"] });
const candidates = () => imported.results.map((r, i) => ({ index: i, concept: concept(i), duplicate_of: null, design_id: r.design_id, status: r.status }));

const report = (ids: string[]) => ({
  edge_margin_mm: 5, usable_pieces: ids.length, standing_note: "Dimensions, outline and thickness are typed by the user.", can_discover: true, blocked_reason: null,
  stock_class_ids: ["sc-b130f378fa26"],
  process: { kind: "flat parts cut from one sheet, modelled as a 2D knife cut", assumed: ["slot width = thickness + 0.2 mm total clearance (a provisional value that has not been measured for any material)"],
    not_modelled: ["strength, stiffness, load or stability", "the order of assembly"] },
  pieces: ids.map((id) => ({ id, category: "plywood", thickness_mm: 4, quantity: 1, shape: id === "SCR-L00001" ? "outline" : "rectangle", bbox_mm: [420, 297],
    outline_vertices: 6, excluded_regions: 2, flute_dir: null, stock_class_id: "sc-b130f378fa26", usable: true, usable_area_mm2: 90300, placeable_area_mm2: 80000, measurement: { source: "user_entered", measured: null, note: "typed by the user" },
    unknowns: id === "SCR-L00001" ? [] : [{ code: "MATERIAL_UNKNOWN", message: "the material is recorded only as 'other'", blocks: false }] })),
});
const preview = (allowed: boolean, ids: string[]) => ({
  prompt_version: "discover-v3", request_sha256: SHA, inventory_ids: ids, stock_class_ids: ["sc-b130f378fa26"], estimated_tokens_in: 2361,
  user_prompt: "outline (simple polygon; the only material that exists): [[0,0], [420,0]]",
  route: [{ provider: "google-gemini", model: "gemini-3.8-flash", reasoning: "thinking_level=low", output_cap: 12000, attested: allowed,
    code: allowed ? "FREE_TIER_ATTESTED" : "ACCOUNT_TIER_NOT_ATTESTED", reason: "r", evidence_expires_utc: "2026-12-31" }],
  max_attempts: 2, approval_sha256: SHA, concepts_asked: 3, inventory_report: report(ids),
  live: allowed ? { allowed: true, blocked: [] } : { allowed: false, blocked: ["Live AI discovery is off on this engine (OFFCUT_AI_APP_LIVE is not 1)."] },
});
const record = (over: Record<string, unknown> = {}) => ({
  outcome: "VERIFIED", started_utc: "2026-12-04T11:00:00Z", generated_by: { provider: "google-gemini", model: "gemini-3.8-flash" }, rejection: null, concept: null,
  attempts: [{ provider: "google-gemini", model: "gemini-3.8-flash", status: "replied", latency_ms: 4200, finish_reason: "STOP",
    usage: { tokens_in: 900, tokens_visible: 1500, tokens_thinking: 300 } }], ...over });

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
let calls: { url: string; body: Record<string, unknown> | null }[] = [];
function stub(answers: Record<string, unknown | (() => Promise<Response>)>) {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, body: init?.body ? JSON.parse(String(init.body)) : null });
    const key = Object.keys(answers).find((k) => url.endsWith(k));
    if (!key) return json({ error: "unexpected" }, 500);
    const a = answers[key];
    return typeof a === "function" ? (a as () => Promise<Response>)() : json(a);
  }));
}
const choose = (name: RegExp) => fireEvent.click(screen.getByRole("checkbox", { name }));
const bodyOf = (url: string) => calls.filter((c) => c.url === url).map((c) => c.body as { materials: { id: string; outline_mm?: number[][]; damaged_mm?: number[][][] }[]; concepts: number; approval?: string });
beforeEach(() => { set.mockClear(); push.mockClear(); });
afterEach(() => vi.unstubAllGlobals());

describe("DiscoveryWorkspace", () => {
  it("sends nothing on render or when a scrap is chosen, and the prepare button waits for a choice", () => {
    stub({});
    render(<DiscoveryWorkspace />);
    expect(calls).toEqual([]);
    expect(screen.getByRole("button", { name: "Prepare discovery" })).toBeDisabled();
    choose(/L offcut/);
    expect(calls).toEqual([]);
    expect(screen.getByRole("button", { name: "Prepare discovery" })).toBeEnabled();
  });
  it("lists a scrap with no thickness as unusable, with the reason, and cannot be chosen", () => {
    stub({});
    render(<DiscoveryWorkspace />);
    const box = screen.getByRole("checkbox", { name: /Unmeasured board/ });
    expect(box).toBeDisabled();
    expect(screen.getByText(/No thickness recorded/)).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: /L offcut/ })).toBeEnabled();
  });
  it("offers every uncut piece of an original scrap, and never a piece that a saved production plan cut", () => {
    stub({});
    render(<DiscoveryWorkspace />);
    expect(screen.getByRole("checkbox", { name: /L offcut/ })).toBeEnabled();
    expect(screen.getByRole("checkbox", { name: /L offcut/ })).toHaveAccessibleName(/Original scrap/);
    // the plywood record has two pieces; #2 was cut by a saved plan, so only #1 is offered
    expect(screen.getAllByRole("checkbox", { name: /Plywood strip/ })).toHaveLength(1);
    expect(screen.getByRole("checkbox", { name: /Plywood strip/ })).toHaveAccessibleName(/piece 1 of 2.*SCR-PLY002#1/);
    expect(screen.queryByText("SCR-PLY002#2")).toBeNull();
    // the box's only piece was cut: it is listed, cannot be chosen, and says why
    const cutBox = screen.getByRole("checkbox", { name: /Box already cut/ });
    expect(cutBox).toBeDisabled();
    expect(cutBox).toHaveAccessibleName(/cut in a saved production plan/);
    expect(screen.queryByText("SCR-CUT004#1")).toBeNull();
    // a saved remnant that a later plan cut is not offered either
    expect(screen.queryByText(REM_GONE.id)).toBeNull();
    expect(calls).toEqual([]);
  });
  it("offers a saved remnant, labelled as derived from the cut layout, with its lineage back to the original scrap", () => {
    stub({});
    render(<DiscoveryWorkspace />);
    const boxes = screen.getAllByRole("checkbox", { name: /Saved remnant/ });
    expect(boxes).toHaveLength(1);
    expect(boxes[0]).toBeEnabled();
    expect(boxes[0]).toHaveAccessibleName(/RMN-0000000000000a/);
    expect(boxes[0]).toHaveAccessibleName(/Derived from the cut layout, not physically measured/);
    expect(boxes[0]).not.toHaveAccessibleName(/Original scrap/);
    expect(screen.getByTestId("picker-lineage")).toHaveTextContent("SCR-CUT004 → SCR-CUT004#1 → RMN-0000000000000a · plan PLN-aaaaaaaaaaaaaa");
    expect(boxes[0]).toHaveAccessibleName(/464\.0 cm² usable/);
    const kinds = screen.getAllByTestId("picker-piece").map((li) => li.getAttribute("data-kind"));
    expect(kinds.sort()).toEqual(["remnant", "scrap_piece", "scrap_piece"]);
  });
  it("sends a chosen remnant's exact outline, excluded regions, material, thickness and grain, as one piece with its own id", async () => {
    stub({ "/v2/ai/discover/preview": preview(false, [REM_A.id]) });
    render(<DiscoveryWorkspace />);
    expect(screen.queryByTestId("remnant-note")).toBeNull();
    fireEvent.click(screen.getByRole("checkbox", { name: /Saved remnant/ }));
    expect(screen.getByTestId("remnant-note")).toHaveTextContent(/derived from a saved cut layout, not physically measured/);
    fireEvent.click(screen.getByRole("button", { name: "Prepare discovery" }));
    await screen.findByTestId("inventory-report");
    const sent = bodyOf("/api/v2/ai/discover/preview")[0];
    expect(sent.materials).toEqual([{
      id: REM_A.id, name: REM_A.name, category: "corrugated_cardboard", length_mm: 250, width_mm: 300, thickness_mm: 4, quantity: 1,
      outline_mm: REM_OUTLINE, damaged_mm: REM_EXCLUDED, flute_dir: "width",
      measurement_source: "derived_from_cut_layout",                      // its geometry is derived, never measured, and the engine is told
    }]);
  });
  it("sends the real outline and every excluded region of every chosen scrap, and asks for three concepts", async () => {
    stub({ "/v2/ai/discover/preview": preview(false, ["SCR-L00001", "SCR-PLY002"]) });
    render(<DiscoveryWorkspace />);
    choose(/L offcut/);
    expect(screen.queryByTestId("mixed-note")).toBeNull();
    choose(/Plywood strip/);
    // 4 mm corrugated and 6 mm plywood: allowed together as stock, but never mixed in one product
    expect(screen.getByTestId("mixed-note")).toHaveTextContent("2 different materials or thicknesses");
    fireEvent.click(screen.getByRole("button", { name: "Prepare discovery" }));
    await screen.findByTestId("inventory-report");
    const sent = bodyOf("/api/v2/ai/discover/preview")[0];
    expect(sent.concepts).toBe(3);
    expect(sent.materials.map((m) => m.id)).toEqual(["SCR-L00001#1", "SCR-PLY002#1"]);     // one physical piece each, never a grouped scrap
    expect(sent.materials.map((m) => (m as { quantity?: number }).quantity)).toEqual([1, 1]);
    expect(sent.materials[0].outline_mm).toEqual(L);
    expect(sent.materials[0].damaged_mm).toHaveLength(2);                       // the hole and the damage, as excluded regions
    expect(sent.materials[1].outline_mm).toBeUndefined();                       // a plain rectangle stays a rectangle
  });
  it("shows what the engine knows about the chosen pieces, including what is not known", async () => {
    stub({ "/v2/ai/discover/preview": preview(false, ["SCR-L00001", "SCR-PLY002"]) });
    render(<DiscoveryWorkspace />);
    choose(/L offcut/);
    choose(/Plywood strip/);
    fireEvent.click(screen.getByRole("button", { name: "Prepare discovery" }));
    const rep = await screen.findByTestId("inventory-report");
    expect(within(rep).getAllByTestId("report-piece")).toHaveLength(2);
    expect(rep).toHaveTextContent("6-point outline");
    expect(rep).toHaveTextContent(/recorded only as 'other'/);
    expect(rep).toHaveTextContent(/never the bounding box/);
    expect(rep).toHaveTextContent(/typed by the user/);
    const proc = within(rep).getByTestId("process-report");
    expect(proc).toHaveTextContent("modelled as a 2D knife cut");
    expect(proc).toHaveTextContent("has not been measured for any material");
    expect(proc).toHaveTextContent("strength, stiffness, load or stability");
  });
  it("when live discovery is blocked it says why, offers no start button, and shows no design", async () => {
    stub({ "/v2/ai/discover/preview": preview(false, ["SCR-L00001"]) });
    render(<DiscoveryWorkspace />);
    choose(/L offcut/);
    fireEvent.click(screen.getByRole("button", { name: "Prepare discovery" }));
    expect(await screen.findByTestId("ai-blocked")).toHaveTextContent("OFFCUT_AI_APP_LIVE is not 1");
    expect(screen.getByText(/Offcut does not invent results/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Start discovery/ })).toBeNull();
    expect(screen.queryByTestId("candidate")).toBeNull();
    expect(screen.queryByText(/phone stand/i)).toBeNull();
    expect(calls.map((c) => c.url)).toEqual(["/api/v2/ai/discover/preview"]);
  });
  it("needs the approval tick, shows a loading state while the run is open, then one card per engine result", async () => {
    let release: (r: Response) => void = () => undefined;
    const pending = new Promise<Response>((res) => { release = res; });
    stub({ "/v2/ai/discover/preview": preview(true, ["SCR-L00001"]), "/v2/ai/discover/run": () => pending });
    render(<DiscoveryWorkspace />);
    choose(/L offcut/);
    fireEvent.click(screen.getByRole("button", { name: "Prepare discovery" }));
    const start = await screen.findByRole("button", { name: /Start discovery/ });
    expect(start).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox", { name: /I approve one live request/ }));
    fireEvent.click(start);
    expect(await screen.findByTestId("discovery-running")).toHaveTextContent(/Asking the AI for up to three designs/);
    expect(screen.queryByTestId("candidate")).toBeNull();
    await act(async () => {
      release(json({ run_id: RUN_ID, record: record(), evaluation: evaluation(), candidates: candidates() }));
    });
    const cards = await screen.findAllByTestId("candidate");
    expect(cards).toHaveLength(imported.results.length);
    expect(cards.map((c) => c.getAttribute("data-status"))).toEqual(imported.results.map((r) => r.status));
    expect(screen.getByTestId("provenance")).toHaveTextContent(/Proposed by gemini-3.8-flash/);
    expect(screen.getAllByText("AI proposal")).toHaveLength(cards.length);                 // every card says it is an AI proposal
    expect(screen.queryByText(/Fixed design|built-in|template/i)).toBeNull();               // and none is, or looks like, a registered design
    expect(screen.getByText(/The engine verified at least one of the AI's designs/)).toBeInTheDocument();
    const run = bodyOf("/api/v2/ai/discover/run");
    expect(run).toHaveLength(1);
    expect(run[0].approval).toBe(SHA);
    expect(run[0].concepts).toBe(3);
    expect(screen.queryByTestId("discovery-running")).toBeNull();
  });
  it("opening a verified candidate keeps the whole check and opens that design's report", async () => {
    stub({ "/v2/ai/discover/preview": preview(true, ["SCR-L00001"]),
      "/v2/ai/discover/run": { run_id: RUN_ID, record: record(), evaluation: evaluation(), candidates: candidates() } });
    render(<DiscoveryWorkspace />);
    choose(/L offcut/);
    fireEvent.click(screen.getByRole("button", { name: "Prepare discovery" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: /I approve one live request/ }));
    fireEvent.click(screen.getByRole("button", { name: /Start discovery/ }));
    const open = await screen.findByRole("button", { name: /Open parts, layout and cutting files/ });
    expect(screen.getAllByRole("button", { name: /Open parts/ })).toHaveLength(1);       // only the verified candidate can be opened
    fireEvent.click(open);
    await waitFor(() => expect(set).toHaveBeenCalledOnce());
    const batch = (set.mock.calls[0] as unknown as [{ response: EvaluateResponse; materials: { id: string }[]; inventory: string }])[0];
    expect(batch.response.results).toHaveLength(imported.results.length);
    expect(batch.response.provenance.kind).toBe("ai");
    expect(batch.materials.map((m) => m.id)).toEqual(["SCR-L00001#1"]);
    expect(batch.inventory).toBe("scraps");
    expect(push).toHaveBeenCalledWith(`/proposals/${encodeURIComponent(imported.results[0].design_id!)}`);
  });
  it("an honest no-result shows the model's reason, no design, and saves nothing", async () => {
    stub({ "/v2/ai/discover/preview": preview(true, ["SCR-L00001"]),
      "/v2/ai/discover/run": { run_id: RUN_ID, evaluation: null, candidates: [],
        record: record({ outcome: "NO_CANDIDATES", rejection: { code: "NO_CANDIDATES", message: "The piece is too small around the hole." } }) } });
    render(<DiscoveryWorkspace />);
    choose(/L offcut/);
    fireEvent.click(screen.getByRole("button", { name: "Prepare discovery" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: /I approve one live request/ }));
    fireEvent.click(screen.getByRole("button", { name: /Start discovery/ }));
    expect(await screen.findByText(/No design to show/)).toBeInTheDocument();
    expect(screen.getAllByText(/too small around the hole/).length).toBeGreaterThan(0);        // in the run notice and in the empty state
    expect(screen.getByText(/Nothing was fabricated/)).toBeInTheDocument();
    expect(screen.queryByTestId("candidate")).toBeNull();
    expect(set).not.toHaveBeenCalled();
  });
  it("a failed provider run shows the failure and no candidate", async () => {
    stub({ "/v2/ai/discover/preview": preview(true, ["SCR-L00001"]),
      "/v2/ai/discover/run": { run_id: RUN_ID, evaluation: null, candidates: [],
        record: record({ outcome: "FREE_QUOTA_EXHAUSTED", generated_by: null, rejection: { code: "FREE_QUOTA_EXHAUSTED", message: "nothing paid was tried" },
          attempts: [{ provider: "google-gemini", model: "gemini-3.8-flash", status: "failed", error_kind: "QUOTA", latency_ms: 300 }] }) } });
    render(<DiscoveryWorkspace />);
    choose(/L offcut/);
    fireEvent.click(screen.getByRole("button", { name: "Prepare discovery" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: /I approve one live request/ }));
    fireEvent.click(screen.getByRole("button", { name: /Start discovery/ }));
    expect(await screen.findByTestId("ai-rejection")).toHaveTextContent("FREE_QUOTA_EXHAUSTED");
    expect(screen.queryByTestId("candidate")).toBeNull();
    expect(set).not.toHaveBeenCalled();
  });
  it("a response whose candidates do not match the engine's results is refused, not shown", async () => {
    const wrong = candidates().reverse();
    stub({ "/v2/ai/discover/preview": preview(true, ["SCR-L00001"]),
      "/v2/ai/discover/run": { run_id: RUN_ID, record: record(), evaluation: evaluation(), candidates: wrong } });
    render(<DiscoveryWorkspace />);
    choose(/L offcut/);
    fireEvent.click(screen.getByRole("button", { name: "Prepare discovery" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: /I approve one live request/ }));
    fireEvent.click(screen.getByRole("button", { name: /Start discovery/ }));
    expect(await screen.findByText(/Nothing new was saved/)).toBeInTheDocument();
    expect(screen.queryByTestId("candidate")).toBeNull();
  });
  it("a recorded multi-concept run is re-checked on the chosen scraps and never generated again", async () => {
    stub({ "/v2/ai/runs": { runs: [{ run_id: RUN_ID, started_utc: "2026-12-04T11:00:00Z", outcome: "VERIFIED",
      generated_by: { provider: "google-gemini", model: "gemini-3.8-flash" }, has_proposal: true, stage: "layout_verified", label: "Layout verified", concepts: 4 }], unreadable: 0 },
      "/v2/ai/runs/evaluate": { run_id: RUN_ID, concept: null, evaluation: evaluation("recorded"), candidates: candidates() } });
    render(<DiscoveryWorkspace />);
    choose(/L offcut/);
    fireEvent.click(screen.getByRole("button", { name: "Recorded AI runs" }));
    fireEvent.click(await screen.findByRole("button", { name: /Check it on the chosen scraps/ }));
    expect(await screen.findAllByTestId("candidate")).toHaveLength(imported.results.length);
    expect(screen.getByTestId("provenance")).toHaveTextContent(/Recorded, not live/);
    expect(calls.some((c) => c.url === "/api/v2/ai/discover/run")).toBe(false);
  });
});
