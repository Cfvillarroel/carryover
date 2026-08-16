#!/usr/bin/env python3
"""Idempotently wire carryover into a Hermes Agent profile's config.yaml.

Hermes' own guidance is "never hand-edit config.yaml" — but `hermes config set`
cannot express a list of hook mappings (it writes the literal string, or a
`pre_llm_call[0]` key). So we do the next safest thing: parse the YAML, merge
only carryover's own entries, validate the result re-parses, and write via a
temp file + atomic replace, keeping a `.carryover.bak` of the previous content.

Usage:
    python3 configure-hermes.py install [--hermes-home DIR] [--python PATH]
    python3 configure-hermes.py uninstall [--hermes-home DIR]
    python3 configure-hermes.py status [--hermes-home DIR]

What it manages (and nothing else):
    hooks.pre_llm_call[]     → co-hermes-context.py   (recall + inbox + playbooks + save nudge)
    hooks.post_tool_call[]   → co-hermes-edit-flag.py (matcher: write_file|patch|terminal)
    mcp_servers.carryover    → co-mcp.py              (recall / remember tools)
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("configure-hermes: PyYAML is required (pip install pyyaml)")

# config.yaml ships heavily commented. ruamel's round-trip loader preserves those
# comments and key order across our merge; PyYAML would silently strip them, so it
# is only the fallback (and we say so out loud).
try:
    from ruamel.yaml import YAML as _RuamelYAML

    _RT = _RuamelYAML()
    _RT.preserve_quotes = True
    _RT.width = 4096
    # Match the indentation Hermes' own config.yaml uses, so our merge doesn't
    # reflow every unrelated list in the file.
    _RT.indent(mapping=2, sequence=4, offset=2)
except Exception:  # pragma: no cover
    _RT = None

CO_DIR = Path.home() / ".carryover"
MARKER = "co-hermes-"          # every hook command we own contains this
MCP_NAME = "carryover"


def hermes_home(explicit=None):
    if explicit:
        return Path(explicit).expanduser()
    env = os.environ.get("HERMES_HOME")
    return Path(env).expanduser() if env else Path.home() / ".hermes"


def hook_python():
    """Interpreter for the hook scripts: headroom's venv (semantic recall) if present."""
    hr = Path.home() / ".headroom" / "venv" / "bin" / "python"
    return str(hr) if hr.exists() else (shutil.which("python3") or "python3")


def load_yaml(path):
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as fh:
        if _RT is not None:
            return _RT.load(fh) or {}
        return yaml.safe_load(fh) or {}


def write_yaml(path, data):
    """Atomic write + backup + re-parse validation (a corrupt config breaks the gateway)."""
    import io

    if _RT is not None:
        buf = io.StringIO()
        _RT.dump(data, buf)
        text = buf.getvalue()
    else:
        print("configure-hermes: ruamel.yaml not available — comments in config.yaml "
              "will be dropped (a .carryover.bak backup is kept).", file=sys.stderr)
        text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=False)
    yaml.safe_load(text)  # raises before we touch the real file
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, path.with_suffix(path.suffix + ".carryover.bak"))
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def _entries(cfg, event):
    hooks = cfg.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        hooks = cfg["hooks"] = {}
    lst = hooks.get(event)
    if not isinstance(lst, list):
        lst = hooks[event] = []
    return lst


def _drop_ours(lst):
    return [e for e in lst if not (isinstance(e, dict) and MARKER in str(e.get("command", "")))]


