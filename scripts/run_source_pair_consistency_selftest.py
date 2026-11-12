#!/usr/bin/env python3
"""Selftest for the .source twin consistency check."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))

import source_pair_consistency as pairs  # noqa: E402


def write(root: Path, relative: str, content: bytes) -> str:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return relative


def main() -> int:
    problems: list[str] = []

    def expect(label: str, result: dict, status: str, fragment: str | None = None) -> None:
        if result["status"] != status:
            problems.append(f"{label}: expected {status}, got {result['status']}: {result['problems']}")
        elif fragment is not None and not any(fragment in item for item in result["problems"]):
            problems.append(f"{label}: expected a problem containing {fragment!r}: {result['problems']}")

    with tempfile.TemporaryDirectory(prefix="source-pair-selftest-") as temporary:
        root = Path(temporary)
        same = [write(root, "a.py", b"x = 1\n"), write(root, "a.py.source", b"x = 1\r\n")]
        only = [write(root, "only.py.source", b"x = 1\n")]
        drift = [write(root, "b.py", b"x = 1\n"), write(root, "b.py.source", b"x = 2\n")]

        result = pairs.evaluate(root, same + only, {})
        expect("identical pair with CRLF twin", result, "PASS")
        if result["identical_count"] != 1 or result["source_only_count"] != 1:
            problems.append(f"identical/source-only counts are wrong: {result}")

        expect("unlisted drift", pairs.evaluate(root, drift, {}), "FAIL", "differs from b.py")

        result = pairs.evaluate(root, drift, {"b.py.source": "wrapper"})
        expect("exempt drift", result, "PASS")
        if [row["source"] for row in result["exempt"]] != ["b.py.source"]:
            problems.append(f"exempt pair was not reported: {result}")

        expect(
            "stale exemption",
            pairs.evaluate(root, same, {"a.py.source": "wrapper"}),
            "FAIL",
            "stale exemption",
        )
        expect(
            "exemption without a tracked source",
            pairs.evaluate(root, same, {"missing.py.source": "wrapper"}),
            "FAIL",
            "does not name a tracked .source file",
        )
        expect(
            "exemption on a source-only file",
            pairs.evaluate(root, only, {"only.py.source": "wrapper"}),
            "FAIL",
            "no tracked twin",
        )

        (root / "b.py").unlink()
        expect("half-deleted pair", pairs.evaluate(root, drift, {}), "FAIL", "half-deleted pair")
        (root / "b.py.source").unlink()
        result = pairs.evaluate(root, drift, {})
        expect("pair deleted from the worktree", result, "PASS")
        if result["pending_delete_count"] != 1:
            problems.append(f"pending delete was not counted: {result}")

        registry = root / pairs.EXEMPTIONS_RELATIVE_PATH
        registry.parent.mkdir(parents=True, exist_ok=True)
        registry.write_text('{"schema_version": "other", "pairs": []}', encoding="utf-8")
        if not pairs.load_exemptions(root)[1]:
            problems.append("an unknown exemption schema_version must be rejected")
        registry.write_text(
            '{"schema_version": "%s", "pairs": [{"source": "a.py.source", "reason": " "}]}'
            % pairs.EXEMPTIONS_SCHEMA_VERSION,
            encoding="utf-8",
        )
        if not pairs.load_exemptions(root)[1]:
            problems.append("an exemption without a reason must be rejected")

    if problems:
        print("FAIL source-pair-consistency-selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS source-pair-consistency-selftest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
