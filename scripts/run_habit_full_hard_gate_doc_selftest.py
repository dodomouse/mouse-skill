#!/usr/bin/env python3
"""Selftest that Full docs do not restore a fixed-count hard gate."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    paths = [
        ROOT / "wuyong-task-wizard/internal-modules/wuyong-habit-full/MODULE.md",
        ROOT / "wuyong-task-wizard/internal-modules/wuyong-habit-full/references/mode-contract.md",
    ]
    text = "\n".join(path.read_text(encoding="utf-8") for path in paths)
    problems: list[str] = []
    for marker in ("agent floor: 4", "minimum_active_agent_count: 4", "continuous_refill_target: 4"):
        if marker in text:
            problems.append(f"retired Full target remains: {marker}")
    if "parallel-independent" not in text and "独立" not in text:
        problems.append("Full docs must describe independent work-unit delegation")
    status = "PASS" if not problems else "FAIL"
    print(json.dumps({"status": status, "problems": problems}, ensure_ascii=False, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
