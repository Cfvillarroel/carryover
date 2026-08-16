#!/usr/bin/env python3
"""carryover ↔ Hermes Agent — pre_llm_call context injector.

Hermes fires ONE `pre_llm_call` per turn (its equivalent of Claude Code's
SessionStart + UserPromptSubmit combined), pipes the hook payload on stdin and
reads a JSON object back on stdout. Everything carryover needs to inject rides
in this single subprocess:

  1. auto-recall  — on the first turn of a session: what carryover already knows
                    about the repo in `cwd` (its group) + a few `general` facts,
                    plus a pointer at the Obsidian vault for graph questions.
  2. inbox        — cross-workspace notes addressed to this workspace, every turn
                    (delivered once, pull-only, never interrupts).
  3. playbooks    — `!macro` expansion when the user's message names a playbook.
  4. save nudge   — after the agent edited files, remind it to offer saving the
                    knowledge with `mem-save`.

Fail-safe by contract: any problem exits 0 printing `{}` so the turn proceeds.
Never writes to stderr on the happy path; Hermes logs a warning otherwise.

stdin  (Hermes shell-hook wire format):
    {"hook_event_name": "pre_llm_call", "session_id": "...", "cwd": "...",
     "extra": {"user_message": "...", "is_first_turn": true, ...}}
stdout:
    {"context": "...markdown..."}   or   {}
"""
import json
import os
import re
import sys
from pathlib import Path

# co_store.py lives next to the carryover hooks; ~/.carryover/co_store.py is a
# symlink to it, and CARRYOVER_HOOKS may point at a checkout directly.
_CANDIDATES = [
    os.environ.get("CARRYOVER_HOOKS", ""),
    os.path.expanduser("~/.carryover"),
    str(Path(__file__).resolve().parent.parent.parent / "claude" / "hooks"),
]

MAX_CHARS = int(os.environ.get("CARRYOVER_HERMES_MAX_CHARS", "6000"))
FACT_CHARS = 180
RECALL_K = 12
GENERAL_K = 4


def _emit(context=None):
    sys.stdout.write(json.dumps({"context": context} if context else {}, ensure_ascii=False) + "\n")
    sys.exit(0)


def _load_store():
    for d in _CANDIDATES:
        if d and os.path.isfile(os.path.join(d, "co_store.py")):
            sys.path.insert(0, os.path.realpath(d))
            import co_store  # noqa: E402
            return co_store
    return None


