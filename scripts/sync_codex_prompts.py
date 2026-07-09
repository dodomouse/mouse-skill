#!/usr/bin/env python3
"""Sync repo slash command templates into a Codex prompts directory."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIR = ROOT / "docs" / "slash-commands"
DEFAULT_TARGET = Path.home() / ".codex" / "prompts"


@dataclass(frozen=True)
class SyncItem:
    source: str
    target: str
    action: str
    reason: str

    def to_dict(self) -> dict[str, str]:
        return {
            "source": self.source,
            "target": self.target,
            "action": self.action,
            "reason": self.reason,
        }


def command_files(source_dir: Path) -> list[Path]:
    if not source_dir.exists():
        return []
    return sorted(path for path in source_dir.glob("*.md") if path.name != "README.md")


def plan_sync(source_dir: Path, target_dir: Path, *, force: bool = False) -> list[SyncItem]:
    items: list[SyncItem] = []
    for source in command_files(source_dir):
        target = target_dir / source.name
        if not target.exists():
            action = "copy"
            reason = "target missing"
        elif target.read_text(encoding="utf-8") == source.read_text(encoding="utf-8"):
            action = "unchanged"
            reason = "content identical"
        elif force:
            action = "overwrite"
            reason = "force enabled"
        else:
            action = "skip"
            reason = "target exists with different content"
        items.append(SyncItem(source=source.as_posix(), target=target.as_posix(), action=action, reason=reason))
    return items


def apply_plan(items: list[SyncItem]) -> None:
    for item in items:
        if item.action not in {"copy", "overwrite"}:
            continue
        source = Path(item.source)
        target = Path(item.target)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")


def run(source_dir: Path = SOURCE_DIR, target_dir: Path = DEFAULT_TARGET, *, install: bool = False, force: bool = False) -> dict[str, Any]:
    items = plan_sync(source_dir, target_dir, force=force)
    if install:
        apply_plan(items)
    status = "PASS"
    return {
        "status": status,
        "source_dir": str(source_dir),
        "target_dir": str(target_dir),
        "install": install,
        "force": force,
        "items": [item.to_dict() for item in items],
        "summary": {
            "copy": sum(1 for item in items if item.action == "copy"),
            "overwrite": sum(1 for item in items if item.action == "overwrite"),
            "skip": sum(1 for item in items if item.action == "skip"),
            "unchanged": sum(1 for item in items if item.action == "unchanged"),
        },
    }


def print_text(result: dict[str, Any]) -> None:
    mode = "install" if result["install"] else "dry-run"
    print(f"sync_codex_prompts {mode}")
    print(f"source_dir: {result['source_dir']}")
    print(f"target_dir: {result['target_dir']}")
    for item in result["items"]:
        print(f"- {item['action']}: {Path(item['source']).name} -> {item['target']} ({item['reason']})")
    summary = result["summary"]
    print(
        "summary: "
        f"copy={summary['copy']} overwrite={summary['overwrite']} "
        f"skip={summary['skip']} unchanged={summary['unchanged']}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync docs/slash-commands templates to Codex prompts")
    parser.add_argument("--dry-run", action="store_true", help="Show planned changes without writing")
    parser.add_argument("--install", action="store_true", help="Copy templates into the target prompts directory")
    parser.add_argument("--force", action="store_true", help="Overwrite changed target files")
    parser.add_argument("--target", default=str(DEFAULT_TARGET), help="Prompt target directory")
    parser.add_argument("--source", default=str(SOURCE_DIR), help=argparse.SUPPRESS)
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    args = parser.parse_args()
    install = bool(args.install and not args.dry_run)
    result = run(Path(args.source), Path(args.target).expanduser(), install=install, force=args.force)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print_text(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
