#!/usr/bin/env python3
"""carryover ↔ Hermes Agent — post_tool_call edit tracker.

Hermes fires `post_tool_call` after every tool. Matched (via the hook's
`matcher` regex) against the file-mutating tools, this drops a per-session flag
that `co-hermes-context.py` reads on a later turn to raise the
save-what-mattered prompt exactly once.

Deliberately trivial: no store access, no imports beyond stdlib, always exits 0
printing `{}` so it can never interfere with a tool result.
"""
import json
import sys
import tempfile
from pathlib import Path


def main():
    try:
        payload = json.load(sys.stdin)
        sid = (payload.get("session_id") or "").strip()
    except Exception:
        sid = ""
    if sid:
        # Path-safe: session ids are opaque, keep only filename-safe characters.
        safe = "".join(ch for ch in sid if ch.isalnum() or ch in "-_")[:80]
        if safe:
            try:
                (Path(tempfile.gettempdir()) / f"carryover-changes-{safe}.flag").touch()
            except OSError:
                pass
    sys.stdout.write("{}\n")


if __name__ == "__main__":
    main()
