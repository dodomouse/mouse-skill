#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
install_scope="user"
external_dependency_mode="ensure"
scan_args=("$@")
for ((i = 0; i < ${#scan_args[@]}; i++)); do
  case "${scan_args[$i]}" in
    --scope)
      if ((i + 1 >= ${#scan_args[@]})); then
        echo "--scope requires user, codex-home, or repo" >&2
        exit 2
      fi
      install_scope="${scan_args[$((i + 1))]}"
      i=$((i + 1))
      ;;
    --check-external-dependencies)
      external_dependency_mode="check"
      ;;
    --check-superpowers)
      external_dependency_mode="check"
      ;;
    --plan-external-dependencies|--dry-run-external-dependencies)
      external_dependency_mode="plan"
      ;;
    --plan-superpowers-install)
      external_dependency_mode="plan"
      ;;
  esac
done

case "$install_scope" in
  user|codex-home|repo)
    ;;
  *)
    echo "Unsupported --scope: $install_scope" >&2
    exit 2
    ;;
esac

if [[ "$external_dependency_mode" == "ensure" && "$install_scope" != "repo" ]]; then
  if command -v python3 >/dev/null 2>&1; then
    python3 "$script_dir/scripts/migrate_visible_skills.py" --apply
  elif command -v python >/dev/null 2>&1; then
    python "$script_dir/scripts/migrate_visible_skills.py" --apply
  else
    echo "Python 3 is required to run migrated visible skill guard." >&2
    exit 127
  fi
fi

case "$(uname -s)" in
  Darwin)
    target="$script_dir/platform/macos/install.sh"
    ;;
  Linux)
    target="$script_dir/platform/linux/install.sh"
    ;;
  *)
    echo "Unsupported POSIX platform: $(uname -s). Use platform/windows/install.ps1 on Windows." >&2
    exit 1
    ;;
esac

exec bash "$target" "$@"
