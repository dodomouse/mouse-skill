#!/usr/bin/env python3
"""Generate the compact public Skill and internal Module inventory."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "skill-map.md"
VERSION_REGISTRY = ROOT / "wuyong-skill-versions.md"
MODULE_REGISTRY = ROOT / "wuyong-task-wizard" / "internal-modules" / "registry.json"


def _version_registry() -> dict[str, object]:
    text = VERSION_REGISTRY.read_text(encoding="utf-8")
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    if not match:
        raise ValueError("wuyong-skill-versions.md lacks its fenced JSON registry")
    value = json.loads(match.group(1))
    if not isinstance(value, dict) or not isinstance(value.get("skills"), list):
        raise ValueError("public Skill registry is malformed")
    return value


def _module_registry() -> dict[str, object]:
    value = json.loads(MODULE_REGISTRY.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not isinstance(value.get("modules"), list):
        raise ValueError("internal Module registry is malformed")
    return value


def render() -> str:
    public = _version_registry()
    internal = _module_registry()
    skills = public["skills"]
    modules = internal["modules"]
    if public.get("installable_skill_count") != len(skills):
        raise ValueError("public Skill count does not match its registry")
    if internal.get("internal_module_count") != len(modules):
        raise ValueError("internal Module count does not match its registry")
    lines = [
        "# Wuyong Skill Map",
        "",
        "<!-- GENERATED PROJECTION: scripts/build_skill_map.py --write -->",
        "<!-- source_of_truth: wuyong-skill-versions.md -->",
        "<!-- source_of_truth: wuyong-task-wizard/internal-modules/registry.json -->",
        "",
        "本页是公开 Skill 与内部 Module 注册表的精简投影，不承载字段级运行合同。",
        "",
        f"## Public/installable Skills ({len(skills)})",
        "",
        "| Skill | 用途 |",
        "| --- | --- |",
    ]
    for item in skills:
        if not isinstance(item, dict) or not all(isinstance(item.get(key), str) for key in ("name", "description")):
            raise ValueError("public Skill registry contains an invalid item")
        lines.append(f"| `{item['name']}` | {item['description']} |")
    lines.extend(
        [
            "",
            "用户任务仍从 Wizard 进入；本表表示可安装清单，模型发现与直接调用规则由能力注册表表达。",
            "",
            f"## Registered internal modules ({len(modules)})",
            "",
            "| Module | 加载职责 |",
            "| --- | --- |",
        ]
    )
    for item in modules:
        if not isinstance(item, dict) or not all(isinstance(item.get(key), str) for key in ("module_id", "role")):
            raise ValueError("internal Module registry contains an invalid item")
        lines.append(f"| `{item['module_id']}` | `{item['role']}` |")
    lines.extend(
        [
            "",
            "普通直接执行不加载内部 Module；Scope Lock、测试结果记录、Foundation 与 Execution Adapter 不是注册 Module。",
            "",
            "## Legacy normalization",
            "",
            "退役调用名只由 `wuyong-task-wizard/internal-modules/legacy-invocation-map.json` 归一化，不对应可安装目录或注册项。",
            "",
            "一致性验证：",
            "",
            "```bash",
            "python3 scripts/build_skill_map.py --check",
            "python3 scripts/run_skill_map_consistency_selftest.py.source",
            "python3 scripts/validate_internal_modules.py",
            "python3 scripts/wuyong_skill_versions.py verify",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true")
    action.add_argument("--write", action="store_true")
    args = parser.parse_args()
    expected = render()
    if args.write:
        TARGET.write_text(expected, encoding="utf-8", newline="\n")
        print(json.dumps({"status": "PASS", "changed": True, "target": str(TARGET)}))
        return 0
    current = TARGET.read_text(encoding="utf-8") if TARGET.is_file() else ""
    status = "PASS" if current == expected else "FAIL"
    print(json.dumps({"status": status, "target": str(TARGET)}))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
