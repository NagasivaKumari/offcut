# Offcut target architecture: audit, design, plan and claims

Date: 2026-12-01. Status: **approved target. Nothing in sections 4 to 6 is implemented.** Section 7 has a prototype package
(built and checked) and no physical build. W0 and W1a are done (section 9).
Evidence: files read and tests run on 2026-11-30 and 2026-12-01 (counts in section 1). Web statements are marked.

**Decisions of 2026-12-01 that bind this document:** (1) `flat-sheet/2` is the consolidated schema, v1 is frozen with a tested
conversion; (2) nothing is called "Assembly checked" until joint engagement and object-fit exist and pass, the top stage today is
"Layout verified"; (3) pinning `google-genai` is approved for later and is not a call; (4) the judge-facing demo is a recorded
genuine paid-tier Gemini response replayed through the real application and labelled as a replay, with no fake AI samples and no
public unrestricted generation endpoint; (5) the prototype is built from the engine's own generated cutting sheet; (6) material
lineage, multi-product allocation, quantity bounds and end-to-end irregular geometry stay in the target in full; (7) the first
provider call needs a separate approval after review of the exact model, prompt, schema, payload, limits, cost, provider settings
and spend controls; (8) no commit or push.

Legend: **Implemented** (code and tests exist, run this session) · **Designed** (written here or in a spec, no code) · **Unverified** (believed, not tested).

---

## 1. Audit: the proposal workflow against the full target

The target is a chain: inventory understanding → AI discovery → design compilation → independent validation → production planning → physical fabrication.

| Stage | Target | Implemented today | Gap | Unverified |
|---|---|---|---|---|
| **Inventory understanding** | Every item has measured geometry (rectangle or true outline), damage, grain, thickness and lineage. Facts are exportable to the AI. Used material is tracked so nothing is counted twice | Rectangular scraps with name, category, thickness, quantity, photo, whole-piece `used_quantity` (IndexedDB, validated parsers). Backend accepts `outline_mm`, `damaged_mm`, `flute_dir` and returns `offcuts` (31 tests) | **The browser cannot create, show or send an outline, damage or grain.** `LayoutCanvas` draws `<rect>` for the sheet. `sheet_svg.py` draws the bounding box. No reservation, no remnant lineage, no facts export | Behaviour of the irregular path through the full UI |
| **AI discovery** | A real model receives measured inventory facts and returns several distinct, structured product proposals | **None.** No provider code, no key, no call. Proposals arrive by paste (provenance `imported`). A prompt exporter exists (measurements only) | Everything: facts builder, provider adapter, consent flow, repair loop, grouping, cost controls, provenance record | Whether Gemini structured output accepts our schema subset |
| **Design compilation** | Open-ended proposals become real part geometry with measured rejection reasons | `flat-sheet/1`: rectangles with edge slots, one thickness declared in the proposal. 20 tests. Rejects with numbers | **Cannot express the phone stand** or any non-rectangular part. No polygons, holes, declared joints, thickness from stock, object-fit. W1a (2026-12-01) added the stage ladder (top stage "Layout verified"), finding records with check, path, measured and limit, and namespaced IDs | Collision check against analytic volumes |
| **Independent validation** | Layout and assembly are checked from output coordinates by code that does not trust the placer or the proposer | Placement validator recomputes shape match, containment, overlap, clearance, completeness (existing, tested). 2.5D collision and connectivity for proposals (shipped, tested qualitatively) | Joint engagement, object-fit, exact volumes, mutation tests. Multi-design validation | "Independent" means separate code. It shares Shapely and the same authors. No external oracle |
| **Production planning** | Several products from one inventory: allocation, feasible quantities, no double counting, remnants reused | One design at a time, one set of parts. No quantity. Sheets of one design only (`place_design`, `validate_layout`) | Multi-design job and validator, quantity search, bounds, pattern pool, planner, ledger with reservations, remnants | Placer behaviour on large part counts |
| **Physical fabrication** | The app's output is cut and assembled; the result is recorded and feeds back | Per-part and combined-sheet SVG (1 unit = 1 mm, 50 mm calibration line), fabrication confirmation that marks material used | **No prototype built or tested.** No fit record. Cutting sheet for irregular stock does not show the real outline | Print scale fidelity, slot fit on real cardboard |

Tests run on 2026-12-01 after W1a: backend 421 passed (176 baseline and 5 phone-stand golden tests unchanged), Vitest 143 passed, `tsc` 0 errors, `next build` succeeded, Playwright 16 passed (real engine, fresh browser profile).

**Verdict.** The pasted-JSON workflow is the *back half* of the main idea (compile, check, report, cut files) working on one narrow geometry class. It is not the main innovation, which needs the front half (real discovery from inventory facts) and the planning layer. No result in this repository comes from an AI provider.

---

## 2. Architecture

### 2.1 Diagram

