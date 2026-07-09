#!/usr/bin/env python3
"""Selftest for path boundary helper."""

from __future__ import annotations

import tempfile
from pathlib import Path

from path_boundary import evaluate_path_boundary


def main() -> int:
    problems: list[str] = []

    result = evaluate_path_boundary(["backend"], ["backend/tmp-test-artifacts"])
    if ["-g", "!backend/tmp-test-artifacts/**"] != result["rg_args"][:2]:
        problems.append("no-touch path was not converted to rg exclusion")
    if "--ignore" not in result["pytest_ignore_args"] or "backend/tmp-test-artifacts" not in result["pytest_ignore_args"]:
        problems.append("no-touch path was not converted to pytest ignore")

    overlap = evaluate_path_boundary(["backend"], ["backend/tmp-test-artifacts"])
    if not any(item["code"] == "allowed-no-touch-overlap" for item in overlap["violations"]):
        problems.append("allowed/no-touch overlap must be reported")

    windows = evaluate_path_boundary(["backend\\src"], ["backend\\tmp\\**"])
    if windows["allowed_paths"] != ["backend/src"] or windows["no_touch_paths"] != ["backend/tmp/**"]:
        problems.append("Windows separators were not normalized")

    drive_overlap = evaluate_path_boundary(["C:\\Repo\\Src"], ["c:\\repo\\src\\generated"])
    if drive_overlap["allowed_paths"] != ["c:/Repo/Src"] or drive_overlap["no_touch_paths"] != ["c:/repo/src/generated"]:
        problems.append("Windows drive letters must be canonicalized to lowercase")
    if not any(item["code"] == "allowed-no-touch-overlap" for item in drive_overlap["violations"]):
        problems.append("Windows drive letter overlap must be case-insensitive")

    drive_separate = evaluate_path_boundary(["C:\\Repo\\Src"], ["D:\\Repo\\Src\\generated"])
    if any(item["code"] == "allowed-no-touch-overlap" for item in drive_separate["violations"]):
        problems.append("different Windows drives must not overlap")

    mixed_absolute_relative = evaluate_path_boundary(["C:\\Repo\\Src"], ["Repo\\Src\\generated"])
    if any(item["code"] == "allowed-no-touch-overlap" for item in mixed_absolute_relative["violations"]):
        problems.append("absolute and relative paths must not overlap")

    escape = evaluate_path_boundary(["src\\..\\secrets"], ["build"])
    if not any(item["code"] == "path-escape" for item in escape["violations"]):
        problems.append("obvious .. escape in allowed_paths must be blocked")

    no_touch_escape = evaluate_path_boundary(["src"], ["src\\..\\secrets"])
    if not any(item["code"] == "path-escape" for item in no_touch_escape["violations"]):
        problems.append("obvious .. escape in no_touch_paths must be blocked")

    unc = evaluate_path_boundary(["src"], ["\\\\server\\share\\tmp"])
    if unc["no_touch_paths"] == ["server/share/tmp"]:
        problems.append("UNC no-touch path must not be misclassified as relative internal path")
    if not any(item["code"] == "unc-path-not-allowed" for item in unc["violations"]):
        problems.append("UNC paths must be blocked unless explicitly allowed")
    if not any("UNC" in item for item in unc["warnings"]):
        problems.append("UNC blocked path should include a warning")
    glob = evaluate_path_boundary(["backend"], ["backend/tmp/**"])
    if "!backend/tmp/**" not in glob["rg_args"]:
        problems.append("glob ** should be preserved in rg exclusion")

    empty = evaluate_path_boundary([], ["tmp"])
    if not any(item["code"] == "empty-allowed-paths" for item in empty["violations"]):
        problems.append("empty allowed_paths must block or warn explicitly")

    with tempfile.TemporaryDirectory(prefix="path-boundary-") as temp_root:
        root = Path(temp_root)
        allowed_dir = root / "repo" / "src"
        no_touch_dir = allowed_dir / "generated"
        no_touch_dir.mkdir(parents=True)
        resolved_overlap = evaluate_path_boundary([str(allowed_dir)], [str(no_touch_dir)])
        if not any(item["code"] == "allowed-no-touch-overlap" for item in resolved_overlap["violations"]):
            problems.append("existing paths must overlap after resolve(strict=False)")

        outside_dir = root / "outside"
        outside_dir.mkdir()
        link_path = allowed_dir / "link-out"
        try:
            link_path.symlink_to(outside_dir, target_is_directory=True)
        except OSError as exc:
            print(f"SKIP symlink escape test: {exc}")
        else:
            symlink_escape = evaluate_path_boundary([str(allowed_dir)], [str(link_path)])
            if any(item["code"] == "allowed-no-touch-overlap" for item in symlink_escape["violations"]):
                problems.append("symlink/junction escape must not overlap as an internal child after resolve")

    status = "PASS" if not problems else "FAIL"
    print(f"{status} path boundary selftest")
    print("problems:")
    print("\n".join(f"- {item}" for item in problems) if problems else "(none)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
