#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
case "$(uname -s)" in
  Darwin)
    target="$script_dir/macos/install.sh"
    ;;
  Linux)
    target="$script_dir/linux/install.sh"
    ;;
  *)
    echo "Unsupported POSIX platform: $(uname -s). Use scripts/windows/install.ps1 on Windows." >&2
    exit 1
    ;;
esac

exec bash "$target" "$@"