```
 BROWSER (IndexedDB "offcut", additive stores)                       TRUST BOUNDARY: nothing from here is trusted
 ┌──────────────────────────────────────────────────────────────┐   geometry, IDs, provenance, counts are
 │ Inventory ledger:  scraps (rect | outline, damage, grain)    │   recomputed server-side from inventory facts
 │                    allocations (reserved | consumed | released)│  
 │                    remnants (lineage → parent)               │
 │ Plans, projects, last discovery run, physical test records   │
 └───────────────┬──────────────────────────────────────────────┘
                 │ HTTPS /api/v2 (stateless, schema-validated, size-limited)
 ┌───────────────▼──────────────────────────────────────────────────────────────────────────────────┐
 │ SERVER (Starlette, Shapely, Pydantic). Holds no user data. Holds the only secret (provider key)   │
 │                                                                                                   │
 │  [1] Inventory facts builder (pure) ──► facts JSON (aliases, usable rectangles, groups, grain)    │
 │            │                                │ shown to the user byte-for-byte; consent hash       │
 │            ▼                                ▼                                                       │
 │  [2] ProposalSource ◄── ImportedSource (paste / samples)      GeminiSource (planned, off by default)│
 │            │                                   │  key, caps, kill switch, repair ≤ 2, no prompt logs│
 │            └─────────────── untrusted proposal JSON ───────────────┘                               │
 │                                   ▼                                                                │
 │  [3] Compiler flat-sheet/2 (C1-C3) ─► [4] Assembly check 2.5D (C5-C8) ─► [5] Envelope (C4)         │
 │                                   ▼                                                                │
 │  [6] Allocator: placer (heuristic) ─► independent validator (C9)  per stock item, true outline     │
 │                                   ▼                                                                │
 │  [7] Planner: quantity (proven ≥ k, bound ≤ U) · pattern pool · selection (fallback now, ILP later)│
 │                                   ▼                                                                │
 │  [8] Outputs: combined sheet SVG (true outline, damage, calibration), cut list, steps, remnants    │
 └───────────────────────────────┬──────────────────────────────────────────────────────────────────┘
                                 ▼
        PHYSICAL: print 1:1 → cut → test-fit → assemble → record measured clearance and result
                                 └──► fit clearance replaces the assumed 0.2 mm for that material
```

Provenance travels with every design from [2] onward: `builtin`, `imported`, or `gemini` with a recorded call. The AI never sees geometry results except machine-readable findings in the repair step, and never writes cut files, coordinates for the placer, or verdicts.

### 2.2 What the current architecture cannot support, and the change each needs

| # | Limit (evidence) | Consequence | Change |
|---|---|---|---|
| L1 | `place_design`, `validate_layout` and `DesignTemplate.instances()` handle **one design**; instance IDs (`A#1`) would collide across designs | No multi-product plan, no quantity of k units, no honest portfolio | `ProductionJob`: a list of (design, units) with namespaced instances `d{i}/u{n}/{instance}`; `place_job` and `validate_job`. The old single-design API stays and a test proves the job result equals it for one design, one unit |
| L2 | Inventory is whole-piece counts (`used_quantity`). Nothing reserves a piece, and no record says a scrap came from another | Two projects can plan on the same piece. Remnants cannot be reused or traced. Double counting is possible | `allocations` store (reserved, consumed, released) and remnant lineage. IndexedDB v3 adds a store and changes no existing one |
| L3 | Irregular stock is invisible outside the engine: no capture UI, canvas draws `<rect>`, SVG draws the bounding box, nothing goes to the AI | The headline "any waste shape" is false | Section 5 |
| L4 | `flat-sheet/1` is rectangles. The phone stand is not expressible | AI proposals collapse into slotted boards. Regression cannot run through the compiler | `flat-sheet/2` polygons and holes (consolidated spec) |
| L5 | Parts with closed interior holes fall back to their full outline in the placer (`placement_shape.py`). No tests exist for holed parts | Tab-and-hole joinery is safe but wasteful. Part-in-hole nesting is absent | Add tests, accept the waste, document it |
| L6 | The server is stateless. A provider key needs spend control, rate limits and a kill switch | A public endpoint with a key is an open tap | Defaults off. Gated by env flag plus consent hash. Hosted demo does not expose live calls (section 4.9) |
| L7 | Placement is greedy and not monotonic in the number of copies (C section 11) | A found layout proves feasibility. A failure proves nothing | Quantities are lower bounds ("at least k"), with a separate area upper bound |
| L8 | Four rotations, no kerf, no material behaviour beyond thickness, category and flute direction | No physical claims, no non-sheet stock | State it. Do not claim universal materials |
| L9 | Planned design IR with geometry, assembly and manufacturing adapters (C section 4) | Abstractions with one implementation | **Do not build the adapter framework yet.** Keep `flat2d` and name the seams. Build an adapter when a second kind exists |

**Challenge to the existing plan.** C section 14 puts the portfolio integer program in a late phase and treats "any waste" as a UI task. Neither works as stated. L1 and L2 are structural and block planning *and* honest quantities. L3 is a full vertical slice, not a screen. Plan around those three (job, ledger, outline), not around the solver.

---

## 3. Genuinely novel, prior art and defensible claims

**Search limits.** Today I ran three searches and read snippets only. The earlier prior-art list (C section 12) came from earlier sessions and public descriptions. I did not read the papers. Treat "exists" below as "a source says so" and phrase claims as "we found no system that…".

