#!/usr/bin/env bash
# Codex plugin entry point for the canonical playbook hook. Codex supplies
# PLUGIN_ROOT; expose it through the Claude compatibility variable expected by
# the shared implementation, then delegate without duplicating its logic.
set -euo pipefail

ROOT="${PLUGIN_ROOT:-${CLAUDE_PLUGIN_ROOT:-}}"
if [ -z "$ROOT" ]; then
  ROOT="$(cd "$(dirname "$0")/.." && pwd)"
fi
export CLAUDE_PLUGIN_ROOT="$ROOT"
exec bash "$ROOT/claude/hooks/co-playbook-hook.sh"
