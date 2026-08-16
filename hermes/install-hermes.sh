#!/usr/bin/env bash
# Wire carryover into Hermes Agent (https://hermes-agent.nousresearch.com).
#
#   bash ~/carryover/hermes/install-hermes.sh            # install into the default profile
#   bash ~/carryover/hermes/install-hermes.sh --profile work
#   bash ~/carryover/hermes/install-hermes.sh --status
#   bash ~/carryover/hermes/install-hermes.sh --uninstall
#
# Idempotent: re-running replaces carryover's own entries and leaves every other
# hook, MCP server and comment in config.yaml untouched. Requires carryover to be
# installed first (bash install.sh) so ~/.carryover exists.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
CO_DIR="$HOME/.carryover"
ACTION=install
PROFILE=""

while [ $# -gt 0 ]; do
  case "$1" in
    --status)    ACTION=status;;
    --uninstall) ACTION=uninstall;;
    --profile)   PROFILE="${2:-}"; shift;;
    -h|--help)   sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0;;
    *) echo "unknown flag: $1" >&2; exit 1;;
  esac
  shift
done

if [ -n "$PROFILE" ]; then
  HERMES_HOME_DIR="$HOME/.hermes/profiles/$PROFILE"
else
  HERMES_HOME_DIR="${HERMES_HOME:-$HOME/.hermes}"
fi

# The interpreter Hermes will run our hooks with: headroom's venv gives semantic
# recall; system python3 falls back to the built-in keyword store.
PY="$HOME/.headroom/venv/bin/python"; [ -x "$PY" ] || PY="$(command -v python3 || true)"
[ -n "$PY" ] || { echo "install-hermes: python3 not found" >&2; exit 1; }

# configure-hermes.py needs PyYAML; Hermes' own venv always has it (plus ruamel,
# which preserves the comments in config.yaml), so prefer that interpreter.
CFG_PY="$PY"
for c in "$HOME/.hermes/hermes-agent/venv/bin/python" "$HOME/.hermes/hermes-agent/.venv/bin/python"; do
  [ -x "$c" ] && { CFG_PY="$c"; break; }
done

if [ "$ACTION" = status ]; then
  exec "$CFG_PY" "$REPO/hermes/configure-hermes.py" status --hermes-home "$HERMES_HOME_DIR"
fi

if [ "$ACTION" = uninstall ]; then
  "$CFG_PY" "$REPO/hermes/configure-hermes.py" uninstall --hermes-home "$HERMES_HOME_DIR"
  rm -f "$HERMES_HOME_DIR/skills/carryover/SKILL.md"
  rmdir "$HERMES_HOME_DIR/skills/carryover" 2>/dev/null || true
  rm -rf "$CO_DIR/hermes"
  echo "carryover: unwired from Hermes ($HERMES_HOME_DIR). ~/.carryover and your memories are untouched."
  exit 0
fi

[ -d "$CO_DIR" ] || { echo "install-hermes: $CO_DIR missing — run 'bash $REPO/install.sh' first." >&2; exit 1; }
[ -d "$HERMES_HOME_DIR" ] || { echo "install-hermes: $HERMES_HOME_DIR missing — is Hermes Agent installed${PROFILE:+ for profile '$PROFILE'}?" >&2; exit 1; }

echo "==> 1/3 hook scripts → $CO_DIR/hermes (symlinks into the repo)"
mkdir -p "$CO_DIR/hermes"
for h in "$REPO"/hermes/hooks/*.py; do
  ln -sf "$h" "$CO_DIR/hermes/$(basename "$h")"
done
# co-mcp.py / co_store.py are linked by the main installer; make sure they're there
[ -e "$CO_DIR/co-mcp.py" ] || ln -sf "$REPO/claude/hooks/co-mcp.py" "$CO_DIR/co-mcp.py"
[ -e "$CO_DIR/co_store.py" ] || ln -sf "$REPO/claude/hooks/co_store.py" "$CO_DIR/co_store.py"

echo "==> 2/3 skill → $HERMES_HOME_DIR/skills/carryover"
mkdir -p "$HERMES_HOME_DIR/skills/carryover"
ln -sf "$REPO/hermes/skill/SKILL.md" "$HERMES_HOME_DIR/skills/carryover/SKILL.md"

echo "==> 3/3 config.yaml (hooks + MCP server)"
"$CFG_PY" "$REPO/hermes/configure-hermes.py" install \
  --hermes-home "$HERMES_HOME_DIR" --python "$PY" --hooks-dir "$CO_DIR/hermes"

cat <<EOF

Done. Restart Hermes (hooks and MCP servers are read at startup).

Verify:
  hermes hooks list
  hermes hooks test pre_llm_call
  hermes mcp test carryover
EOF
