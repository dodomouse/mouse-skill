#!/usr/bin/env python3
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

ROOT = Path.cwd()


def require(path: str) -> Path:
    p = ROOT / path
    if not p.exists():
        raise SystemExit(f"Missing required file: {path}")
    return p


def read(path: str) -> str:
    return require(path).read_text(encoding="utf-8")


def write(path: str, text: str) -> None:
    require(path).write_text(text, encoding="utf-8")


def extract_json_document(text: str) -> str:
    if text.lstrip().startswith("{"):
        return text
    fence = "```json"
    start = text.find(fence)
    if start == -1:
        raise ValueError("missing ```json fenced block")
    json_start = text.find("\n", start)
    end = text.find("```", json_start + 1)
    if json_start == -1 or end == -1:
        raise ValueError("unterminated ```json fenced block")
    return text[json_start + 1 : end].strip()


def format_registry_markdown(data: dict) -> str:
    rendered = json.dumps(data, ensure_ascii=False, indent=2)
    return (
        "# Wuyong Skill Versions\n\n"
        "Machine-readable registry for repo-managed `wuyong-*` skills.\n\n"
        "```json\n"
        f"{rendered}\n"
        "```\n"
    )


def replace_required(text: str, old: str, new: str, file: str) -> str:
    if old not in text:
        raise SystemExit(f"Expected text not found in {file}: {old[:120]}")
    return text.replace(old, new)


def patch_lite_skill() -> None:
    path = "wuyong-habit-lite/SKILL.md"
    text = read(path)

    text = text.replace(
        "description: 当用户需要使用吴勇默认执行习惯的轻量模式，只保留进度汇报、总耗时、北京时间、路径边界、Markdown 上下文摘要、证据索引和可验证收口，但不默认安装 CLI-Anything、不强制不少于 5 个 agents、不自动写知识库、不自动 commit 或 push 时使用。",
        "description: 当用户需要使用吴勇默认执行习惯的轻量模式，保留进度汇报、总耗时、北京时间、路径边界、Markdown 上下文摘要、证据索引、可验证收口，以及不少于 3 个轻量职责互补 agents，但不默认安装 CLI-Anything、不自动写知识库、不自动 commit 或 push 时使用。",
    )

    text = text.replace(
        "- 默认不强制不少于 5 个并行 agents；可以按任务需要做角色化思考，但不要为了形式虚构 agent。",
        "- 默认启用不少于 3 个轻量职责互补 agents；它们用于目标/边界、上下文/调查、验证/记录三类职责分工，不要求重型并行执行。",
    )

    text = text.replace(
        "默认关闭：\n\n- CLI-Anything 自动安装\n- 强制不少于 5 个 agents\n- 自动写长期知识库",
        "默认关闭：\n\n- CLI-Anything 自动安装\n- 重型不少于 6 个 agents 的 full 模式并行编排\n- 自动写长期知识库",
    )

    if "## 轻量 agents 职责模型" not in text:
        marker = "## 什么时候升级到 full"
        insert = """## 轻量 agents 职责模型

`wuyong-habit-lite` 默认不少于 3 个轻量职责互补 agents：

| Agent | 职责 | 边界 |
| --- | --- | --- |
| Planner / Boundary Agent | 澄清目标、边界、路径、验收和停止条件 | 不做大规模实现 |
| Investigator / Context Agent | 读取上下文、源码、文档、业务字典或约束 | 只读优先，不擅自扩大范围 |
| Verifier / Recorder Agent | 检查证据、记录结论、区分 pass / partial / blocked / unverified | 不把未验证内容写成通过 |

这 3 个 agents 是轻量职责分工，不要求像 full 模式那样进行重型并行执行。

"""
        if marker not in text:
            raise SystemExit(f"Marker not found in {path}: {marker}")
        text = text.replace(marker, insert + marker)

    write(path, text)


