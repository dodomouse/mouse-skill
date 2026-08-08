#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
case "$(uname -s)" in
  Darwin)
    bash "$script_dir/macos/self-test.sh" "$@"
    ;;
  Linux)
    bash "$script_dir/linux/self-test.sh" "$@"
    ;;
  *)
    echo "SKIP: use scripts/windows/self-test.ps1 on Windows"
    exit 0
    ;;
esac
python3 "$script_dir/chrome_conservative_gate_selftest.py"
