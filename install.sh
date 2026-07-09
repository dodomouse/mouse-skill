#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if command -v python3 >/dev/null 2>&1; then
  python3 "$script_dir/scripts/migrate_visible_skills.py" --apply
elif command -v python >/dev/null 2>&1; then
  python "$script_dir/scripts/migrate_visible_skills.py" --apply
else
  echo "Python 3 is required to run migrated visible skill guard." >&2
  exit 127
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
