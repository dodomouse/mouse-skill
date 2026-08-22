#!/usr/bin/env python3
"""Generate/check README and cluster inventory projections from canonical registries."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from context_governance import extract_registry, invocation_class


ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
CLUSTER = ROOT / "WUYONG_SKILL_CLUSTER.md"
MODULE_REGISTRY = ROOT / "wuyong-task-wizard/internal-modules/registry.json"
GENERATED_BLOCK_RE = re.compile(
    r"<!-- BEGIN GENERATED: (?P<name>[A-Za-z0-9._-]+) -->.*?"
    r"<!-- END GENERATED: (?P=name) -->",
    re.S,
)


def skill_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in extract_registry(ROOT).get("skills", []):
        capability = json.loads((ROOT / item["path"] / "skill.capability.json").read_text(encoding="utf-8"))
        invocation = capability["invocation"]
        rows.append({
            "name": item["name"],
            "role": capability["notes"]["human_summary"].split("；", 1)[0].rstrip("。"),
            "invocation": invocation_class(invocation),
        })
    return rows


def module_rows() -> list[dict[str, Any]]:
    registry = json.loads(MODULE_REGISTRY.read_text(encoding="utf-8"))
    return [{"name": item["module_id"], "role": item["role"]} for item in registry.get("modules", [])]


def readme_section() -> str:
    skills = skill_rows()
    modules = module_rows()
    lines = [
        "## 当前能力面",
        "",
        "<!-- BEGIN GENERATED: public-capabilities -->",
        "<!-- SOURCE OF TRUTH: wuyong-skill-versions.md + skill.capability.json + internal module registry. DO NOT EDIT. -->",
        "",
        f"公开可安装 Skill 共 {len(skills)} 个；invocation 三轴由 capability metadata 决定：",
        "",
        "| Skill | Invocation | 角色 |",
        "| --- | --- | --- |",
    ]
    lines.extend(f"| `{row['name']}` | `{row['invocation']}` | {row['role']} |" for row in skills)
    lines.extend(["", f"注册内部 Module 共 {len(modules)} 个，全部为 `INTERNAL_ONLY`：", "", "```text"])
    lines.extend(row["name"] for row in modules)
    lines.extend([
        "```",
        "",
        "Architecture、Code Map、Business Map 与 Business Knowledge 保持用户可直接调用；Workflow Runtime 也保留兼容用户入口并允许 Wizard 按需发现。内部 Module 不进入公开 Registry。",
        "<!-- END GENERATED: public-capabilities -->",
        "",
    ])
    return "\n".join(lines)


def cluster_public_section() -> str:
    skills = skill_rows()
    lines = [
        "## Public discovery",
        "",
        "<!-- BEGIN GENERATED: public-capabilities -->",
        "<!-- SOURCE OF TRUTH: wuyong-skill-versions.md + skill.capability.json. DO NOT EDIT. -->",
        "",
        "| Component | Invocation |",
        "| --- | --- |",
    ]
    lines.extend(f"| `{row['name']}` | `{row['invocation']}` |" for row in skills)
    lines.extend(["", "Only `model_discoverable=true` descriptions pay catalog context cost; user-only entries remain installed and explicitly callable.", "<!-- END GENERATED: public-capabilities -->", ""])
    return "\n".join(lines)


def cluster_module_section() -> str:
    modules = module_rows()
    lines = [
        "## Registered internal capabilities",
        "",
        "<!-- BEGIN GENERATED: internal-capabilities -->",
        "<!-- SOURCE OF TRUTH: wuyong-task-wizard/internal-modules/registry.json + module.capability.json. DO NOT EDIT. -->",
        "",
        "| Capability | Invocation | Role |",
        "| --- | --- | --- |",
    ]
    lines.extend(f"| `{row['name']}` | `INTERNAL_ONLY` | `{row['role']}` |" for row in modules)
    lines.extend(["", "普通 Direct Execution 不按任务类别加载 Module；内部能力只由命中 branch 的 Wizard lazy-load。", "<!-- END GENERATED: internal-capabilities -->", ""])
    return "\n".join(lines)


def replace_section(text: str, heading: str, next_heading: str, replacement: str) -> str:
    pattern = re.compile(rf"^## {re.escape(heading)}\n.*?(?=^## {re.escape(next_heading)}\n)", re.M | re.S)
    if not pattern.search(text):
        raise ValueError(f"missing section {heading!r} before {next_heading!r}")
    return pattern.sub(replacement + "\n", text, count=1)


def expected() -> dict[Path, str]:
    readme = replace_section(README.read_text(encoding="utf-8"), "当前能力面", "执行成本合同", readme_section())
    cluster = CLUSTER.read_text(encoding="utf-8")
    cluster = replace_section(cluster, "Public discovery", "Registered internal capabilities", cluster_public_section())
    cluster = replace_section(cluster, "Registered internal capabilities", "Unregistered deterministic packages", cluster_module_section())
    return {README: readme, CLUSTER: cluster}


def handwritten_duplicate_problems() -> list[str]:
    """Reject hand-maintained inventory projections outside generated blocks."""
    skills = [row["name"] for row in skill_rows()]
    modules = [row["name"] for row in module_rows()]
    problems: list[str] = []
    for path in (README, CLUSTER):
        text = path.read_text(encoding="utf-8")
        authored = GENERATED_BLOCK_RE.sub("", text)
        relative = path.relative_to(ROOT).as_posix()
        for name in (*skills, *modules):
            if re.search(
                rf"^\|\s*`?{re.escape(name)}`?\s*\|[^\n]*\|\s*$",
                authored,
                re.M,
            ):
                problems.append(
                    f"{relative} contains handwritten duplicate inventory row for {name}"
                )
        if re.search(r"公开(?:可安装\s*)?Skill\s*共\s*\d+\s*个", authored):
            problems.append(f"{relative} contains handwritten duplicate public Skill count")
        if re.search(r"注册内部\s*Module\s*共\s*\d+\s*个", authored, re.I):
            problems.append(f"{relative} contains handwritten duplicate internal Module count")
    return sorted(set(problems))


def check_projections() -> list[str]:
    problems = handwritten_duplicate_problems()
    for path, rendered in expected().items():
        if path.read_text(encoding="utf-8") != rendered:
            problems.append(f"{path.relative_to(ROOT).as_posix()} generated projection is stale")
    return problems


def write_projections() -> list[str]:
    problems = handwritten_duplicate_problems()
    if problems:
        return problems
    for path, rendered in expected().items():
        path.write_text(rendered, encoding="utf-8")
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    problems = check_projections() if args.check else write_projections()
    print("PASS" if not problems else "FAIL")
    for problem in problems:
        print(f"- {problem}")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
