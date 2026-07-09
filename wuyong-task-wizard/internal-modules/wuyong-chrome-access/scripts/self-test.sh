#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
case "$(uname -s)" in
  Darwin)
    exec bash "$script_dir/macos/self-test.sh" "$@"
    ;;
  Linux)
    exec bash "$script_dir/linux/self-test.sh" "$@"
    ;;
  *)
    echo "SKIP: use scripts/windows/self-test.ps1 on Windows"
    exit 0
    ;;
esac