def _repo_for(cwd):
    """Repo name from the git remote of `cwd` (same derivation the other hooks use)."""
    import subprocess
    try:
        url = subprocess.run(["git", "-C", cwd, "remote", "get-url", "origin"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        return ""
    return re.sub(r"\.git$", "", url.rstrip("/").rsplit("/", 1)[-1]) if url else ""


def _workspace(cwd):
    return os.environ.get("CONDUCTOR_WORKSPACE_NAME") or os.path.basename(os.path.abspath(cwd or "."))


def _recall_block(store, repo):
    picked, seen = [], set()
    try:
        rows = store.recall(query=None, repos=store.group_for(repo), k=RECALL_K) if repo else []
        rows += store.recall(query=None, repos={"general"}, k=GENERAL_K)
    except Exception:
        return None, []
    for m in rows:
        mid = m.get("id")
        if mid and mid not in seen:
            seen.add(mid)
            picked.append(m)
    if not picked:
        return None, []
    lines = ["# carryover — what you already know" + (f" about {repo}" if repo else "")]
    for m in picked:
        c = " ".join((m.get("content") or "").split())
        if not c:
            continue
        if len(c) > FACT_CHARS:
            c = c[:FACT_CHARS].rstrip() + "…"
        tag = "" if (m.get("metadata") or {}).get("repo", "general") == repo else " (general)"
        lines.append(f"- {c}{tag}")
    vault = os.environ.get("CARRYOVER_VAULT") or os.path.expanduser("~/Documents/carryover-vault")
    if os.path.isdir(vault):
        lines += [
            "",
            f"## carryover vault (graph) — {vault}",
            "- Structural questions (what links to X, hub entities, notes mentioning both X and Y) are not "
            "answerable from the flat facts above: grep `knowledge/*.md` (frontmatter id/repo/entities, aliases) "
            "and `entities/*.md` ([[backlinks]]) in that vault instead.",
        ]
    lines += [
        "",
        "_Save new durable knowledge with `mem-save \"…\"` (or `mem-save --json '<json>'` for facts + entities + "
        "relationships) — it lands in the same store every carryover tool reads._",
    ]
    return "\n".join(lines), picked


def _inbox_block(store, ws):
    try:
        msgs = store.inbox(who=ws, consume=True) if ws else []
    except Exception:
        return None
    if not msgs:
        return None
    lines = ["## 📬 messages for this workspace (left by other workspaces)"]
    for m in msgs:
        lines += store.render_msg_lines(m)
    lines.append("_(delivered once; run `co-inbox --all` to re-read them)_")
    if any((m.get("metadata") or {}).get("handover") for m in msgs):
        lines.append("**A ⚡HANDOVER is a task to execute now**, not just a note — act on it this turn.")
    try:
        store.log_activity("inbox", n=len(msgs))
    except Exception:
        pass
    return "\n".join(lines)


MODES = {
    "plan": "▶ MODE: PLAN — do NOT edit files or run mutating commands this turn; investigate and produce a plan/spec only.",
    "interrogate": "▶ MODE: INTERROGATE — ask ONE question at a time (offer a recommended answer), resolve each decision branch before the next, and do not implement yet.",
}


def _parse_playbook(text):
    mode, body = "", text.strip()
    if body.startswith("---"):
        lines = body.split("\n")
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                found = False
                for ln in lines[1:i]:
                    k, sep, v = ln.partition(":")
                    if sep and k.strip().lower() == "mode":
                        mode, found = v.strip().lower(), True
                if found:
                    body = "\n".join(lines[i + 1:]).strip()
                break
    return mode, body


def _playbook_block(prompt):
    if not prompt:
        return None
    dirs = [os.path.expanduser("~/.carryover/playbooks")]
    out, names = [], []
    for m in re.finditer(r"(?<![\w/!])!([a-zA-Z][\w-]*)", prompt):
        n = m.group(1).lower()
        if n not in names:
            names.append(n)
    for n in names:
        for d in dirs:
            p = os.path.join(d, n + ".md")
            if os.path.isfile(p):
                try:
                    mode, body = _parse_playbook(open(p, encoding="utf-8").read())
                except Exception:
                    break
                hdr = f"## ▶ Playbook: !{n}\n"
                if mode in MODES:
                    hdr += MODES[mode] + "\n"
                out.append(f"{hdr}The user invoked the `!{n}` playbook. Follow this procedure for this task:\n\n{body}")
                break
    return "\n\n---\n\n".join(out) or None


def _safe_sid(session_id):
    """Filename-safe form of an opaque session id (must match co-hermes-edit-flag.py)."""
    return "".join(ch for ch in (session_id or "") if ch.isalnum() or ch in "-_")[:80]


def _save_nudge(session_id):
    """Files were edited earlier in this session → ask once about persisting the knowledge."""
    sid = _safe_sid(session_id)
    if not sid:
        return None
    import tempfile
    tmp = Path(tempfile.gettempdir())
    flag = tmp / f"carryover-changes-{sid}.flag"
    asked = tmp / f"carryover-asked-{sid}.flag"
    if not flag.exists() or asked.exists():
        return None
    try:
        asked.touch()
        flag.unlink()
    except OSError:
        return None
    return (
        "## 💾 carryover — save what mattered\n"
        "Files were edited earlier in this session. Before you finish this turn, ask the user (briefly) whether to "
        "save the durable knowledge to carryover. If they agree, run:\n"
        "`mem-save --json '{\"content\":\"1-line summary\",\"facts\":[\"atomic self-contained facts\"],"
        "\"entities\":[{\"entity\":\"X\",\"type\":\"project|tech|person|concept\"}],"
        "\"relationships\":[{\"source\":\"X\",\"relationship\":\"uses\",\"destination\":\"Y\"}],"
        "\"category\":\"area\",\"tags\":[\"…\"],\"importance\":0.7}'`\n"
        "Ask only once per session."
    )


def main():
    payload = {}
    try:
        payload = json.load(sys.stdin)
    except Exception:
        _emit()
    if not isinstance(payload, dict):
        _emit()

    extra = payload.get("extra") or {}
    cwd = payload.get("cwd") or os.getcwd()
    session_id = payload.get("session_id") or ""
    prompt = extra.get("user_message") or ""
    first_turn = bool(extra.get("is_first_turn"))

    store = _load_store()
    blocks, picked = [], []

    if store is not None:
        repo = _repo_for(cwd)
        if first_turn:
            block, picked = _recall_block(store, repo)
            if block:
                blocks.append(block)
        inbox = _inbox_block(store, _workspace(cwd))
        if inbox:
            blocks.append(inbox)

    pb = _playbook_block(prompt)
    if pb:
        blocks.append(pb)
    nudge = _save_nudge(session_id)
    if nudge:
        blocks.append(nudge)

    if not blocks:
        _emit()

    out = "\n\n".join(blocks)
    if len(out) > MAX_CHARS:
        out = out[:MAX_CHARS].rstrip() + "\n…(truncated)"

    if store is not None and picked:
        try:  # auto-recall counts as use (the ♻ badge in co-dash)
            store.touch([m.get("id") for m in picked if m.get("id")])
            store.log_activity("recall", repo=_repo_for(cwd) or "general", n=len(picked), chars=len(out))
        except Exception:
            pass
    _emit(out)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        _emit()
