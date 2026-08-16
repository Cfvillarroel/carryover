#!/usr/bin/env python3
"""Contract tests for Carryover's Hermes Agent integration.

Exercises the real hook scripts against Hermes' documented shell-hook wire
format, and configure-hermes.py against a throwaway HERMES_HOME.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOOKS = ROOT / "hermes" / "hooks"
CONFIGURE = ROOT / "hermes" / "configure-hermes.py"


def run_hook(script, payload, *, env=None):
    """Fire a hook the way Hermes does: JSON on stdin, JSON on stdout."""
    proc_env = os.environ.copy()
    proc_env.update(env or {})
    result = subprocess.run(
        [sys.executable, str(HOOKS / script)],
        input=json.dumps(payload), text=True, capture_output=True,
        check=True, env=proc_env, cwd=ROOT,
    )
    return json.loads(result.stdout)


def tmpname(session_id, kind):
    return pathlib.Path(tempfile.gettempdir()) / f"carryover-{kind}-{session_id}.flag"


# ── every hook is fail-safe: garbage in, `{}` out, exit 0 ────────────────────
for script in ("co-hermes-context.py", "co-hermes-edit-flag.py"):
    for bad in ("not json", "", "[]", "null"):
        proc = subprocess.run(
            [sys.executable, str(HOOKS / script)],
            input=bad, text=True, capture_output=True, cwd=ROOT,
        )
        assert proc.returncode == 0, (script, bad, proc.stderr)
        assert json.loads(proc.stdout) == {}, (script, bad, proc.stdout)

# ── first turn injects scoped recall from the shared store ──────────────────
with tempfile.TemporaryDirectory() as home:
    remote = subprocess.check_output(
        ["git", "remote", "get-url", "origin"], text=True, cwd=ROOT,
    ).strip().rstrip("/").split("/")[-1].removesuffix(".git")
    seed = (
        "import asyncio, sys; sys.path.insert(0, sys.argv[1]); import co_store; "
        "asyncio.run(co_store.save(content='Hermes recall fixture', uid='test', "
        "metadata={'repo': sys.argv[2]}))"
    )
    subprocess.run(
        [sys.executable, "-c", seed, str(ROOT / "claude/hooks"), remote],
        check=True, env={**os.environ, "HOME": home},
    )
    out = run_hook(
        "co-hermes-context.py",
        {"hook_event_name": "pre_llm_call", "session_id": "t1", "cwd": str(ROOT),
         "extra": {"user_message": "hola", "is_first_turn": True}},
        env={"HOME": home},
    )
    assert "Hermes recall fixture" in out["context"], out

    # a later turn in the same session must NOT re-inject the recall block
    out2 = run_hook(
        "co-hermes-context.py",
        {"hook_event_name": "pre_llm_call", "session_id": "t1", "cwd": str(ROOT),
         "extra": {"user_message": "seguimos", "is_first_turn": False}},
        env={"HOME": home},
    )
    assert "Hermes recall fixture" not in out2.get("context", ""), out2

# ── playbook macros expand from ~/.carryover/playbooks ──────────────────────
with tempfile.TemporaryDirectory() as home:
    pb = pathlib.Path(home) / ".carryover/playbooks"
    pb.mkdir(parents=True)
    (pb / "focus.md").write_text("---\nmode: plan\n---\n# Focus\n\nDo the focused work.\n")
    out = run_hook(
        "co-hermes-context.py",
        {"hook_event_name": "pre_llm_call", "session_id": "t2", "cwd": str(ROOT),
         "extra": {"user_message": "please !focus now", "is_first_turn": False}},
        env={"HOME": home},
    )
    assert "Do the focused work." in out["context"], out
    assert "MODE: PLAN" in out["context"], out

# ── edit flag → save nudge, exactly once per session ────────────────────────
session = "carryover-hermes-plugin-test"
for kind in ("changes", "asked"):
    tmpname(session, kind).unlink(missing_ok=True)
try:
    assert run_hook("co-hermes-edit-flag.py",
                    {"hook_event_name": "post_tool_call", "tool_name": "write_file",
                     "session_id": session, "cwd": str(ROOT), "extra": {}}) == {}
    assert tmpname(session, "changes").exists(), "edit flag not written"

    with tempfile.TemporaryDirectory() as home:
        first = run_hook(
            "co-hermes-context.py",
            {"hook_event_name": "pre_llm_call", "session_id": session, "cwd": str(ROOT),
             "extra": {"user_message": "listo", "is_first_turn": False}},
            env={"HOME": home},
        )
        assert "mem-save" in first["context"], first
        second = run_hook(
            "co-hermes-context.py",
            {"hook_event_name": "pre_llm_call", "session_id": session, "cwd": str(ROOT),
             "extra": {"user_message": "y ahora", "is_first_turn": False}},
            env={"HOME": home},
        )
        assert second == {}, ("save nudge repeated", second)
finally:
    for kind in ("changes", "asked"):
        tmpname(session, kind).unlink(missing_ok=True)

# ── configure-hermes.py: install is idempotent, uninstall is surgical ───────
with tempfile.TemporaryDirectory() as fake_home:
    hermes_home = pathlib.Path(fake_home) / ".hermes"
    hermes_home.mkdir(parents=True)
    config = hermes_home / "config.yaml"
    # a pre-existing config with a foreign hook + a foreign MCP server
    config.write_text(
        "model:\n  default: some-model\n"
        "hooks:\n  pre_llm_call:\n    - command: /opt/other/hook.sh\n"
        "mcp_servers:\n  other:\n    command: npx\n    args:\n      - other-server\n"
    )

    def configure(action):
        return subprocess.run(
            [sys.executable, str(CONFIGURE), action, "--hermes-home", str(hermes_home),
             "--python", "/usr/bin/python3", "--hooks-dir", "/tmp/co-hooks"],
            capture_output=True, text=True, check=True,
        ).stdout

    configure("install")
    after_first = config.read_text()
    configure("install")
    assert config.read_text() == after_first, "install is not idempotent"

    state = json.loads(subprocess.run(
        [sys.executable, str(CONFIGURE), "status", "--hermes-home", str(hermes_home)],
        capture_output=True, text=True, check=True,
    ).stdout)
    assert len(state["hooks"]["pre_llm_call"]) == 1, state
    assert len(state["hooks"]["post_tool_call"]) == 1, state
    assert state["mcp_server"]["args"] == [str(pathlib.Path.home() / ".carryover/co-mcp.py")], state

    # consent was recorded for both hook commands
    allow = json.loads((hermes_home / "shell-hooks-allowlist.json").read_text())
    events = {a["event"] for a in allow["approvals"]}
    assert events == {"pre_llm_call", "post_tool_call"}, allow

    configure("uninstall")
    final = config.read_text()
    assert "co-hermes-" not in final, final
    assert "/opt/other/hook.sh" in final, "uninstall clobbered a foreign hook"
    assert "other-server" in final, "uninstall clobbered a foreign MCP server"
    assert "some-model" in final, "uninstall clobbered unrelated config"

# ── the skill Hermes loads is present and well-formed ───────────────────────
skill = (ROOT / "hermes/skill/SKILL.md").read_text()
assert skill.startswith("---\n"), "SKILL.md needs YAML frontmatter"
assert "\nname: carryover\n" in skill, "SKILL.md must declare name: carryover"
assert "description:" in skill.split("---")[1], "SKILL.md needs a description"

print("hermes plugin contract tests: ok")
