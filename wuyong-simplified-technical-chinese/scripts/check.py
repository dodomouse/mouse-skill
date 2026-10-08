#!/usr/bin/env python3
"""Run the pinned STC checker read-only, retaining the caller's working directory."""
from pathlib import Path
import runpy
import sys


def main() -> int:
    if sys.version_info < (3, 9):
        print("STC requires Python 3.9 or newer.", file=sys.stderr)
        return 2
    checker = Path(__file__).resolve().parent / "vendor" / "tools" / "check.py"
    if not checker.is_file():
        print(f"Missing pinned STC checker: {checker}", file=sys.stderr)
        return 2
    # The upstream module owns argument parsing, vocabulary resolution, and findings.
    # No chdir: all user-supplied relative input and --vocab paths retain their meaning.
    sys.dont_write_bytecode = True
    sys.argv[0] = str(checker)
    try:
        runpy.run_path(str(checker), run_name="__main__")
    except (OSError, UnicodeError) as exc:
        print(f"STC input error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
