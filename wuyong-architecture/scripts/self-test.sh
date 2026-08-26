#!/usr/bin/env bash
set -euo pipefail

skill_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*)
    if command -v py >/dev/null 2>&1; then
      exec py -3 -X utf8 -B \
        "$skill_dir/selftests/platform_validation_selftest.py.source" \
        --expected-platform windows
    fi
    echo "py -3 is required for Architecture validation under a Windows shell." >&2
    exit 2
    ;;
  Linux*) expected_platform="linux" ;;
  Darwin*) expected_platform="macos" ;;
  *)
    echo "Unsupported platform for Architecture validation: $(uname -s)" >&2
    exit 2
    ;;
esac
exec python3 -X utf8 -B \
  "$skill_dir/selftests/platform_validation_selftest.py.source" \
  --expected-platform "$expected_platform"
