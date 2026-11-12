#!/usr/bin/env python3
"""Business Map autonomy and evidence-boundary contract regression."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
BUSINESS = ROOT / "wuyong-business-map"


def run(script: Path) -> tuple[int, str, str]:
    environment = os.environ.copy()
    environment.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    completed = subprocess.run(
        [sys.executable, str(script)],
        cwd=ROOT,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    return (
        completed.returncode,
        completed.stdout.decode("utf-8", errors="replace"),
        completed.stderr.decode("utf-8", errors="replace"),
    )


def main() -> int:
    problems: list[str] = []
    for label, script in (
        ("bootstrap", BUSINESS / "scripts" / "business_kb_bootstrap_selftest.py"),
        ("source/claim/no-vendor", BUSINESS / "scripts" / "consolidated_intake_selftest.py"),
        ("knowledge lifecycle", BUSINESS / "scripts" / "business_map_lifecycle_selftest.py"),
        ("context projection", BUSINESS / "scripts" / "business_context_projection_selftest.py"),
        (
            "code-business link admission",
            BUSINESS / "scripts" / "code_business_link_admission_selftest.py",
        ),
    ):
        code, stdout, stderr = run(script)
        if code:
            problems.append(f"{label} selftest failed ({code}): {stdout}\n{stderr}")

    skill_text = (BUSINESS / "SKILL.md").read_text(encoding="utf-8")
    required_phrases = (
        "唯一 canonical write/admission owner",
        "`BUILD`",
        "`MAINTAIN`",
        "`PROMOTE`",
        "`PROJECT`",
        "ADMIT|SUPERSEDE|CONFLICT|REVIEW_REQUIRED|REJECT",
        "用户明确初始化、生成、更新或维护时，当前任务授权项目内必要扫描与写入",
        "bootstrap 只创建空 schema，不虚构 source、claim、entity 或 relation",
        "registry/context-pointers.json",
    )
    for phrase in required_phrases:
        if phrase not in skill_text:
            problems.append(f"Business Map skill missing autonomy contract: {phrase}")
    forbidden_phrases = (
        "无 `target_kb.root`：只能 plan/proposal",
        "写入前必须有 Policy Decision",
        "缺 root/授权/source registry",
    )
    for phrase in forbidden_phrases:
        if phrase in skill_text:
            problems.append(f"stale duplicate write gate remains: {phrase}")

    capability = json.loads((BUSINESS / "skill.capability.json").read_text(encoding="utf-8"))
    confirmations = capability["risk"]["requires_user_confirmation"]
    for stale in ("TARGET_KB_ROOT scan", "target knowledge base write"):
        if stale in confirmations:
            problems.append(f"capability still requires duplicate confirmation: {stale}")
    writes = "\n".join(capability["risk"]["writes"])
    if "minimal source registry" not in writes or "project-local" not in writes:
        problems.append("capability does not expose project-local bootstrap writes")

    if problems:
        print("FAIL business map function contract selftest")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print("PASS business map function contract selftest (autonomy + evidence boundaries)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
