#!/usr/bin/env python3
"""Materialize or verify canonical and deployed Scope Drift runtime copies."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import shutil


ROOT = Path(__file__).resolve().parent.parent
CANONICAL = ROOT / "wuyong-task-wizard" / "internal-runtime" / "scope-lock"
RUNTIME = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "foundation"
    / "assets"
    / "runtime"
)
NAMES = ("scope_guard.py", "git_scope.py")
EXTRA_PROJECTIONS = (
    (
        CANONICAL / "selftest.py.source",
        (CANONICAL / "selftest.py",),
    ),
    (
        ROOT / "test" / "test_wizard_scope_lock.py.source",
        (ROOT / "test" / "test_wizard_scope_lock.py",),
    ),
    (
        ROOT / "scripts" / "sync_scope_guard_runtime.py.source",
        (ROOT / "scripts" / "sync_scope_guard_runtime.py",),
    ),
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    problems: list[str] = []
    for name in NAMES:
        source = CANONICAL / f"{name}.source"
        targets = (CANONICAL / name, RUNTIME / name)
        if not source.is_file():
            problems.append(f"source of truth missing: {source.relative_to(ROOT)}")
            continue
        if args.check:
            for target in targets:
                if not target.is_file():
                    problems.append(f"runtime copy missing: {target.relative_to(ROOT)}")
                elif digest(source) != digest(target):
                    problems.append(f"runtime copy hash mismatch: {target.relative_to(ROOT)}")
        else:
            for target in targets:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
    for source, targets in EXTRA_PROJECTIONS:
        if not source.is_file():
            problems.append(f"source of truth missing: {source.relative_to(ROOT)}")
            continue
        if args.check:
            for target in targets:
                if not target.is_file():
                    problems.append(f"runtime copy missing: {target.relative_to(ROOT)}")
                elif digest(source) != digest(target):
                    problems.append(f"runtime copy hash mismatch: {target.relative_to(ROOT)}")
        else:
            for target in targets:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
    if problems:
        print("Scope Drift runtime sync: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print(f"Scope Drift runtime sync: {'PASS' if args.check else 'UPDATED'}")
    for name in NAMES:
        print(f"- {name}: {digest(CANONICAL / f'{name}.source')}")
    print("- Scope tests and sync runtime: synchronized")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
