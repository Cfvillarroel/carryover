#!/usr/bin/env python3
"""Contract tests for Carryover's bundled Codex plugin."""
import json
import os
import pathlib
import subprocess
import tempfile


ROOT = pathlib.Path(__file__).resolve().parent.parent


def run(script, payload, *, env=None, args=()):
    proc_env = os.environ.copy()
    if env:
        proc_env.update(env)
    result = subprocess.run(
        ["bash", str(ROOT / script), *args],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
        env=proc_env,
        cwd=ROOT,
    )
    return result.stdout.strip()


manifest = json.loads((ROOT / ".codex-plugin/plugin.json").read_text())
assert manifest["name"] == "carryover"
assert manifest["version"] == "1.23.0"
assert "Lifecycle hooks" in manifest["interface"]["capabilities"]

hooks = json.loads((ROOT / "hooks/hooks.json").read_text())["hooks"]
assert hooks["SessionStart"][0]["matcher"] == "startup|resume"
assert hooks["PostToolUse"][0]["matcher"] == "apply_patch|Edit|Write"
for groups in hooks.values():
    for group in groups:
        for hook in group["hooks"]:
            command = hook["command"]
            if "hooks/" in command:
                assert "${PLUGIN_ROOT}" in command, command

# A SessionStart hook restores scoped Carryover knowledge as Codex developer
# context. It uses the same backend as the Claude integration.
with tempfile.TemporaryDirectory() as home:
    remote = subprocess.check_output(
        ["git", "remote", "get-url", "origin"], text=True, cwd=ROOT
    ).strip().rstrip("/").split("/")[-1].removesuffix(".git")
    seed = (
        "import asyncio, sys; "
        "sys.path.insert(0, sys.argv[1]); "
        "import co_store; "
        "asyncio.run(co_store.save(content='Codex recall fixture', uid='test', "
        "metadata={'repo': sys.argv[2]}))"
    )
    subprocess.run(
        ["python3", "-c", seed, str(ROOT / "claude/hooks"), remote],
        check=True,
        env={**os.environ, "HOME": home},
    )
    output = run(
        "hooks/carryover-recall.sh",
        {"cwd": str(ROOT)},
        env={"HOME": home, "PLUGIN_ROOT": str(ROOT)},
    )
    recalled = json.loads(output)["hookSpecificOutput"]
    assert recalled["hookEventName"] == "SessionStart"
    assert "Codex recall fixture" in recalled["additionalContext"]

# A Codex UserPromptSubmit hook must inject a selected playbook as additional
# developer context. This exercises the root-level plugin entry point as well.
with tempfile.TemporaryDirectory() as home:
    playbooks = pathlib.Path(home) / ".carryover/playbooks"
    playbooks.mkdir(parents=True)
    (playbooks / "focus.md").write_text("# Focus\n\nDo the focused work.\n")
    output = run(
        "hooks/co-playbook-hook.sh",
        {"prompt": "Please follow !focus now"},
        env={"HOME": home, "PLUGIN_ROOT": str(ROOT)},
    )
    injected = json.loads(output)["hookSpecificOutput"]
    assert injected["hookEventName"] == "UserPromptSubmit"
    assert "Do the focused work." in injected["additionalContext"]

# Codex's Stop event uses a continuation prompt. Carryover asks once after an
# edit and emits the documented decision:block contract rather than Claude-only
# output.
session_id = "carryover-codex-plugin-test"
flag = pathlib.Path("/tmp") / f"hr-changes-{session_id}.flag"
asked = pathlib.Path("/tmp") / f"hr-asked-{session_id}.flag"
flag.touch()
try:
    output = run(
        "hooks/mem-prompt.sh",
        {"session_id": session_id, "stop_hook_active": False},
        args=(str(ROOT),),
    )
    prompt = json.loads(output)
    assert prompt["decision"] == "block"
    assert "save this change to carryover memory" in prompt["reason"].lower()
finally:
    flag.unlink(missing_ok=True)
    asked.unlink(missing_ok=True)

# Codex supplies last_assistant_message directly to Stop hooks. Carryover uses
# it for handoff nudges instead of relying on the unstable transcript format.
with tempfile.TemporaryDirectory() as home:
    env = {"HOME": home, "CONDUCTOR_WORKSPACE_NAME": "london"}
    subprocess.run(
        ["python3", str(ROOT / "claude/hooks/co-mem"), "connect", "doha"],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, **env},
        cwd=ROOT,
    )
    output = run(
        "claude/hooks/co-stop-inbox.sh",
        {
            "cwd": str(ROOT),
            "stop_hook_active": False,
            "last_assistant_message": "The doha workspace should take this follow-up.",
        },
        env=env,
    )
    continuation = json.loads(output)
    assert continuation["decision"] == "block"
    assert "referenced connected workspace" in continuation["reason"].lower()

print("test_codex_plugin: all passed")
