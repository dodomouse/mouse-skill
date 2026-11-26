#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Delegated scope contract: scope="user"; mode="link"; supports --scope,
# --scope=*, AISKILL_SKILLS_ROOT, codex-home, claude-home (CLAUDE_CONFIG_DIR), gemini-home (GEMINI_CLI_HOME), and repo mode.
# Repo-scope install is intentionally not automatic.
exec bash "$script_dir/../linux/install.sh" "$@"
