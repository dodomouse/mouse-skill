#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Delegates to the shared POSIX installer, which removes an existing same-name
# install before copy: rm -rf "$dest_dir"
# Delegated scope contract: scope="user"; mode="link"; supports --scope,
# --scope=*, AISKILL_SKILLS_ROOT, codex-home, and repo mode.
# Repo-scope install is intentionally not automatic.
exec bash "$script_dir/../linux/install.sh" "$@"
