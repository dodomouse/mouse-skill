#!/usr/bin/env python3
"""Verify that every tracked ``<file>.source`` matches its ``<file>`` twin.

``.source`` files keep an authored UTF-8 copy readable where local security
tooling presents the twin's worktree bytes as protected. The fixed sync tools
own only a few of those pairs, so this read-only check covers all of them and
a twin can no longer fall behind unnoticed. Pairs that differ on purpose are
listed in ``registry/source-pair-exemptions.json`` with a reason.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))

from run_tracked_python import tracked_source_bytes  # noqa: E402


ROOT = Path(__file__).resolve().parent.parent
SOURCE_SUFFIX = ".source"
EXEMPTIONS_RELATIVE_PATH = "registry/source-pair-exemptions.json"
EXEMPTIONS_SCHEMA_VERSION = "wuyong-source-pair-exemptions/v1"


def tracked_paths(root: Path) -> list[str]:
    completed = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        error = completed.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git ls-files failed: {error or completed.returncode}")
    return [item for item in completed.stdout.decode("utf-8").split("\0") if item]


def logical_bytes(path: Path) -> bytes:
    """Return file content with protected bytes resolved and newlines normalized."""

    return tracked_source_bytes(path).replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def load_exemptions(root: Path) -> tuple[dict[str, str], list[str]]:
    path = root / EXEMPTIONS_RELATIVE_PATH
    if not path.is_file():
        return {}, []
    problems: list[str] = []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {}, [f"{EXEMPTIONS_RELATIVE_PATH}: unreadable exemption registry: {exc}"]
    if not isinstance(payload, dict) or payload.get("schema_version") != EXEMPTIONS_SCHEMA_VERSION:
        return {}, [f"{EXEMPTIONS_RELATIVE_PATH}: schema_version must be {EXEMPTIONS_SCHEMA_VERSION}"]
    rows = payload.get("pairs")
    if not isinstance(rows, list):
        return {}, [f"{EXEMPTIONS_RELATIVE_PATH}: pairs must be a list"]
    exemptions: dict[str, str] = {}
    for index, row in enumerate(rows):
        source = row.get("source") if isinstance(row, dict) else None
        reason = row.get("reason") if isinstance(row, dict) else None
        if (
            not isinstance(source, str)
            or not source.endswith(SOURCE_SUFFIX)
            or not isinstance(reason, str)
            or not reason.strip()
        ):
            problems.append(
                f"{EXEMPTIONS_RELATIVE_PATH}: pairs[{index}] needs a .source path and a reason"
            )
            continue
        if source in exemptions:
            problems.append(f"{EXEMPTIONS_RELATIVE_PATH}: duplicate exemption {source}")
            continue
        exemptions[source] = reason.strip()
    return exemptions, problems


def evaluate(root: Path, tracked: Iterable[str], exemptions: dict[str, str]) -> dict[str, Any]:
    tracked_set = set(tracked)
    problems: list[str] = []
    identical: list[str] = []
    exempt: list[str] = []
    source_only: list[str] = []
    pending_delete: list[str] = []
    seen_exemptions: set[str] = set()

    for source in sorted(path for path in tracked_set if path.endswith(SOURCE_SUFFIX)):
        twin = source[: -len(SOURCE_SUFFIX)]
        if twin not in tracked_set:
            source_only.append(source)
            if source in exemptions:
                seen_exemptions.add(source)
                problems.append(f"{source}: exempted, but it has no tracked twin")
            continue
        source_exists = (root / source).is_file()
        twin_exists = (root / twin).is_file()
        if not source_exists and not twin_exists:
            pending_delete.append(source)
            if source in exemptions:
                seen_exemptions.add(source)
                problems.append(f"{source}: exempted, but the pair is deleted from the worktree")
            continue
        if not source_exists or not twin_exists:
            missing = source if not source_exists else twin
            problems.append(f"{source}: half-deleted pair; {missing} is missing from the worktree")
            continue
        same = logical_bytes(root / source) == logical_bytes(root / twin)
        if source in exemptions:
            seen_exemptions.add(source)
            if same:
                problems.append(f"{source}: stale exemption; the pair is identical")
            else:
                exempt.append(source)
            continue
        if same:
            identical.append(source)
        else:
            problems.append(
                f"{source}: differs from {twin}; sync the stale side or record an exemption"
            )

    for source in sorted(set(exemptions) - seen_exemptions):
        problems.append(f"{source}: exemption does not name a tracked .source file")

    return {
        "status": "PASS" if not problems else "FAIL",
        "pair_count": len(identical) + len(exempt),
        "identical_count": len(identical),
        "exempt": [{"source": source, "reason": exemptions[source]} for source in exempt],
        "source_only_count": len(source_only),
        "pending_delete_count": len(pending_delete),
        "problems": problems,
    }


def run(root: Path) -> dict[str, Any]:
    exemptions, registry_problems = load_exemptions(root)
    result = evaluate(root, tracked_paths(root), exemptions)
    if registry_problems:
        result["problems"] = [*registry_problems, *result["problems"]]
        result["status"] = "FAIL"
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    result = run(ROOT)
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(result["status"])
        print(
            f"pairs: {result['pair_count']} "
            f"(identical {result['identical_count']}, exempt {len(result['exempt'])}); "
            f"source-only: {result['source_only_count']}; "
            f"pending delete: {result['pending_delete_count']}"
        )
        for row in result["exempt"]:
            print(f"- exempt: {row['source']}: {row['reason']}")
        print("problems:")
        for problem in result["problems"] or ["(none)"]:
            print(f"- {problem}" if result["problems"] else problem)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