def patch_lite_readme() -> None:
    path = "wuyong-habit-lite/README.md"
    text = read(path)
    text = text.replace(
        "同时关闭默认自动安装、默认多 agents、默认写知识库、默认 commit/push。",
        "同时关闭默认自动安装、重型多 agents 编排、默认写知识库、默认 commit/push；但保留不少于 3 个轻量职责互补 agents。",
    )
    text = text.replace(
        "- skill 编写和审计\n- 上下文整理",
        "- skill 编写和审计\n- 上下文整理\n- 需要 3 个轻量职责互补 agents 的短中型任务",
    )
    text = text.replace(
        "| CLI-Anything 自动安装 | 关闭 | 开启 |",
        "| CLI-Anything 自动安装 | 关闭 | 开启 |",
    )
    if "## 轻量 agents" not in text:
        text += """

## 轻量 agents

`wuyong-habit-lite` 默认启用不少于 3 个轻量职责互补 agents：

1. Planner / Boundary Agent
2. Investigator / Context Agent
3. Verifier / Recorder Agent

它们用于提高任务质量，但不启用 full 模式的重型不少于 6 agents 编排。
"""
    write(path, text)


def patch_lite_config() -> None:
    path = "wuyong-habit-lite/config.yaml"
    text = read(path)
    old = """agents:
  require_parallel_agents: false
  minimum_agents: 0
  use_role_separation_when_helpful: true
"""
    new = """agents:
  require_parallel_agents: true
  minimum_agents: 3
  require_complementary_roles: true
  lightweight_roles: true
"""
    text = replace_required(text, old, new, path)
    write(path, text)


def patch_lite_contract() -> None:
    path = "wuyong-habit-lite/references/mode-contract.md"
    text = read(path)
    text = text.replace(
        "- 强制不少于 5 个 agents\n- 自动写长期知识库",
        "- 重型不少于 6 个 agents 的 full 模式并行编排\n- 自动写长期知识库",
    )
    if "## 轻量 agents 下限" not in text:
        text += """

## 轻量 agents 下限

lite 模式默认不少于 3 个轻量职责互补 agents：

1. Planner / Boundary Agent：澄清目标、边界、路径、验收和停止条件。
2. Investigator / Context Agent：读取上下文、源码、文档、业务字典或约束。
3. Verifier / Recorder Agent：检查证据、记录结论、区分 pass / partial / blocked / unverified。

这 3 个 agents 是轻量职责分工，不代表 full 模式的重型执行编排。
"""
    write(path, text)


def patch_full_skill() -> None:
    path = "wuyong-habit-full/SKILL.md"
    text = read(path)

    text = text.replace(
        "description: 当用户需要完整启用吴勇默认执行习惯，包括每 30 秒进度、总耗时、北京时间、CLI-Anything 检查或安装、不少于 5 个职责互补 agents、持续执行、同模型容量不足重试、Apps/Connectors 韧性、knowledge/context sink、README governance gate、auto git publish 和 playdown 联动进度时使用；只应在用户明确要求 full、长任务、正式执行或 playdown 阶段使用。",
        "description: 当用户需要完整启用吴勇默认执行习惯，包括每 30 秒进度、总耗时、北京时间、CLI-Anything 检查或安装、不少于 6 个职责互补 agents、持续执行、同模型容量不足重试、Apps/Connectors 韧性、knowledge/context sink、README governance gate、auto git publish 和 playdown 联动进度时使用；只应在用户明确要求 full、长任务、正式执行或 playdown 阶段使用。",
    )

    text = text.replace(
        "- 默认启用不少于 5 个职责互补的并行 agents。",
        "- 默认启用不少于 6 个职责互补的并行 agents。",
    )
    text = text.replace(
        "6. 建立不少于 5 个职责互补 agents 的协作模型。",
        "6. 建立不少于 6 个职责互补 agents 的协作模型。",
    )

    if "## Full agents 职责模型" not in text:
        marker = "## 标准流程"
        insert = """## Full agents 职责模型

`wuyong-habit-full` 默认不少于 6 个职责互补 agents：

| Agent | 职责 | 边界 |
| --- | --- | --- |
| Planner / Orchestrator | 拆解目标、规划阶段、控制范围、统一收口 | 不直接替代验证 |
| Environment / Dependency Agent | 检查运行环境、依赖、CLI-Anything、连接器状态 | 不修改业务逻辑 |
| Investigator / Codebase Agent | 读取源码、文档、上下文、历史任务和约束 | 只读优先 |
| Executor / Builder Agent | 执行实现、配置、脚本或工程改动 | 不越权修改 |
| Verifier / Tester Agent | 运行测试、复现失败、确认验收和回归 | 不把 smoke 冒充完整验收 |
| Recorder / Evidence Agent | 记录进度、命令、证据、handoff、knowledge/context sink | 不伪造证据 |

"""
        if marker not in text:
            raise SystemExit(f"Marker not found in {path}: {marker}")
        text = text.replace(marker, insert + marker)

    write(path, text)


