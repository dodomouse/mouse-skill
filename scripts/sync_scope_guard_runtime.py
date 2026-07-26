#!/usr/bin/env python3
"""Materialize or verify Runtime Foundation copies of canonical Scope Lock code."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import shutil


ROOT = Path(__file__).resolve().parent.parent
CANONICAL = (
    ROOT / "wuyong-task-wizard" / "internal-runtime" / "scope-lock"
)
RUNTIME = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-modules"
    / "wuyong-runtime-foundation"
    / "assets"
    / "runtime"
)
FILES = ("scope_guard.py", "git_scope.py")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    problems: list[str] = []
    for name in FILES:
        source = CANONICAL / name
        target = RUNTIME / name
        if not source.is_file():
            problems.append(f"canonical file missing: {source.relative_to(ROOT)}")
            continue
        if args.check:
            if not target.is_file():
                problems.append(f"runtime copy missing: {target.relative_to(ROOT)}")
            elif digest(source) != digest(target):
                problems.append(f"runtime copy hash mismatch: {name}")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    if problems:
        print("Scope Guard runtime sync: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print(f"Scope Guard runtime sync: {'PASS' if args.check else 'UPDATED'}")
    for name in FILES:
        print(f"- {name}: {digest(CANONICAL / name)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
