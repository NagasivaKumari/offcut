"""
Ask the configured provider for product concepts for an inventory, then verify them with Offcut's deterministic pipeline.

DEFAULT IS A DRY RUN: it builds the exact request, prints its size, hash and worst-case cost, and sends NOTHING.
A live call needs ALL of:
  - OFFCUT_AI_ENABLED=1 and every OFFCUT_AI_* setting plus GEMINI_API_KEY in the environment (see backend/offcut/ai_discovery.py);
  - --live --approved-ceiling-usd X, where X is the amount the owner approved. The call is refused unless the worst-case cost
    of THIS request is at most X, and X is at most OFFCUT_AI_BUDGET_USD.

Usage (repository root):
  python scripts/ai_discover.py --inventory prototype/pen-brush-divider/inventory.json             # dry run
  python scripts/ai_discover.py --inventory inv.json --live --approved-ceiling-usd 0.05           # one real call

Free-only router (discover-v2, one concept; Gemini primary, Groq fallback; see backend/offcut/ai_providers.py):
  python scripts/ai_discover.py --router --inventory submission/demo/demo-L-inventory.json                  # dry run
  python scripts/ai_discover.py --router --inventory submission/demo/demo-L-inventory.json --live --approve <full approval sha256>
A router run writes ``<out-dir>/<UTC time>-<request hash>.router.json`` whatever the outcome, with every attempt.

Output of a live call: ``<out-dir>/<UTC time>-<request hash>.json`` with the provenance record, every concept, and for each concept
the stage the deterministic pipeline gave it. Nothing is written for a dry run. The key is never printed or written.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "fabrication")]

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gemini_transport import gemini_transport                         # noqa: E402
from offcut import ai_discovery as AI                                # noqa: E402
from offcut.api import _detail                                       # noqa: E402
from offcut.models import MaterialIn, PlanSettings                    # noqa: E402
from offcut.proposal_eval import ProposalContext, evaluate_one        # noqa: E402


def load_inventory(path: Path) -> list:
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw if isinstance(raw, list) else [raw]
    return [MaterialIn.model_validate(x) for x in items]


def verify_concepts(concepts: list, materials: list) -> list:
    ctx = ProposalContext(materials, PlanSettings(), None)
    out = []
    for i, c in enumerate(concepts):
        ev = evaluate_one(i, c["proposal"], ctx, _detail)
        err = next((f for f in ev["findings"] if f["severity"] == "error"), None)
        out.append({**c, "verification": {
            "status": ev["status"], "stage": ev["verification"]["stage"], "label": ev["verification"]["label"],
            "design_id": ev.get("design_id"), "failed_at": ev.get("failed_at"),
            "first_error": {"check": err["check"], "code": err["code"], "message": err["message"][:300]} if err else None,
            "not_checked": ev.get("not_checked", [])}})
    return out


def router_main(args) -> int:
    """discover-v2 through the free-only router (Gemini primary, Groq fallback). Dry run unless --live --approve <hash>,
    where <hash> is the full approval sha256 the dry run printed for this exact request and routing."""
    import os
    from datetime import datetime, timezone
    from offcut import ai_providers as R
    try:
        materials = load_inventory(args.inventory)
        cfg = R.RouterConfig.from_env(os.environ)
        req = AI.build_request_v2(materials)
    except AI.AiDiscoveryError as e:
        print(f"refused: {e.code}: {e.message}")
        return 2
    policy = R.FreeOnlyPolicy(R.load_registry(), datetime.now(timezone.utc).date())
    transports = {}
    if args.live:
        from gemini_transport import gemini_router_transport
        from groq_transport import groq_router_transport
        transports = {"gemini": gemini_router_transport, "groq": groq_router_transport}
    providers = R.build_providers(cfg, policy, transports)
    ledger = R.FileUsageLedger()
    approval = R.approval_hash(req, providers, cfg.max_attempts)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    print(f"prompt {req.prompt_version}, request sha256 {AI.request_hash_v2(req)}")
    print(f"schema sha256 {hashlib.sha256(json.dumps(req.response_schema, sort_keys=True).encode('utf-8')).hexdigest()}, "
          f"{len(json.dumps(req.response_schema))} characters")
    print(f"inventory ids {list(req.inventory_ids)}, stock classes {list(req.stock_class_ids)}")
    print(f"estimated input tokens {AI.estimate_tokens_in_v2(req)} (characters / 3)")
    print(f"route: primary {cfg.primary}, fallback {cfg.fallback or 'none'}, max attempts {cfg.max_attempts}, timeout {cfg.timeout_s:g} s, "
          f"daily limit {cfg.daily_request_limit} (calls reserved today {ledger.calls_on(today)}, ledger {ledger.path})")
    for p in providers:
        print(f"  {p.provider_name}: model {p.model_id}, key {'set' if p.api_key else 'missing'}, output cap sent {p.output_cap(req)}, "
              f"{p.reasoning_setting()}")
        print(f"    free tier: {p.eligibility.code}: {p.eligibility.reason}")
        if p.eligibility.evidence:
            print(f"      evidence checked {p.eligibility.evidence.checked_utc}, expires {p.eligibility.evidence.expires_utc}")
            for u in p.eligibility.evidence.sources:
                print(f"      evidence: {u}")
    callable_ = [p for p in providers if p.is_free_tier_attested]
    print(f"cost: {R.COST_STATUS}" if callable_
          else "no provider may be called: none has current free-tier evidence and an owner attestation, so no request will be made")
    print(f"APPROVAL sha256 (binds the request, provider order, models, output caps, reasoning, attempts and timeout):\n  {approval}")
    if args.show_prompt:
        print("\n--- system ---\n" + req.system + "\n--- user ---\n" + req.user)
    if not args.live:
        print("dry run: nothing was sent.")
        return 0
    try:
        R.check_approval(args.approve, approval)
    except AI.AiDiscoveryError as e:
        print(f"refused: {e.code}: {e.message}")
        return 2
    router = R.ProviderRouter(providers, cfg.max_attempts, cfg.daily_request_limit, ledger)
    ctx = ProposalContext(materials, PlanSettings(), None)

    def verify(proposal: dict) -> dict:
        ev = evaluate_one(0, proposal, ctx, _detail)
        err = next((f for f in ev["findings"] if f["severity"] == "error"), None)
        return {"status": ev["status"], "stage": ev["verification"]["stage"], "label": ev["verification"]["label"],
                "design_id": ev.get("design_id"), "failed_at": ev.get("failed_at"),
                "first_error": {"check": err["check"], "code": err["code"], "message": err["message"][:300]} if err else None,
                "not_checked": ev.get("not_checked", [])}

    result = router.run(req, verify, args.approve)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    path = args.out_dir / f"{result['started_utc'].replace(':', '-')}-{result['request_sha256'][:12]}.router.json"
    path.write_text(json.dumps(R.router_record_document(result, materials, req), indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8", newline="\n")
    for a in result["attempts"]:
        print(f"  attempt {a['provider']} {a['model']}: {a['status']}"
              + (f", {a.get('error_kind')}" if a.get("error_kind") else "")
              + (f", usage {a['usage']}, {a['latency_ms']} ms, finish {a['finish_reason']}" if a["status"] == "replied" else ""))
    print(f"outcome {result['outcome']}" + (f": {result['rejection']}" if result["rejection"] else ""))
    if result["verification"]:
        v = result["verification"]
        print(f"verification: {v['label']} ({v['status']}, stage {v['stage']})")
    print("wrote", path)
    return 0 if result["outcome"] == "VERIFIED" else 1

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--router", action="store_true", help="discover-v2 through the free-only router (Gemini, then Groq)")
    ap.add_argument("--approve", default=None, help="router mode: the full 64-character approval sha256 the dry run printed (no prefixes)")
    ap.add_argument("--inventory", required=True, type=Path, help="JSON file: one material record or a list of them")
    ap.add_argument("--live", action="store_true", help="make the real provider call (otherwise a dry run)")
    ap.add_argument("--approved-ceiling-usd", type=float, default=None, help="the spend the owner approved for this call")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "submission" / "ai-runs")
    ap.add_argument("--show-prompt", action="store_true", help="print the full system and user prompt")
    args = ap.parse_args()
    if args.router:
        return router_main(args)
    try:
        materials = load_inventory(args.inventory)
        cfg = AI.AiConfig.from_env()
        req = AI.build_request(materials, cfg)
    except AI.AiDiscoveryError as e:
        print(f"refused: {e.code}: {e.message}")
        return 2
    worst = AI.worst_case_cost(req, cfg)
    print(f"provider {AI.PROVIDER}, model {cfg.model}, prompt {AI.PROMPT_VERSION}")
    print(f"request sha256 {AI.request_hash(req)}")
    print(f"estimated input tokens {AI.estimate_tokens_in(req)}, output cap {req.max_output_tokens}")
    print(f"configured prices per million tokens: in ${cfg.price_in_per_m}, out ${cfg.price_out_per_m}")
    print(f"WORST-CASE cost of this one call: ${worst:.4f}   (budget ${cfg.budget_usd}, max calls {cfg.max_calls})")
    if args.show_prompt:
        print("\n--- system ---\n" + req.system + "\n--- user ---\n" + req.user)
    if not args.live:
        print("dry run: nothing was sent.")
        return 0
    if args.approved_ceiling_usd is None or args.approved_ceiling_usd <= 0:
        print("refused: --live needs --approved-ceiling-usd with the amount the owner approved.")
        return 2
    if args.approved_ceiling_usd > cfg.budget_usd or worst > args.approved_ceiling_usd:
        print(f"refused: worst case ${worst:.4f} or the budget ${cfg.budget_usd} exceeds the approved ceiling ${args.approved_ceiling_usd}.")
        return 2
    try:
        result = AI.discover(materials, cfg, AI.Spend(), gemini_transport)
    except AI.AiDiscoveryError as e:
        print(f"failed: {e.code}: {e.message}")
        return 1
    record = result["record"]
    print(f"call done: {record['usage']}, estimated cost ${record['estimated_cost_usd']}")
    if result["rejection"]:
        print("reply NOT used:", result["rejection"]["message"])
    args.out_dir.mkdir(parents=True, exist_ok=True)
    raw_path = args.out_dir / f"{record['requested_utc'].replace(':', '-')}-{record['request_sha256'][:12]}.raw.json"
    raw_path.write_text(json.dumps({"record": record, "request": result["request"], "response_text": result["response_text"]},
                                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")   # saved before anything can fail
    print("raw request and response saved:", raw_path)
    checked = verify_concepts(result["concepts"], materials)
    for c in checked:
        v = c["verification"]
        print(f"  {c['title']}: {v['label']} ({v['status']})" + (f"; {v['first_error']['check']} {v['first_error']['code']}" if v["first_error"] else ""))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    stamp = record["requested_utc"].replace(":", "-")
    path = args.out_dir / f"{stamp}-{record['request_sha256'][:12]}.json"
    path.write_text(json.dumps({"record": record, "inventory": [m.model_dump(mode="json") for m in materials],
                                "request": result["request"], "response_text": result["response_text"],
                                "rejection": result["rejection"], "concepts": checked,
                                "label": "recorded, not live: the response of one real call, replayed"},
                               indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print("wrote", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