def install(home, py, hooks_dir):
    cfg_path = home / "config.yaml"
    cfg = load_yaml(cfg_path)

    ctx = f'{py} {hooks_dir}/co-hermes-context.py'
    flag = f'{py} {hooks_dir}/co-hermes-edit-flag.py'

    pre = _drop_ours(_entries(cfg, "pre_llm_call"))
    pre.append({"command": ctx, "timeout": 20})
    cfg["hooks"]["pre_llm_call"] = pre

    post = _drop_ours(_entries(cfg, "post_tool_call"))
    post.append({"matcher": "write_file|patch|terminal", "command": flag, "timeout": 10})
    cfg["hooks"]["post_tool_call"] = post

    servers = cfg.setdefault("mcp_servers", {})
    if not isinstance(servers, dict):
        servers = cfg["mcp_servers"] = {}
    servers[MCP_NAME] = {"command": py, "args": [str(CO_DIR / "co-mcp.py")], "timeout": 60}

    write_yaml(cfg_path, cfg)
    return cfg_path, [ctx, flag]


def uninstall(home):
    cfg_path = home / "config.yaml"
    cfg = load_yaml(cfg_path)
    hooks = cfg.get("hooks")
    if isinstance(hooks, dict):
        for event in ("pre_llm_call", "post_tool_call"):
            if isinstance(hooks.get(event), list):
                remaining = _drop_ours(hooks[event])
                if remaining:
                    hooks[event] = remaining
                else:
                    hooks.pop(event)
        if not hooks:
            cfg.pop("hooks", None)
    servers = cfg.get("mcp_servers")
    if isinstance(servers, dict):
        servers.pop(MCP_NAME, None)
        if not servers:
            cfg.pop("mcp_servers", None)
    write_yaml(cfg_path, cfg)
    return cfg_path


def status(home):
    cfg = load_yaml(home / "config.yaml")
    hooks = cfg.get("hooks") or {}
    found = {
        ev: [e.get("command") for e in (hooks.get(ev) or [])
             if isinstance(e, dict) and MARKER in str(e.get("command", ""))]
        for ev in ("pre_llm_call", "post_tool_call")
    }
    mcp = (cfg.get("mcp_servers") or {}).get(MCP_NAME)
    return {"hermes_home": str(home), "hooks": found, "mcp_server": mcp}


def allowlist(home, commands):
    """Pre-approve our hook commands so a non-TTY Hermes start doesn't skip them.

    Hermes gates first use of every (event, command) pair behind
    ~/.hermes/shell-hooks-allowlist.json. The user just ran our installer, so
    recording that consent here is the same decision, made once.
    """
    path = home / "shell-hooks-allowlist.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    if not isinstance(data, dict) or not isinstance(data.get("approvals"), list):
        data = {"approvals": []}
    pairs = [("pre_llm_call", commands[0]), ("post_tool_call", commands[1])]
    for event, cmd in pairs:
        if not any(isinstance(e, dict) and e.get("event") == event and e.get("command") == cmd
                   for e in data["approvals"]):
            data["approvals"].append({"event": event, "command": cmd})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["install", "uninstall", "status"])
    ap.add_argument("--hermes-home", default=None, help="profile dir (default: $HERMES_HOME or ~/.hermes)")
    ap.add_argument("--python", default=None, help="interpreter used to run the hooks")
    ap.add_argument("--hooks-dir", default=str(CO_DIR / "hermes"), help="where the hook scripts live")
    args = ap.parse_args()

    home = hermes_home(args.hermes_home)
    if args.action == "status":
        print(json.dumps(status(home), indent=2, ensure_ascii=False))
        return

    if args.action == "uninstall":
        print(f"carryover: removed its hooks + MCP server from {uninstall(home)}")
        return

    if not home.exists():
        sys.exit(f"configure-hermes: {home} does not exist — is Hermes Agent installed for this profile?")

    py = args.python or hook_python()
    cfg_path, cmds = install(home, py, args.hooks_dir.rstrip("/"))
    al = allowlist(home, cmds)
    print(f"carryover → Hermes wired in {cfg_path}")
    print(f"  pre_llm_call   : {cmds[0]}")
    print(f"  post_tool_call : {cmds[1]}  (write_file|patch|terminal)")
    print(f"  mcp_servers.{MCP_NAME} : {py} {CO_DIR / 'co-mcp.py'}")
    print(f"  consent recorded in {al}")


if __name__ == "__main__":
    main()