| Capability | Prior art found | Offcut status |
|---|---|---|
| Pack a user's design onto real remaining sheets, track remaining material, warn when short, suggest substitutes | **Fabricaide** (CHI 2021, MIT CSAIL): archive of remaining material per user, live packing, insufficient-material alerts ([MIT CSAIL](https://www.csail.mit.edu/news/less-wasteful-laser-cutting), [project page](https://hcie.csail.mit.edu/research/fabricaide/fabricaide.html)) | Our placement and inventory tracking are **not novel** |
| LLM in a design-to-laser-cutter workflow | Makatura et al., "How Can Large Language Models Help Humans in Design and Manufacturing?" and Part 2, which includes a laser-cut cabinet ([arXiv 2307.14377](https://arxiv.org/pdf/2307.14377)) | LLM-to-laser-cut is **not novel**. Theirs is not conditioned on a scrap inventory (from the snippet) |
| Generative design from a reclaimed inventory | Reclaimed timber with co-robotic fabrication ([arXiv 2604.24648](https://arxiv.org/pdf/2604.24648)); design based on availability for non-standard sheet metal ([SAGE 2022](https://journals.sagepub.com/doi/10.1177/09560599221081104)); generative structural design for reuse from material banks ([MDPI 2026](https://www.mdpi.com/2075-5309/16/22/4525)) | Inventory-conditioned generation is **not novel as a concept**. These are architecture and structures, not small-scale personal sheet scrap (from snippets) |
| Tool-using LLMs with a CAD engine in a loop | Text-to-CAD research ([arXiv 2604.07960](https://arxiv.org/html/2604.07960v1)); multi-agent DFM ([arXiv 2609.05559](https://arxiv.org/html/2609.05559v1)) | Verification loops are **not novel** |
| Nesting | SVGnest and Deepnest, Fabricaide | Ours is weaker |
| Scrap as infill, AR design with scrap digital twins, zero-waste furniture | Scrappy, XR-penter, Koo et al. (C section 12) | Different problems |

**What we can defend** (as a composition, tested):
1. **Open-ended proposals from a language model, conditioned on measured facts about a personal inventory of flat scrap, accepted only after deterministic compilation, an assembly check and an independent layout validation on the real stock.** A run report shows how many proposals failed each check. Status: the back half is implemented for imported proposals. The front half is designed.
2. **Joint planning across several products with proven lower bounds, area upper bounds, no double counting through a reservation ledger, and remnants as first-class stock with lineage.** Status: designed.
3. **A closed loop to the physical piece:** printable 1:1 outputs, a recorded fit measurement that replaces the assumed clearance. Status: designed. No physical result exists yet.
4. **Honest labelling enforced by code:** provenance set by the server, stage vocabulary, "at least / no more than". Status: partly implemented.

**What we must not claim:** first or only; novelty from using Gemini; optimal nesting or plans; universal materials; general 3D verification; strength or stability; any rejection rate, waste figure or time saving not computed from a stored run; that Kiro-written samples are AI output of the app.

---

## 4. Real AI discovery

### 4.1 Principles
1. The model proposes and explains. Deterministic code decides. No verdict, coordinate list, SVG or quantity comes from the model.
2. The model receives **facts** (measured geometry summarised, grain, thickness, process) and returns **structured JSON** in `flat-sheet/2`. It never writes code.
3. Every proposal gets a result. None is dropped or skipped.
4. No live call without your approval of the exact request. No fake outputs.

### 4.2 Sequence
```
 user presses "Discover"
   1. server builds facts (pure)               ── GET-like preview: returns payload bytes + hash, no call
   2. UI shows the exact payload and cost cap  ── user confirms, sending consent_hash
   3. server rebuilds the payload, compares hash (mismatch → 409), checks env gates and caps
   4. ONE generation call: N = 8 proposals, structured output, capped tokens
   5. parse each proposal ─► compile (C1-C3) ─► assembly (C5-C8) ─► envelope (C4) ─► placement + validator (C9)
   6. failures with findings go into at most 2 batched repair calls (machine-readable codes, paths, measured, limit)
   7. group: geometric signature and use signature (C section 7). Group, never discard
   8. diversity report; at most 1 top-up call listing uncovered use contexts
   9. persist run: provenance, usage, per-proposal results, counts per check
 failure at any gate → {"error": "AI discovery unavailable", "fallback": "builtin"}; the app keeps working
```

### 4.3 Facts payload (`offcut-inventory-facts/1`)
Sent: material family, thickness groups with provenance, **usable** rectangle sizes after margin, largest usable rectangles for irregular pieces, quantities, grain, process (cutter, kerf, joint clearance with provenance), constraints, and what to avoid. Not sent: names, notes, photos, outlines, IDs, project data. Pieces get aliases `S1…Sn`, groups `G1…Gn`.

For the demo inventory (synthetic, so it is safe to send even under the free tier's data terms):
```json
{
  "schema": "offcut-inventory-facts/1",
  "process": {"cutter": "knife", "kerf_mm": 0, "joint_clearance_mm": 0.2, "clearance_provenance": "assumed"},
  "stock_groups": [
    {"group": "G1", "family": "corrugated_cardboard", "thickness_mm": 4.0, "thickness_provenance": "measured",
     "pieces": [{"alias": "S1", "usable_mm": [410, 287], "quantity": 1, "shape": "rectangle"},
                {"alias": "S2", "usable_mm": [190, 140], "quantity": 2, "shape": "rectangle"}]},
    {"group": "G2", "family": "plywood", "thickness_mm": 6.0, "thickness_provenance": "measured",
     "pieces": [{"alias": "S3", "usable_mm": [290, 190], "quantity": 1, "shape": "rectangle"}]}
  ],
  "constraints": {"geometry": "flat parts, axis-aligned assembly", "joinery": ["slot_interlock", "tab_in_hole", "glue"],
                  "max_part_types": 12, "max_instances": 64, "no": ["bending", "curves", "fasteners", "hinges"]},
  "request": {"count": 8, "span_use_contexts": true, "already_shown": []}
}
```
Usable sizes are the sheet sizes minus the 5 mm edge margin (420 × 297 → 410 × 287), computed by the engine.

### 4.4 Request (to be frozen and shown to you before any call)
| Item | Proposal |
|---|---|
| Model | `gemini-3.8-flash`, paid tier. Alternative: `gemini-3.5-flash-lite` (cheaper, weaker). Chosen at approval time, set by `OFFCUT_GEMINI_MODEL` |
| SDK | official `google-genai`. Pinning approved 2026-12-01 for later integration. **Not pinned yet and not imported anywhere.** Approval to pin is not approval to call |
| Instructions | role and rules; the compiler's rules in plain text (slot width T + clearance, depth limits, margins); "do not name product types from a list"; "spread across use contexts"; unverified claims go in `assumptions` |
| Output | JSON constrained by a response schema derived from the Pydantic model, simplified to the provider's supported subset. **Unverified:** which schema keywords the SDK accepts. Every response is re-validated by the full Pydantic model regardless |
| Limits | `max_output_tokens` 8,800 including thinking; temperature set explicitly; timeout 30 s; 1 attempt per call |
| Calls per discovery | 1 generation, ≤ 2 repair, ≤ 1 top-up (4 maximum) |
| Retries | none on content; transport errors count toward the 4 |
| Data | facts payload only (4.3) |

### 4.5 Provenance of a real call
A result gets `provenance.kind = "gemini"` only inside `GeminiSource`, from a `ProviderCallRecord` (model ID, UTC time, request hash, response hash, prompt and schema versions, token usage from the response, consent hash). No other code path can construct that kind (test: static scan plus unit test). Replayed recordings of a *real* approved call are labelled "recorded response from <date>, model <id>". A test double used in unit tests is only injectable in tests and its output is never shown as a result.

### 4.6 Consent, secrets, abuse
- `GEMINI_API_KEY` read by the server only. Never sent to the browser, logged, or stored in fixtures. `.env` stays ignored; a pre-commit secret scan runs.
- Logs record token counts, latency, model, payload hash. Never prompts or responses.
- Gates: `OFFCUT_AI_ENABLED=1`, a key, a per-request cost ceiling (refuse if the cap-based estimate exceeds it), a daily count, a kill switch.
- Prompt injection: free text is excluded by default. Model output is parsed as data, rendered as text only, and every field is length-limited.
- **A public hosted endpoint would be an open tap, so there is none.** Decided 2026-12-01: the judge-facing demo is a **recorded genuine paid-tier Gemini response replayed through the real application**. It is labelled as a replay (model ID, the UTC date of the real call, "recorded, not live"), the replay goes through the same compile, assembly and validation code as any proposal, and a hosted build has the live path off. Live calls happen only on a local machine with the gates above, after the separate approval in 4.9. No fake AI samples are used anywhere. The replay exists only after a real approved call has been made.

### 4.7 Cost (estimates, not measured)
Prices from <https://aistudio.google.com/docs/pricing>, fetched 2026-12-01, standard paid tier, per 1M tokens. `gemini-3.8-flash`: $0.75 in, $3.75 out (through 2026-12-31; $1.50 and $7.50 from 2027-01-01). `gemini-3.5-flash-lite`: $0.30 in, $2.50 out. The same page lists the free tier as free of charge but "used to improve our products". Paid standard tier says no.

Token estimates from schema and prompt size: input about 3,500 (instructions 1,000, schema 1,500 to 1,800, facts 500 to 800); output cap 8,800 (4,800 JSON for 8 proposals, 4,000 thinking). The v2 schema is larger than the earlier estimate assumed, so the input figure rose.

| Scenario | Tokens in / out | `3.8-flash` | `3.5-flash-lite` |
|---|---|---|---|
| **First approval ask: 1 generation call, no repair** | 3,500 / 8,800 cap | **≤ $0.0357** | ≤ $0.0231 |
| Typical request (generation + 1 repair) | about 11,500 / 17,600 | about $0.075 | about $0.048 |
| Worst case (4 calls at cap) | about 23,500 / 35,200 | about $0.150 | about $0.095 |
| 100 typical requests | | about $7.46 | about $4.75 |
| 100 worst-case requests | | about $15 | about $9.5 |
| Recording fixtures (10 to 20 real calls) | | ≤ $3 | ≤ $2 |

Outputs at the cap dominate, so real cost should be lower. Real counts come from the response usage data and are stored per request.

### 4.8 Testing without spending
1. **Request builder:** golden test on the exact payload bytes and hash.
2. **Contract tests:** responses written by Kiro and labelled as such ("Kiro-written test response, not model output") exercise parsing, compile, repair prompts and grouping. Never shown in the UI as a result.
3. **Gates:** disabled by default, no key, mismatched consent hash, cap exceeded, daily limit, timeout, malformed JSON, truncated output, each give the fallback error. Tests assert that no provider module is imported in those cases.
4. **Accounting:** for any response with n proposals the run has n results.
5. Real fixtures are recorded only from approved calls.

### 4.9 Approval dossier (what I will give you before call 0)
Before I ask for the first call, you will see all of these, each as exact text and not as a description:
1. **Exact model ID** and tier (for example `gemini-3.8-flash`, paid).
2. **Final prompt**: the full instructions, byte for byte.
3. **Schema**: the response schema as sent to the provider, and the simplification from the Pydantic model, if any.
4. **Exact data payload**: the facts JSON and its hash. For the first call it is the synthetic demo inventory only.
5. **Token limits**: maximum input, `max_output_tokens`, thinking budget.
6. **Estimated cost**: the cap-based maximum for the single call, and how it was computed, with the price page and fetch date.
7. **Provider settings**: temperature and other sampling settings, safety settings, structured-output mode, timeout, retries (none).
8. **Spend controls**: per-request ceiling, daily count, kill switch, billing cap on the account, where the key lives, what is logged.
9. The SDK version to be pinned, the single call that will be made, where the response will be stored, and how to revoke.

I make no call, import no SDK and read no key until you reply with approval of that specific dossier.

### 4.10 What is unverified
Schema acceptance by the provider; whether 8 proposals fit the output cap; real compile pass rate (**unknown; it may be low and that is a result**); real diversity; whether `3.8-flash` follows geometric rules.

---

## 5. Irregular material, end to end

Goal: a user can describe a non-rectangular, damaged or remnant piece, see it exactly, send its facts to discovery, plan on it, print it, and cut on it.

### 5.1 Data (additive; no store or record deleted)
`ScrapRecord` gains optional fields, parsed with defaults so old rows read unchanged:
```
shape:   {kind: "rectangle"} | {kind: "polygon", outline_mm: Point[], provenance: "measured"|"traced"|"derived", accuracy_mm?: number}
damaged_mm: Point[][]         flute_dir: "length"|"width"|null
origin:  {kind: "user"} | {kind: "remnant", parent_id, plan_id, created_at}
```
`length_mm` and `width_mm` stay as the bounding box. The server normalises and validates (existing `MaterialIn` rules: simple polygon, area, size), and is the **only** place polygon geometry is computed.

### 5.2 Workflow
| Step | What the user does | Mechanism | Status |
|---|---|---|---|
| 1. Describe | Choose: rectangle; rectangle with cut corners; L-shape; free polygon | Presets generate vertices; a vertex editor with millimetre snapping and typed coordinates | Designed |
| 2. Mark damage and grain | Draw damaged regions; pick flute direction with a diagram | Same editor; regions are polygons | Designed |
| 3. Validate | Live feedback: self-crossing, too small, outside bounds | `POST /api/v2/materials/check` returns normalised geometry, area, bounding box, largest rectangles, or errors with paths. No TypeScript polygon maths | Designed |
| 4. **Verify against the real piece** | Print the outline 1:1, lay the scrap on the paper, confirm it matches | `POST /api/v2/materials/outline.svg` (outline, damage, flute arrows, 50 mm calibration line) | Designed |
| 5. Save | Confirm; stored with provenance and accuracy | Repository + parser | Designed |
| 6. Use | Discovery facts, compatibility, planning, layout view, cutting sheet | Payload carries `outline_mm`, `damaged_mm`, `flute_dir`; canvas and SVG draw the true outline and damage | **Gap** (canvas and SVG draw a rectangle today) |
| 7. Remnants | After confirmed cutting, accept derived remnants as new stock | Section 6.5 | Designed |

Photo tracing with scale calibration (reference object) is a *later* capture method. It adds a measurement error that print-and-lay (step 4) catches, so it is never trusted on its own. It is not in the critical path.

### 5.3 Engine and UI changes
- `LayoutCanvas`: draw `sheet.outline` and `sheet.damaged` (already returned in `SheetInfo`).
- `sheet_svg.py`: draw the true sheet outline and damage as dashed boundaries, with the grain arrow.
- Facts builder: for irregular pieces send area, usable bounding box and the largest usable rectangles (computed by the existing offcut routine), plus `shape: "irregular"`. The model sees a simplification. The placer decides on the true outline.
- Existing 31 irregular tests stay. New tests below.

### 5.4 Acceptance
1. An L-shaped piece created in the UI persists, reloads, and appears as an L on the layout canvas and the cutting sheet, with parts inside it. Playwright asserts the SVG sheet contains the outline polygon with the expected vertices.
2. A damaged region keeps every part at least the margin away (validator test on UI-created data, not only API fixtures).
3. The printed outline SVG has the expected bounding box in mm and a 50 mm calibration line (dimension test, as for existing SVGs).
4. A self-crossing outline is refused in the editor with the server's message.
5. The facts payload for an irregular piece contains the largest rectangles and no coordinates of the outline.
6. Old scrap rows without the new fields read as rectangles (parser test).

**Unverified:** UI usability of a vertex editor; accuracy of manual outlines; behaviour of the placer on complex outlines at scale.

---

## 6. Production planning across the whole inventory

### 6.1 Entities
`StockItem` (a scrap or remnant: geometry, thickness, grain, quantity) · `Product` (a compiled design, with a source) · `Pattern` (a validated placement of a multiset of parts on **one** stock item) · `Plan` (units per product, one pattern per stock item) · `Allocation` (reserved, consumed or released, per project and stock item) · `Remnant` (derived region with lineage).

### 6.2 Quantity tiers (never merged into one number)
| Label | Meaning | Source | Shown as |
|---|---|---|---|
| **Proven** | A validated layout containing k complete units exists. The layout is stored and downloadable | Placer plus independent validator | "At least k" |
| **Bound** | No plan can exceed U, by area and per-part arguments (C section 8.2) | Arithmetic | "No more than U". "Exactly k" only when k = U |
| **Estimate** | Anything else: generator guesses, AI statements, predictions of remnant usefulness | | "Estimate, unverified", visually distinct. Never in totals |

A plan across products is "**best among the generated patterns**". It is never called optimal. The solver's zero gap still says only that.

### 6.3 Preventing double counting
1. All plans use one ledger: available = quantity − consumed − reserved by *other* projects.
2. Quantities come out of one joint allocation. The UI never adds per-product counts from separate runs.
3. One pattern per stock item in a plan (a constraint of the selection).
4. A stock item's leftover area is used by its own pattern or becomes a remnant, never both.
5. A remnant becomes stock only after confirmed fabrication and user acceptance. Before that it appears as "expected remnant, not stock".
6. A remnant's region must lie inside the parent's usable region and clear of the parts actually cut (checked by the server). On acceptance the parent is marked consumed and the child links to it.
7. Reservations are idempotent per (project, stock item) and released when a project changes or is deleted. Releasing is a status change, not a delete.
8. Concurrent tabs: writes check the item's version in the same IndexedDB transaction.

### 6.4 Pipeline
1. Build the job: products × units, namespaced instances (L1).
2. Pattern pool per stock item: one unit, fills, pairwise mixes, remainder (C section 9.2), each validated.
3. Selection: sequential allocation over product priority orders (weaker, no new dependency) now. Integer program (`scipy.optimize.milp`) only after the C section 9.6 tests pass and you approve pinning SciPy.
4. Re-validate the combined layout with `validate_job` from output coordinates.
5. Show the upper bound beside the plan, the contested stock, and remaining material.

### 6.5 Remnants
`proposed` (computed at confirmation from the validated layout's unused regions, holes become damage) → `accepted` (user confirms the physical piece, may edit the outline) → stock with origin `remnant`; or `discarded`. Remnants use the irregular-stock data model, so Section 5 and Section 6 share one mechanism.

### 6.6 Acceptance
1. A one-design, one-unit job reproduces the existing placement geometry (modulo IDs).
2. A hand-built instance where independent per-product counts over-promise: the joint plan is lower, and equals the known optimum.
3. Brute-force enumeration over small pattern pools equals the selection result (when ILP exists); fallback never beats it.
4. Upper bound ≥ every plan found. Frontier is non-increasing.
5. Two projects cannot both reserve the same single piece (ledger test, including two tabs).
6. Confirming fabrication creates remnants whose area is inside the parent and disjoint from cut parts, and marks the parent consumed.
7. Nothing displayed as "proven" lacks a stored validated layout.

**Unverified:** placement speed for jobs with dozens of parts; placer failure patterns (non-monotonic).

---

## 7. Shortest path to a physical prototype made from the application's output

**Option P0: the package is built and checked (2026-12-01). The physical build is NOT done.** About 3 hours of physical work.
Everything is in `prototype/pen-brush-divider/`: `proposal.json` (the imported sample, written during development with the Kiro
coding assistant), `cutting-sheet.svg` (generated by the engine from a complete validated layout), `generation-record.json`
(design `imported:94845234a86d0239`, stage "Layout verified", hashes, what was not checked), `generate_sheet.py` (regenerate for your own
piece), `README.md` and `physical-test-log.md` (an empty record).

Found while preparing it: the engine's cutting sheet has a 24 mm footer below the sheet (disclaimer and calibration line), so an
A4-sized sheet (297 × 210 mm) makes an SVG 297 × 234 mm that does not fit an A4 page at 100%. The package therefore uses a 150 × 130 mm
piece (SVG 150 × 154 mm, which fits any A4 printer). The parts also sit exactly 5 mm from the sheet edge, which is the limit of many printers.
`test_prototype_pen_brush_divider.py` asserts the page fits inside A4 with default margins.

Checked by 15 automated tests: the committed sheet equals what the engine produces now; the SVG, read back with a plain XML parser,
has two strips of 120 × 50 mm, slots 4.2 × 25 mm opening on opposite edges with depths summing to the strip height, 5 mm margin,
3 mm clearance, and a 50 mm calibration line. These checks say nothing about a physical board.

| Step | Detail |
|---|---|
| 1. Material | A flat piece of 4 mm corrugated cardboard, at least 150 × 130 mm. Craft knife, steel ruler, cutting mat, glue stick, printer, calipers or a good ruler |
| 2. Measure | Thickness at five points (mean and range). Length and width. Which way the flutes run |
| 3. Regenerate if needed | If the thickness is not 4.0 mm or the piece is a different size: `python prototype/pen-brush-divider/generate_sheet.py --length L --width W --thickness T`. The sample accepts 3.7 to 4.2 mm. No sheet is written if the engine does not verify a layout |
| 4. Output | `cutting-sheet.svg` (or the one you regenerated) |
| 5. Print | A4 at 100 % scale (no "fit to page"). **Check the printed 50 mm line with a ruler.** Stop if it is off by more than 0.5 mm |
| 6. Cut | Tape or glue the paper to the board and cut along the lines. Cut slots first |
| 7. Test-fit | Slide one strip into the other. Measure the slot width and the gap. Note if the joint is loose, snug or forced, and whether it holds a pen pot |
| 8. Record | Photographs, measured thickness, measured slot, deviations, failures, corrections, a one-paragraph verdict, in `prototype/pen-brush-divider/physical-test-log.md`. Corrections change the generator's inputs, never the SVG by hand |

P0b: the "Drawer divider grid" (5 strips) tests multiple slots and is a better demonstration object. It needs about 290 mm of sheet width, so a larger piece.

**Acceptance for P0:** every part within 1 mm of its printed size; the strips assemble without glue; the measured slot gap is recorded; photographs exist; the log states what failed.
**What we may claim afterwards:** "One prototype (two-part cross divider) was cut from 4 mm corrugated cardboard using a layout generated by Offcut from an imported proposal; the slots fitted with a measured gap of X mm." Nothing about strength, other materials or other designs.

**Option P1: a prototype from a real AI proposal.** Only after the first approved live call. Take the best accepted proposal, repeat P0. About 3 more hours.

**Why this matters beyond a photo:** the measured gap replaces the assumed 0.2 mm clearance for that material (`fit_clearance_mm` exists on the engine's material model and is not yet used). That is the closed loop in the architecture diagram.

**Risks:** corrugated board compresses, so the measured gap may be larger or smaller than the slot; print scaling; knife tear-out at slot corners. Expect to adjust once and say so.

---

## 8. Implementation dependencies

```
 W0 spec review ─► W1a stage/records ─► W1b flat-sheet/2 ─► W1c lowering ─► W1d phone stand ─┐
                                              │                                              │
                                              ├─► W2 exact assembly, joints, mutation ───────┤
                                              └─► W7 AI discovery service (no live call) ──► W8 discovery UI ──► [APPROVAL: live call 0]
 W3 multi-design job ─► W6 quantity ─► W9 planner ─► W10 plan UI + outputs                       │
 W4 ledger v3 ───────────────────────────┘     ▲                                                 ▼
 W5 irregular UI + canvas + SVG ─► (remnants feed W4/W10)                                  W11b prototype from real proposal
 W11a prototype P0 (independent, start now)          W12 Kiro evidence      W13 submission, hosting [APPROVAL]
```

## 9. Work items with acceptance

Hours are implementation plus test runs, not review time. They are my estimates, not measurements.

| ID | Work | Depends | Hours | Acceptance (all automated unless stated) | Approval needed | Today |
|---|---|---|---|---|---|---|
| W0 | Review `docs/spec-reconciliation.md` | none | review | Decisions answered | you | **Done 2026-12-01** |
| W1a | Stage ladder, record format, `source` on designs, namespaced IDs | W0 | 5 | Fixtures, tests and e2e updated together. UI says "Layout verified" and never "Assembly checked" | none | **Done 2026-12-01** |
| W1b | `flat-sheet/2`, C1 to C3, polygons, stock group, `"T"` | W1a | 10 | Every rejection code has a test on a real polygon, with `measured` and `limit` | none | **Done 2026-12-01, under review** (also exact assembly volumes, C4/C5 numbers, migration, phone stand in v2) |
| W1c | v1 lowering | W1b | 4 | AC2: identical parts, assembly, placement | none | Designed |
| W1d | Phone stand in v2 | W1b | 4 | T1: vertex-equal to `parts.py`; same placement; golden test unmodified | none | Designed |
| W2 | Exact volumes, joints, holes, object-fit, mutation tests, drop-guard | W1b | 12 | AC3, AC4, AC5 | none | Designed |
| W3 | `ProductionJob`, `place_job`, `validate_job` | none | 10 | 6.6 item 1 | none | Designed |
| W4 | Ledger v3: allocations, reservations, remnant lineage | none | 10 | 6.6 items 5 and 6; v2 data migrates unchanged | none (additive store) | Designed |
| W5 | Irregular capture UI, canvas and SVG outlines, print-verify, facts | W4 (fields) | 18 | Section 5.4 items 1 to 6 | none | Designed |
| W6 | Quantity: proven minimum, upper bound | W3 | 7 | Known-geometry tests, including a sheet that fits exactly 2 and not 3; bound ≥ found | none | Designed |
| W7 | Discovery service: facts, request, adapter, parse, repair, group, provenance, gates | W1b | 16 | 4.8 items 1 to 4. No live call | **`google-genai` pin** | Designed |
| W8 | Discovery UI: payload preview, consent, run report, groups, diversity | W7 | 10 | Vitest and Playwright with the test double in tests only | none | Designed |
| **Live call 0** | One generation call, demo inventory | W7, W8 | 1 | Dossier 4.9 reviewed; usage and result stored; provenance `gemini` | **you, explicitly** | Not done |
| W9 | Planner: pattern pool, fallback selection, bounds, frontier. ILP later | W3, W4, W6 | 20 | 6.6 items 2 to 4 | **SciPy pin for ILP** | Designed |
| W10 | Plan UI, combined sheets, remnant confirmation | W9, W4, W5 | 14 | 6.6 items 6 and 7 | none | Designed |
| W11a | Prototype P0 | none | 3 (physical) | Section 7 | none | **Package built and checked (15 tests). Physical build not done** |
| W11b | Prototype from a real proposal | live call 0 | 3 (physical) | Section 7 | live call | Not done |
| W12 | Kiro evidence: custom agent, MCP validator server, hook for new tests, property-based tests | W1b | 10 | Each used in a real commit | `hypothesis`, MCP SDK | Not done |
| W13 | Hosting, video, write-up, posts | most | 12 | Judges can open and run it | **hosting cost**, commit and push | Not done |

**Schedule reality.** It is 2026-12-01 evening. The submission target is Fri 4 Dec 20:00 IST, about 75 hours away. The items sum to about 170 hours. Work that is independent can run in parallel only with strict file ownership (the earlier parallel-session incident). Even so, **not everything fits before the deadline.** I will not shrink the architecture to fit. I will sequence so that at each cut the product tells a true story:

| Cut | Contains | The story it supports |
|---|---|---|
| **Must** | W0, W1a to W1d, W2, W7, W8, live call 0, W11a, W11b, W13 | Real model proposes from inventory facts; deterministic engine rejects with numbers; one physical prototype |
| **Strong** | plus W3, W4, W6 | Plus "at least k units" and a ledger that prevents double use |
| **Stretch** | plus W5, W9 (fallback), W10 | Plus irregular stock and a multi-product plan |
| **After** | ILP, photo tracing, non-sheet stock | |

What is **designed but will not be implemented** at submission must be labelled "Planned" in the product and the write-up.

---

## 10. Risk register

L = likelihood, I = impact (H, M, L).

| ID | Risk | L | I | Mitigation | Detect |
|---|---|---|---|---|---|
| R1 | Most real model proposals fail compilation | H | M | Report it as a result (counts per check). Constrain the schema, give the compiler's rules in the prompt, repair loop. Do not loosen checks | Run report |
| R2 | Proposals are trivial variants (slotted boards) | M | H | v2 polygons, holes, tab joints. Use-context spread. Diversity report. One top-up | Diversity numbers |
| R3 | Compiler accepts something physically unbuildable (false accept) | M | H | Analytic-volume tests, mutation tests, declared joints, physical prototype, "geometric check only" wording | AC3, AC4, prototype |
| R4 | Prototype slots do not fit | M | M | Measure thickness at five points, test-fit, record the gap, adjust the clearance, claim only the measurement | Section 7 log |
| R5 | Placer non-monotonic or slow on jobs | M | M | Lower bounds only; time budgets; fallback planner | W6 tests |
| R6 | Cost overrun or key leak | L | H | Caps, kill switch, daily limit, billing cap on the account, secret scan, no key in repo or browser, `.env` ignored | Usage log, scan |
| R7 | Public endpoint abused | M | H | Off by default on hosted builds; recorded replay for judges | Config test |
| R8 | User data sent under free-tier terms | M | H | Paid tier for real inventories, payload preview, aliases, free tier only for synthetic demo data | Dossier |
| R9 | Model deprecation or price change (the pricing page lists a 2026-12-01 routing change and a 2027-01-01 price change) | M | M | Model name in env, recorded in provenance, nothing depends on one model | Provenance |
| R10 | Schedule: scope exceeds time | H | H | Section 9 cuts. Honest status labels | Daily check |
| R11 | Parallel agents overwrite each other | M | H | One owner per module, branches, small commits (needs commit approval) | Git history |
| R12 | Irregular outline capture is inaccurate | M | M | Print-and-lay verification, accuracy stated, user confirmation | Step 4 of 5.2 |
| R13 | IndexedDB migration loses data | L | H | Additive only, tests with old rows, export before upgrade | Migration tests |
| R14 | Eligibility: no commit history, `.kiro` not pushed, remote empty | M | H | Commit and push after your approval; verify the GitHub repo is public with a license in About | `git ls-remote` |
| R15 | Judges cannot run it | M | H | Hosting decision, clean-clone test, video | W13 |
| R16 | Duplicate or contradictory specs | H | M | This reconciliation | Review |
| R17 | Overclaiming novelty | M | H | Section 3 matrix, "we found no system that…" | Review |
| R18 | "Independent validation" is not independent of shared assumptions | M | M | Name it precisely ("separate code, same library"), mutation tests, prototype | Review |
| R19 | 2.5D scope excludes angled or rotated designs | H | L | State it; reject out-of-scope features with a code | Rejections |
| R20 | New dependencies (`google-genai`, SciPy, `hypothesis`, MCP SDK) need approval | H | M | Ask once, with reasons | Approvals |
| R21 | Kiro-written samples mistaken for AI output | M | H | Label in UI, README, fixtures and tests (done 2026-12-01); provenance steering rule | Tests |

---

## 11. Honest status ledger

**Implemented and run this session:** shape-aware placement and independent validator; per-part and combined SVG; inventory, projects, fabrication confirmation; `flat-sheet/1` compiler with numeric rejections and finding records (check, path, measured, limit, unit); the stage ladder with explicit transitions (`stages.py`), top stage "Layout verified", `assembly_checked` unreachable and refused by the client guard; batch evaluation with server-set `imported` provenance and `source` on every design; namespaced deterministic IDs; prompt export; proposal UI and detail page with cutting-sheet download and a "Not checked" list; `/sheet.svg` thickness gate; backend irregular-outline support (API only); the pen-and-brush divider prototype package, with 15 tests on its sheet.

**Designed only:** `flat-sheet/2` and the v1 conversion; exact assembly volumes; declared joints, joint-engagement and object-fit checks; AI discovery and its consent, cost and provenance controls; the recorded-replay demo; irregular stock in the UI, canvas and SVG; multi-design jobs; quantity bounds; ledger and remnants; planner; physical test records beyond the empty log.

**Unverified:** every item in the "Unverified" column of section 1; provider schema acceptance; real proposal pass rate and diversity; print fidelity of the prototype sheet; slot fit on real cardboard; the "My scraps" path for proposals; validator behaviour on holed parts; the collision check against analytic volumes.

**Not done and not claimed:** any model call; the physical prototype; any quantity calculation; any multi-product plan; hosting; commit or push.