def patch_full_readme() -> None:
    path = "wuyong-habit-full/README.md"
    text = read(path)
    text = text.replace(
        "- 需要不少于 5 个职责互补 agents",
        "- 需要不少于 6 个职责互补 agents",
    )
    text = text.replace(
        "| 不少于 5 agents | 不强制 | 强制 |",
        "| agents 下限 | 不少于 3 个轻量职责互补 agents | 不少于 6 个职责互补 agents |",
    )
    if "## Full agents" not in text:
        text += """

## Full agents

`wuyong-habit-full` 默认启用不少于 6 个职责互补 agents：

1. Planner / Orchestrator
2. Environment / Dependency Agent
3. Investigator / Codebase Agent
4. Executor / Builder Agent
5. Verifier / Tester Agent
6. Recorder / Evidence Agent
"""
    write(path, text)


def patch_full_config() -> None:
    path = "wuyong-habit-full/config.yaml"
    text = read(path)
    old = """agents:
  require_parallel_agents: true
  minimum_agents: 5
  require_complementary_roles: true
"""
    new = """agents:
  require_parallel_agents: true
  minimum_agents: 6
  require_complementary_roles: true
"""
    text = replace_required(text, old, new, path)
    write(path, text)


def patch_full_contract() -> None:
    path = "wuyong-habit-full/references/mode-contract.md"
    text = read(path)
    text = text.replace(
        "- 不少于 5 个职责互补 agents",
        "- 不少于 6 个职责互补 agents",
    )
    if "## Full agents 下限" not in text:
        text += """

## Full agents 下限

full 模式默认不少于 6 个职责互补 agents：

1. Planner / Orchestrator
2. Environment / Dependency Agent
3. Investigator / Codebase Agent
4. Executor / Builder Agent
5. Verifier / Tester Agent
6. Recorder / Evidence Agent
"""
    write(path, text)


def patch_versions() -> None:
    for skill in ["wuyong-habit-lite", "wuyong-habit-full"]:
        write(f"{skill}/VERSION", "1.1\n")

    path = "wuyong-skill-versions.md"
    data = json.loads(extract_json_document(read(path)))
    data["updated_at"] = date.today().isoformat()
    for item in data.get("skills", []):
        if item.get("name") == "wuyong-habit-lite":
            item["version"] = "1.1"
            item["description"] = "吴勇默认执行习惯轻量模式：进度、耗时、北京时间、路径边界、Markdown 上下文摘要、证据索引，以及不少于 3 个轻量职责互补 agents；默认不安装、不写库、不提交、不推送。"
        elif item.get("name") == "wuyong-habit-full":
            item["version"] = "1.1"
            item["description"] = "吴勇默认执行习惯完整模式：承接 wuyong-habit 4.2 的 CLI-Anything、不少于 6 个 agents、持续执行、自动恢复、knowledge/context sink 和 auto git publish。"
    write(path, format_registry_markdown(data))


