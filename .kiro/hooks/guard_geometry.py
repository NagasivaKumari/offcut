"""PreToolUse guard: ask before any tool call that touches protected geometry files.

Reads the hook JSON from stdin and searches it for protected paths. It
prints an "ask" decision so the user confirms the edit. It never blocks
outright and never fails the tool call if the input cannot be parsed.
"""
import json
import sys

PROTECTED = (
    "fabrication/parts.py",
    "fabrication/test_parts.py",
    "fabrication/test_integration.py",
    "geometry_check/test_geometry.py",
)

raw = sys.stdin.read().replace("\\\\", "/").replace("\\", "/")
hit = next((p for p in PROTECTED if p in raw), None)
if hit:
    print(json.dumps({
        "hookSpecificOutput": {
            "permissionDecision": "ask",
            "permissionDecisionReason": (
                f"{hit} is source-of-truth geometry or a protected test. "
                "Confirm this change is intended."
            ),
        }
    }))
sys.exit(0)
