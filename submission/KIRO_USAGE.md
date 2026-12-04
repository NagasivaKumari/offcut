# How Kiro was used (draft for the Devpost "Kiro usage" write-up)

Everything below comes from the repository files or from the recorded development conversation. Items marked
**[CONFIRM]** or **[YOU WRITE]** are things only you know. Do not submit them as they are. The repository has three
commits (2026-12-03 and 2026-12-04), so its history cannot show who wrote which line. This draft therefore does **not** claim manual authorship of any code.

## Which Kiro apps
- **Other AI tools: [CONFIRM].** A stray file `.git/opencode` (created 2026-11-23, 40 bytes) was found and deleted at your request on 2026-12-03. State here, in your own words, whether Kiro was the only AI coding tool you used. If it was, write exactly that. If any other tool touched any file, say which. I cannot fill this in for you.
- **Kiro IDE**: the development sessions in this record ran in Kiro IDE. **[CONFIRM]** whether you also used Kiro CLI, Web or Crew, and if so how they differed. The rules ask this directly. If you did not, say "IDE only".

## What was built with Kiro
In the development record available to me (the audit, allocation, Production Plan, scrap-geometry, small-fix and submission work), the Kiro agent wrote and edited the code, tests and documents under your direction, ran the test suites and the real browser, and reported counts. I have no record of the earliest work (the files dated 2026-11-22 to 2026-11-30, such as the phone-stand prototype and `docs/project-brief.md`). **[CONFIRM]** how that work was made and with which tools.
**[CONFIRM / YOU WRITE]** what you personally wrote, edited or reviewed line by line. State it plainly in your own words. If the answer is "I directed and reviewed, Kiro wrote the code", say that.

## Kiro features, one by one (the rules ask about each)
| Feature | Used? | Evidence in the repository | Effect |
|---|---|---|---|
| **Spec-driven development** | Yes | `.kiro/specs/`: 12 folders, each with `requirements.md`, `design.md`, `tasks.md` (offcut, material-management, material-compatibility, design-library, fabrication, project-management, workspace, product-architecture, design-compiler, proposal-compiler, proposal-evaluation, proposal-pipeline). `proposal-pipeline/` is authoritative and has a separate `w1d-design.md` | The proposal compiler, evaluation and verification ladder were specified first, implemented, then the specs were updated to what actually passed. Requirements are marked Implemented, Partial or Not implemented. `design-compiler/` was superseded and is kept for traceability. **[YOU WRITE]** how this compared with vibe coding, from your own experience |
| **Steering docs** | Yes | `.kiro/steering/` has 7 files: product-vision, technical-architecture, coding-standards, testing-requirements, provenance, geometry-preservation, ui-ux-standards | The rules that changed behaviour: the server sets a proposal's source and the UI never calls an import "AI-generated"; no "Assembly checked" label; no physical claims without a prototype; no new dependency without approval; no test count quoted unless it was run; no provider call without separate approval of the exact request. The provenance rule is the one with the biggest effect on the product's wording **[CONFIRM which you found most useful]** |
| **Agent hooks** | Yes (3 `PostFileSave` command hooks and 1 `PreToolUse` command hook; steering: 5 files `inclusion: always`, 2 `fileMatch`) | `.kiro/hooks/`: backend regression on save, frontend tests on save, frontend typecheck on save, and a guard that asks for confirmation before edits to `fabrication/parts.py` or its protected tests (`guard_geometry.py`) | Regression ran on every save. Found during this work: the backend hook's 120 s timeout was shorter than the real run (125 to 136 s). It was raised (now 420 s) with scope unchanged, and its description ("176 tests, 2 seconds") corrected |
| **Custom agents** | Yes, one | `.kiro/agents/claims-auditor.md`, read-only (`tools: ["read"]`), checks every public claim against code, tests and evidence | Used before submission; its report led to the claim corrections in this folder |
| **MCP** | No | no `.kiro/settings/mcp.json` | |
| **Property-based testing library** | Yes (Hypothesis 6.122.3) | `backend/tests/test_allocation_properties.py`: 3 `@given` property tests on the allocation engine, plus 1 plain test that guards the input generator | Alongside it: an independent oracle (253 geometry cases checked against Shapely, a randomised allocation audit with 48 opt-in tests) and mutation checks, which are not PBT |
| **Kiro powers** | No | none | |
| Parallel sessions | Yes, twice | `docs/audit-and-plan.md`, section 8 | First: three sessions produced two competing storage layers; the work was stopped, the session logs were read, and one IndexedDB store was kept. Second (2026-12-04): one session built AI discovery, measurement provenance and a Next.js upgrade while another built remnant reuse and multi-piece products in the same files. Each waited for the other to go quiet, checked file times and diffs before editing, and the merged result passed every suite (1268 / 776 / 66) |

## How testing and adversarial checks were used
- Baseline tests were run before and after each phase and the counts reported only from real runs.
- The browser was driven by Playwright against the real engine and real IndexedDB. Screenshots were reviewed. This caught a label-overlap bug in the layout view and, in the latest work, an empty form that showed a geometry error and broke an existing test.
- The allocation engine was attacked with an independent oracle. The audit found a search-cost problem, a dropped ledger and gaps in the checker. All were fixed.
- **Mutation checks** inject faults into the code and require the tests to fail: 11 of 11 for allocation and checker, 14 of 14 for geometry validation. One mutant survived the first time and exposed dead code, which was removed.
- Geometry checks use a Python/Shapely oracle to produce expected results independently of the TypeScript code. A backend test requires the committed corpus to equal a fresh run.

## Failures found and corrected (honest list)
1. A vertex-only containment test would have accepted a hole bridging an L's notch. The check now splits edges at intersections and tests midpoints.
2. A form-reset bug wiped a refused save's own error message (found from a screenshot of a stale-tab test).
3. An empty form showed a geometry alert and broke an existing test. Fixed, and a regression test added.
4. `toPayload` sent `plastic` where the engine accepts `plastic_sheet` (found while building the planner, fixed later with tests).
5. The one live call to an external model (below) came back truncated and unusable.

## Decisions and approvals that came from you (from the recorded conversation)
- Chose "competition-first": real checks, no fabricated claims.
- Approved pinning `google-genai` and a single capped live call (model `gemini-3.8-flash`, at most $0.10 and 3 calls, demo inventory only). **One call completed** on 2026-12-03 (about $0.031 estimated at assumed prices, not a bill). It stopped at the token limit and produced no proposal. A second live attempt on 2026-12-04 was reserved in the local usage ledger and recorded no response (`backend/tests/test_gemini_deadline.py`). Whether it reached the provider is not recorded.
- Approved each milestone in turn (allocation audit, Production Plan, real scrap geometry, small fixes, submission preparation), and required a stop and report after each.
- Required no git staging, commits, pushes, deployment or publication by the agent.
- Decided that sample proposals be labelled "written during development with the Kiro coding assistant".

## What was pre-existing and what was built in the period
See `PRE_EXISTING_WORK.md`. Short form: file timestamps show the repository starting on 2026-11-22. Whether anything came from before October 30 **[CONFIRM]**.

## [YOU WRITE] in your own words (for the form and for the Social Blitz post)
- Your favourite thing about Kiro and how it changed the way you approached development. One true, specific story (for example how the steering file stopped an unsupported claim, or what a hook caught). Do not paste text written by an AI: the Social Blitz judging looks for original thoughts.
- One example of something Kiro got wrong and you caught.
- Whether specs helped or slowed you compared with direct chat.