def patch_self_tests() -> None:
    lite_sh = read("wuyong-habit-lite/scripts/self-test.sh")
    if "minimum_agents: 3" not in lite_sh:
        lite_sh = lite_sh.replace(
            'grep -q "核心约束" "$skill_dir/SKILL.md"',
            'grep -q "核心约束" "$skill_dir/SKILL.md"\n'
            'grep -q "minimum_agents: 3" "$skill_dir/config.yaml"\n'
            'grep -q "require_parallel_agents: true" "$skill_dir/config.yaml"\n'
            'grep -q "require_complementary_roles: true" "$skill_dir/config.yaml"',
        )
    write("wuyong-habit-lite/scripts/self-test.sh", lite_sh)

    full_sh = read("wuyong-habit-full/scripts/self-test.sh")
    if "minimum_agents: 6" not in full_sh:
        full_sh = full_sh.replace(
            'grep -q "核心约束" "$skill_dir/SKILL.md"',
            'grep -q "核心约束" "$skill_dir/SKILL.md"\n'
            'grep -q "minimum_agents: 6" "$skill_dir/config.yaml"\n'
            'grep -q "require_parallel_agents: true" "$skill_dir/config.yaml"\n'
            'grep -q "require_complementary_roles: true" "$skill_dir/config.yaml"',
        )
    write("wuyong-habit-full/scripts/self-test.sh", full_sh)

    lite_ps1 = read("wuyong-habit-lite/scripts/self-test.ps1")
    if "minimum_agents: 3" not in lite_ps1:
        lite_ps1 += """
$config = Get-Content (Join-Path $skillDir "config.yaml") -Raw
if (-not $config.Contains("minimum_agents: 3")) { throw "Missing minimum_agents: 3" }
if (-not $config.Contains("require_parallel_agents: true")) { throw "Missing require_parallel_agents: true" }
if (-not $config.Contains("require_complementary_roles: true")) { throw "Missing require_complementary_roles: true" }
"""
    write("wuyong-habit-lite/scripts/self-test.ps1", lite_ps1)

    full_ps1 = read("wuyong-habit-full/scripts/self-test.ps1")
    if "minimum_agents: 6" not in full_ps1:
        full_ps1 += """
$config = Get-Content (Join-Path $skillDir "config.yaml") -Raw
if (-not $config.Contains("minimum_agents: 6")) { throw "Missing minimum_agents: 6" }
if (-not $config.Contains("require_parallel_agents: true")) { throw "Missing require_parallel_agents: true" }
if (-not $config.Contains("require_complementary_roles: true")) { throw "Missing require_complementary_roles: true" }
"""
    write("wuyong-habit-full/scripts/self-test.ps1", full_ps1)


def patch_root_readme() -> None:
    path = "README.md"
    text = read(path)

    text = text.replace(
        "- 默认不强制不少于 5 个 agents",
        "- 默认启用不少于 3 个轻量职责互补 agents",
    )
    text = text.replace(
        "- 不少于 5 个职责互补 agents",
        "- 不少于 6 个职责互补 agents",
    )
    text = text.replace(
        "默认不安装、不写库、不提交、不推送",
        "默认不安装、不写库、不提交、不推送，并启用不少于 3 个轻量职责互补 agents",
    )

    write(path, text)


def main() -> None:
    required = [
        "wuyong-habit-lite/SKILL.md",
        "wuyong-habit-lite/README.md",
        "wuyong-habit-lite/config.yaml",
        "wuyong-habit-lite/references/mode-contract.md",
        "wuyong-habit-full/SKILL.md",
        "wuyong-habit-full/README.md",
        "wuyong-habit-full/config.yaml",
        "wuyong-habit-full/references/mode-contract.md",
        "wuyong-skill-versions.md",
        "README.md",
    ]
    for p in required:
        require(p)

    patch_lite_skill()
    patch_lite_readme()
    patch_lite_config()
    patch_lite_contract()

    patch_full_skill()
    patch_full_readme()
    patch_full_config()
    patch_full_contract()

    patch_versions()
    patch_self_tests()
    patch_root_readme()

    print("Patched wuyong-habit-lite to minimum_agents=3.")
    print("Patched wuyong-habit-full to minimum_agents=6.")
    print("Versions bumped to 1.1.")
    print("Next validation commands:")
    print("  python3 scripts/wuyong_skill_versions.py verify")
    print("  bash wuyong-habit-lite/scripts/self-test.sh")
    print("  bash wuyong-habit-full/scripts/self-test.sh")
    print("  bash wuyong-habit/scripts/self-test.sh")
    print("  bash wuyong-task-wizard/internal-modules/wuyong-task-playdown/scripts/self-test.sh")


if __name__ == "__main__":
    main()
